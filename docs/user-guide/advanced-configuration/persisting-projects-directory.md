# Persisting Projects Directory

In cases which you want to persist the `/var/lib/projects` directory, there are a few variables that are customizable.

| Name                         | Description                                                                                    | Default       |
| ---------------------------- | ---------------------------------------------------------------------------------------------- | ------------- |
| projects_persistence         | Whether or not the /var/lib/projects directory will be persistent                              | false         |
| projects_storage_class       | Define the PersistentVolume storage class                                                      | Not set (the cluster's default storage class) |
| projects_storage_size        | Define the PersistentVolume size                                                               | 8Gi           |
| projects_storage_access_mode | Define the PersistentVolume access mode                                                        | ReadWriteMany |
| projects_existing_claim      | Define an existing PersistentVolumeClaim to use. The operator then does not create a claim, and `projects_storage_*` are ignored | Not set       |

Example of customization when the operator automatically handles the persistent volume could be:

```yaml
---
spec:
  ...
  projects_persistence: true
  projects_storage_class: rook-ceph
  projects_storage_size: 20Gi
```

When `projects_persistence` is `true` and the operator creates the claim, the claim is named `<name>-projects-claim`. The web and task pods all mount it at `/var/lib/awx/projects`.

When `projects_persistence` is `false` (the default), each web and task pod gets its own empty directory (`emptyDir`) for `/var/lib/awx/projects`. The content is lost when the pod is replaced, and pods do not share it. If you run more than one web or task replica, use a claim that can be mounted by several pods at once: `ReadWriteMany` is the default access mode, and your storage class (or the existing claim) must support it. See [Planning a production install](../../installation/production-planning.md).
