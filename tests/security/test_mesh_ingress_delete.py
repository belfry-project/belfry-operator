"""Deleting an AWXMeshIngress while its AWX exists but no task pod runs does not hang."""
import unittest

import harness
from harness import run

FINALIZER = 'roles/mesh_ingress/tasks/finalizer.yml'
VARS = {'_mesh_finalizer_pod_retries': 2, '_mesh_finalizer_pod_delay': 0, 'ansible_operator_meta': {'name': 'mesh1', 'namespace': 'ns'},
        'deployment_name': 'awx', 'deployment_type': 'awx'}


class MeshIngressDeleteTests(unittest.TestCase):
    def test_without_a_task_pod_it_goes_on_with_a_warning(self):
        r = run(FINALIZER, VARS, k8s_db={})
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('was not deprovisioned in AWX and its instance record stays', r.out)
        self.assertIn('awx-manage deprovision_instance --hostname mesh1', r.out)
        self.assertFalse(r.exists('execs.log'))

    def test_with_a_task_pod_the_instance_is_deprovisioned(self):
        db = {'TaskPod/awx-task-1': {'metadata': {'name': 'awx-task-1', 'creationTimestamp': '2024-01-01T00:00:00Z'}}}
        r = run(FINALIZER, VARS, k8s_db=db)
        self.assertEqual(r.rc, 0, r.out)
        self.assertNotIn('was not deprovisioned in AWX and its instance record stays', r.out)
        with open(r.sandbox + '/execs.log') as f:
            self.assertIn("'deprovision_instance'", f.read())

    def test_a_task_pod_that_is_being_deleted_does_not_count(self):
        db = {'TaskPod/awx-task-1': {'metadata': {'name': 'awx-task-1', 'creationTimestamp': '2024-01-01T00:00:00Z',
                                                   'deletionTimestamp': '2024-01-02T00:00:00Z'}}}
        r = run(FINALIZER, VARS, k8s_db=db)
        self.assertEqual(r.rc, 0, r.out)
        self.assertIn('was not deprovisioned in AWX and its instance record stays', r.out)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
