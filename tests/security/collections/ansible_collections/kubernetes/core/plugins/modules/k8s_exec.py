#!/usr/bin/python
# Test stand-in for kubernetes.core.k8s_exec: runs the command on this machine
# the way the real module does (shlex.split, no shell), with fake pg_* tools on
# the PATH. /backups and /tmp/.pgpass* are moved into the sandbox.
import os
import shlex
import subprocess

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec=dict(
        namespace=dict(), pod=dict(), container=dict(), command=dict(required=True)))
    if not module.params['pod']:
        module.fail_json(msg='the name of the pod is empty')  # the real module fails on it too
    sandbox = os.environ['SECTEST_SANDBOX']
    argv = shlex.split(module.params['command'])
    argv = [a.replace('/backups', sandbox + '/backups').replace('/tmp/.pgpass', sandbox + '/tmp/.pgpass') for a in argv]
    env = dict(os.environ)
    env['PATH'] = os.environ['SECTEST_FAKEBIN'] + ':' + env['PATH']
    env['SECTEST_PODROOT'] = sandbox
    with open(os.path.join(sandbox, 'execs.log'), 'a') as log:
        log.write(repr(argv) + '\n')
    p = subprocess.run(argv, capture_output=True, text=True, cwd=sandbox, env=env)
    result = dict(changed=True, rc=p.returncode, return_code=p.returncode, stdout=p.stdout, stderr=p.stderr,
                  stdout_lines=p.stdout.splitlines(), stderr_lines=p.stderr.splitlines())
    # a failed command: the real module gives only rc and the output, no msg (Ansible sees the rc and fails the task)
    module.exit_json(**result)


if __name__ == '__main__':
    main()
