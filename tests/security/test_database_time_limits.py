"""The commands of the management pod end when the database does not answer, and have no limit on the whole run."""
import os
import shutil
import socket
import subprocess
import threading
import unittest

import harness
from harness import run

BACKUP_POSTGRES = 'roles/backup/tasks/postgres.yml'
RESTORE_POSTGRES = 'roles/restore/tasks/postgres.yml'
SERVICE = '/tmp/.pgpass-belfry.service'
PSQL = shutil.which('psql') or next((p for p in ('/data/belfry-work/hosts/pgextra/pgserver/pginstall/bin/psql',) if os.path.exists(p)), None)


class TimeLimitTests(unittest.TestCase):
    def test_the_settings_file_is_written_for_backup_and_restore(self):
        for task, extra in ((BACKUP_POSTGRES, {}), (RESTORE_POSTGRES, {'force_drop_db': True})):
            r = run(task, extra, k8s_db={})
            self.assertEqual(r.rc, 0, r.out)
            with open(r.sandbox + SERVICE) as f:
                text = f.read()
            for line in ('[belfry]', 'connect_timeout=10', 'keepalives=1', 'keepalives_idle=30', 'keepalives_interval=10',
                         'keepalives_count=3', 'tcp_user_timeout=60000'):
                self.assertIn(line, text, task)
            # no limit on the whole command
            self.assertNotIn('statement_timeout', text)

    def test_every_database_command_uses_them(self):
        for task, extra in ((BACKUP_POSTGRES, {}), (RESTORE_POSTGRES, {'force_drop_db': True})):
            r = run(task, extra, k8s_db={})
            self.assertEqual(r.rc, 0, r.out)
            tools = [c for c in r.calls() if c['tool'] in ('pg_dump', 'pg_restore', 'psql', 'pg_isready')]
            self.assertTrue(tools)
            with open(r.sandbox + '/execs.log') as f:
                execs = f.read()
            self.assertIn('PGSERVICE=belfry', execs)
            self.assertIn('PGCONNECT_TIMEOUT=10', execs)

    def test_the_wait_for_the_database_ends(self):
        saved = os.environ.get('SECTEST_PGISREADY_FAIL')
        os.environ['SECTEST_PGISREADY_FAIL'] = '1'
        try:
            r = run(RESTORE_POSTGRES, {'force_drop_db': True, '_pg_ready_tries': 2}, k8s_db={})
        finally:
            if saved is None:
                os.environ.pop('SECTEST_PGISREADY_FAIL')
            else:
                os.environ['SECTEST_PGISREADY_FAIL'] = saved
        self.assertNotEqual(r.rc, 0)
        self.assertIn('PostgreSQL does not answer', r.out)
        self.assertEqual(r.calls('pg_restore'), [])

    @unittest.skipUnless(PSQL, 'psql is not installed')
    def test_a_database_that_does_not_answer_ends_the_connection(self):
        # a server that accepts the connection and never says anything
        server = socket.socket()
        server.bind(('127.0.0.1', 0))
        server.listen(5)
        held = []
        threading.Thread(target=lambda: [held.append(server.accept()) for _ in range(3)], daemon=True).start()
        r = run(BACKUP_POSTGRES, {}, k8s_db={})
        service = r.sandbox + SERVICE
        env = dict(os.environ, PGSERVICEFILE=service, PGSERVICE='belfry', PGPASSFILE=r.sandbox + '/tmp/.pgpass-belfry')
        env.pop('PGCONNECT_TIMEOUT', None)
        try:
            p = subprocess.run([PSQL, '-h', '127.0.0.1', '-p', str(server.getsockname()[1]), '-U', 'x', '-d', 'x', '-c', 'select 1'],
                               env=env, capture_output=True, text=True, timeout=60)
        finally:
            server.close()
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('timeout expired', p.stderr)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
