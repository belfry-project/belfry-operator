"""Regression tests for the mesh ingress: names are data, the CA key stays out of the long-running container."""
import unittest

import harness
from harness import run

MESH_VARS = {'image_pull_secrets': [], '_control_plane_ee_image': 'example.invalid/ee:1', '_image_pull_policy': 'IfNotPresent',
             'node_selector': '', 'topology_spread_constraints': '', 'tolerations': '', 'affinity': {}}
MESH_TEMPLATE = 'roles/mesh_ingress/templates/deployment.yml.j2'
MESH_VALIDATE = 'roles/mesh_ingress/tasks/validate.yml'


def mounts(container):
    return [(m['mountPath']) for m in container.get('volumeMounts', [])]


class MeshIngressTests(unittest.TestCase):
    def _render(self, **extra):
        variables = dict(MESH_VARS)
        variables.update(extra)
        rc, out, docs, text = harness.render(MESH_TEMPLATE, variables)
        self.assertEqual(rc, 0, out)
        pod = docs[0]['spec']['template']['spec']
        return pod, text

    def test_hostname_and_address_are_environment_variables(self):
        pod, text = self._render(external_hostname='x; touch /marker; #', external_ipaddress='1.2.3.4" $(id)')
        init = pod['initContainers'][0]
        env = {e['name']: e['value'] for e in init['env']}
        self.assertEqual(env['EXTERNAL_HOSTNAME'], 'x; touch /marker; #')
        self.assertEqual(env['EXTERNAL_IPADDRESS'], '1.2.3.4" $(id)')
        script = '\n'.join(init['args'])
        self.assertNotIn('touch', script)
        self.assertNotIn('$(id)', script)
        self.assertIn('dnsname="$EXTERNAL_HOSTNAME"', script)
        for container in pod['containers']:
            self.assertNotIn('touch', '\n'.join(container['args']))

    def test_ca_key_is_only_in_the_init_container(self):
        pod, _ = self._render(external_hostname='mesh.example.com')
        self.assertIn('/etc/receptor/tls/ca/mesh-CA.key', mounts(pod['initContainers'][0]))
        self.assertEqual(len(pod['containers']), 1)
        main = pod['containers'][0]
        self.assertNotIn('/etc/receptor/tls/ca/mesh-CA.key', mounts(main))
        self.assertIn('/etc/receptor/tls/ca/mesh-CA.crt', mounts(main))
        self.assertIn('/etc/receptor/tls/', mounts(main))
        self.assertNotIn('cakey', '\n'.join(main['args']))
        self.assertIn('exec receptor --config /etc/receptor/receptor.conf', main['args'])

    def test_without_external_names(self):
        pod, _ = self._render()
        env = [e['name'] for e in pod['initContainers'][0]['env']]
        self.assertEqual(env, ['INTERNAL_HOSTNAME'])

    def test_check_accepts_names_and_addresses(self):
        for name, ip in [('mesh.example.com', '192.0.2.10'), ('a', '2001:db8::1'), ('mesh_1.example-site.org', '::1')]:
            r = run(MESH_VALIDATE, {'external_hostname': name, 'external_ipaddress': ip})
            self.assertEqual(r.rc, 0, (name, r.out))

    def test_check_refuses_shell_text_and_yaml(self):
        for name in ['x; id', 'x\ny: z', 'a b', '$(id)', 'x"y', '-x.example.com', 'x.example.com-', "x'y"]:
            r = run(MESH_VALIDATE, {'external_hostname': name})
            self.assertNotEqual(r.rc, 0, name)
            self.assertIn('external_hostname must be a host name', r.out, name)
        for ip in ['1.2.3.4; id', '1.2.3.4 5', 'x', '$(id)']:
            r = run(MESH_VALIDATE, {'external_ipaddress': ip})
            self.assertNotEqual(r.rc, 0, ip)
            self.assertIn('external_ipaddress must be', r.out, ip)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
