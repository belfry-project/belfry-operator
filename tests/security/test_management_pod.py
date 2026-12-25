"""The management pod of a backup or restore must be able to write to the backup volume, whoever owns its root."""
import unittest

import harness

TEMPLATES = ['roles/backup/templates/management-pod.yml.j2', 'roles/restore/templates/management-pod.yml.j2']
VARS = {'_postgres_image': 'example.invalid/postgresql:1', 'image_pull_policy': 'IfNotPresent', 'backup_pvc': 'claim', 'backup_pvc_namespace': 'awx',
        'db_management_pod_node_selector': ''}


class ManagementPodTests(unittest.TestCase):
    def pod(self, template, **extra):
        rc, out, docs, _ = harness.render(template, dict(VARS, **extra))
        self.assertEqual(rc, 0, out)
        return docs[0]['spec']

    def test_group_of_the_volume_on_kubernetes(self):
        for template in TEMPLATES:
            with self.subTest(template=template):
                spec = self.pod(template, is_k8s=True, is_openshift=False)
                self.assertEqual(spec['securityContext'], {'fsGroup': 26, 'fsGroupChangePolicy': 'OnRootMismatch'})
                self.assertEqual(spec['containers'][0]['volumeMounts'][0]['mountPath'], '/backups')

    def test_openshift_sets_the_group_itself(self):
        for template in TEMPLATES:
            with self.subTest(template=template):
                self.assertNotIn('securityContext', self.pod(template, is_k8s=False, is_openshift=True))


if __name__ == '__main__':
    unittest.main()
