#!/usr/bin/python
# Test stand-in for kubernetes.core.k8s_json_patch: applies "test" and "remove" operations to the
# resource in the JSON file ({"Kind/name": {...}}) and writes it back, so a test sees the result.
import json
import os

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        api_version=dict(), kind=dict(), name=dict(), namespace=dict(), patch=dict(type='list', elements='dict')))
    path = os.environ['SECTEST_K8S']
    with open(path) as f:
        db = json.load(f)
    key = '%s/%s' % (module.params['kind'], module.params['name'])
    if key not in db:
        module.fail_json(msg='not found: ' + key)
    for op in module.params['patch']:
        parts = op['path'].strip('/').split('/')
        parent = db[key]
        for part in parts[:-1]:
            parent = parent[int(part)] if isinstance(parent, list) else parent[part]
        last = int(parts[-1]) if isinstance(parent, list) else parts[-1]
        if op['op'] == 'test':
            if parent[last] != op['value']:
                module.fail_json(msg='test failed at ' + op['path'])
        elif op['op'] == 'remove':
            del parent[last]
        else:
            module.fail_json(msg='operation not supported by the stand-in: ' + op['op'])
    with open(path, 'w') as f:
        json.dump(db, f)
    with open(os.path.join(os.environ['SECTEST_SANDBOX'], 'patches.log'), 'a') as log:
        log.write(json.dumps(module.params['patch']) + '\n')
    module.exit_json(changed=True)


if __name__ == '__main__':
    main()
