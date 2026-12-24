# Debugging the Belfry operator

## General Debugging

When the operator deploys Belfry, it runs the `installer` role inside the operator container. If the status of the AWX resource shows a failure, look at the operator logs, which show the output of the installer role. To see these logs, run (in the namespace of the operator):

```sh
kubectl logs deployments/awx-operator-controller-manager -c awx-manager -f
```

To see the status of an instance:

```sh
kubectl get awx <name> -o jsonpath='{.status}{"\n"}'
kubectl describe awx <name>
```

### Common problems

- **The operator pod is in `ImagePullBackOff`.** The operator image is `ghcr.io/belfry-project/belfry-operator:<tag>`. Check that the tag exists. If you deployed with `make deploy` from a fork, set `VERSION` or `IMG`, see [Basic Install](../installation/basic-install.md).
- **The instance does not start.** The operator first starts the database (when it is managed), then runs the database migration in a Job named `<name>-migration-<hash>`, and then creates the `<name>-web` and `<name>-task` deployments. Check `kubectl get pods,jobs` and the logs of the migration pod.
- **An external database is not reachable.** The web and task pods and the migration Job connect to the host and port in the database secret. The pod that fails shows the error. See [Database configuration](../user-guide/database-configuration.md#external-postgresql-service).
- **Pods are `Pending`.** Look at `kubectl describe pod <pod>`. Usual causes are a PersistentVolumeClaim that cannot be bound (storage class, or `ReadWriteMany` not supported, see [Persisting the projects directory](../user-guide/advanced-configuration/persisting-projects-directory.md)) and resource requests that no node can satisfy.

### Inspect k8s Resources

Past that, it is often useful to inspect various resources the operator manages like:

* awx
* awxbackup
* awxrestore
* pod
* deployment
* pvc
* service
* ingress
* route
* secrets
* serviceaccount

To inspect these resources you can use these commands

```sh
# Inspecting k8s resources
kubectl describe -n <namespace> <resource> <resource-name>
kubectl get -n <namespace> <resource> <resource-name> -o yaml
kubectl logs -n <namespace> <resource>/<resource-name>

# Inspecting pods
kubectl exec -it -n <namespace> <pod-name> -- sh
```

### Configure No Log

It is possible to show task output for debugging by setting `no_log` to `false` on the AWX resource spec.
This shows output in the operator logs for any failed tasks where `no_log` was set to true. The output can contain passwords, so set it back to `true` afterwards.

For example:

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
spec:
  service_type: nodeport
  no_log: false                  # <------------

```

## Iterating on the installer without deploying the operator

Go through the [normal basic install](../installation/basic-install.md) steps. Run the commands below from a clone of the belfry-operator repository.

Install some dependencies:

```sh
ansible-galaxy collection install -r molecule/requirements.yml
pip install -r molecule/requirements.txt
```

To prevent the changes we're about to make from being overwritten, scale down any running instance of the operator:

```sh
kubectl scale deployment awx-operator-controller-manager --replicas=0 -n awx
```

Create a playbook that invokes the installer role (the operator uses ansible-runner's role execution feature):

```yaml
# run.yml
---
- hosts: localhost
  roles:
    - installer
```

Create a vars file:

```yaml
# vars.yml
---
ansible_operator_meta:
  name: awx
  namespace: awx
set_self_labels: false
update_status: false
service_type: nodeport
```

The vars file replaces the AWX resource, so put any value that you would set in the resource in the vars file. For example, if you want to use your own image, version and pull policy, specify them like this:

```yaml
# vars.yml
---
ansible_operator_meta:
  name: awx
  namespace: awx
set_self_labels: false
update_status: false
service_type: nodeport
image: ghcr.io/belfry-project/belfry_kube_devel
image_pull_policy: Always
image_version: <your-image-tag>
```

Run the installer:

```sh
ansible-playbook run.yml -e @vars.yml -v
```

Grab the URL and admin password:

```sh
$ kubectl get secret awx-admin-password -n awx -o jsonpath="{.data.password}" | base64 --decode ; echo
LU6lTfvnkjUvDwL240kXKy1sNhjakZmT
```
