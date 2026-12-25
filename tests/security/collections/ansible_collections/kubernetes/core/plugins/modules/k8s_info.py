#!/usr/bin/python
# Test stand-in for kubernetes.core.k8s_info: answers from a JSON file
# ({"Kind/name": {...resource...}}); a database pod when the selector asks for one.
import json
import os

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        api_version=dict(), kind=dict(), name=dict(), namespace=dict(),
        label_selectors=dict(type='list', elements='str'), field_selectors=dict(type='list', elements='str'),
        wait=dict(type='bool'), wait_timeout=dict(type='int')))
    db = {}
    if os.environ.get('SECTEST_K8S'):
        with open(os.environ['SECTEST_K8S']) as f:
            db = json.load(f)
    kind, name = module.params['kind'], module.params['name']
    resources = []
    if name and '%s/%s' % (kind, name) in db:
        resources = [db['%s/%s' % (kind, name)]]
    elif kind == 'Pod' and any('postgres-' in s for s in module.params['label_selectors'] or []):
        resources = [{'metadata': {'name': 'stub-postgres-0'}, 'status': {'phase': 'Running', 'containerStatuses': [{'ready': True}]}}]
    module.exit_json(changed=False, resources=resources)


if __name__ == '__main__':
    main()
