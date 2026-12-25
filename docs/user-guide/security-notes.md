# Security notes

This page lists what to decide and what to set when you run the operator for more than one team. None of it is needed for a cluster where everyone who may change resources in the namespace is trusted.

## Who may change which resources

The operator works on its own namespace. Several resource kinds are more powerful than their names suggest:

- **AWX.** The `AWX` resource describes pods: it has fields for commands, volumes, environment variables, images, extra settings and privileged tasks. Whoever may edit an `AWX` resource can run code in the pods of that instance and use their service account. Treat the right to edit `AWX` as the right to administer the namespace, and do not give it to people you would not give that.
- **AWXBackup and AWXRestore.** They start a management pod that holds the database password and mounts the backup volume. Whoever may create them can read what a backup holds: the database dump and the Secrets of the instance. Give these rights only to people who may read those Secrets.
- **AWXMeshIngress.** It uses the certificate authority of the instance it names in `deployment_name`. Give this right only to people who may manage that instance.

The roles `awx-editor-role`, `awxbackup-editor-role`, `awxrestore-editor-role` and `awxmeshingress-editor-role` that come with the operator are not part of the Helm chart and are not added to the Kubernetes `edit` or `admin` roles. Bind them on purpose, and only to the people described above.

## One namespace for the operator

The operator can read and change Secrets, pods, roles, role bindings and network policies in its namespace, and it can run commands in the pods there. Run it in a namespace of its own, with the instances it manages, and without other applications. Everything else in that namespace is within its reach.

## Images for backup and restore

`postgres_image` and `postgres_image_version` on an AWXBackup or AWXRestore choose the image of the management pod. That pod receives the database password and mounts the backup volume. Allow these fields only for people who may choose such an image, and use an admission policy of your cluster to limit the registries if you need to. The network policy of the management pod lets it reach DNS and the database port only.

## Annotations on the Ingress

`ingress_annotations` and `route_annotations` are copied to the Ingress or Route as they are. If your ingress controller accepts annotations that hold configuration snippets, anyone who can edit the `AWX` resource can add configuration to the controller. Switch snippet annotations off in the controller, or limit them with a policy of the cluster.

## Database connection

The default `sslmode` for an external database is `prefer`. That means a connection without TLS is accepted when the server does not offer TLS, and the certificate of the server is not checked. For a database that is reached over a network you do not control, set `sslmode: verify-full` in the database configuration Secret and give the certificate authority of the database with `bundle_cacert_secret`. The database that the operator manages itself does not use TLS: keep it on a network that only the instance can reach.

## Backups

A backup holds everything needed to run the instance: the database dump and the Secrets with the secret key, the admin password, the database password and the keys of the mesh. It is not encrypted. Treat the backup volume as being as sensitive as the instance itself:

- use a volume that only the operator and the people who manage backups can mount;
- do not keep the backup in a namespace or on a storage class that others can read;
- remove backups that are no longer needed (`clean_backup_on_delete: true` removes the directory of a backup when its AWXBackup is deleted; the AWXBackup then waits for the operator when it is deleted, see the [backup role](https://github.com/belfry-project/belfry-operator/blob/main/roles/backup/README.md) for the way out when the operator is gone).

## Values that are checked

Some values from the resources are used in commands, file names and paths. The operator checks them and refuses a restore, a backup or a migration with a message when they are not valid:

| Field | What is accepted |
|---|---|
| `pg_dump_suffix` | pg_dump options of letters, digits and `= . _ : / , * + @ % -`, where parts of a word may be in single or double quotes |
| `backup_dir` | a directory below `/backups` (the `backupDirectory` status of an AWXBackup) |
| `cluster_name` | a DNS name such as `cluster.local` |
| `external_hostname`, `external_ipaddress` | a host name and an IP address |

A restore also checks the secrets file of the backup before it applies anything. If the file does not look like the file a backup writes, for example because it was changed by hand, the restore stops with a message. Make a new backup and restore that one.
