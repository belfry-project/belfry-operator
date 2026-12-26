"""A restore from a backup that is not complete says so."""
import unittest

import harness
from harness import run


class RestoreFromABackupThatIsNotComplete(unittest.TestCase):
    def init(self, db):
        v = {'backup_name': 'b1', 'backup_kind': 'AWXBackup', 'backup_api_version': 'awx.ansible.com/v1beta1', 'backup_pvc': '', 'no_log': False}
        return run('roles/restore/tasks/init.yml', v, k8s_db=db, drop=('backup_dir',))

    def test_a_backup_that_does_not_exist(self):
        r = self.init({})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('Cannot restore from AWXBackup b1: it does not exist', r.out)

    def test_a_backup_without_a_complete_status(self):
        for status in ({}, {'backupClaim': 'c'}, {'backupDirectory': '/backups/x'}, {'backupClaim': '', 'backupDirectory': ''}):
            r = self.init({'AWXBackup/b1': {'metadata': {'name': 'b1'}, 'status': status}})
            self.assertNotEqual(r.rc, 0, status)
            self.assertIn('Cannot restore from AWXBackup b1', r.out)
            self.assertIn('the backup is not complete', r.out)
            self.assertNotIn('has no attribute', r.out)

    def test_a_backup_without_any_status(self):
        r = self.init({'AWXBackup/b1': {'metadata': {'name': 'b1'}}})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('the backup is not complete', r.out)

    def test_a_complete_backup_still_restores(self):
        status = {'backupClaim': 'c', 'backupDirectory': '/backups/tower-openshift-backup-2024-01-01-000000'}
        r = self.init({'AWXBackup/b1': {'metadata': {'name': 'b1'}, 'status': status}, 'PersistentVolumeClaim/c': {'metadata': {'name': 'c'}}})
        self.assertNotIn('Cannot restore from', r.out)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
