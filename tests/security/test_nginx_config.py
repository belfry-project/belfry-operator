"""Regression test: the static files location of the web nginx must not leave its directory."""
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

import harness

CONFIG = 'roles/installer/templates/configmaps/config.yaml.j2'


def nginx_conf(ingress_path):
    rc, out, docs, _ = harness.render(CONFIG, {'ingress_path': ingress_path, 'api_urlpattern_prefix': ''})
    assert rc == 0, out
    configmap = [d for d in docs if d and d.get('kind') == 'ConfigMap'][0]
    return configmap['data']['nginx_conf']


class StaticLocationTests(unittest.TestCase):
    def test_static_location_ends_with_a_slash_like_its_alias(self):
        for ingress_path, location in [('/', '/static/'), ('/awx', '/awx/static/'), ('/awx/', '/awx/static/')]:
            conf = nginx_conf(ingress_path)
            match = re.search(r'location (\S+) \{\s+alias /var/lib/awx/public/static/;', conf)
            self.assertIsNotNone(match, conf)
            self.assertEqual(match.group(1), location)

    @unittest.skipUnless(shutil.which('nginx'), 'nginx is not installed')
    def test_files_next_to_the_static_directory_are_not_served(self):
        conf = nginx_conf('/')
        work = tempfile.mkdtemp(dir=harness.WORK)
        public = os.path.join(work, 'public')
        os.makedirs(os.path.join(public, 'static'))
        for path, text in [('static/a.txt', 'static file'), ('secret.txt', 'outside')]:
            with open(os.path.join(public, path), 'w') as f:
                f.write(text)
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.close()
        location = re.search(r'(location /static/? \{.*?\})', conf, re.S).group(1).replace('/var/lib/awx/public', public)
        with open(os.path.join(work, 'nginx.conf'), 'w') as f:
            f.write('daemon off;\npid %s/nginx.pid;\nerror_log %s/error.log;\nevents {}\nhttp {\n  access_log off;\n'
                    '  client_body_temp_path %s/b; proxy_temp_path %s/p; fastcgi_temp_path %s/f; uwsgi_temp_path %s/u; scgi_temp_path %s/s;\n'
                    '  server {\n    listen 127.0.0.1:%d;\n%s\n  }\n}\n' % (work, work, work, work, work, work, work, port, location))
        proc = subprocess.Popen(['nginx', '-c', os.path.join(work, 'nginx.conf'), '-p', work], stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.5)

            def get(path):
                request = subprocess.run(['curl', '-s', '-o', '-', '-w', '%{http_code}', '--path-as-is', 'http://127.0.0.1:%d%s' % (port, path)],
                                         capture_output=True, text=True)
                return request.stdout
            self.assertEqual(get('/static/a.txt'), 'static file200')
            for path in ['/static../secret.txt', '/static%2e%2e/secret.txt']:
                self.assertTrue(get(path).endswith('404'), path)
                self.assertNotIn('outside', get(path))
        finally:
            proc.terminate()
            proc.wait()


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
