# Upgrading

To upgrade Belfry, upgrade belfry-operator. Each operator release deploys the Belfry version of the same release (the same tag, for example operator `1.3.1` deploys `ghcr.io/belfry-project/belfry:1.3.1`). To see the Belfry version that an operator release deploys by default, read `DEFAULT_AWX_VERSION` from the operator image:

```shell
BELFRY_VERSION=<tag>
docker run --rm --entrypoint="" ghcr.io/belfry-project/belfry-operator:$BELFRY_VERSION bash -c "env | grep DEFAULT_AWX_VERSION"
```

Make sure you have a backup before upgrading. Then upgrade the operator: change the `ref` and `newTag` in your `kustomization.yaml` to the new tag and run `kubectl apply -k .`, or run `make deploy` on the new tag, or apply the `belfry-operator.yaml` of the new release. By default the operator then upgrades your Belfry instances too (see [Auto upgrade](../user-guide/advanced-configuration/auto-upgrade.md)).

Kubernetes does not update CRDs when you upgrade a Helm release. If you installed the operator with the Helm chart, apply the CRDs of the new release first, as described in the [chart README](https://github.com/belfry-project/helm-charts#readme).

If you come from awx-operator, see [Migrating from AWX](https://belfry-project.github.io/docs/migrate/).

## Backup

The first part of any upgrade should be a backup. Note, there are secrets in the pod which work in conjunction with the database. Having just a database backup without the required secrets will not be sufficient for recovering from an issue when upgrading to a new version. See the [backup role documentation](https://github.com/belfry-project/belfry-operator/tree/main/roles/backup) for information on how to backup your database and secrets.

In the event you need to recover the backup see the [restore role documentation](https://github.com/belfry-project/belfry-operator/tree/main/roles/restore). _Before Restoring from a backup_, be sure to:

- delete the old existing AWX resource
- delete the persistent volume claim (PVC) for the database from the old deployment, which has a name like `postgres-18-<deployment-name>-postgres-18-0` (`postgres-15-<deployment-name>-postgres-15-0` before the move to PostgreSQL 18)

**Note**: Do not delete the namespace/project, as that will delete the backup and the backup's PVC as well.

## Upgrading the managed PostgreSQL database

belfry-operator 1.0.0, like awx-operator 2.15.0 to 2.19.1, runs the managed database on PostgreSQL 15 (`quay.io/sclorg/postgresql-15-c9s`). belfry-operator 1.1.0 and later run it on PostgreSQL 18 (`quay.io/sclorg/postgresql-18-c10s`): PostgreSQL 15 is supported until November 2027, PostgreSQL 18 until November 2030.

When you upgrade the operator, it migrates a managed PostgreSQL 15 (or older) database once, during the first reconciliation of each AWX instance:

1. It scales down the web and task deployments, so AWX is unavailable during the migration.
2. It creates the StatefulSet `<deployment-name>-postgres-18`, with a new PVC `postgres-18-<deployment-name>-postgres-18-0` of the same size (`postgres_storage_requirements`) and storage class as configured in the AWX spec.
3. It streams the data from the old database into the new one with `pg_dump` and `pg_restore`, and points the `<deployment-name>-postgres-configuration` secret to the new database.
4. It removes the old StatefulSet, Service and NetworkPolicy (`<deployment-name>-postgres-15`), sets `status.upgradedPostgresVersion` to `18` and starts AWX again.

What you need to do:

- Make a backup (see above) before upgrading the operator.
- Make sure the cluster can provision a second database volume: the old PVC stays until you delete it, so both need room during and after the migration.
- If your AWX spec sets `postgres_image` or `postgres_image_version`, remove them (or point them to a PostgreSQL 18 image) before the upgrade.
- Plan for downtime: the migration takes about as long as a `pg_dump` and restore of your database.
- After checking that AWX works, delete the old PVC: `kubectl -n <namespace> delete pvc postgres-15-<deployment-name>-postgres-15-0`. Until then you can still go back to the old database.

External databases (a `postgres_configuration_secret` that is not of type `managed`) are not touched; you upgrade them yourself when you want to. The tests run on the version the operator deploys (18). See [Database configuration](../user-guide/database-configuration.md#postgresql-version).

### Upgrading AWX with an external database

When the image of an instance with an external database changes, the operator runs a Job with the new image that applies the database migrations. Before that, it runs the same Job with `awx-manage migrate --check` to see whether migrations are pending. If there are (or if that cannot be determined), it scales the web and task Deployments that still run the old image down to 0 replicas before the migration Job starts, so old pods do not read or write the schema while it changes. It remembers their replicas in the annotation `awx.ansible.com/replicas-before-migration`, applies the new Deployments after the migration succeeded, and sets the replicas again where the operator does not manage them (`web_manage_replicas` or `task_manage_replicas` false). AWX is unavailable from the moment the old pods are stopped until the new pods are ready.

If the migration fails, the Deployments stay at 0 replicas (old image) and the operator retries; nothing starts on the half-migrated schema by itself. Look at the migration Job (`<name>-migration-<hash>`) and its logs, fix the cause (or restore the database snapshot you took before upgrading), and the next reconcile continues. When no migrations are pending, nothing is stopped and the pods are replaced as usual. With `auto_upgrade: false` an instance that exists is not changed at all. This applies to external databases only: with a managed database the pods are only stopped for its PostgreSQL upgrade.

Backups made from a PostgreSQL 15 database, including backups made with awx-operator, can be restored with an AWXRestore: the operator restores them into a new PostgreSQL 18 database.
