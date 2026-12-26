"""A Secret that a backup would hold but that does not exist is a warning; one that a restore cannot do without stops the backup."""
import os
import unittest

import harness
from harness import b64, run, secret_data

BACKUP_DIR = 'backups/tower-openshift-backup-2024-01-01-000000/'
STATUS = {'secretKeySecret': 'sk', 'adminPasswordSecret': 'ap', 'broadcastWebsocketSecret': 'bw', 'postgresConfigurationSecret': 'pgc'}


def backup(spec=None, missing=()):
    names = {'sk': 'Opaque', 'ap': 'Opaque', 'bw': 'Opaque', 'pgc': 'Opaque', 'awx-receptor-ca': 'kubernetes.io/tls',
             'awx-receptor-work-signing': 'kubernetes.io/tls', 'my-route-tls': 'kubernetes.io/tls', 'host-tls': 'kubernetes.io/tls'}
    db = {'Secret/' + n: {'data': {'k': b64('v')}, 'type': t} for n, t in names.items() if n not in missing}
    if 'pgc' not in missing:
        db['Secret/pgc']['data'] = secret_data()
    v = {'this_awx': {'resources': [{'status': STATUS}]},
         'awx_spec': {'spec': dict({'admin_user': 'admin'}, **(spec or {})), 'previous_deployment_name': 'awx'}, 'deployment_name': 'awx', 'no_log': False}
    r = run('roles/backup/tasks/secrets.yml', v, k8s_db=db)
    written = os.path.join(r.sandbox, BACKUP_DIR, 'secrets.yml')
    return r, written


class MissingSecretTests(unittest.TestCase):
    def test_a_backup_where_everything_exists_is_unchanged(self):
        r, written = backup({'route_tls_secret': 'my-route-tls', 'ingress_hosts': [{'hostname': 'x', 'tls_secret': 'host-tls'}]})
        self.assertEqual(r.rc, 0, r.out)
        self.assertNotIn('Warning: the secret', r.out)

    def test_missing_mesh_secrets_are_a_warning(self):
        r, written = backup(missing=('awx-receptor-ca', 'awx-receptor-work-signing'))
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('Warning: the secret awx-receptor-ca does not exist', r.out)
        self.assertTrue(os.path.exists(written))

    def test_a_missing_ingress_tls_secret_is_a_warning(self):
        r, _ = backup({'ingress_hosts': [{'hostname': 'x', 'tls_secret': 'host-tls'}]}, missing=('host-tls',))
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('Warning: the secret host-tls does not exist', r.out)

    def test_a_missing_secret_named_in_the_spec_is_a_warning(self):
        r, _ = backup({'route_tls_secret': 'my-route-tls'}, missing=('my-route-tls',))
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('Warning: the secret my-route-tls (route_tls_secret of the AWX resource) does not exist', r.out)

    def test_a_secret_that_a_restore_cannot_do_without_stops_the_backup_and_is_named(self):
        for name, field in (('sk', 'secretKeySecret'), ('ap', 'adminPasswordSecret'), ('bw', 'broadcastWebsocketSecret'),
                            ('pgc', 'postgresConfigurationSecret')):
            r, _ = backup(missing=(name,))
            self.assertNotEqual(r.rc, 0, name)
            self.assertIn('The secret %s (%s of the AWX resource) does not exist' % (name, field), r.out)

    def test_the_database_secret_is_checked_when_the_configuration_is_read(self):
        r = run('roles/backup/tasks/set_database_config.yml', {'this_awx': {'resources': [{'status': STATUS}]}, 'no_log': False}, k8s_db={})
        self.assertNotEqual(r.rc, 0)
        self.assertIn('pgc has been deleted', r.out)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
