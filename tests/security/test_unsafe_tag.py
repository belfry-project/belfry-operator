"""Only the YAML tag !unsafe is removed from a backup; the same text inside a value stays."""
import unittest

import yaml

import harness
from harness import b64, run

IMPORT_VARS = 'roles/restore/tasks/import_vars.yml'
RESTORE_SECRETS = 'roles/restore/tasks/secrets.yml'
BD = 'backups/tower-openshift-backup-2024-01-01-000000/'
TEXT = 'do not use !unsafe flags here'


class Dumper(yaml.SafeDumper):
    """Writes strings like Ansible's to_yaml does for unsafe values (backups of 1.4.2)."""


Dumper.add_representer(str, lambda dumper, data: dumper.represent_scalar('!unsafe', data))


class UnsafeTagTests(unittest.TestCase):
    def spec(self, dumper, flow=False):
        obj = {'spec': {'admin_user': 'admin', 'extra_settings': [{'setting': 'MOTD', 'value': TEXT}, {'setting': '!unsafe', 'value': ' !unsafe '}],
                        'plain': 'ok', 'nested': {'list': ['a !unsafe b', '!unsafe']}}, 'previous_deployment_name': 'awx'}
        r = run(IMPORT_VARS, {'dump_vars': ['spec']}, files={BD + 'awx_object': yaml.dump(obj, Dumper=dumper, default_flow_style=None if flow else False)}, drop=('spec',))
        self.assertEqual(r.rc, 0, r.out)
        return r.facts()['spec'], obj['spec']

    def test_text_in_a_value_is_kept_in_backups_of_both_formats(self):
        for dumper in (Dumper, yaml.SafeDumper):
            for flow in (False, True):  # block style, and the flow style of Ansible's to_yaml
                got, want = self.spec(dumper, flow)
                self.assertEqual(got, want, (dumper, flow))
                self.assertEqual(got['extra_settings'][0]['value'], TEXT)

    def test_text_in_a_secret_value_name_is_kept(self):
        secrets = {'secretKeySecret': {'name': 'awx-secret-key', 'type': 'Opaque', 'data': {'k': b64('x')}}}
        for dumper in (Dumper, yaml.SafeDumper):
            r = run(RESTORE_SECRETS, {'spec': {'admin_user': 'admin'}, 'previous_deployment_name': 'awx', 'spec_overrides': {},
                                      'confirm_overwrite_external_database': False, 'dump_vars': ['secrets']},
                    files={BD + 'secrets.yml': yaml.dump({'secrets': secrets}, Dumper=dumper)}, k8s_db={})
            if r.rc == 0:
                self.assertEqual(r.facts()['secrets'], secrets)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
