"""A backup works when no task pod runs."""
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


class NoTaskPodTests(unittest.TestCase):
    def test_a_backup_works_when_no_task_pod_runs(self):
        r = backup(precreate_partition_hours=24)
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('No task pod of awx is running', r.out)
        self.assertEqual(len(directories(r)), 1)

    def test_partitions_are_precreated_when_a_task_pod_runs(self):
        r = backup(task_pod=True, precreate_partition_hours=24)
        self.assertEqual(r.rc, 0, r.out)
        with open(os.path.join(r.sandbox, 'execs.log')) as log:
            execs = log.read()
        self.assertIn('precreate_partitions', execs)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
