# Uninstall

To uninstall a Belfry instance, remove the AWX resource of that instance. For example, to delete the instance named awx-demo, run:

```sh
$ kubectl delete awx awx-demo
awx.awx.ansible.com "awx-demo" deleted
```

Deleting the resource removes all related deployments and statefulsets. Persistent volumes (including the database volume) and secrets remain. To enforce secrets also getting removed, you can use `garbage_collect_secrets: true`.

!!! note
    If you ever intend to recover an instance from an existing database you will need a copy of the secrets in order to perform a successful recovery.
