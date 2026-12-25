"""Regression tests: the spec of a resource becomes extra variables, which beat the variables a task sets itself.
Values that end up in a path or a delete call are checked, whatever variable they come from."""
import os
import unittest

import harness
from harness import run

DELETE = 'roles/backup/tasks/delete_backup.yml'
CHECK_DIR = 'roles/backup/tasks/check_backup_dir.yml'
BACKUP_INIT = 'roles/backup/tasks/init.yml'
CHECK_TMP = 'roles/restore/tasks/check_tmp_file.yml'
RESTORE_CLEANUP = 'roles/restore/tasks/cleanup.yml'
IMPORT_VARS = 'roles/restore/tasks/import_vars.yml'
KEEP = 'backups/keep/data.txt'
BACKUP = 'backups/tower-openshift-backup-2024-01-01-000000'
FILES = {KEEP: 'keep', BACKUP + '/tower.db': 'dump'}
BAD_DIRS = ['/backups', '/', '/etc', '/backups/..', '/backups/../etc', '/backups/.', '/backups/x/../..', '/backups/a b',
            '/backups/x; touch @SANDBOX@/marker', '/backups/$(touch @SANDBOX@/marker)', '', 'backups/x']


class DeleteBackupTests(unittest.TestCase):
    def test_the_directory_of_a_backup_is_removed(self):
        r = run(DELETE, {'backup_dir': '/backups/tower-openshift-backup-2024-01-01-000000'}, files=FILES)
        self.assertEqual(r.rc, 0, r.out)
        self.assertFalse(r.exists(BACKUP))
        self.assertTrue(r.exists(KEEP))

    def test_other_values_remove_nothing_and_do_not_block_the_deletion(self):
        for value in BAD_DIRS:
            r = run(DELETE, {'backup_dir': value}, files=FILES)
            self.assertEqual(r.rc, 0, (value, r.out))
            self.assertIn('was not removed', r.out, value)
            self.assertTrue(r.exists(KEEP), value)
            self.assertTrue(r.exists(BACKUP + '/tower.db'), value)
            self.assertFalse(r.exists('marker'), value)


class BackupDirectoryTests(unittest.TestCase):
    def test_check(self):
        for value in ['/backups/tower-openshift-backup-2024-01-01-000000', '/backups/x.y_z-1']:
            self.assertEqual(run(CHECK_DIR, {'backup_dir': value}).rc, 0, value)
        for value in BAD_DIRS:
            r = run(CHECK_DIR, {'backup_dir': value})
            self.assertNotEqual(r.rc, 0, value)
            self.assertIn('must be a directory below /backups', r.out, value)

    def test_a_directory_from_the_spec_is_not_used_by_a_backup(self):
        # backup_dir as a field of the resource beats the variable that init.yml sets
        r = run(BACKUP_INIT, {'backup_dir': '/backups/../etc', 'finalizer_run': False, 'backup_pvc': 'x', 'create_backup_pvc': False,
                              'now': '2024-01-01',
                              'this_backup': {'resources': [{'metadata': {'uid': '0a1b2c3d-1111-4222-8333-444455556666'}}]}}, k8s_db={'PersistentVolumeClaim/x': {'metadata': {'name': 'x'}}})
        self.assertNotEqual(r.rc, 0, r.out)
        self.assertIn('must be a directory below /backups', r.out)
        self.assertNotIn('execs.log', os.listdir(r.sandbox))


class TemporaryFileTests(unittest.TestCase):
    def test_check(self):
        for value in ['/tmp/ansible.abc123', '/tmp/ansible.x_1.json', '/var/tmp/ansible.q']:
            self.assertEqual(run(CHECK_TMP, {'_tmp_file_path': value}).rc, 0, value)
        for value in ['/etc/passwd', '/tmp', '/tmp/x', '/tmp/ansible.', '/tmp/a/ansible.x', '/home/user/ansible.x', '/tmp/../etc/ansible.x', '']:
            r = run(CHECK_TMP, {'_tmp_file_path': value})
            self.assertNotEqual(r.rc, 0, value)

    def test_cleanup_only_removes_files_of_the_restore(self):
        r = run(RESTORE_CLEANUP, {'tmp_spec': {'path': '@SANDBOX@/victim.txt'}, 'tmp_secrets': {'path': '@SANDBOX@/victim2.txt'}},
                files={'victim.txt': 'a', 'victim2.txt': 'b'}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        self.assertTrue(r.exists('victim.txt') and r.exists('victim2.txt'))

    def test_a_file_name_from_the_spec_is_not_written_to(self):
        r = run(IMPORT_VARS, {'tmp_spec': {'path': '@SANDBOX@/victim.txt'}}, files={'victim.txt': 'original', BACKUP + '/awx_object': 'x: 1'},
                drop=('spec',))
        self.assertNotEqual(r.rc, 0, r.out)
        with open(os.path.join(r.sandbox, 'victim.txt')) as f:
            self.assertEqual(f.read(), 'original')


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
