#!/usr/bin/python
# Test stand-in for operator_sdk.util.k8s_status.
from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        api_version=dict(), kind=dict(), name=dict(), namespace=dict(), status=dict(type='raw'),
        conditions=dict(type='raw'), force=dict(type='bool')))
    module.exit_json(changed=False)


if __name__ == '__main__':
    main()
