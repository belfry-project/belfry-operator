"""A restore that fails after it idled an instance lets it run again only when the database was not changed."""
import json
import os
import unittest

import harness
from harness import run

AFTER = 'roles/restore/tasks/after_failure.yml'
VARS = {'kind': 'AWXRestore', 'deployment_name': 'awx', 'restore_idled_instance': True, '_instance_was_idle': False,
        'ansible_failed_result': {'msg': 'restoring failed with exit code 1'}, 'this_restore': {'resources': [{'status': {}}]}}


def calls(r):
    path = os.path.join(r.sandbox, 'k8s_calls.log')
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f]


def statuses(r):
    path = os.path.join(r.sandbox, 'status.log')
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f]


class IdleAfterFailureTests(unittest.TestCase):
    def check(self, **extra):
        r = run(AFTER, dict(VARS, **extra), k8s_db={})
        self.assertNotEqual(r.rc, 0, 'the restore still fails')
        self.assertIn('restoring failed with exit code 1', r.out)
        return r

    def test_before_the_database_was_changed_the_instance_runs_again(self):
        r = self.check()
        self.assertEqual([(c['kind'], c['name'], c['state']) for c in calls(r)], [('AWX', 'awx', 'patched')])
        self.assertEqual(statuses(r), [])

    def test_after_the_database_was_changed_the_instance_stays_idle_and_the_status_says_what_to_do(self):
        r = self.check(_restore_db_touched=True)
        self.assertEqual(calls(r), [])
        message = statuses(r)[0]['instanceIdle']
        self.assertIn('stays idle', message)
        self.assertIn('set idle_deployment to false', message)

    def test_an_earlier_try_that_changed_the_database_counts(self):
        r = self.check(this_restore={'resources': [{'status': {'restoreDatabase': 'db:5432/awx'}}]})
        self.assertEqual(calls(r), [])
        self.assertIn('stays idle', statuses(r)[0]['instanceIdle'])

    def test_an_instance_that_was_idle_before_stays_as_it_was(self):
        r = self.check(_instance_was_idle=True)
        self.assertEqual(calls(r), [])
        self.assertEqual(statuses(r), [])

    def test_an_instance_the_restore_did_not_idle_is_not_touched(self):
        r = self.check(restore_idled_instance=False, _restore_db_touched=True)
        self.assertEqual(calls(r), [])
        self.assertEqual(statuses(r), [])


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
