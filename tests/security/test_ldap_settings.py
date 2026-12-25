"""An AWX resource that still has ldap_* fields must start: the settings files are executed on a machine that
has no python-ldap (as the Belfry image), and the status says that LDAP is not supported."""
import base64
import json
import sys
import unittest

import harness
from harness import run

TEMPLATE = 'roles/installer/templates/secrets/app_credentials.yaml.j2'
CACERT = 'roles/installer/tasks/load_ldap_cacert_secret.yml'
PASSWORD = 'roles/installer/tasks/load_ldap_password_secret.yml'


def settings_files(**ldap):
    variables = {
        'awx_postgres_database': 'awx', 'awx_postgres_user': 'awx', 'awx_postgres_pass': 'x', 'awx_postgres_host': 'db.example.com',
        'awx_postgres_port': 5432, 'awx_postgres_sslmode': 'prefer', 'awx_postgres_target_session_attrs': '',
        'broadcast_websocket_secret_value': 'x', 'ldap_password_secret': '', 'ldap_bind_password': '', 'ldap_cacert_ca_crt': '',
    }
    variables.update(ldap)
    rc, out, docs, _ = harness.render(TEMPLATE, variables)
    assert rc == 0, out
    return [d for d in docs if d and d.get('kind') == 'Secret'][0]['data']


def execute(data, name):
    result = {}
    # a None entry in sys.modules makes "import ldap" fail, whatever is installed on this machine
    saved = sys.modules.get('ldap', 'absent')
    sys.modules['ldap'] = None
    try:
        exec(compile(base64.b64decode(data[name]).decode('utf-8'), name, 'exec'), result)
    finally:
        if saved == 'absent':
            del sys.modules['ldap']
        else:
            sys.modules['ldap'] = saved
    return result


class LdapSettingsTests(unittest.TestCase):
    def test_the_settings_run_without_python_ldap_when_a_ca_is_set(self):
        data = settings_files(ldap_cacert_ca_crt='-----BEGIN CERTIFICATE-----\nsynthetic\n-----END CERTIFICATE-----\n')
        self.assertNotIn('import ldap', base64.b64decode(data['ldap.py']).decode())
        self.assertEqual(execute(data, 'ldap.py')['AUTH_LDAP_GLOBAL_OPTIONS'], {})

    def test_the_settings_run_with_a_bind_password_and_with_none(self):
        data = settings_files(ldap_password_secret='s', ldap_bind_password='p"a\\ss')
        self.assertEqual(execute(data, 'ldap.py')['AUTH_LDAP_BIND_PASSWORD'], 'p"a\\ss')
        self.assertNotIn('AUTH_LDAP_BIND_PASSWORD', execute(settings_files(), 'ldap.py'))

    def test_the_status_says_that_ldap_is_not_supported(self):
        for tasks, field in ((CACERT, 'ldap_cacert_secret'), (PASSWORD, 'ldap_password_secret')):
            data = {'ldap-ca.crt': base64.b64encode(b'x').decode(), 'ldap-password': base64.b64encode(b'x').decode()}
            r = run(tasks, {field: 'my-secret'}, k8s_db={'Secret/my-secret': {'data': data}})
            self.assertEqual(r.rc, 0, r.out)
            with open(r.sandbox + '/status.log') as f:
                statuses = [json.loads(line) for line in f]
            self.assertEqual(len(statuses), 1)
            self.assertIn('%s is set, but Belfry does not support LDAP' % field, statuses[0]['ldapNotice'])


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
