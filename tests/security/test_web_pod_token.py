"""The web pod: the service account token is mounted by default (the test of a Vault credential with Kubernetes
authentication runs in the web pod and sends it as the identity of the pod); web_automount_service_account_token: false
keeps it out. The task pod always has it (container groups)."""
import unittest

import harness

WEB = 'roles/installer/templates/deployments/web.yaml.j2'
TASK = 'roles/installer/templates/deployments/task.yaml.j2'
EMPTY = {'resources': [{'data': {}}]}
VARS = {
    'bundle_cacert': EMPTY, 'route_tls': EMPTY, 'ldap_cacert': EMPTY, 'secret_key': EMPTY, 'receptor_ca': EMPTY,
    'receptor_work_signing': EMPTY, 'awx_postgres_sslmode': 'prefer', 'awx_postgres_target_session_attrs': '',
    'broadcast_websocket_secret_value': 'x', 'secret_key_secret_name': 'awx-secret-key', '_image': 'registry.example/belfry:1.0',
    # a template that renders nothing is None in newer ansible-core and breaks the indent filter of the pod template
    'extra_settings_files': {'configmaps': [{'name': 'extra', 'key': 'extra.py'}], 'secrets': [{'name': 'extra', 'key': 'extra2.py'}]},
}


def pod_spec(template, extra=None):
    rc, out, docs, _ = harness.render(template, dict(VARS, **(extra or {})))
    assert rc == 0, out
    deployment = [d for d in docs if d and d.get('kind') == 'Deployment'][0]
    return deployment['spec']['template']['spec']


class WebPodTokenTests(unittest.TestCase):
    def test_default_keeps_the_token(self):
        spec = pod_spec(WEB)
        self.assertEqual(spec['serviceAccountName'], 'test')
        self.assertNotIn('automountServiceAccountToken', spec)

    def test_true_keeps_the_token(self):
        for value in (True, 'true', 'True'):
            self.assertNotIn('automountServiceAccountToken', pod_spec(WEB, {'web_automount_service_account_token': value}), value)

    def test_false_keeps_the_token_out_of_the_web_pod_only(self):
        for value in (False, 'false', 'False'):
            spec = pod_spec(WEB, {'web_automount_service_account_token': value})
            self.assertIs(spec['automountServiceAccountToken'], False, value)
            self.assertEqual(spec['serviceAccountName'], 'test')
            # the volumes of the pod are the same: no volume was taken away or added by hand
            self.assertEqual([v['name'] for v in spec['volumes']], [v['name'] for v in pod_spec(WEB)['volumes']])
        self.assertNotIn('automountServiceAccountToken', pod_spec(TASK, dict(web_automount_service_account_token=False)))


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
