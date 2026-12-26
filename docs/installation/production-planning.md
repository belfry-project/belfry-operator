# Planning a production install

This page lists what to decide before you install Belfry for production. [Basic Install](basic-install.md) shows the commands. Every setting here is a field of the `AWX` resource, see the [custom resource reference](../user-guide/spec-reference.md) for all of them.

## What the operator creates

The operator watches the namespace it is installed in (`WATCH_NAMESPACE` is set to the namespace of its pod). Create each instance in the namespace of an operator.

For an instance named `<name>`, the operator creates:

| Object | Name | Notes |
| ------ | ---- | ----- |
| Deployment | `<name>-web` | Pods with the containers `redis`, `<name>-web` and `<name>-rsyslog` |
| Deployment | `<name>-task` | Pods with the containers `redis`, `<name>-task`, `<name>-ee` and `<name>-rsyslog` |
| StatefulSet | `<name>-postgres-18` | One pod. Only for a managed database |
| Service | `<name>-service` | Port 80, to port 8052 of the web pods |
| Job | `<name>-migration-<hash>` | Runs the database migration for the image |
| Secrets | `<name>-admin-password`, `<name>-secret-key`, `<name>-postgres-configuration`, `<name>-broadcast-websocket`, `<name>-receptor-ca`, `<name>-receptor-work-signing` | Kept when you delete the instance, unless `garbage_collect_secrets` is `true` |
| NetworkPolicies | `<name>-default-deny`, `<name>-web`, `<name>-task`, `<name>-postgres-18`, `<name>-db-management` | Applied to the pods of the instance only |

## Database

The managed database is one PostgreSQL pod with one volume. There is no replication and no failover. Use an external PostgreSQL service if you need a database with high availability or if you already have a service with backups, monitoring and upgrades.

To use an external database:

1. Create the database and a user that can create and change tables in it. The operator does not create them.
2. Create a secret with the connection details and set `postgres_configuration_secret` to its name. The secret must exist before you create the `AWX` resource. The format, with `sslmode`, is in [Database configuration](../user-guide/database-configuration.md#external-postgresql-service).
3. Make sure the web, task, migration, backup and restore pods can reach the host and port of the database. The NetworkPolicies of the operator allow all egress from the web and task pods, and egress to the database port (and DNS) from the migration, backup and restore pods. If other policies apply in the namespace, allow the same.

Notes:

- `sslmode` is `prefer` when the secret does not set it. For a database that is reached over an untrusted network, set a mode that requires TLS (`require`, `verify-ca` or `verify-full`).
- The operator deploys PostgreSQL 18 and the tests run on it. The operator does not check the version of an external database.
- Do not use quotes or backslashes in the password.
- Backup and restore use `pg_dump` and `pg_restore` with the values from the secret and the `sslmode` of the secret (with `verify-ca` or `verify-full`, the certificate of the database must be trusted through the image or `bundle_cacert_secret`).
- A managed database keeps its volume when you delete the instance.
- **Connections.** Every web and task pod keeps many connections open. In one measurement (2 web and 2 task pods, an external PostgreSQL 15 with `max_connections=100`) the instance held 26 idle connections, and 79 while three jobs ran with some API use. At that point the server refused connections (`remaining connection slots are reserved`) and one job stayed `running` after its pod had finished until the task pods were replaced. This was one measurement on one setup, not a formula; measure `pg_stat_activity` on your own instance. Set `max_connections` of the server well above what the pods use (with a connection pooler, only session pooling works), and add a margin for each pod you scale up.
- **Restore into an older server.** A restore into a PostgreSQL server older than 17 works: the operator writes the restore as SQL and runs it with `psql`, because `pg_restore` 18 sends a setting that older servers refuse. See [restoring a backup](../user-guide/database-configuration.md#restoring-a-backup-of-an-instance-with-an-external-database).

## Storage

| Volume | Setting | Default |
| ------ | ------- | ------- |
| Database (managed only) | `postgres_storage_class`, `postgres_storage_requirements` | Default storage class, `8Gi` |
| Projects directory | `projects_persistence`, `projects_storage_class`, `projects_storage_size`, `projects_storage_access_mode`, `projects_existing_claim` | No volume, `8Gi`, `ReadWriteMany` |
| Backups | `backup_pvc`, `backup_storage_class`, `backup_storage_requirements` in the `AWXBackup` resource | Default storage class |

The projects directory is `/var/lib/awx/projects`. With the default (`projects_persistence: false`), each web and task pod uses its own empty directory, which is lost when the pod is replaced. Set `projects_persistence: true` to use a volume. The volume is mounted by all web and task pods, so with more than one replica the storage class must support the access mode `ReadWriteMany` (the default of `projects_storage_access_mode`). Without `ReadWriteMany` support, bring an existing claim with `projects_existing_claim` that can be mounted by several pods. See [Persisting the projects directory](../user-guide/advanced-configuration/persisting-projects-directory.md).

## Replicas

`replicas` (default `1`) sets the number of replicas of both the web and the task deployment. Use `web_replicas` and `task_replicas` to set them separately. See [Scaling the web and task pods independently](../user-guide/advanced-configuration/scaling-the-web-and-task-pods-independently.md).

The operator does not create a PodDisruptionBudget and does not set anti-affinity. To spread the replicas over nodes or zones, set `topology_spread_constraints` or `affinity` (also available as `web_*` and `task_*`), see [Assigning pods to specific nodes](../user-guide/advanced-configuration/assigning-awx-pods-to-specific-nodes.md). If you use a HorizontalPodAutoscaler, set `web_manage_replicas` or `task_manage_replicas` to `false`, see [Horizontal Pod Autoscaler](../user-guide/advanced-configuration/horizontal-pod-autoscaler.md).

The operator runs as one pod (leader election is on).

## Resources

The defaults set requests only, no limits:

| Container | Requests |
| --------- | -------- |
| web, task | `cpu: 100m`, `memory: 128Mi` |
| ee (in the task pod) | `cpu: 100m`, `memory: 64Mi` |
| redis | `cpu: 50m`, `memory: 64Mi` |
| rsyslog, init containers | `cpu: 100m`, `memory: 128Mi` |
| postgres (managed) | `cpu: 10m`, `memory: 64Mi` |

These are starting values, not sizes for production. Set `web_resource_requirements`, `task_resource_requirements` and the other `*_resource_requirements` for your load, and limits if your namespace has a ResourceQuota. See [Containers resource requirements](../user-guide/advanced-configuration/containers-resource-requirements.md). The probes are off by default, see [Container probes](../user-guide/advanced-configuration/container-probes.md).

## Network access and TLS

Choose one way to reach the service `<name>-service`: `ingress_type: ingress` (an Ingress), `ingress_type: route` (OpenShift), or `service_type: LoadBalancer` or `NodePort`. All options are in [Network and TLS configuration](../user-guide/network-and-tls-configuration.md).

For an Ingress:

- Set `ingress_class_name` to the IngressClass of the controller that you run (`kubectl get ingressclass`). If you leave it out, the Ingress uses the default class of the cluster, if there is one.
- Set the host names and TLS secrets with `ingress_hosts`. A TLS secret is a `kubernetes.io/tls` secret in the namespace of the instance.
- The controller must pass WebSocket connections (`/websocket/` and `/api/websocket/`).
- Annotations that your controller needs go in `ingress_annotations`.

TLS ends at the Ingress, Route or load balancer. The web pods serve plain HTTP on port 8052. The NetworkPolicy of the web pods allows ingress to port 8052 from any source.

## Secrets

By default the operator generates the admin password and the secret key. The secret key encrypts the credentials in the database. If you lose it, you cannot decrypt them. For production, create these secrets yourself and name them in `admin_password_secret` and `secret_key_secret`, or keep a copy of the generated ones. See [Admin user account configuration](../user-guide/admin-user-account-configuration.md).

## Backups

Back up with an `AWXBackup` resource. A backup contains the database dump, the spec of the `AWX` resource and the secrets that belong to it (secret key, admin password, broadcast websocket secret, database configuration). Both the dump and the secret key are needed to restore. The backup is written to a PersistentVolumeClaim (`backup_pvc`, or a new one made from `backup_storage_class` and `backup_storage_requirements`). The operator does not copy backups off the cluster and does not schedule them: copy the volume to another place, and create `AWXBackup` resources on a schedule with a CronJob or your GitOps tool. See the [backup role](https://github.com/belfry-project/belfry-operator/tree/main/roles/backup) and the [restore role](https://github.com/belfry-project/belfry-operator/tree/main/roles/restore), and [Backup and restore](https://belfry-project.github.io/docs/backup-restore/).

Deleting the namespace deletes the backup volume. If you use an external database, back it up with the tools of your database service as well.

## Upgrades

Each operator release deploys the Belfry version of the same release, and by default upgrades all instances in its namespace (`auto_upgrade`). Pin the operator version in your `kustomization.yaml` or Helm values, and read [Upgrading](../upgrade/upgrading.md) first. Make a backup before an upgrade.
