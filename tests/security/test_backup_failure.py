"""A backup that fails removes its own unfinished directory and shows why, without the password."""
import os
import unittest

import harness
from harness import run, secret_data

CREATION = 'roles/backup/tasks/creation.yml'
UID = '0a1b2c3d-1111-4222-8333-444455556666'
PASSWORD = 'dummy-password'
STATUS = {'secretKeySecret': 'sk', 'adminPasswordSecret': 'ap', 'broadcastWebsocketSecret': 'bw', 'postgresConfigurationSecret': 'pgc'}
VARS = {'finalizer_run': False, 'clean_backup_on_delete': False, 'set_self_labels': False, 'backup_complete': False, 'backup_pvc': '',
        'create_backup_pvc': True, 'deployment_name': 'awx', 'kind': 'AWXBackup', 'api_version': 'awx.ansible.com/v1beta1',
        'precreate_partition_hours': 0, 'no_log': True, 'awx_postgres_pass': PASSWORD}


def cluster(task_pod=False):
    db = {'AWXBackup/test': {'metadata': {'name': 'test', 'namespace': 'ns', 'uid': UID}, 'status': {}},
          'AWX/awx': {'metadata': {'name': 'awx', 'uid': 'u'}, 'spec': {}, 'status': STATUS},
          'Secret/pgc': {'data': secret_data(password=PASSWORD), 'type': 'Opaque'}}
    for name in ('sk', 'ap', 'bw'):
        db['Secret/' + name] = {'data': {'k': harness.b64('v')}, 'type': 'Opaque'}
    for name in ('awx-receptor-ca', 'awx-receptor-work-signing'):
        db['Secret/' + name] = {'data': {'k': harness.b64('v')}, 'type': 'kubernetes.io/tls'}
    if task_pod:
        db['TaskPod/awx-task-1'] = {'metadata': {'name': 'awx-task-1', 'creationTimestamp': '2024-01-01T00:00:00Z'}}
    return db


def backup(env=None, task_pod=False, **extra):
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        return run(CREATION, dict(VARS, **extra), k8s_db=cluster(task_pod), drop=('backup_dir',), files={'backups/keep/data.txt': 'keep'})
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def directories(r):
    return sorted(d for d in os.listdir(os.path.join(r.sandbox, 'backups')) if d.startswith('tower-openshift-backup-') and UID in d)


class FailedBackupTests(unittest.TestCase):
    def test_a_backup_that_works_keeps_its_directory(self):
        r = backup()
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(len(directories(r)), 1)

    def test_a_failed_backup_removes_only_its_own_directory(self):
        r = backup({'SECTEST_PGDUMP_FAIL': 'pg_dump: error: could not write to output file: No space left on device'})
        self.assertNotEqual(r.rc, 0)
        self.assertEqual(directories(r), [], r.out)
        self.assertTrue(r.exists('backups/keep/data.txt'), 'the other directories on the volume stay')
        self.assertTrue(r.exists('backups/tower-openshift-backup-2024-01-01-000000'), 'a directory of another backup stays')

    def test_the_error_shows_the_last_lines_and_never_the_password(self):
        lines = '\\n'.join(['pg_dump: error: connection to server failed: password authentication failed for password %s' % PASSWORD,
                           'pg_dump: error: could not write to output file: No space left on device'])
        r = backup({'SECTEST_PGDUMP_FAIL': lines.replace('\\n', ' | ')})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('No space left on device', r.out)
        self.assertIn('exit code 1', r.out)
        self.assertNotIn(PASSWORD, r.out)
        self.assertIn('was removed', r.out)

    def test_a_clean_up_that_fails_does_not_hide_the_first_error(self):
        r = backup({'SECTEST_PGDUMP_FAIL': 'pg_dump: error: No space left on device', 'SECTEST_RM_FAIL': '1'})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('No space left on device', r.out)
        self.assertIn('could not be removed', r.out)
        self.assertEqual(len(directories(r)), 1, 'the directory stays, and the message says so')

    def final_message(self, r):
        self.assertNotEqual(r.rc, 0)
        return r.out.split('Fail with the error that stopped the backup')[1]

    def test_a_full_volume_is_named(self):
        r = backup({'SECTEST_MKDIR_FAIL': '1'})
        message = self.final_message(r)
        self.assertIn('Create directory for backup', message)
        self.assertIn('No space left on device', message)

    def test_the_output_of_a_hidden_task_stays_hidden(self):
        r = backup({'SECTEST_CP_FAIL': 'content was s3cret-value'})
        message = self.final_message(r)
        self.assertIn('Its output is hidden', message)
        self.assertNotIn('s3cret-value', message)

    def test_the_status_of_a_backup_and_a_restore_keeps_the_message(self):
        import yaml
        for name in ('awxbackups', 'awxrestores'):
            with open(os.path.join(harness.ROOT, 'config', 'crd', 'bases', 'awx.ansible.com_%s.yaml' % name)) as f:
                crd = yaml.safe_load(f)
            for version in crd['spec']['versions']:
                status = version['schema']['openAPIV3Schema']['properties']['status']['properties']
                self.assertIn('message', status['conditions']['items']['properties'], name)

    def test_a_failure_before_the_directory_exists_removes_nothing(self):
        r = backup(backup_pvc='missing', create_backup_pvc=False)
        self.assertNotEqual(r.rc, 0)
        self.assertTrue(r.exists('backups/keep/data.txt'))
        execs = ''
        if r.exists('execs.log'):
            with open(os.path.join(r.sandbox, 'execs.log')) as log:
                execs = log.read()
        self.assertNotIn("'rm'", execs)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
