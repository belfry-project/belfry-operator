Restore Role
=========

The purpose of this role is to restore your AWX deployment from an existing PVC backup. The backup includes:
  - custom deployment specific values in the spec section of the AWX custom resource object
  - backup of the postgresql database
  - secret_key, admin_password, and broadcast_websocket secrets
  - database configuration



Requirements
------------

This role assumes you are authenticated with an Openshift or Kubernetes cluster:
  - The awx-operator has been deployed to the cluster
  - AWX is deployed to via the operator
  - An AWX backup is available on a PVC in your cluster (see the backup [README.md](../backup/README.md))

*Before Restoring from a backup*, be sure to:
  - delete the old existing AWX CR
  - delete the persistent volume claim (PVC) for the database from the old deployment, which has a name like `postgres-<postgres version>-<deployment-name>-postgres-<postgres version>-0`

**Note**: Do not delete the namespace/project, as that will delete the backup and the backup's PVC as well.


Usage
----------------

Then create a file named `restore-awx.yml` with the following contents:

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: restore1
  namespace: my-namespace
spec:
  deployment_name: mytower
  backup_name: awxbackup-2021-04-22
```

Note that the `deployment_name` above is the name of the AWX deployment you intend to create and restore to.

The namespace specified is the namespace the resulting AWX deployment will be in.  The namespace you specified must be pre-created.

```
kubectl create ns my-namespace
```

Finally, use `kubectl` to create the restore object in your cluster:

```bash
$ kubectl apply -f restore-awx.yml
```

This will create a new deployment and restore your backup to it.

> :warning: admin_password_secret value will replace the password for the `admin_user` user (by default, this is the `admin` user).


Role Variables
--------------

The name of the backup directory can be found as a status on your AWXBackup object.  This can be found in your cluster's console, or with the client as shown below.

```bash
$ kubectl get awxbackup awxbackup1 -o jsonpath="{.items[0].status.backupDirectory}"
/backups/tower-openshift-backup-2021-04-02-03:25:08
```

```
backup_dir: '/backups/tower-openshift-backup-2021-04-02-03:25:08'
```


The name of the PVC can also be found by looking at the backup object.

```bash
$ kubectl get awxbackup awxbackup1 -o jsonpath="{.items[0].status.backupClaim}"
awx-backup-volume-claim
```

```
backup_pvc: 'awx-backup-volume-claim'
```

The backup pvc will be created in the same namespace the awxbackup object is created in.

If a custom postgres configuration secret was used when deploying AWX, it must be set:

```
postgres_configuration_secret: 'awx-postgres-configuration'
```

If the awxbackup object no longer exists, it is still possible to restore from the backup it created by specifying the pvc name and the back directory.

```
backup_pvc: myoldtower-backup-claim
backup_dir: /backups/tower-openshift-backup-2021-04-02-03:25:08
```

### Restoring into an external database

When the backed up installation used an external database (a `postgres_configuration_secret` of type `unmanaged`), the backup holds the connection to that database. The restore reads it from the backup, so by default it writes to **the database of the installation that was backed up**, even when the restored installation has another name or runs in another namespace or cluster.

An external database is restored before the AWX resource of the restored instance is created, so that the operator does not start its Deployments or its migration Job against a database that is still being restored (the database it manages itself is restored after the AWX resource). The restore therefore looks at the database before it changes anything (and before it applies any secret). If the database already has AWX tables, the restore stops and says why in the `Failure` condition and an event of the AWXRestore, and nothing has been changed:

```bash
$ kubectl get awxrestore restore1 -o jsonpath='{.status.conditions[?(@.type=="Failure")].message}'
```

You then have two options.

1. Restore into another, empty database. Create the database (the user must be able to create objects in it, in PostgreSQL 15 or later that means owning it) and a Secret of type `unmanaged` for it, and point the restore at that Secret. The restored AWX uses it as its database too. The Secret in the backup is not applied, so it cannot replace yours, and the original database is not touched:

   ```yaml
   apiVersion: v1
   kind: Secret
   metadata:
     name: restored-postgres-configuration
     namespace: my-namespace
   stringData:
     host: other-db.example.com
     port: "5432"
     database: awx_restored
     username: awx
     password: <password>
     sslmode: prefer
     type: unmanaged
   ---
   apiVersion: awx.ansible.com/v1beta1
   kind: AWXRestore
   metadata:
     name: restore1
     namespace: my-namespace
   spec:
     deployment_name: mytower
     backup_name: awxbackup-2021-04-22
     spec_overrides:
       postgres_configuration_secret: restored-postgres-configuration
   ```

2. Replace the data in the database on purpose, for example to recover that installation. Stop everything that uses the database, make sure you have a copy of it, and set `confirm_overwrite_external_database: true`. **This is destructive: everything in the database is lost.** The restore ends the connections of the database user, removes the objects that the user owns and restores the backup. If an AWX resource with the name of `deployment_name` exists, the restore sets `idle_deployment: true` on it for the time of the restore, so that its operator neither scales its pods up nor runs a migration, and removes the flag afterwards. It cannot know about other AWX instances or tools that use the same database: stop those yourself (for example scale their web and task Deployments to 0, or set `idle_deployment: true`) before you confirm.

An empty database needs no confirmation. Neither does a retry of the restore itself: the restore records the database it started to write to in `status.restoreDatabase`, and when a restore fails halfway (the database then has AWX tables), the next try of the same AWXRestore for that database empties it again. Changing the AWXRestore to point at another database starts the check again.

`force_drop_db` is a separate setting: it chooses how an external database is emptied (`DROP DATABASE` and `CREATE DATABASE`, instead of removing the objects the database user owns). It does not confirm anything: a database with AWX tables still needs `confirm_overwrite_external_database: true`. It needs a database user that has the CREATEDB privilege (or is a superuser) and owns the database. The restore checks this before it writes anything: without the privilege it stops with a message that nothing was written, instead of dropping a database that it cannot create again. A retry after an interrupted drop (the database does not exist) only needs CREATEDB. Without `force_drop_db` the restore empties the database itself, as the owner, and needs neither privilege. The operator always recreates the database it manages itself, which has no data of its own at that point.

With `postgres_skip_data: true` the restore does not write to the database and does not check it.

### Servers older than PostgreSQL 17

The operator restores with `pg_restore` 18. That version sends `SET transaction_timeout`, which servers before PostgreSQL 17 refuse, and then exits with an error although the data is restored. For such a server (the restore asks it for `server_version_num`) the operator lets `pg_restore` write the restore as SQL, removes that one line from the header and runs the result with `psql -v ON_ERROR_STOP=1`, so the restore stops at the first error and its exit code is the first failing command's. From PostgreSQL 17 on, and for the database the operator manages, `pg_restore` restores directly. Backups made from older servers by `pg_dump` 18 need nothing special, and the migration of a managed database to a new PostgreSQL version restores into PostgreSQL 18.

### When the restore fails

The task that restores the database hides its output, because it holds the password (`no_log`). When it fails, the `Failure` condition of the AWXRestore holds the exit code and the last lines of the error output, cut to 300 characters each and with the password replaced. Set `no_log: false` on the AWXRestore for the complete output (it then also shows the password in the operator log).

### While an AWX resource waits for a restore

An AWX resource does not start (and does not change) while an AWXRestore for the same instance (`deployment_name`) is not complete, so it never starts on a half restored database. This holds for a restore that is still running and for one that has failed. The status of the AWX resource (`status.waitingForRestore`) and the operator log name the AWXRestore it waits for. To end the wait for a failed AWXRestore, fix the cause and let it run again, or delete the failed AWXRestore: the AWX resource then goes on.

### Restoring from a backup that is not complete

An AWXBackup that is still running or has failed has no `backupDirectory` and `backupClaim` in its status. A restore from it stops at once with a message that says so (or that the AWXBackup does not exist). Wait for the backup, or make a new one.

### Secrets and migrations

The Secrets of a backup are restored byte for byte, also a value with a line break at the end, leading spaces or a carriage return. After the database was restored, the finished migration Jobs of the instance (named `<name>-migration-<hash>`, labelled for that instance) are removed, so the operator runs the migration again on the restored database; a Job that still runs and the Jobs of other instances are left alone.

Variable to define Pull policy.You can pass other options like `Always`, `always`, `Never`, `never`, `IfNotPresent`, `ifnotpresent`.

```
image_pull_policy: 'IfNotPresent'
```

Variable to define resources limits and request for restore CR.

```
restore_resource_requirements:
  limits:
    cpu: "1000m"
    memory: "4096Mi"
  requests:
    cpu: "25m"
    memory: "32Mi"
```

Testing
----------------

You can test this role directly by creating and running the following playbook with the appropriate variables:

```
---
- name: Restore AWX
  hosts: localhost
  gather_facts: false
  roles:
    - restore
```

License
-------

MIT
