"""An AWX resource waits for the AWXRestores of its instance that are not complete, and says which one."""
import json
import unittest

import harness

WAIT = 'roles/installer/tasks/wait_for_restore.yml'
VARS = {'ansible_operator_meta': {'name': 'awx', 'namespace': 'ns'}, 'kind': 'AWX', '_run_uid': 'u1', '_run_resource_gone': False, '_restore_wait_retries': 1, '_restore_wait_delay': 0}


def restore(name, instance='awx', status=None):
    return {'metadata': {'name': name}, 'spec': {'deployment_name': instance}, 'status': status if status is not None else {}}


def failed():
    return {'conditions': [{'type': 'Failure', 'status': 'True', 'reason': 'Failed', 'message': 'pg_restore failed'}]}


class RestoreWaitTests(unittest.TestCase):
    def wait(self, restores):
        db = {'AWX/awx': {'metadata': {'uid': 'u1'}}}
        db.update({'AWXRestore/' + r['metadata']['name']: r for r in restores})
        return harness.run(WAIT, VARS, k8s_db=db)

    def statuses(self, r):
        if not r.exists('status.log'):
            return []
        with open(r.sandbox + '/status.log') as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_a_restore_that_is_not_complete_is_waited_for_and_named(self):
        r = self.wait([restore('restore-1')])
        self.assertNotEqual(r.rc, 0, 'the instance must not go on')
        message = self.statuses(r)[0]['waitingForRestore']
        self.assertIn('AWXRestore restore-1', message)
        self.assertIn('half restored database', message)
        self.assertIn('deleting the failed AWXRestore ends the wait', message)
        self.assertIn('AWXRestore restore-1 (not complete)', r.out)  # the log
        self.assertIn('delete the failed AWXRestore', r.out)  # the failure that makes the operator try again

    def test_a_failed_restore_is_still_waited_for_and_the_message_says_how_to_end_it(self):
        r = self.wait([restore('restore-2', status=failed())])
        self.assertNotEqual(r.rc, 0, 'a failed restore must not be skipped')
        message = self.statuses(r)[0]['waitingForRestore']
        self.assertIn('AWXRestore restore-2 (failed)', message)
        self.assertIn('delete the failed AWXRestore: deleting it ends the wait', message)

    def test_only_the_restores_of_this_instance_hold_it(self):
        r = self.wait([restore('other', instance='other-awx'), restore('done', status={'restoreComplete': True})])
        self.assertEqual(r.rc, 0, r.out)
        self.assertEqual(self.statuses(r), [])

    def test_no_restore_does_not_hold_it(self):
        r = self.wait([])
        self.assertEqual(r.rc, 0, r.out)


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
