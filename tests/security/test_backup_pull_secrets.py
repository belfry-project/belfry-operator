"""The image pull secrets of the AWX resource are in the backup; a missing one is a warning."""
import json
import os
import unittest

import yaml

import harness
from harness import b64, run, secret_data

BACKUP_DIR = 'backups/tower-openshift-backup-2024-01-01-000000/'
IMPORT_SPEC = {'admin_user': 'admin', 'secret_key_secret': 'awx-secret-key', 'admin_password_secret': 'awx-admin-password',
               'broadcast_websocket_secret': 'awx-broadcast-websocket', 'postgres_configuration_secret': 'awx-postgres-configuration'}


def _read(path):
    with open(path) as f:
        return f.read()


def minimal_secrets():
    """The Secrets that every backup holds, in the format of the secrets file."""
    one = lambda name, kind='Opaque', data=None: {'name': name, 'type': kind, 'data': data or {'k': b64('v')}}  # noqa: E731
    return {'secretKeySecret': one('awx-secret-key'), 'adminPasswordSecret': one('awx-admin-password'),
            'broadcastWebsocketSecret': one('awx-broadcast-websocket'),
            'postgresConfigurationSecret': one('awx-postgres-configuration', data=secret_data()),
            'awx-receptor-ca': one('awx-receptor-ca', 'kubernetes.io/tls'), 'awx-receptor-work-signing': one('awx-receptor-work-signing', 'kubernetes.io/tls')}


class PullSecretsAreInTheBackup(unittest.TestCase):
    def backup(self, spec, existing):
        db = {'Secret/' + n: {'data': {'.dockerconfigjson': b64('{"auths":{}}\n')}, 'type': 'kubernetes.io/dockerconfigjson'} for n in existing}
        for n in ('sk', 'ap', 'bw', 'pgc'):
            db['Secret/' + n] = {'data': {'k': b64('v')}, 'type': 'Opaque'}
        db['Secret/pgc']['data'] = secret_data()
        for n in ('awx-receptor-ca', 'awx-receptor-work-signing'):
            db['Secret/' + n] = {'data': {'k': b64('v')}, 'type': 'kubernetes.io/tls'}
        v = {'this_awx': {'resources': [{'status': {'secretKeySecret': 'sk', 'adminPasswordSecret': 'ap', 'broadcastWebsocketSecret': 'bw',
                                                   'postgresConfigurationSecret': 'pgc'}}]},
             'awx_spec': {'spec': dict({'admin_user': 'admin'}, **spec), 'previous_deployment_name': 'awx'}, 'deployment_name': 'awx',
             'no_log': False}
        r = run('roles/backup/tasks/secrets.yml', v, k8s_db=db)
        written = r.sandbox + '/' + BACKUP_DIR + 'secrets.yml'
        return r, (yaml.safe_load(_read(written))['secrets'] if os.path.exists(written) else None)

    def test_the_list_of_image_pull_secrets_of_the_awx_resource_is_saved(self):
        r, secrets = self.backup({'image_pull_secrets': ['regcred1', 'regcred2']}, ['regcred1', 'regcred2'])
        self.assertEqual(r.rc, 0, r.out)
        for name in ('regcred1', 'regcred2'):
            self.assertEqual(secrets[name]['name'], name)
            self.assertEqual(secrets[name]['type'], 'kubernetes.io/dockerconfigjson')
            self.assertEqual(secrets[name]['data'], {'.dockerconfigjson': b64('{"auths":{}}\n')})

    def test_the_single_image_pull_secret_of_the_awx_resource_is_saved(self):
        r, secrets = self.backup({'image_pull_secret': 'regcred1'}, ['regcred1'])
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('regcred1', secrets)

    def test_a_missing_secret_is_a_warning_and_the_backup_goes_on(self):
        r, secrets = self.backup({'image_pull_secrets': ['regcred1', 'gone']}, ['regcred1'])
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('regcred1', secrets)
        self.assertNotIn('gone', secrets)
        self.assertIn('Warning: the image pull secret gone', r.out)

    def test_the_warning_is_in_the_status_of_the_backup(self):
        r = run('roles/backup/tasks/update_status.yml', {'backup_complete': True, 'kind': 'AWXBackup', 'backup_dir': '/backups/x', 'backup_pvc': 'c',
                                                         'awx_postgres_type': 'managed', '_backup_warnings': ['The image pull secret gone is not there.']})
        self.assertEqual(r.rc, 0, r.out)
        with open(r.sandbox + '/status.log') as f:
            statuses = [json.loads(line) for line in f]
        self.assertIn({'backupWarnings': ['The image pull secret gone is not there.']}, statuses)

    def test_the_restore_accepts_what_the_backup_wrote_and_refuses_another_name(self):
        spec = dict(IMPORT_SPEC, image_pull_secrets=['regcred1'])
        file = minimal_secrets()
        file['regcred1'] = {'name': 'regcred1', 'type': 'kubernetes.io/dockerconfigjson', 'data': {'.dockerconfigjson': b64('{}')}}
        ok = run('roles/restore/tasks/check_secrets.yml', {'secrets': file, 'spec': spec, 'previous_deployment_name': 'awx', 'backup_dir': '/backups/x'})
        self.assertEqual(ok.rc, 0, ok.out)
        file['regcred1']['name'] = 'other'
        bad = run('roles/restore/tasks/check_secrets.yml', {'secrets': file, 'spec': spec, 'previous_deployment_name': 'awx', 'backup_dir': '/backups/x'})
        self.assertNotEqual(bad.rc, 0)
        del file['regcred1']
        file['regcred9'] = {'name': 'regcred9', 'type': 'Opaque', 'data': {}}
        bad = run('roles/restore/tasks/check_secrets.yml', {'secrets': file, 'spec': spec, 'previous_deployment_name': 'awx', 'backup_dir': '/backups/x'})
        self.assertNotEqual(bad.rc, 0, 'a Secret that the spec does not name is still refused')


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
