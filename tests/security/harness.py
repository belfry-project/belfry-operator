"""Runs a task file of the operator with stand-in Kubernetes modules and fake pg_* tools.

The stand-in k8s_exec runs the command on this machine exactly as the real module
does (shlex.split, no shell), so a value that reaches a shell shows up as a file
or a process that the test can see.
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORK = os.environ.get('SECTEST_WORKDIR') or os.path.join(HERE, '.work')


# Extra variables, because the variables of a role beat the variables of a play
DEFAULTS = {
    'ansible_operator_meta': {'name': 'test', 'namespace': 'ns'},
    'deployment_name': 'awx',
    'deployment_type': 'awx',
    'api_version': 'awx.ansible.com/v1beta1',
    'backup_pvc_namespace': 'ns',
    'no_log': True,
    'use_db_compression': True,
    'precreate_partition_hours': 0,
    'postgres_skip_data': False,
    'force_drop_db': False,
    'supported_pg_version': 18,
    'pg_drop_create': '',
    'pg_reset': '',
    'restore_target_unmanaged': True,
    'restore_target_populated': False,
    'restore_target_own_retry': False,
    'restore_target_id': 'db.example:5432/awx',
    'awx_postgres_type': 'unmanaged',
    'awx_postgres_host': 'db.example',
    'awx_postgres_port': '5432',
    'awx_postgres_user': 'awx',
    'awx_postgres_database': 'awx',
    'awx_postgres_pass': 'dummy-password',
    'cluster_name': 'cluster.local',
    'backup_dir': '/backups/tower-openshift-backup-2024-01-01-000000',
    'spec': {},
    'this_restore': {'resources': [{'status': {}}]},
}


def b64(value):
    return base64.b64encode(value.encode()).decode()


TRICKY_PASSWORD = "p'a\"s$s;x`id`\\ y:z"


def secret_data(user='awx', password='dummy-password', database='awx', port='5432', host='db.example', kind='unmanaged'):
    return {'username': b64(user), 'password': b64(password), 'database': b64(database), 'port': b64(port),
            'host': b64(host), 'type': b64(kind)}


def seen_password(call):
    """The password a fake pg tool was given: through PGPASSWORD or through the file PGPASSFILE names."""
    if call['PGPASSWORD']:
        return call['PGPASSWORD']
    line = call['passfile_text'].rstrip('\n')
    return line.split(':', 4)[4].replace('\\:', ':').replace('\\\\', '\\') if line else None


class Result:
    def __init__(self, rc, out, sandbox):
        self.rc = rc
        self.out = out
        self.sandbox = sandbox

    def calls(self, tool=None):
        path = os.path.join(self.sandbox, 'calls.log')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            calls = [json.loads(line) for line in f if line.strip()]
        return [c for c in calls if tool is None or c['tool'] == tool]

    def facts(self):
        with open(os.path.join(self.sandbox, 'facts.json')) as f:
            return json.load(f)

    def db(self):
        """The stand-in cluster after the run (the k8s_db of the case, changed by the stand-in patch module)."""
        with open(os.path.join(self.sandbox, 'k8s.json')) as f:
            return json.load(f)

    def exists(self, relpath):
        return os.path.exists(os.path.join(self.sandbox, relpath))


def run(tasks_file, extra_vars=None, k8s_db=None, pg_version=None, files=None, drop=()):
    """tasks_file is 'roles/<role>/tasks/<file>.yml'. @SANDBOX@ in a value is replaced by the sandbox path."""
    _, role, _, tasks_from = tasks_file.split('/')
    os.makedirs(WORK, exist_ok=True)
    sandbox = tempfile.mkdtemp(dir=WORK)
    os.makedirs(os.path.join(sandbox, 'backups', 'tower-openshift-backup-2024-01-01-000000'))
    os.makedirs(os.path.join(sandbox, 'tmp'))
    os.makedirs(os.path.join(sandbox, 'roles'))
    for name in ('backup', 'restore', 'installer', 'mesh_ingress'):
        os.symlink(os.path.join(ROOT, 'roles', name), os.path.join(sandbox, 'roles', name))
    os.symlink(os.path.join(HERE, 'stubroles', 'common'), os.path.join(sandbox, 'roles', 'common'))
    for name, content in (files or {}).items():
        os.makedirs(os.path.dirname(os.path.join(sandbox, name)), exist_ok=True)
        with open(os.path.join(sandbox, name), 'w') as f:
            f.write(content.replace('@SANDBOX@', sandbox))
    variables = {k: v for k, v in DEFAULTS.items() if k not in drop}
    variables.update(extra_vars or {})
    variables['role_name'] = role
    variables['tasks_from'] = tasks_from
    text = json.dumps(variables).replace('@SANDBOX@', sandbox)
    varfile = os.path.join(sandbox, 'vars.json')
    with open(varfile, 'w') as f:
        f.write(text)
    env = dict(os.environ)
    env.update({
        'SECTEST_SANDBOX': sandbox,
        'SECTEST_FAKEBIN': os.path.join(HERE, 'fakebin'),
        'ANSIBLE_COLLECTIONS_PATH': os.path.join(HERE, 'collections'),
        'ANSIBLE_HOME': os.path.join(sandbox, 'ansible-home'),
        'ANSIBLE_LOCAL_TEMP': os.path.join(sandbox, 'ansible-tmp'),
        'ANSIBLE_REMOTE_TEMP': os.path.join(sandbox, 'ansible-tmp'),
        'ANSIBLE_ROLES_PATH': os.path.join(sandbox, 'roles'),
        # ansible-core 2.18 (the version of the operator image) does not find the filters of a role that is included in a task
        'ANSIBLE_FILTER_PLUGINS': os.path.join(sandbox, 'roles', 'installer', 'filter_plugins'),
        # the operator image runs the roles without the strict conditionals of ansible-core 2.19
        'ANSIBLE_ALLOW_BROKEN_CONDITIONALS': '1',
        'ANSIBLE_NOCOLOR': '1',
        'ANSIBLE_FORCE_COLOR': '0',
        'TMPDIR': sandbox,
    })
    if pg_version is not None:
        env['SECTEST_PGVERSION'] = str(pg_version)
    if k8s_db is not None:
        dbfile = os.path.join(sandbox, 'k8s.json')
        with open(dbfile, 'w') as f:
            json.dump(k8s_db, f)
        env['SECTEST_K8S'] = dbfile
    p = subprocess.run(['ansible-playbook', os.path.join(HERE, 'playbooks', 'run_tasks.yml'), '-e', '@' + varfile],
                       capture_output=True, text=True, env=env, cwd=sandbox)
    return Result(p.returncode, p.stdout + p.stderr, sandbox)


def render(template, extra_vars=None):
    """Renders roles/<role>/templates/<file> inside its role (defaults, vars and the common templates
    are available as in the operator) and returns (rc, output, parsed YAML documents, raw text)."""
    import yaml
    parts = template.split('/')
    role, src = parts[1], '/'.join(parts[3:])
    os.makedirs(WORK, exist_ok=True)
    sandbox = tempfile.mkdtemp(dir=WORK)
    out = os.path.join(sandbox, 'rendered.yml')
    roles = os.path.join(sandbox, 'roles')
    os.makedirs(os.path.join(roles, role, 'tasks'))
    os.makedirs(os.path.join(roles, 'common', 'tasks'))
    for sub in ('defaults', 'vars', 'templates', 'files'):
        if os.path.exists(os.path.join(ROOT, 'roles', role, sub)):
            os.symlink(os.path.join(ROOT, 'roles', role, sub), os.path.join(roles, role, sub))
    os.symlink(os.path.join(ROOT, 'roles', 'common', 'templates'), os.path.join(roles, 'common', 'templates'))
    with open(os.path.join(roles, role, 'tasks', 'render.yml'), 'w') as f:
        f.write('---\n- name: Render the template\n  template:\n    src: "%s"\n    dest: "{{ out }}"\n    mode: "0600"\n' % src)
    with open(os.path.join(roles, 'common', 'tasks', 'main.yml'), 'w') as f:
        f.write('---\n- name: Nothing to do\n  debug:\n    msg: stub\n    verbosity: 3\n')
    variables = dict(DEFAULTS)
    variables.update(extra_vars or {})
    variables.update({'role_name': role, 'tasks_from': 'render.yml', 'out': out})
    varfile = os.path.join(sandbox, 'vars.json')
    with open(varfile, 'w') as f:
        json.dump(variables, f)
    env = dict(os.environ)
    env.update({'ANSIBLE_HOME': os.path.join(sandbox, 'ansible-home'), 'ANSIBLE_LOCAL_TEMP': os.path.join(sandbox, 'ansible-tmp'),
                'ANSIBLE_REMOTE_TEMP': os.path.join(sandbox, 'ansible-tmp'), 'ANSIBLE_NOCOLOR': '1', 'TMPDIR': sandbox,
                'ANSIBLE_FILTER_PLUGINS': os.path.join(ROOT, 'roles', role, 'filter_plugins'),
                'ANSIBLE_ROLES_PATH': roles, 'ANSIBLE_ALLOW_BROKEN_CONDITIONALS': '1'})
    p = subprocess.run(['ansible-playbook', os.path.join(HERE, 'playbooks', 'run_tasks.yml'), '-e', '@' + varfile],
                       capture_output=True, text=True, env=env, cwd=sandbox)
    text = ''
    if os.path.exists(out):
        with open(out) as f:
            text = f.read()
    docs = []
    if text and not template.endswith('.sh.j2'):
        docs = list(yaml.safe_load_all(text))
    return p.returncode, p.stdout + p.stderr, docs, text


def cleanup():
    shutil.rmtree(WORK, ignore_errors=True)
