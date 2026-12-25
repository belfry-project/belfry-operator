"""The settings files of AWX must hold the values of the Secrets exactly, whatever characters they have."""
import base64
import unittest

import harness

TEMPLATE = 'roles/installer/templates/secrets/app_credentials.yaml.j2'
VALUES = ['plain', 'Pa:ss\\w\'o"r$d x', 'ends with a backslash\\', '%s {0} #', 'p\u00e4ss \u20ac \U0001f600', '12345', '{"a": 1}']


def settings(value):
    rc, out, docs, _ = harness.render(TEMPLATE, {
        'awx_postgres_database': 'awx', 'awx_postgres_user': 'awx', 'awx_postgres_pass': value, 'awx_postgres_host': 'db.example.com',
        'awx_postgres_port': 5432, 'awx_postgres_sslmode': 'prefer', 'awx_postgres_target_session_attrs': '',
        'broadcast_websocket_secret_value': value, 'ldap_password_secret': 'x', 'ldap_bind_password': value, 'ldap_cacert_ca_crt': '',
    })
    assert rc == 0, out
    data = [d for d in docs if d and d.get('kind') == 'Secret'][0]['data']
    result = {}
    for name in ('credentials.py', 'ldap.py'):
        exec(compile(base64.b64decode(data[name]).decode('utf-8'), name, 'exec'), result)
    return result


class SettingsValuesTests(unittest.TestCase):
    def test_values_of_secrets_reach_the_settings_unchanged(self):
        for value in VALUES:
            with self.subTest(value=value):
                result = settings(value)
                self.assertEqual(result['DATABASES']['default']['PASSWORD'], value)
                self.assertEqual(result['BROADCAST_WEBSOCKET_SECRET'], value)
                self.assertEqual(result['AUTH_LDAP_BIND_PASSWORD'], value)
                self.assertEqual(result['DATABASES']['default']['PORT'], '5432')
                self.assertEqual(result['DATABASES']['default']['HOST'], 'db.example.com')


if __name__ == '__main__':
    unittest.main()
