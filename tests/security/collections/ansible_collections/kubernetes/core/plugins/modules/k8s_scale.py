#!/usr/bin/python
# Test stand-in: accepts anything and changes nothing.
from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        name=dict(), kind=dict(), api_version=dict(), namespace=dict(), state=dict(), definition=dict(type='raw'),
        wait=dict(type='bool'), force=dict(type='bool'), apply=dict(type='bool'), replicas=dict(type='int'),
        server_side_apply=dict(type='dict'), wait_timeout=dict(type='int'), wait_condition=dict(type='dict')))
    module.exit_json(changed=False, result={})


if __name__ == '__main__':
    main()
