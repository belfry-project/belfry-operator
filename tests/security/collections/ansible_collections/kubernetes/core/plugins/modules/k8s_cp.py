#!/usr/bin/python
# Test stand-in for kubernetes.core.k8s_cp: the "pod" is a directory.
import os
import shutil

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        namespace=dict(), pod=dict(), container=dict(), remote_path=dict(required=True),
        local_path=dict(), content=dict(no_log=True), state=dict(default='to_pod')))
    sandbox = os.environ['SECTEST_SANDBOX']
    remote = sandbox + module.params['remote_path']
    if os.environ.get('SECTEST_CP_FAIL'):
        module.fail_json(msg='Failed to copy: ' + os.environ['SECTEST_CP_FAIL'])
    if module.params['state'] == 'from_pod':
        shutil.copyfile(remote, module.params['local_path'])
    else:
        os.makedirs(os.path.dirname(remote), exist_ok=True)
        fd = os.open(remote, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(module.params['content'] or '')
    module.exit_json(changed=True)


if __name__ == '__main__':
    main()
