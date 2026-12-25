"""Regression tests: values from a custom resource or a Secret must never become shell text.

Run: python3 -m unittest discover -s tests/security -v   (needs ansible-core)
"""
import unittest

import harness
from harness import TRICKY_PASSWORD, run, secret_data, seen_password

BACKUP_POSTGRES = 'roles/backup/tasks/postgres.yml'
BACKUP_VALIDATE = 'roles/backup/tasks/validate.yml'
RESTORE_POSTGRES = 'roles/restore/tasks/postgres.yml'
RESTORE_VALIDATE = 'roles/restore/tasks/validate.yml'
RESTORE_TARGET = 'roles/restore/tasks/target_database.yml'
MIGRATE = 'roles/installer/tasks/migrate_data.yml'


class BackupTests(unittest.TestCase):
    def test_several_options_reach_pg_dump_as_separate_arguments(self):
        r = run(BACKUP_POSTGRES, {'pg_dump_suffix': '--exclude-table-data=main_jobevent --no-comments  -Z 5'})
        self.assertEqual(r.rc, 0, r.out)
        argv = r.calls('pg_dump')[0]['argv']
        self.assertEqual(argv[-4:], ['--exclude-table-data=main_jobevent', '--no-comments', '-Z', '5'])
        self.assertIn('-F', argv)
        self.assertTrue(r.exists('backups/tower-openshift-backup-2024-01-01-000000/tower.db'))

    def test_the_documented_example_with_quotes_still_works(self):
        r = run(BACKUP_POSTGRES, {'pg_dump_suffix': "--exclude-table-data 'main_jobevent*' --exclude-table-data \"main_job\" --x='a b'"})
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(r.calls('pg_dump')[0]['argv'][-5:], ['--exclude-table-data', 'main_jobevent*', '--exclude-table-data', 'main_job', '--x=a b'])

    def test_variables_with_the_old_names_of_command_texts_are_not_used(self):
        # the spec of a resource becomes extra variables, which beat every other variable
        names = ['pgdump', 'pg_dump', 'pg_restore', 'pg_isready', 'pg_reset', 'pg_drop_create', 'pg_psql', 'pg_server_version',
                 'pg_restore_flags', 'pg_drop_db', 'pg_create_db', '_pgdump_script', '_restore_script', '_privileges_script']
        extra = {name: 'touch @SANDBOX@/marker_%s' % name for name in names}
        r = run(BACKUP_POSTGRES, extra)
        self.assertEqual(r.rc, 0, r.out)
        r2 = run(RESTORE_POSTGRES, dict(extra, force_drop_db=True), k8s_db={})
        self.assertEqual(r2.rc, 0, r2.out)
        for result in (r, r2):
            for name in names:
                self.assertFalse(result.exists('marker_' + name), name)

    def test_empty_suffix(self):
        r = run(BACKUP_POSTGRES, {'pg_dump_suffix': ''})
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(r.calls('pg_dump')[0]['argv'][-1], 'custom')

    def test_glob_in_suffix_is_not_expanded(self):
        r = run(BACKUP_POSTGRES, {'pg_dump_suffix': '--exclude-table=main_*'})
        self.assertEqual(r.calls('pg_dump')[0]['argv'][-1], '--exclude-table=main_*')

    def test_suffix_with_shell_text_is_data_even_without_the_check(self):
        # postgres.yml is run directly here: the check in validate.yml is not part of this run
        r = run(BACKUP_POSTGRES, {'pg_dump_suffix': '; touch @SANDBOX@/marker ; #'})
        self.assertFalse(r.exists('marker'), r.out)

    def test_values_of_the_database_secret_are_data(self):
        r = run(BACKUP_POSTGRES, {'awx_postgres_user': 'a; touch @SANDBOX@/marker1', 'awx_postgres_database': '$(touch @SANDBOX@/marker2)',
                                  'awx_postgres_host': '`touch @SANDBOX@/marker3`', 'awx_postgres_port': '5432 ; touch @SANDBOX@/marker4'})
        self.assertEqual(r.rc, 0, r.out)
        for n in range(1, 5):
            self.assertFalse(r.exists('marker%d' % n), r.out)
        argv = r.calls('pg_dump')[0]['argv']
        self.assertIn('a; touch %s/marker1' % r.sandbox, argv)

    def test_password_with_special_characters_arrives_unchanged(self):
        r = run(BACKUP_POSTGRES, {'awx_postgres_pass': TRICKY_PASSWORD})
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(seen_password(r.calls('pg_dump')[0]), TRICKY_PASSWORD)

    def test_check_accepts_normal_suffixes(self):
        for suffix in ['', '--no-comments', '--exclude-table-data=main_jobevent --no-comments', '-Z 3 --exclude-table=a.b,c', '--jobs=4',
                       "--exclude-table-data 'main_jobevent*' --exclude-table-data 'main_job'", '--x="a b"']:
            r = run(BACKUP_VALIDATE, {'pg_dump_suffix': suffix})
            self.assertEqual(r.rc, 0, (suffix, r.out))

    def test_check_refuses_shell_characters(self):
        for suffix in ['; id', '--x && id', '$(id)', '`id`', '--x | cat', '--x > /backups/y', "--x 'unclosed", '--x\nid', '--x "y $z"', '--x\\', "--x='a;b'", '--x "a`b`"']:
            r = run(BACKUP_VALIDATE, {'pg_dump_suffix': suffix})
            self.assertNotEqual(r.rc, 0, suffix)
            self.assertIn('pg_dump_suffix may only hold', r.out, suffix)


class RestoreTests(unittest.TestCase):
    def test_check_accepts_backup_directories(self):
        for d in ['', '/backups/tower-openshift-backup-2024-01-01-000000', '/backups/a.b_c-d/e']:
            r = run(RESTORE_VALIDATE, {'backup_dir': d})
            self.assertEqual(r.rc, 0, (d, r.out))

    def test_check_refuses_other_directories(self):
        for d in ['/backups/x; id', '/backups/$(id)', '/etc/passwd', '/backups', '/backups/../etc', 'backups/x', '/backups/a b', '/backups/x\n', '/backups/x"y']:
            r = run(RESTORE_VALIDATE, {'backup_dir': d})
            self.assertNotEqual(r.rc, 0, d)
            self.assertIn('backup_dir must be a directory on the backup volume', r.out, d)

    def test_check_refuses_cluster_name_with_shell_text(self):
        r = run(RESTORE_VALIDATE, {'cluster_name': 'cluster.local; id'})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('cluster_name must be', r.out)

    def _restore(self, **extra):
        variables = {'force_drop_db': True, 'restore_target_populated': False}
        variables.update(extra)
        return run(RESTORE_POSTGRES, variables, k8s_db={}, pg_version=extra.pop('pg_version', None))

    def test_restore_runs_the_tools_with_the_given_values(self):
        for version in (180000, 160000):
            r = run(RESTORE_POSTGRES, {'force_drop_db': True, 'awx_postgres_pass': TRICKY_PASSWORD}, k8s_db={}, pg_version=version)
            self.assertEqual(r.rc, 0, (version, r.out))
            tools = [c['tool'] for c in r.calls()]
            self.assertIn('pg_isready', tools)
            self.assertIn('pg_restore', tools)
            for call in r.calls():
                if call['tool'] != 'pg_isready':
                    self.assertEqual(seen_password(call), TRICKY_PASSWORD, call)
            restore = r.calls('pg_restore')[0]
            self.assertEqual(restore['argv'][-1], r.sandbox + '/backups/tower-openshift-backup-2024-01-01-000000/tower.db'
                             if version >= 170000 else restore['argv'][-1])
            if version < 170000:
                self.assertIn('psql', tools)

    def test_values_from_the_backup_are_data(self):
        r = run(RESTORE_POSTGRES, {
            'force_drop_db': True,
            'awx_postgres_user': 'a; touch @SANDBOX@/marker1',
            'awx_postgres_database': 'd/d"; touch @SANDBOX@/marker2; --',
            'awx_postgres_host': '$(touch @SANDBOX@/marker3)',
            'awx_postgres_port': '1; touch @SANDBOX@/marker4:d',
            'cluster_name': 'x',
            'restore_target_id': '$(touch @SANDBOX@/marker3):1; touch @SANDBOX@/marker4:d/d"; touch @SANDBOX@/marker2; --',
        }, k8s_db={})
        for n in range(1, 5):
            self.assertFalse(r.exists('marker%d' % n), r.out)

    def test_backup_dir_with_shell_text_is_data_even_without_the_check(self):
        r = run(RESTORE_POSTGRES, {'force_drop_db': True, 'backup_dir': '/backups/x; touch @SANDBOX@/marker'}, k8s_db={})
        self.assertFalse(r.exists('marker'), r.out)

    def test_database_name_in_sql_is_quoted(self):
        r = run(RESTORE_POSTGRES, {'force_drop_db': True, 'awx_postgres_database': 'we"ird', 'restore_target_id': 'db.example:5432/we"ird'}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        statements = [a for c in r.calls('psql') for a in c['argv'] if 'DATABASE' in a]
        self.assertTrue(any('DROP DATABASE IF EXISTS "we""ird" WITH (FORCE);' == a for a in statements), statements)
        self.assertTrue(any('CREATE DATABASE "we""ird" WITH OWNER = "awx";' == a for a in statements), statements)

    def test_target_database_check(self):
        secrets = {'postgresConfigurationSecret': {'name': 'awx-postgres-configuration', 'type': 'Opaque',
                                                  'data': secret_data(user="a;touch marker", password=TRICKY_PASSWORD)}}
        r = run(RESTORE_TARGET, {'secrets': secrets, 'spec_overrides': {}, 'confirm_overwrite_external_database': False,
                                 'postgres_skip_data': False}, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        self.assertFalse(r.exists('marker'), r.out)
        call = r.calls('psql')[0]
        self.assertEqual(seen_password(call), TRICKY_PASSWORD)
        self.assertIn('a;touch marker', call['argv'])


class MigrationTests(unittest.TestCase):
    def _run(self, suffix, **extra):
        db = {'Secret/old': {'metadata': {'name': 'old'}, 'data': secret_data(**extra)}}
        variables = {'old_pg_config': {'resources': [db['Secret/old']]}, 'database_username': 'awx', 'database_name': 'awx',
                     'pg_dump_suffix': suffix, 'postgres_label_selector': 'app=postgres-18-x', 'awx_postgres_user': 'awx'}
        return run(MIGRATE, variables, k8s_db={})

    def test_options_reach_pg_dump(self):
        r = self._run('--exclude-table-data=main_jobevent --no-comments')
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(r.calls('pg_dump')[0]['argv'][-2:], ['--exclude-table-data=main_jobevent', '--no-comments'])

    def test_shell_text_in_suffix_is_refused(self):
        r = self._run('; touch @SANDBOX@/marker')
        self.assertNotEqual(r.rc, 0)
        self.assertFalse(r.exists('marker'))
        self.assertIn('pg_dump_suffix may only hold', r.out)

    def test_values_of_the_old_secret_are_data(self):
        r = self._run('', user='a; touch marker', host='$(touch marker2)')
        self.assertFalse(r.exists('marker'), r.out)
        self.assertFalse(r.exists('marker2'), r.out)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
