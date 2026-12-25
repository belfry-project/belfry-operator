"""Regression tests: the files of a backup are data, and a backup only restores the Secrets a backup holds."""
import unittest

import yaml

import harness
from harness import b64, run, secret_data

IMPORT_VARS = 'roles/restore/tasks/import_vars.yml'
RESTORE_SECRETS = 'roles/restore/tasks/secrets.yml'
CHECK_SECRETS = 'roles/restore/tasks/check_secrets.yml'
BACKUP_DIR = 'backups/tower-openshift-backup-2024-01-01-000000/'


class UnsafeDumper(yaml.SafeDumper):
    """Writes strings like Ansible's to_yaml does for unsafe values (backups of this operator)."""


UnsafeDumper.add_representer(str, lambda dumper, data: dumper.represent_scalar('!unsafe', data))


def awx_object(spec=None, previous='awx'):
    spec = {'admin_user': 'admin', 'secret_key_secret': 'awx-secret-key', 'admin_password_secret': 'awx-admin-password',
            'broadcast_websocket_secret': 'awx-broadcast-websocket', 'postgres_configuration_secret': 'awx-postgres-configuration',
            'ingress_hosts': [{'hostname': 'awx.example.com', 'tls_secret': 'awx-tls'}], **(spec or {})}
    return {'spec': spec, 'previous_deployment_name': previous}


def one_secret(name, data=None, kind='Opaque'):
    return {'name': name, 'type': kind, 'data': data or {'key': b64('dummy')}}


def backup_secrets(extra=None):
    secrets = {
        'secretKeySecret': one_secret('awx-secret-key'),
        'adminPasswordSecret': one_secret('awx-admin-password'),
        'broadcastWebsocketSecret': one_secret('awx-broadcast-websocket'),
        'postgresConfigurationSecret': one_secret('awx-postgres-configuration', secret_data()),
        'awx-tls': one_secret('awx-tls', kind='kubernetes.io/tls'),
        'awx-receptor-ca': one_secret('awx-receptor-ca', kind='kubernetes.io/tls'),
        'awx-receptor-work-signing': one_secret('awx-receptor-work-signing', kind='kubernetes.io/tls'),
    }
    secrets.update(extra or {})
    return secrets


def files(obj=None, secrets=None, unsafe=False):
    """Backup files in the format of 2.19.1 (plain YAML) or of this operator (!unsafe)."""
    dumper = UnsafeDumper if unsafe else yaml.SafeDumper
    out = {}
    if obj is not None:
        out[BACKUP_DIR + 'awx_object'] = yaml.dump(obj, Dumper=dumper)
    if secrets is not None:
        out[BACKUP_DIR + 'secrets.yml'] = yaml.dump({'secrets': secrets}, Dumper=dumper)
    return out


class RestoreFromBackupTests(unittest.TestCase):
    def test_backups_of_both_formats_are_read_as_before(self):
        for unsafe in (False, True):
            r = run(IMPORT_VARS, {'dump_vars': ['spec', 'previous_deployment_name']}, files=files(awx_object(), unsafe=unsafe),
                    drop=('spec',))
            self.assertEqual(r.rc, 0, r.out)
            self.assertEqual(r.facts()['spec'], awx_object()['spec'])
            self.assertEqual(r.facts()['previous_deployment_name'], 'awx')

    def test_template_text_in_awx_object_is_not_evaluated(self):
        bad = awx_object({'hostname': "{{ lookup('pipe', 'touch @SANDBOX@/marker') }}",
                          'nested': {'list': ["{{ lookup('pipe', 'touch @SANDBOX@/marker2') }}"]}})
        r = run(IMPORT_VARS, {'dump_vars': ['spec']}, files=files(bad), drop=('spec',))
        self.assertEqual(r.rc, 0, r.out)
        self.assertFalse(r.exists('marker') or r.exists('marker2'), r.out)
        self.assertEqual(r.facts()['spec']['hostname'], "{{ lookup('pipe', 'touch %s/marker') }}" % r.sandbox)

    def test_a_normal_backup_passes_the_secrets_check_and_is_applied(self):
        for unsafe in (False, True):
            r = run(RESTORE_SECRETS, {'spec': awx_object()['spec'], 'previous_deployment_name': 'awx', 'spec_overrides': {},
                                      'confirm_overwrite_external_database': False, 'dump_vars': ['secrets']},
                    files=files(secrets=backup_secrets(), unsafe=unsafe), k8s_db={})
            self.assertEqual(r.rc, 0, r.out)
            self.assertEqual(sorted(r.facts()['secrets']), sorted(backup_secrets()))

    def _check(self, secrets, spec=None, previous='awx'):
        return run(CHECK_SECRETS, {'secrets': secrets, 'spec': (spec or awx_object()['spec']), 'previous_deployment_name': previous,
                                   'backup_dir': '/backups/x'})

    def test_secrets_check_accepts_what_a_backup_holds(self):
        full = backup_secrets({
            'route_tls_secret': one_secret('my-route-tls', kind='kubernetes.io/tls'),
            'bundle_cacert_secret': one_secret('my-ca'), 'ee_pull_credentials_secret': one_secret('pull', kind='kubernetes.io/dockerconfigjson'),
            'ldap_cacert_secret': one_secret('ldap-ca'), 'ingress_tls_secret': one_secret('old-tls', kind='kubernetes.io/tls'),
        })
        spec = awx_object({'route_tls_secret': 'my-route-tls', 'bundle_cacert_secret': 'my-ca', 'ee_pull_credentials_secret': 'pull',
                           'ldap_cacert_secret': 'ldap-ca', 'ingress_tls_secret': 'old-tls'})['spec']
        r = self._check(full, spec)
        self.assertEqual(r.rc, 0, r.out)

    def test_secrets_check_accepts_a_backup_without_the_mesh_secrets(self):
        secrets = backup_secrets()
        del secrets['awx-receptor-ca'], secrets['awx-receptor-work-signing']
        self.assertEqual(self._check(secrets).rc, 0)

    def test_secrets_check_refuses_other_secrets(self):
        cases = {
            'a Secret of another instance': {'other-secret-key': one_secret('other-secret-key')},
            'another name for a known key': {'secretKeySecret': one_secret('other-secret-key')},
            'receptor with another name': {'awx-receptor-ca': one_secret('other-receptor-ca')},
            'template text as the name': {'secretKeySecret': one_secret({'__ansible_unsafe': "{{ lookup('pipe', 'touch @SANDBOX@/marker') }}"})},
            'a name with a path': {'secretKeySecret': one_secret('../x')},
            'a service account token': {'awx-tls': one_secret('awx-tls', kind='kubernetes.io/service-account-token')},
            'a data key that breaks the YAML': {'secretKeySecret': one_secret('awx-secret-key', {'a: b\nc': b64('x')})},
            'data that is not base64': {'secretKeySecret': one_secret('awx-secret-key', {'k': 'x\n  extra: y'})},
        }
        for label, extra in cases.items():
            r = self._check(backup_secrets(extra))
            self.assertNotEqual(r.rc, 0, label)
            self.assertIn('does not look like the file a backup writes', r.out, label)
            self.assertFalse(r.exists('marker'), label)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
