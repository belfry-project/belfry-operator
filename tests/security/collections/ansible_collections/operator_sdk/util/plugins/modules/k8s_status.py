#!/usr/bin/python
# Test stand-in for operator_sdk.util.k8s_status.
import json
import os

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        api_version=dict(), kind=dict(), name=dict(), namespace=dict(), status=dict(type='raw'),
        conditions=dict(type='raw'), force=dict(type='bool')))
    if os.environ.get('SECTEST_SANDBOX'):
        with open(os.path.join(os.environ['SECTEST_SANDBOX'], 'status.log'), 'a') as log:
            log.write(json.dumps(module.params['status']) + '\n')
    module.exit_json(changed=False)


if __name__ == '__main__':
    main()
