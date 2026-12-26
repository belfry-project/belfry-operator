#!/usr/bin/python
# Test stand-in: accepts anything and changes nothing.
import json
import os

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        name=dict(), kind=dict(), api_version=dict(), namespace=dict(), state=dict(), definition=dict(type='raw'),
        wait=dict(type='bool'), force=dict(type='bool'), apply=dict(type='bool'), replicas=dict(type='int'),
        server_side_apply=dict(type='dict'), wait_timeout=dict(type='int'), wait_condition=dict(type='dict'),
        delete_options=dict(type='dict')))
    if os.environ.get('SECTEST_SANDBOX'):
        with open(os.path.join(os.environ['SECTEST_SANDBOX'], 'k8s_calls.log'), 'a') as log:
            definition = module.params['definition'] if isinstance(module.params['definition'], dict) else {}
            log.write(json.dumps({'kind': module.params['kind'] or definition.get('kind'),
                                  'name': module.params['name'] or definition.get('metadata', {}).get('name'), 'state': module.params['state'],
                                  'delete_options': module.params['delete_options']}) + '\n')
    module.exit_json(changed=False, result={})


if __name__ == '__main__':
    main()
