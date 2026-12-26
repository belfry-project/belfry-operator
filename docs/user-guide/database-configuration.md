# Database Configuration

## PostgreSQL Version

The default PostgreSQL version of belfry-operator is PostgreSQL 18 (the `quay.io/sclorg/postgresql-18-c10s` image). belfry-operator 1.0.0 and awx-operator 2.15.0 to 2.19.1 used PostgreSQL 15; belfry-operator 1.1.0 and later use PostgreSQL 18. You can find the default of a given version in the value of [supported_pg_version](https://github.com/belfry-project/belfry-operator/blob/main/roles/installer/vars/main.yml).

When the operator finds a managed database of an older PostgreSQL version (12, 13 or 15), it migrates the data: it scales down AWX, creates a new `<deployment-name>-postgres-18` StatefulSet with a new PVC, streams the data with `pg_dump` and `pg_restore`, and then removes the old StatefulSet, Service and NetworkPolicy. See [Upgrading the managed PostgreSQL database](../upgrade/upgrading.md#upgrading-the-managed-postgresql-database). External databases (a `postgres_configuration_secret` that is not of type `managed`) are never touched.

We only test with the default version of PostgreSQL (18). Belfry runs on Django 5.2, which supports PostgreSQL 14 and newer, but the operator does not check the version of an external database. If your database is managed by the operator (the default when you don't specify a `postgres_configuration_secret`), do not override the default version, as this may cause issues when the operator upgrades your PostgreSQL pod.

## External PostgreSQL Service

To use an external database, create a Kubernetes secret with the connection details, and set the name of the secret as `postgres_configuration_secret` in the spec of the AWX resource. The secret must exist before you create the AWX resource, otherwise the operator stops with the error "PostgreSQL configuration ... not found".

The operator does not create the database or the user on an external server. Create them first. The user needs to be able to create and change tables in the database, because Belfry creates its schema with its database migrations.

The secret is formatted as follows:

```yaml
---
apiVersion: v1
kind: Secret
metadata:
  name: <resourcename>-postgres-configuration
  namespace: <target namespace>
stringData:
  host: <external ip or url resolvable by the cluster>
  port: "<external port, this usually defaults to 5432>"
  database: <desired database name>
  username: <username to connect as>
  password: <password to connect with>
  sslmode: prefer
  type: unmanaged
type: Opaque
```

| Key                    | Required | Description |
| ---------------------- | -------- | ----------- |
| `host`                 | yes      | Host name or IP address of the server, resolvable from the cluster. |
| `port`                 | yes      | Port of the server. Usually `5432`. Put it in quotes. |
| `database`             | yes      | Name of the database. |
| `username`             | yes      | User to connect as. |
| `password`             | yes      | Password of the user. |
| `sslmode`              | no       | One of `disable`, `allow`, `prefer`, `require`, `verify-ca`, `verify-full`. Default: `prefer`. |
| `target_session_attrs` | no       | One of `any`, `read-write`, `read-only`, `primary`, `standby`, `prefer-standby`. Default: not set, which means `any`. |
| `type`                 | no       | `managed` for a database that the operator manages. Any other value, or no value, means an external database: the operator creates no PostgreSQL pod. |

!!! warning
    Please ensure that the value for the variable `password` should _not_ contain single or double quotes (`'`, `"`) or backslashes (`\`) to avoid any issues during deployment, [backup](https://github.com/belfry-project/belfry-operator/tree/main/roles/backup) or [restoration](https://github.com/belfry-project/belfry-operator/tree/main/roles/restore).

!!! tip
    It is possible to set a specific username, password, port, or database, but still have the database managed by the operator. In this case, when creating the postgres-configuration secret, the `type: managed` field should be added.

!!! note
    `target_session_attrs` is only useful for clustered external databases. Of the allowed values, only `read-write` and `primary` make sense for Belfry, as you want to connect to a database node that offers write support.

    Backup and restore connect with `pg_dump` and `pg_restore` using the host, port, database, username and password from the secret. They use the `sslmode` of the secret too; for `verify-ca` and `verify-full` they trust the certificate authorities of the management pod image and of `bundle_cacert_secret`, as the application does. They do not use `target_session_attrs`.

Once the secret is created, you can specify it on your spec:

```yaml
---
spec:
  ...
  postgres_configuration_secret: <name-of-your-secret>
```

### Connection timeouts

All AWX database connections (web, task, callback receiver, heartbeat and the listener) use these client-side options, so that a silently dropped network path, for example during a cloud database failover, is noticed in about 30 seconds instead of after roughly 15 minutes:

| Name                      | Description                                                                                                         | Default |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------- | ------- |
| postgres_keepalives       | Use TCP keepalives                                                                                                  | `true`  |
| postgres_keepalives_idle  | Seconds of inactivity before a keepalive is sent                                                                    | `5`     |
| postgres_keepalives_interval | Seconds before an unanswered keepalive is retransmitted | `5`     |
| postgres_keepalives_count | Lost keepalives before the connection is considered dead                                                            | `5`     |
| postgres_tcp_user_timeout | Milliseconds that sent data may stay unacknowledged before the connection is closed (`0` is the operating system default) | `30000` |

The connection attempt itself times out after 10 seconds (`connect_timeout`). `tcp_user_timeout` only concerns data the database has not acknowledged, so a long-running query is not interrupted. The options apply to TCP connections only and do not affect `sslmode` or `target_session_attrs`. To change anything else, set `DATABASES` in `extra_settings`, which is applied after these settings.

The operator creates a NetworkPolicy for the pods of the instance. It allows all egress from the web and task pods, and egress on the database port (and DNS) for the backup, restore and migration pods, so an external database needs no extra policy in the namespace of the instance. The management pod of an AWXBackup or AWXRestore also gets a NetworkPolicy of its own (`<name>-backup-db-access` or `<name>-restore-db-access`) while it works: it selects only that pod and allows DNS and the port of the database in the database Secret (a restore into an external database needs it when the namespace has no instance with an external database). The operator removes it when the run ends, also when it fails. If your cluster has other policies, make sure the pods can reach the database host and port.

See [Planning a production install](../installation/production-planning.md) for what else to plan for the database.

## Migrating data from an old AWX instance

For instructions on how to migrate from an older version of AWX, see [migration.md](../migration/migration.md).

## Managed PostgreSQL Service

If you don't have access to an external PostgreSQL service, the operator can deploy one for you alongside the Belfry instance itself. It runs as one pod of the StatefulSet `<name>-postgres-18`, with one volume. There is no replication or failover.

The following variables are customizable for the managed PostgreSQL service

| Name                                          | Description                                                     | Default                                 |
| --------------------------------------------- | --------------------------------------------------------------- | --------------------------------------- |
| postgres_image                                | Path of the image to pull                                       | quay.io/sclorg/postgresql-18-c10s       |
| postgres_image_version                        | Image version to pull                                           | latest                                  |
| postgres_resource_requirements                | PostgreSQL container (and initContainer) resource requirements  | requests: {cpu: 10m, memory: 64Mi}      |
| postgres_storage_requirements                 | PostgreSQL container storage requirements                       | requests: {storage: 8Gi}                |
| postgres_storage_class                        | PostgreSQL PV storage class                                     | Not set (the cluster default storage class) |
| postgres_priority_class                       | Priority class used for PostgreSQL pod                          | Not set                                 |
| postgres_extra_settings                       | PostgreSQL configuration settings to be added to postgresql.conf | `[]`                                    |

Example of customization could be:

```yaml
---
spec:
  ...
  postgres_resource_requirements:
    requests:
      cpu: 500m
      memory: 2Gi
    limits:
      cpu: '1'
      memory: 4Gi
  postgres_storage_requirements:
    requests:
      storage: 8Gi
    limits:
      storage: 50Gi
  postgres_storage_class: fast-ssd
  postgres_extra_settings:
    - setting: max_connections
      value: "1000"
```

!!! note
    If `postgres_storage_class` is not defined, PostgreSQL will store it's data on a volume using the default storage class for your cluster.

## PostgreSQL Extra Settings

!!! warning "Deprecation Notice"
    The `postgres_extra_args` parameter is **deprecated** and should no longer be used. Use `postgres_extra_settings` instead for configuring PostgreSQL parameters. The `postgres_extra_args` parameter will be removed in a future version of the operator.

You can customize PostgreSQL configuration by adding settings to the `postgresql.conf` file using the `postgres_extra_settings` parameter. This allows you to tune PostgreSQL performance, security, and behavior according to your specific requirements.

The `postgres_extra_settings` parameter accepts an array of setting objects, where each object contains a `setting` name and its corresponding `value`.

!!! note
    The `postgres_extra_settings` parameter replaces the deprecated `postgres_extra_args` parameter and provides a more structured way to configure PostgreSQL settings.

### Configuration Format

```yaml
spec:
  postgres_extra_settings:
    - setting: max_connections
      value: "499"
    - setting: ssl_ciphers
      value: "HIGH:!aNULL:!MD5"
```

**Common PostgreSQL settings you might want to configure:**

| Setting | Description | Example Value |
|---------|-------------|---------------|
| `max_connections` | Maximum number of concurrent connections | `"200"` |
| `ssl_ciphers` | SSL cipher suites to use | `"HIGH:!aNULL:!MD5"` |
| `shared_buffers` | Amount of memory for shared memory buffers | `"256MB"` |
| `effective_cache_size` | Planner's assumption about effective cache size | `"1GB"` |
| `work_mem` | Amount of memory for internal sort operations | `"4MB"` |
| `maintenance_work_mem` | Memory for maintenance operations | `"64MB"` |
| `checkpoint_completion_target` | Target for checkpoint completion | `"0.9"` |
| `wal_buffers` | Amount of memory for WAL buffers | `"16MB"` |

### Important Notes

!!! warning
    - Changes to `postgres_extra_settings` require a PostgreSQL pod restart to take effect.
    - Some settings may require specific PostgreSQL versions or additional configuration.
    - Always test configuration changes in a non-production environment first.

!!! tip
    - String values should be quoted in the YAML configuration.
    - Numeric values can be provided as strings or numbers.
    - Boolean values should be provided as strings ("on"/"off" or "true"/"false").

For a complete list of available PostgreSQL configuration parameters, refer to the [PostgreSQL documentation](https://www.postgresql.org/docs/current/runtime-config.html).

**Verification:**

You can verify that your settings have been applied by connecting to the PostgreSQL database and running:

```bash
kubectl exec -it <postgres-pod-name> -n <namespace> -- psql
```

Then run the following query:

```sql
SELECT name, setting FROM pg_settings;
```

## Note about overriding the postgres image

We recommend you use the default sclorg image. If you are coming from a deployment using the old postgres image from dockerhub (postgres:13) or the PostgreSQL 15 sclorg image (postgresql-15-c9s), the operator migrates your data to the new PostgreSQL image (postgresql-18-c10s).

If you set `postgres_image` or `postgres_image_version` in your AWX spec, the operator uses that image for the new `-postgres-18` StatefulSet. Remove these fields (or point them to a PostgreSQL 18 image with the same conventions) before you upgrade the operator; a PostgreSQL 15 image there would be migrated into a PostgreSQL 15 database that the operator treats as 18.

You cannot configure a custom `postgres_data_path`, because the path is fixed in the quay.io/sclorg/postgresql-18-c10s image.

If you override the postgres image to use a custom postgres image like postgres:18 for example, the default data directory path may be different. These images cannot be used interchangeably.

## Initialize Postgres data volume

When using a hostPath backed PVC and some other storage classes like longhorn storagfe, the postgres data directory needs to be accessible by the user in the postgres pod (UID 26).

To initialize this directory with the correct permissions, configure the following setting, which will use an init container to set the permissions in the postgres volume.

```yaml
spec:
  postgres_data_volume_init: true
```

Should you need to modify the init container commands, there is an example below.

```yaml
postgres_init_container_commands: |
  chown 26:0 /var/lib/pgsql/data
  chmod 700 /var/lib/pgsql/data
```

## Restoring a backup of an instance with an external database

A backup of an instance with an external database holds the connection to that database, so an AWXRestore writes to the original database by default. The restore refuses to do that when the database already has AWX tables, and says so in the `Failure` condition of the AWXRestore. Restore into another, empty database with `spec_overrides.postgres_configuration_secret`, or replace the data on purpose with `confirm_overwrite_external_database: true` (destructive). See the [restore role documentation](https://github.com/belfry-project/belfry-operator/tree/main/roles/restore#restoring-into-an-external-database).
