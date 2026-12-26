"""The Secrets of a backup are restored byte for byte, and the host of a managed database is rewritten."""
import base64
import unittest

import yaml

import harness
from harness import b64, run, secret_data

BACKUP_DIR = 'backups/tower-openshift-backup-2024-01-01-000000/'
IMPORT_SPEC = {'admin_user': 'admin', 'secret_key_secret': 'awx-secret-key', 'admin_password_secret': 'awx-admin-password',
               'broadcast_websocket_secret': 'awx-broadcast-websocket', 'postgres_configuration_secret': 'awx-postgres-configuration'}


class SecretsAreRestoredByteForByte(unittest.TestCase):
    VALUES = ['plain', 'with newline\n', 'two\n\n', '  leading spaces', 'trailing spaces  ', 'a\r\nb\r\n', '', ' ', 'café 日本',
              '-----BEGIN CERTIFICATE-----\nAAAA\nBBBB\n-----END CERTIFICATE-----\n', 'colon: #hash {brace} "quote" \'single\'', '!unsafe x', '|-', '- item']

    def rendered(self, values):
        data = {'key%d' % i: b64(v) for i, v in enumerate(values)}
        secrets = {'secretKeySecret': {'name': 'awx-secret-key', 'type': 'Opaque', 'data': data}}
        rc, out, docs, _ = harness.render('roles/restore/templates/secrets.yml.j2', {'secrets': secrets})
        self.assertEqual(rc, 0, out)
        return [d for d in docs if d][0]

    def test_every_value_comes_back_as_it_was(self):
        secret = self.rendered(self.VALUES)
        self.assertNotIn('stringData', secret)
        for i, value in enumerate(self.VALUES):
            self.assertEqual(base64.b64decode(secret['data']['key%d' % i]).decode(), value, repr(value))

    def test_the_stored_text_is_applied_unchanged(self):
        secret = self.rendered(self.VALUES)
        for i, value in enumerate(self.VALUES):
            self.assertEqual(secret['data']['key%d' % i], b64(value))
        self.assertEqual((secret['type'], secret['metadata']['name']), ('Opaque', 'awx-secret-key'))


def secrets_file(kind, host='old-db.example'):
    pg = {'name': 'awx-postgres-configuration', 'type': 'Opaque', 'data': secret_data(kind=kind, host=host, password='pw\n')}
    return {'secretKeySecret': {'name': 'awx-secret-key', 'type': 'Opaque', 'data': {'secret_key': b64('s3cret\n')}},
            'adminPasswordSecret': {'name': 'awx-admin-password', 'type': 'Opaque', 'data': {'password': b64('x')}},
            'broadcastWebsocketSecret': {'name': 'awx-broadcast-websocket', 'type': 'Opaque', 'data': {'secret': b64('x')}},
            'postgresConfigurationSecret': pg,
            'awx-receptor-ca': {'name': 'awx-receptor-ca', 'type': 'kubernetes.io/tls', 'data': {'tls.crt': b64('c')}},
            'awx-receptor-work-signing': {'name': 'awx-receptor-work-signing', 'type': 'kubernetes.io/tls', 'data': {'tls.crt': b64('c')}}}


class DatabaseHostRewrite(unittest.TestCase):
    def restore_secrets(self, secrets, deployment='awx'):
        text = yaml.safe_dump({'secrets': secrets})
        return run('roles/restore/tasks/secrets.yml', {'spec': dict(IMPORT_SPEC), 'previous_deployment_name': 'awx', 'spec_overrides': {},
                                                       'confirm_overwrite_external_database': False, 'deployment_name': deployment,
                                                       'dump_vars': ['secrets']},
                   files={BACKUP_DIR + 'secrets.yml': text}, k8s_db={})

    def test_a_managed_database_gets_the_host_of_the_new_instance_and_nothing_else_changes(self):
        file = secrets_file('managed')
        r = self.restore_secrets(file, 'new-awx')
        self.assertEqual(r.rc, 0, r.out)
        got = r.facts()['secrets']
        pg = got['postgresConfigurationSecret']
        self.assertEqual(base64.b64decode(pg['data']['host']).decode(), 'new-awx-postgres-18')
        self.assertEqual(pg['name'], 'new-awx-postgres-configuration')
        for key, value in file['postgresConfigurationSecret']['data'].items():
            if key != 'host':
                self.assertEqual(pg['data'][key], value, key)
        self.assertEqual(got['secretKeySecret']['data'], file['secretKeySecret']['data'])
        self.assertEqual(base64.b64decode(got['secretKeySecret']['data']['secret_key']).decode(), 's3cret\n')

    def test_an_unmanaged_database_keeps_its_host(self):
        file = secrets_file('unmanaged')
        r = self.restore_secrets(file)
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(r.facts()['secrets']['postgresConfigurationSecret'], file['postgresConfigurationSecret'])


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
