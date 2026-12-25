"""Regression tests: the database password is not part of the command line of an exec call.

The stand-in k8s_exec writes every command it runs to execs.log, which is what the URL of the real call carries.
"""
import os
import unittest

import harness
from harness import TRICKY_PASSWORD, run, secret_data, seen_password

BACKUP_POSTGRES = 'roles/backup/tasks/postgres.yml'
RESTORE_POSTGRES = 'roles/restore/tasks/postgres.yml'
RESTORE_TARGET = 'roles/restore/tasks/target_database.yml'
PASSFILE_LINE = "*:*:*:awx:p'a\"s$s;x`id`\\\\ y\\:z\n"


def execs_log(result):
    with open(os.path.join(result.sandbox, 'execs.log')) as f:
        return f.read()


class PasswordFileTests(unittest.TestCase):
    def _assert_file_not_command_line(self, result, password):
        self.assertEqual(result.rc, 0, result.out)
        self.assertNotIn(password, execs_log(result))
        for fragment in ('PGPASSWORD', "p'a"):
            self.assertNotIn(fragment, execs_log(result))
        calls = [c for c in result.calls() if c['tool'] != 'pg_isready']
        self.assertTrue(calls)
        for call in calls:
            self.assertIsNone(call['PGPASSWORD'], call)
            self.assertEqual(call['PGPASSFILE'], result.sandbox + '/tmp/.pgpass-belfry')
            self.assertEqual(call['passfile_mode'], '0o600')
            self.assertEqual(call['passfile_text'], PASSFILE_LINE)
            self.assertEqual(seen_password(call), password)

    def test_backup(self):
        r = run(BACKUP_POSTGRES, {'awx_postgres_pass': TRICKY_PASSWORD})
        self._assert_file_not_command_line(r, TRICKY_PASSWORD)

    def test_restore_for_both_kinds_of_server(self):
        for version in (180000, 160000):
            r = run(RESTORE_POSTGRES, {'force_drop_db': True, 'awx_postgres_pass': TRICKY_PASSWORD}, k8s_db={}, pg_version=version)
            self._assert_file_not_command_line(r, TRICKY_PASSWORD)
            self.assertIn('pg_restore', [c['tool'] for c in r.calls()])

    def test_check_of_the_target_database(self):
        secrets = {'postgresConfigurationSecret': {'name': 'awx-postgres-configuration', 'type': 'Opaque',
                                                  'data': secret_data(password=TRICKY_PASSWORD)}}
        r = run(RESTORE_TARGET, {'secrets': secrets, 'spec_overrides': {}, 'confirm_overwrite_external_database': False,
                                 'postgres_skip_data': False}, k8s_db={})
        self._assert_file_not_command_line(r, TRICKY_PASSWORD)

    def test_password_with_a_backslash_and_colon_in_the_user_and_password(self):
        r = run(BACKUP_POSTGRES, {'awx_postgres_user': 'a:b\\c', 'awx_postgres_pass': 'x\\:y'})
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(r.calls('pg_dump')[0]['passfile_text'], '*:*:*:a\\:b\\\\c:x\\\\\\:y\n')


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
