"""One directory per AWXBackup, and the finalizer that is only kept when the directory is removed on delete."""
import ast
import os
import unittest

import harness
from harness import run

INIT = 'roles/backup/tasks/init.yml'
CREATION = 'roles/backup/tasks/creation.yml'
CHECK_DIR = 'roles/backup/tasks/check_backup_dir.yml'
DELETE = 'roles/backup/tasks/delete_backup.yml'
RESTORE_VALIDATE = 'roles/restore/tasks/validate.yml'
FINALIZER = 'awx.ansible.com/finalizer'
NOW = '2024-01-01-000000'
UID_A = '0a1b2c3d-1111-4222-8333-444455556666'
UID_B = '9f8e7d6c-1111-4222-8333-444455556666'


def backup(uid, finalizers=None, status=None):
    meta = {'name': 'test', 'namespace': 'ns', 'uid': uid}
    if finalizers is not None:
        meta['finalizers'] = finalizers
    return {'metadata': meta, 'status': status or {}}


def start(uid):
    """init.yml for a new backup with the given uid; returns the directory it made."""
    r = run(INIT, {'finalizer_run': False, 'backup_pvc': 'x', 'create_backup_pvc': False, 'now': NOW,
                   'this_backup': {'resources': [backup(uid)]}, 'dump_vars': ['backup_dir']},
            k8s_db={'PersistentVolumeClaim/x': {'metadata': {'name': 'x'}}}, drop=('backup_dir',))
    return r


class DirectoryTests(unittest.TestCase):
    def test_two_backups_in_the_same_second_get_two_directories(self):
        a, b = start(UID_A), start(UID_B)
        self.assertEqual(a.rc, 0, a.out)
        self.assertEqual(b.rc, 0, b.out)
        dir_a, dir_b = a.facts()['backup_dir'], b.facts()['backup_dir']
        self.assertEqual(dir_a, '/backups/tower-openshift-backup-%s-%s' % (NOW, UID_A))
        self.assertNotEqual(dir_a, dir_b)
        # the directory is really made, with the name that is in the status
        with open(os.path.join(a.sandbox, 'execs.log')) as f:
            made = [ast.literal_eval(line) for line in f]
        self.assertIn(['mkdir', '-p', a.sandbox + dir_a], made)
        self.assertTrue(a.exists(dir_a.lstrip('/')) and not a.exists(dir_b.lstrip('/')))

    def test_the_new_name_passes_the_checks_of_backup_and_restore(self):
        value = '/backups/tower-openshift-backup-%s-%s' % (NOW, UID_A)
        self.assertEqual(run(CHECK_DIR, {'backup_dir': value}).rc, 0)
        r = run(RESTORE_VALIDATE, {'backup_dir': value})
        self.assertEqual(r.rc, 0, r.out)

    def test_restore_still_accepts_the_names_of_earlier_backups(self):
        for value in ['/backups/tower-openshift-backup-2024-01-01-000000', '/backups/tower-openshift-backup-2021-04-02-032508']:
            self.assertEqual(run(RESTORE_VALIDATE, {'backup_dir': value}).rc, 0, value)

    def test_an_odd_uid_does_not_pass_the_check(self):
        for uid in ['x/../../etc', 'a b', 'x;touch marker']:
            r = start(uid)
            self.assertNotEqual(r.rc, 0, uid)
            self.assertNotIn('execs.log', os.listdir(r.sandbox), uid)

    def test_the_directory_of_a_new_backup_is_removed_on_delete(self):
        name = 'backups/tower-openshift-backup-%s-%s' % (NOW, UID_A)
        r = run(DELETE, {'backup_dir': '/' + name}, files={name + '/tower.db': 'dump', 'backups/keep/data.txt': 'keep'})
        self.assertEqual(r.rc, 0, r.out)
        self.assertFalse(r.exists(name))
        self.assertTrue(r.exists('backups/keep/data.txt'))


def creation(finalizers, clean, **extra):
    """creation.yml of a backup that is complete (status.backupDirectory is set): only the first tasks run."""
    db = {'AWXBackup/test': backup(UID_A, finalizers, {'backupDirectory': '/backups/x', 'backupClaim': 'c'})}
    variables = {'finalizer_run': False, 'clean_backup_on_delete': clean, 'set_self_labels': False, 'backup_complete': False}
    variables.update(extra)
    return run(CREATION, variables, k8s_db=db)


class FinalizerTests(unittest.TestCase):
    def test_removed_when_the_directory_is_not_removed_on_delete(self):
        for clean in (False, 'false', 'False'):
            r = creation([FINALIZER], clean)
            self.assertEqual(r.rc, 0, r.out)
            self.assertEqual(r.db()['AWXBackup/test']['metadata']['finalizers'], [], clean)

    def test_kept_when_the_directory_is_removed_on_delete(self):
        for clean in (True, 'true', 'True'):
            r = creation([FINALIZER], clean)
            self.assertEqual(r.rc, 0, r.out)
            self.assertEqual(r.db()['AWXBackup/test']['metadata']['finalizers'], [FINALIZER], clean)
            self.assertFalse(r.exists('patches.log'))

    def test_a_finalizer_of_somebody_else_stays_where_the_position_changes(self):
        for before in (['other.example/f', FINALIZER], [FINALIZER, 'other.example/f'], ['a', FINALIZER, 'b']):
            r = creation(before, False)
            self.assertEqual(r.rc, 0, r.out)
            self.assertEqual(r.db()['AWXBackup/test']['metadata']['finalizers'], [f for f in before if f != FINALIZER])

    def test_nothing_to_do_without_the_finalizer(self):
        for before in (None, [], ['other.example/f']):
            r = creation(before, False)
            self.assertEqual(r.rc, 0, r.out)
            self.assertFalse(r.exists('patches.log'))


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
