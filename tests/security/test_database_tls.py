"""Backup, restore and the checks around them connect to the database with the sslmode of its Secret.

The application reads sslmode from the database configuration Secret ("prefer" when it has none) and, for verify-ca and verify-full,
trusts the certificate authorities of its image and the ones of bundle_cacert_secret. The commands of the management pod do the same.
The first tests look at the files the tasks write; the last ones connect to a PostgreSQL server that needs TLS with the real client.
"""
import base64
import os
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import unittest

import harness
from harness import b64, run, secret_data

BACKUP_POSTGRES = 'roles/backup/tasks/postgres.yml'
RESTORE_POSTGRES = 'roles/restore/tasks/postgres.yml'
RESTORE_TARGET = 'roles/restore/tasks/target_database.yml'
SERVICE = '/tmp/.pgpass-belfry.service'
CA_FILE = '/tmp/.pgpass-belfry-ca.pem'
PEM = '-----BEGIN CERTIFICATE-----\nMIIBsTCCARqgAwIBAgIUdummy\n-----END CERTIFICATE-----\n'
PGBIN = '/data/belfry-work/hosts/pgextra/pgserver/pginstall/bin'
PSQL = shutil.which('psql') or (PGBIN + '/psql' if os.path.exists(PGBIN + '/psql') else None)


def service_text(result):
    with open(result.sandbox + SERVICE) as f:
        return f.read()


def bundle_secret(name='my-ca', pem=PEM):
    return {'Secret/%s' % name: {'metadata': {'name': name}, 'data': {'bundle-ca.crt': b64(pem)}}}


class ServiceFileTests(unittest.TestCase):
    def test_without_a_sslmode_in_the_secret_the_mode_is_prefer_and_no_certificate_file_is_made(self):
        for task, extra in ((BACKUP_POSTGRES, {}), (RESTORE_POSTGRES, {'force_drop_db': True})):
            r = run(task, extra, k8s_db={})
            self.assertEqual(r.rc, 0, r.out)
            self.assertIn('sslmode=prefer\n', service_text(r))
            self.assertNotIn('sslrootcert', service_text(r))
            self.assertFalse(r.exists('tmp/.pgpass-belfry-ca.pem'))

    def test_every_mode_is_written_as_it_is(self):
        for mode in ('disable', 'allow', 'prefer', 'require'):
            for task, extra in ((BACKUP_POSTGRES, {}), (RESTORE_POSTGRES, {'force_drop_db': True})):
                r = run(task, dict(extra, awx_postgres_sslmode=mode), k8s_db={})
                self.assertEqual(r.rc, 0, r.out)
                self.assertIn('sslmode=%s\n' % mode, service_text(r))
                self.assertNotIn('sslrootcert', service_text(r))

    def test_the_certificate_is_checked_with_the_authorities_of_the_image_and_of_the_secret(self):
        for mode in ('verify-ca', 'verify-full'):
            r = run(BACKUP_POSTGRES, {'awx_postgres_sslmode': mode, 'this_awx': {'resources': [{'spec': {'bundle_cacert_secret': 'my-ca'}}]}}, k8s_db=bundle_secret())
            self.assertEqual(r.rc, 0, r.out)
            self.assertIn('sslmode=%s\n' % mode, service_text(r))
            self.assertIn('sslrootcert=%s\n' % CA_FILE, service_text(r))
            with open(r.sandbox + CA_FILE) as f:
                combined = f.read()
            self.assertIn(PEM.strip(), combined)  # the authorities of the secret are in the file
            self.assertEqual(r.calls('pg_dump')[0]['tool'], 'pg_dump')

    def test_verify_without_a_bundle_secret_uses_the_authorities_of_the_image(self):
        if not os.path.exists('/etc/pki/tls/certs/ca-bundle.crt'):
            self.skipTest('no system bundle on this machine')
        r = run(BACKUP_POSTGRES, {'awx_postgres_sslmode': 'verify-full'}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('sslrootcert=%s\n' % CA_FILE, service_text(r))

    def test_a_whole_backup_uses_the_bundle_of_the_awx_resource(self):
        # all steps in their real order, from the look-up of the AWX resource to the dump
        import test_backup_failure
        db = test_backup_failure.cluster()
        db['AWX/awx']['spec'] = {'bundle_cacert_secret': 'my-ca'}
        db['Secret/pgc']['data']['sslmode'] = b64('verify-full')
        db.update(bundle_secret())
        db['Secret/my-ca']['type'] = 'Opaque'
        r = run('roles/backup/tasks/creation.yml', test_backup_failure.VARS, k8s_db=db, drop=('backup_dir', 'this_awx'))
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('sslmode=verify-full\n', service_text(r))
        with open(r.sandbox + CA_FILE) as f:
            self.assertIn(PEM.strip(), f.read())

    def test_restore_uses_the_bundle_of_the_backup(self):
        secrets = {'bundle_cacert_secret': {'name': 'my-ca', 'type': 'Opaque', 'data': {'bundle-ca.crt': b64(PEM)}}}
        r = run(RESTORE_POSTGRES, {'force_drop_db': True, 'awx_postgres_sslmode': 'verify-full', 'secrets': secrets}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        with open(r.sandbox + CA_FILE) as f:
            self.assertIn(PEM.strip(), f.read())

    def test_the_check_of_the_target_database_uses_the_mode_of_the_secret_it_reads(self):
        secrets = {'postgresConfigurationSecret': {'name': 'awx-postgres-configuration', 'type': 'Opaque',
                                                  'data': dict(secret_data(), sslmode=b64('verify-ca'))},
                   'bundle_cacert_secret': {'name': 'my-ca', 'type': 'Opaque', 'data': {'bundle-ca.crt': b64(PEM)}}}
        r = run(RESTORE_TARGET, {'secrets': secrets, 'spec_overrides': {}, 'confirm_overwrite_external_database': False,
                                 'postgres_skip_data': False}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('sslmode=verify-ca\n', service_text(r))
        self.assertIn('sslrootcert=%s\n' % CA_FILE, service_text(r))

    def test_a_mode_that_is_not_a_mode_is_refused_before_anything_is_written(self):
        for bad in ('verify-full\nhost=evil', 'verify', 'REQUIRE', ''):
            r = run(BACKUP_POSTGRES, {'awx_postgres_sslmode': bad}, k8s_db={})
            self.assertNotEqual(r.rc, 0, bad)
            self.assertIn('sslmode', r.out)
            self.assertEqual(r.calls('pg_dump'), [])


class MigrationOrderTests(unittest.TestCase):
    def test_the_checks_run_before_web_and_task_are_scaled_down(self):
        import yaml

        with open(os.path.join(harness.ROOT, 'roles/installer/tasks/migrate_data.yml')) as f:
            names = [t.get('name', '') for t in yaml.safe_load(f)]
        scale = names.index('Scale down Deployment for migration')
        for name in names:
            if name.startswith('Refuse '):
                self.assertLess(names.index(name), scale, name)


class ShellValueTests(unittest.TestCase):
    def test_a_host_is_not_run_by_the_message_of_the_wait(self):
        sandbox = tempfile.mkdtemp(dir=os.environ.get('TMPDIR'))
        host = '$(touch %s/PWNED)' % sandbox
        rc, out, _, text = harness.render('roles/restore/templates/pg_restore.sh.j2', {'resolvable_db_host': host, '_pg_ready_tries': 1, 'restore_recreate_db': False, 'restore_reset_db': False})
        self.assertEqual(rc, 0, out)
        env = dict(os.environ, PATH=os.path.join(os.path.dirname(os.path.abspath(harness.__file__)), 'fakebin') + ':' + os.environ['PATH'],
                   SECTEST_PGISREADY_FAIL='1', SECTEST_PODROOT=sandbox)
        p = subprocess.run(['bash', '-c', text], capture_output=True, text=True, env=env, cwd=sandbox)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn(host, p.stderr)  # the text is shown as it is
        self.assertFalse(os.path.exists(sandbox + '/PWNED'))
        shutil.rmtree(sandbox, ignore_errors=True)

    def test_the_old_database_of_a_migration_is_dumped_with_its_sslmode(self):
        for mode, root in (('require', False), ('verify-full', True)):
            rc, out, _, text = harness.render('roles/installer/templates/pg_migrate_data.sh.j2', {
                'awx_old_postgres_sslmode': mode, 'awx_old_postgres_host': 'old', 'awx_old_postgres_user': 'u',
                'awx_old_postgres_database': 'd', 'awx_old_postgres_port': '5432', 'database_username': 'awx', 'database_name': 'awx'})
            self.assertEqual(rc, 0, out)
            self.assertIn('PGSSLMODE=%s' % mode, text)
            self.assertEqual('PGSSLROOTCERT=' in text, root)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TlsOnly(threading.Thread):
    """Puts TLS in front of a PostgreSQL server, the way a server with ssl=on and only hostssl lines in pg_hba.conf behaves for the
    client: it answers the SSL request of libpq with the TLS handshake and then passes the bytes on. A client that does not ask for TLS
    gets the error that such a server sends. (The PostgreSQL build of this machine has no TLS of its own.)"""

    SSL_REQUEST = bytes([0, 0, 0, 8, 4, 210, 22, 47])

    def __init__(self, certfile, keyfile, target_port):
        super().__init__(daemon=True)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certfile, keyfile)
        self.target_port = target_port
        self.server = socket.socket()
        self.server.bind(('127.0.0.1', 0))
        self.server.listen(20)
        self.port = self.server.getsockname()[1]
        self.start()

    def run(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(conn,), daemon=True).start()

    def handle(self, conn):
        try:
            if conn.recv(8, socket.MSG_WAITALL) != self.SSL_REQUEST:
                text = b'SFATAL\x00C28000\x00Mpg_hba.conf rejects the connection: no encryption\x00\x00'
                conn.sendall(b'E' + struct.pack('>I', len(text) + 4) + text)
                return
            conn.sendall(b'S')
            tls = self.context.wrap_socket(conn, server_side=True)
            upstream = socket.create_connection(('127.0.0.1', self.target_port))
            for source, sink in ((tls, upstream), (upstream, tls)):
                threading.Thread(target=self.pipe, args=(source, sink), daemon=True).start()
            return
        except (OSError, ssl.SSLError):
            pass
        conn.close()

    @staticmethod
    def pipe(source, sink):
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                sink.sendall(data)
        except (OSError, ssl.SSLError):
            pass
        for sock in (source, sink):
            try:
                sock.close()
            except OSError:
                pass

    def stop(self):
        self.server.close()


@unittest.skipUnless(PSQL and os.path.exists(PGBIN + '/initdb') and shutil.which('openssl'), 'needs PostgreSQL server programs and openssl')
class RealServerTests(unittest.TestCase):
    """A PostgreSQL server that needs TLS, with a certificate for db.example.test signed by a test authority."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(dir=os.environ.get('TMPDIR'))
        d = cls.dir

        def sh(*args, **kw):
            subprocess.run(args, check=True, capture_output=True, cwd=d, **kw)

        sh('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'ca.key', '-out', 'ca.crt', '-days', '2', '-subj', '/CN=test-ca')
        sh('openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'server.key', '-out', 'server.csr', '-subj', '/CN=db.example.test')
        with open(d + '/ext.cnf', 'w') as f:
            f.write('subjectAltName=DNS:db.example.test,IP:127.0.0.1\n')
        sh('openssl', 'x509', '-req', '-in', 'server.csr', '-CA', 'ca.crt', '-CAkey', 'ca.key', '-CAcreateserial', '-out', 'server.crt', '-days', '2', '-extfile', 'ext.cnf')
        sh(PGBIN + '/initdb', '-D', d + '/data', '-U', 'awx', '--auth=trust')
        pg_port = free_port()
        with open(d + '/data/postgresql.conf', 'a') as f:
            f.write("listen_addresses='127.0.0.1'\nport=%d\nunix_socket_directories='%s'\n" % (pg_port, d))
        subprocess.run([PGBIN + '/pg_ctl', '-D', d + '/data', '-l', d + '/log', '-w', 'start'], check=True, capture_output=True)
        cls.shim = TlsOnly(d + '/server.crt', d + '/server.key', pg_port)
        cls.port = cls.shim.port

    @classmethod
    def tearDownClass(cls):
        cls.shim.stop()
        subprocess.run([PGBIN + '/pg_ctl', '-D', cls.dir + '/data', '-m', 'immediate', 'stop'], capture_output=True)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def connect(self, mode, host, ca_secret_pem):
        """Writes the service file with the tasks of the backup and connects with psql, as the commands of the management pod do."""
        extra = {'awx_postgres_sslmode': mode, 'awx_postgres_host': host}
        db = {}
        if ca_secret_pem:
            extra['this_awx'] = {'resources': [{'spec': {'bundle_cacert_secret': 'my-ca'}}]}
            db = bundle_secret(pem=ca_secret_pem)
        r = run(BACKUP_POSTGRES, extra, k8s_db=db)
        self.assertEqual(r.rc, 0, r.out)
        service = service_text(r).replace(CA_FILE, r.sandbox + CA_FILE)
        service_file = os.path.join(r.sandbox, 'service.conf')
        with open(service_file, 'w') as f:
            f.write(service)
        env = dict(os.environ, PGSERVICEFILE=service_file, PGSERVICE='belfry')
        p = subprocess.run([PSQL, '-h', host, '-p', str(self.port), '-U', 'awx', '-d', 'postgres', '-Atc', 'select 1'], env=env,
                           capture_output=True, text=True, timeout=60)
        return p

    def ca(self):
        with open(self.dir + '/ca.crt') as f:
            return f.read()

    def test_the_certificate_is_trusted_through_bundle_cacert_secret(self):
        for mode in ('verify-ca', 'verify-full'):
            p = self.connect(mode, '127.0.0.1', self.ca())
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_an_unknown_authority_is_refused_with_a_message_about_the_certificate(self):
        for mode in ('verify-ca', 'verify-full'):
            p = self.connect(mode, '127.0.0.1', None)
            self.assertNotEqual(p.returncode, 0)
            # on a machine without a system bundle the file is empty and libpq says so instead
            self.assertRegex(p.stderr, 'certificate verify failed|no certificate or crl found')
            print('\nMESSAGE %s without the authority:' % mode, p.stderr.strip())

    def test_verify_full_checks_the_name_verify_ca_does_not(self):
        # 127.0.0.1 is in the certificate, so build a name that is not: connect by the address of another loopback name
        p = self.connect('verify-full', 'localhost', self.ca())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('does not match host name', p.stderr)
        print('\nMESSAGE verify-full with a wrong name:', p.stderr.strip())
        p = self.connect('verify-ca', 'localhost', self.ca())
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_require_needs_tls_and_does_not_check_the_certificate(self):
        p = self.connect('require', '127.0.0.1', None)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_server_that_wants_tls_refuses_disable(self):
        p = self.connect('disable', '127.0.0.1', None)
        self.assertNotEqual(p.returncode, 0)
        print('\nMESSAGE disable against a server that needs TLS:', p.stderr.strip())


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
