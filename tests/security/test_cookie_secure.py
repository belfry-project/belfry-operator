"""session_cookie_secure and csrf_cookie_secure: `auto` follows what the resource says about https, true and false always win.
Every case runs the real task file and renders the real settings template; the table is in
docs/user-guide/advanced-configuration/session-cookie-secure-setting.md."""
import unittest

import harness
from harness import run, render

TASKS = 'roles/installer/tasks/cookie_secure.yml'
TEMPLATE = 'roles/installer/templates/configmaps/config.yaml.j2'
TLS = {'ingress_type': 'ingress', 'ingress_tls_secret': 'tls-secret', 'hostname': 'awx.example.com'}
HOSTS_TLS = {'ingress_type': 'ingress', 'ingress_hosts': [{'hostname': 'a.example.com', 'tls_secret': 'a'},
                                                          {'hostname': 'b.example.com', 'tls_secret': 'b'}]}

# name, resource (spec), is the cookie Secure when nothing is set (auto)
AUTO_CASES = [
    # ways in that are clearly https
    ('route, edge (default)', {'ingress_type': 'route'}, True),
    ('route, passthrough', {'ingress_type': 'route', 'route_tls_termination_mechanism': 'passthrough'}, True),
    ('route, reencrypt', {'ingress_type': 'Route', 'route_tls_termination_mechanism': 'reencrypt'}, True),
    ('ingress with TLS secret and hostname', dict(TLS), True),
    ('ingress with TLS secret, type in capitals', dict(TLS, ingress_type='Ingress'), True),
    ('ingress hosts, all with a TLS secret', dict(HOSTS_TLS), True),
    ('ingress with TLS and a redirect that is on', dict(TLS, ingress_annotations='nginx.ingress.kubernetes.io/ssl-redirect: "true"\n'), True),
    ('ingress with TLS and an unrelated annotation', dict(TLS, ingress_annotations='nginx.ingress.kubernetes.io/proxy-connect-timeout: 60s\n'), True),
    ('load balancer service with protocol https', {'service_type': 'LoadBalancer', 'loadbalancer_protocol': 'https'}, True),
    ('load balancer service with protocol HTTPS', {'service_type': 'loadbalancer', 'loadbalancer_protocol': 'HTTPS'}, True),
    ('ingress with TLS and a load balancer with https', dict(TLS, service_type='LoadBalancer', loadbalancer_protocol='https'), True),
    # http only, or not clear: the cookies stay as they were (not Secure)
    ('defaults: no ingress, ClusterIP', {}, False),
    ('ingress_type none, ClusterIP', {'ingress_type': 'none', 'service_type': 'ClusterIP'}, False),
    ('ingress without TLS (TLS may end at a load balancer in front)', {'ingress_type': 'ingress', 'hostname': 'awx.example.com'}, False),
    ('ingress without hostname', {'ingress_type': 'ingress', 'ingress_tls_secret': 'tls-secret'}, False),
    ('ingress with a TLS secret but no hostname and no hosts', {'ingress_type': 'ingress', 'ingress_tls_secret': 'x', 'hostname': ''}, False),
    ('ingress hosts, one without a TLS secret', {'ingress_type': 'ingress', 'ingress_hosts': [{'hostname': 'a.example.com', 'tls_secret': 'a'},
                                                                                              {'hostname': 'b.example.com'}]}, False),
    ('ingress hosts, an empty TLS secret', {'ingress_type': 'ingress', 'ingress_hosts': [{'hostname': 'a.example.com', 'tls_secret': ''}]}, False),
    ('ingress with TLS, ssl-redirect false', dict(TLS, ingress_annotations='nginx.ingress.kubernetes.io/ssl-redirect: "false"\n'), False),
    ('ingress with TLS, ssl-redirect false without quotes', dict(TLS, ingress_annotations='ingress.kubernetes.io/ssl-redirect: false'), False),
    ('ingress with TLS, ssl-redirect false in a list of annotations',
     dict(TLS, ingress_annotations='a: b\nnginx.ingress.kubernetes.io/ssl-redirect: "False"\nc: d\n'), False),
    ('load balancer service, protocol http (default)', {'service_type': 'LoadBalancer'}, False),
    ('load balancer service, protocol http', {'service_type': 'LoadBalancer', 'loadbalancer_protocol': 'http'}, False),
    ('node port', {'service_type': 'NodePort'}, False),
    ('route and a node port', {'ingress_type': 'route', 'service_type': 'NodePort'}, False),
    ('ingress with TLS and a load balancer with http', dict(TLS, service_type='LoadBalancer'), False),
    ('route and a load balancer with http', {'ingress_type': 'route', 'service_type': 'LoadBalancer', 'loadbalancer_protocol': 'http'}, False),
    ('ingress type that is not known', {'ingress_type': 'gateway', 'ingress_tls_secret': 'x', 'hostname': 'h'}, False),
]
# value of the setting -> is the cookie Secure, when the resource is clearly https (a route) and when it is http only
EXPLICIT = [
    (True, True, True), (False, False, False), ('true', True, True), ('false', False, False), ('True', True, True), ('False', False, False),
    ('yes', True, True), ('no', False, False), ('1', True, True), ('0', False, False), ('on', True, True), ('off', False, False),
    ('auto', True, False), ('Auto', True, False), (' AUTO ', True, False),
    # not a yes: as before, anything else is a no
    ('', False, False), ('banana', False, False),
]


def decide(spec):
    """The decision of the task file and the settings file it ends up in."""
    r = run(TASKS, dict(spec, dump_vars=[
        '_session_cookie_secure', '_csrf_cookie_secure', '_session_cookie_secure_status', '_csrf_cookie_secure_status']))
    assert r.rc == 0, r.out
    facts = r.facts()
    rc, out, _, text = render(TEMPLATE, {
        '_session_cookie_secure': facts['_session_cookie_secure'], '_csrf_cookie_secure': facts['_csrf_cookie_secure'],
        'extra_settings': [], 'api_urlpattern_prefix': '', 'receptor_log_level': 'info', 'nginx_worker_processes': 1})
    assert rc == 0, out
    lines = {line.strip() for line in text.splitlines()}
    return facts, lines


class AutoTests(unittest.TestCase):
    def test_every_case(self):
        for name, spec, secure in AUTO_CASES:
            with self.subTest(name):
                facts, lines = decide(spec)
                self.assertIs(facts['_session_cookie_secure'], secure)
                self.assertIs(facts['_csrf_cookie_secure'], secure)
                # the settings file of the web and task pods
                self.assertIn('SESSION_COOKIE_SECURE = %s' % secure, lines)
                self.assertIn('CSRF_COOKIE_SECURE = %s' % secure, lines)
                self.assertTrue(facts['_session_cookie_secure_status'].startswith('%s (auto: ' % str(secure).lower()),
                                facts['_session_cookie_secure_status'])

    def test_the_reason_says_what_cannot_be_seen(self):
        facts, _ = decide({'ingress_type': 'ingress', 'hostname': 'awx.example.com'})
        self.assertIn('TLS that ends before the ingress cannot be seen', facts['_session_cookie_secure_status'])
        facts, _ = decide({})
        self.assertIn('does not set up a way in', facts['_csrf_cookie_secure_status'])

    def test_an_upgrade_changes_only_what_is_clearly_https(self):
        before = False  # the default until now
        changed = [name for name, spec, secure in AUTO_CASES if secure != before]
        self.assertEqual(changed, [
            'route, edge (default)', 'route, passthrough', 'route, reencrypt', 'ingress with TLS secret and hostname',
            'ingress with TLS secret, type in capitals', 'ingress hosts, all with a TLS secret',
            'ingress with TLS and a redirect that is on', 'ingress with TLS and an unrelated annotation',
            'load balancer service with protocol https', 'load balancer service with protocol HTTPS',
            'ingress with TLS and a load balancer with https'])


class ExplicitTests(unittest.TestCase):
    def test_a_value_of_the_resource_wins(self):
        for value, on_https, on_http in EXPLICIT:
            for resource, expected in (({'ingress_type': 'route'}, on_https), ({}, on_http)):
                with self.subTest(value=value, https=bool(resource)):
                    facts, lines = decide(dict(resource, session_cookie_secure=value, csrf_cookie_secure=value))
                    self.assertIs(facts['_session_cookie_secure'], expected)
                    self.assertIs(facts['_csrf_cookie_secure'], expected)
                    self.assertIn('SESSION_COOKIE_SECURE = %s' % expected, lines)
                    self.assertIn('CSRF_COOKIE_SECURE = %s' % expected, lines)

    def test_the_two_settings_are_decided_separately(self):
        facts, lines = decide({'ingress_type': 'route', 'session_cookie_secure': False})
        self.assertEqual((facts['_session_cookie_secure'], facts['_csrf_cookie_secure']), (False, True))
        self.assertIn('SESSION_COOKIE_SECURE = False', lines)
        self.assertIn('CSRF_COOKIE_SECURE = True', lines)
        facts, lines = decide({'csrf_cookie_secure': 'true'})
        self.assertEqual((facts['_session_cookie_secure'], facts['_csrf_cookie_secure']), (False, True))
        self.assertTrue(facts['_session_cookie_secure_status'].startswith('false (auto: '))
        self.assertEqual(facts['_csrf_cookie_secure_status'], 'true (set in the resource)')

    def test_true_with_http_only_is_what_the_user_asked_for(self):
        facts, _ = decide({'session_cookie_secure': 'true'})
        self.assertIs(facts['_session_cookie_secure'], True)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
