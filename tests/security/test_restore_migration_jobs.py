"""After a restore the finished migration Jobs of the instance are removed, so that the migration runs."""
import json
import os
import unittest

import harness
from harness import run


class MigrationJobsAfterARestore(unittest.TestCase):
    PART_OF = {'app.kubernetes.io/part-of': 'awx', 'app.kubernetes.io/managed-by': 'awx-operator'}

    def job(self, name, status=None, labels=None, **meta):
        return {'metadata': dict({'name': name, 'labels': labels or self.PART_OF}, **meta), 'status': status or {}}

    def removed(self, jobs):
        db = {'Job/' + j['metadata']['name']: j for j in jobs}
        r = run('roles/restore/tasks/remove_migration_jobs.yml', {'deployment_name': 'awx'}, k8s_db=db)
        self.assertEqual(r.rc, 0, r.out)
        path = r.sandbox + '/k8s_calls.log'
        calls = []
        if os.path.exists(path):
            with open(path) as f:
                calls = [json.loads(line) for line in f]
        for call in calls:
            self.assertEqual((call['kind'], call['state']), ('Job', 'absent'))
            self.assertEqual(call['delete_options'], {'propagationPolicy': 'Background'})
        return sorted(c['name'] for c in calls)

    def test_finished_migration_jobs_of_the_instance_are_removed(self):
        done = self.job('awx-migration-0123456789', {'succeeded': 1, 'conditions': [{'type': 'Complete', 'status': 'True'}]})
        dead = self.job('awx-migration-abcdef0123', {'failed': 6, 'conditions': [{'type': 'Failed', 'status': 'True'}]})
        self.assertEqual(self.removed([done, dead]), ['awx-migration-0123456789', 'awx-migration-abcdef0123'])

    def test_a_job_that_runs_or_has_not_started_is_not_removed(self):
        running = self.job('awx-migration-0123456789', {'active': 1})
        new = self.job('awx-migration-abcdef0123')
        busy = self.job('awx-migration-aaaaaaaaaa', {'active': 1, 'succeeded': 1})
        deleting = self.job('awx-migration-bbbbbbbbbb', {'succeeded': 1}, deletionTimestamp='2024-01-01T00:00:00Z')
        self.assertEqual(self.removed([running, new, busy, deleting]), [])

    def test_jobs_of_another_instance_and_other_jobs_are_not_removed(self):
        done = {'succeeded': 1}
        other_labels = {'app.kubernetes.io/part-of': 'awx-2', 'app.kubernetes.io/managed-by': 'awx-operator'}
        jobs = [self.job('awx-2-migration-0123456789', done, other_labels),
                self.job('awx-migration-0123456789', done, other_labels),  # a name that looks like ours, with the label of another instance
                self.job('awx-metrics-report-0123456789', done),
                self.job('awx-migration-xyz', done),
                self.job('awx-migration-0123456789-extra', done)]
        self.assertEqual(self.removed(jobs), [])

    def test_no_job_is_fine(self):
        self.assertEqual(self.removed([]), [])


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        harness.cleanup()
