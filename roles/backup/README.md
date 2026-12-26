Backup Role
=========

The purpose of this role is to create a backup of your AWX deployment which includes:
  - custom deployment specific values in the spec section of the AWX custom resource object
  - backup of the postgresql database
  - secret_key, admin_password, and broadcast_websocket secrets
  - database configuration

Requirements
------------

This role assumes you are authenticated with an Openshift or Kubernetes cluster:
  - The awx-operator has been deployed to the cluster
  - AWX is deployed to via the operator


Usage
----------------

Then create a file named `backup-awx.yml` with the following contents:

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWXBackup
metadata:
  name: awxbackup-2021-04-22
  namespace: my-namespace
spec:
  deployment_name: mytower
```

Note that the `deployment_name` above is the name of the AWX deployment you intend to backup from.  The namespace above is the one containing the AWX deployment that will be backed up.

Finally, use `kubectl` to create the backup object in your cluster:

```bash
$ kubectl apply -f backup-awx.yml
```

The resulting pvc will contain a backup tar that can be used to restore to a new deployment. Future backups will also be stored in separate tars on the same pvc.


Role Variables
--------------

A custom, pre-created pvc can be used by setting the following variables.

```
backup_pvc: 'awx-backup-volume-claim'
```

> If no pvc or storage class is provided, the cluster's default storage class will be used to create the pvc.

This role will automatically create a pvc using a Storage Class if provided:

```
backup_storage_class: 'standard'
backup_storage_requirements: '20Gi'
```

By default, the backup pvc will be created in the same namespace the awxbackup object is created in.  If you want your backup to be stored
in a specific namespace, you can do so by specifying `backup_pvc_namespace`.  Keep in mind that you will
need to provide the same namespace when restoring.

```
backup_pvc_namespace: 'custom-namespace'
```
The backup pvc will be created in the same namespace the awxbackup object is created in.

If a custom postgres configuration secret was used when deploying AWX, it will automatically be used by the backup role.
To check the name of this secret, look at the postgresConfigurationSecret status on your AWX object.

The postgresql pod for the old deployment is used when backing up data to the new postgresql pod.  If your postgresql pod has a custom label,
you can pass that via the `postgres_label_selector` variable to make sure the postgresql pod can be found.

Every backup is written to its own directory on the volume, `/backups/tower-openshift-backup-<date and time>-<uid of the AWXBackup>`, so
backups that start in the same second never share a directory. The name is in the `backupDirectory` status; a restore reads it from there,
and restores of backups with the older name (without the uid) work as before.

It is also possible to tie the lifetime of the backup files to that of the AWXBackup resource object. To do that you can set the
`clean_backup_on_delete` value to true. This will delete the `backupDirectory` on the pvc associated with the AWXBackup object deleted.

```
clean_backup_on_delete: true
```

The AWXBackup then has a finalizer (`awx.ansible.com/finalizer`) that holds the deletion until the operator has removed the
directory. If the operator is not running when the AWXBackup is deleted (for example when the whole namespace is deleted at
once), the AWXBackup and the namespace stay in `Terminating` until the operator runs again. To get out without the operator,
remove the finalizer; the backup directory then stays on the volume:

```
kubectl -n <namespace> patch awxbackup <name> --type=merge -p '{"metadata":{"finalizers":null}}'
```

Without `clean_backup_on_delete` the AWXBackup has no finalizer, so deleting it (or its namespace) never waits for the operator.
The operator takes the finalizer off AWXBackups that already had one (made before this behaviour) the next time it runs for them.

Variable to define Pull policy.You can pass other options like `Always`, `always`, `Never`, `never`, `IfNotPresent`, `ifnotpresent`.

```
image_pull_policy: 'IfNotPresent'
```

Variable to define resources limits and request for backup CR.
```
backup_resource_requirements:
  limits:
    cpu: "1000m"
    memory: "4096Mi"
  requests:
    cpu: "25m"
    memory: "32Mi"
```

To customize the pg_dump command that will be executed on a backup use the `pg_dump_suffix` variable. This variable will append your provided pg_dump parameters to the end of the 'standard' command. For example to exclude the data from 'main_jobevent' and 'main_job' to decrease the size of the backup use:

```
pg_dump_suffix: "--exclude-table-data 'main_jobevent*' --exclude-table-data 'main_job'"
```

Testing
----------------

You can test this role directly by creating and running the following playbook with the appropriate variables:

```
---
- name: Backup AWX
  hosts: localhost
  gather_facts: false
  roles:
    - backup
```

License
-------

MIT

When the backup fails
---------------------

A backup that fails removes the directory it made on the backup volume (only that one) and says so. The `Failure` condition of the AWXBackup holds the exit code and the last lines of the error output of `pg_dump`, with the password replaced. If the directory cannot be removed, the message says so; the error that stopped the backup is always the one shown.

Image pull secrets
------------------

The Secrets named in `image_pull_secrets` (and `image_pull_secret`) of the AWX resource are part of the backup. A Secret that does not exist is a warning in the operator log and in `status.backupWarnings`; the backup goes on without it.

No task pod
-----------

`precreate_partition_hours` needs a running task pod. When none runs (the instance is stopped, or crashes), the backup goes on without precreating the partitions.
