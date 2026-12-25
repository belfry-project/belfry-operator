"""The Services and the ServiceMonitor of the operator manifests must select pods that exist, and the selector of the
Deployment (immutable: a change breaks an upgrade with kubectl apply or Helm) stays as it is."""
import os
import shutil
import subprocess
import unittest

import yaml

import harness

CONFIG = os.path.join(harness.ROOT, 'config')


def load(*paths):
    docs = []
    for path in paths:
        with open(os.path.join(CONFIG, path)) as f:
            docs.extend(d for d in yaml.safe_load_all(f) if d)
    return docs


def check(test, docs):
    pods = [d['spec']['template']['metadata'].get('labels', {}) for d in docs if d['kind'] == 'Deployment']
    services = [d for d in docs if d['kind'] == 'Service']
    test.assertTrue(pods and services)
    for service in services:
        selector = service['spec']['selector']
        test.assertTrue(any(selector.items() <= labels.items() for labels in pods),
                        'selector %s of Service %s matches no pod template (%s)' % (selector, service['metadata']['name'], pods))
    for monitor in [d for d in docs if d['kind'] == 'ServiceMonitor']:
        wanted = monitor['spec']['selector']['matchLabels']
        test.assertTrue(any(wanted.items() <= s['metadata'].get('labels', {}).items() for s in services),
                        'the ServiceMonitor selects no Service: %s' % wanted)
    for deployment in [d for d in docs if d['kind'] == 'Deployment']:
        # the selector of a Deployment cannot be changed; it is what the first release had
        test.assertEqual(deployment['spec']['selector']['matchLabels'], {'control-plane': 'controller-manager'})
        test.assertLessEqual(deployment['spec']['selector']['matchLabels'].items(),
                             deployment['spec']['template']['metadata']['labels'].items())


class ManifestTests(unittest.TestCase):
    def test_the_files_of_config(self):
        check(self, load('manager/manager.yaml', 'default/metrics_service.yaml', 'prometheus/monitor.yaml'))

    def test_the_rendered_default(self):
        kustomize = shutil.which('kustomize') or (os.path.join(harness.ROOT, 'bin', 'kustomize') if os.path.exists(os.path.join(harness.ROOT, 'bin', 'kustomize')) else None)
        if not kustomize:
            self.skipTest('kustomize is not installed')
        out = subprocess.run([kustomize, 'build', os.path.join(CONFIG, 'default')], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        docs = [d for d in yaml.safe_load_all(out.stdout) if d]
        check(self, docs + load('prometheus/monitor.yaml'))


if __name__ == '__main__':
    unittest.main()
