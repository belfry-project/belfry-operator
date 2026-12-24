# Basic Install

This page installs the operator and a small Belfry instance for testing. For a production install, read [Planning a production install](production-planning.md) first.

Choose the release to install on the [releases page](https://github.com/belfry-project/belfry-operator/releases). The tags are plain version numbers such as `1.3.1`, without a `v`. In the commands below, replace `<tag>` with the tag you chose.

## Install the operator

You need a running Kubernetes cluster and `kubectl`. Since kubectl 1.14, [Kustomize](https://kubectl.docs.kubernetes.io/guides/introduction/kustomize/) is built in.

!!! tip
    If you don't have a Kubernetes cluster, you can use [Minikube](https://minikube.sigs.k8s.io/docs/) or [Kind](kind-install.md) for testing. See the [Minikube install docs](./creating-a-minikube-cluster-for-testing.md).

!!! note
    Some things need to be configured differently for different Kubernetes flavors. When installing on Kind, see the [kind install docs](./kind-install.md).

Create a file called `kustomization.yaml` in an empty directory:

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - github.com/belfry-project/belfry-operator/config/default?ref=<tag>

# Set the image tag to match the ref above
images:
  - name: ghcr.io/belfry-project/belfry-operator
    newTag: <tag>

# The namespace in which to install the operator and Belfry
namespace: awx
```

!!! tip
    If you need to change any of the default settings for the operator (such as resources.limits), you can add [patches](https://kubectl.docs.kubernetes.io/references/kustomize/kustomization/patches/) at the bottom of your kustomization.yaml file.

Install the manifests:

```sh
$ kubectl apply -k .
namespace/awx created
customresourcedefinition.apiextensions.k8s.io/awxbackups.awx.ansible.com created
customresourcedefinition.apiextensions.k8s.io/awxmeshingresses.awx.ansible.com created
customresourcedefinition.apiextensions.k8s.io/awxrestores.awx.ansible.com created
customresourcedefinition.apiextensions.k8s.io/awxs.awx.ansible.com created
serviceaccount/awx-operator-controller-manager created
role.rbac.authorization.k8s.io/awx-operator-awx-manager-role created
role.rbac.authorization.k8s.io/awx-operator-leader-election-role created
clusterrole.rbac.authorization.k8s.io/awx-operator-metrics-auth-role created
clusterrole.rbac.authorization.k8s.io/awx-operator-metrics-reader created
rolebinding.rbac.authorization.k8s.io/awx-operator-awx-manager-rolebinding created
rolebinding.rbac.authorization.k8s.io/awx-operator-leader-election-rolebinding created
clusterrolebinding.rbac.authorization.k8s.io/awx-operator-metrics-auth-rolebinding created
configmap/awx-operator-awx-manager-config created
service/awx-operator-controller-manager-metrics-service created
deployment.apps/awx-operator-controller-manager created
```

Wait a bit and you should have the operator running:

```sh
$ kubectl get pods -n awx
NAME                                               READY   STATUS    RESTARTS   AGE
awx-operator-controller-manager-66ccd8f997-rhd4z   1/1     Running   0          11s
```

The resource kind and the object names still start with `awx`, so that existing AWX installations and tools keep working.

### Other ways to install the operator

- Every release has a single manifest, `belfry-operator.yaml`, with the CRDs, RBAC and the operator deployment in the namespace `awx`:

    ```sh
    kubectl apply --server-side -f https://github.com/belfry-project/belfry-operator/releases/download/<tag>/belfry-operator.yaml
    ```

- With a clone of this repository, check out the tag and run `make deploy`. It builds the manifests with Kustomize and applies them with `kubectl`:

    ```sh
    git clone https://github.com/belfry-project/belfry-operator.git
    cd belfry-operator
    git checkout <tag>
    make deploy
    ```

    `make deploy` uses the image `ghcr.io/belfry-project/belfry-operator:<version>`, where the version comes from `git describe --tags`. If you work from a fork and made changes since the tag, set the version (or the whole image) yourself, or the operator pod ends in `ImagePullBackOff`:

    ```sh
    VERSION=<tag> make deploy
    IMG=ghcr.io/<your-account>/belfry-operator:<your-tag> make deploy
    ```

- The [Helm chart](https://github.com/belfry-project/helm-charts) installs the same operator.

## Create a Belfry instance

So we don't have to keep repeating `-n awx`, set the current namespace for `kubectl`:

```sh
kubectl config set-context --current --namespace=awx
```

Next, create a file named `awx-demo.yml` in the same folder with the content below. The `metadata.name` you provide is the name of the resulting instance.

!!! note
    If you deploy more than one instance to the same namespace, use unique names.

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
spec:
  service_type: nodeport
```

!!! tip
    It may make sense to create and specify your own secret key for your deployment so that if the k8s secret gets deleted, it can be re-created if needed. If it is not provided, one is generated and cannot be recovered if lost. Read more [here](../user-guide/admin-user-account-configuration.md#secret-key-configuration).

If you are on OpenShift, you can use Routes by setting the following in your spec. This creates a Route with a generated hostname. You can find it in the Route section of the OpenShift console.

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
spec:
  service_type: clusterip
  ingress_type: Route
```

Add the new file to the list of `resources` in your `kustomization.yaml` file:

```yaml
...
resources:
  - github.com/belfry-project/belfry-operator/config/default?ref=<tag>
  # Add this extra line:
  - awx-demo.yml
...
```

Finally, apply the changes to create the instance in your cluster:

```sh
kubectl apply -k .
```

After a few seconds, the operator begins to create the resources:

```sh
$ kubectl get pods -l "app.kubernetes.io/managed-by=awx-operator"
NAME                             READY   STATUS    RESTARTS   AGE
awx-demo-postgres-18-0           1/1     Running   0          3m34s
awx-demo-task-6c8d5b7f94-x2k9p   4/4     Running   0          3m24s
awx-demo-web-5f7b9c6d8-q7m4r     3/3     Running   0          3m24s

$ kubectl get svc -l "app.kubernetes.io/managed-by=awx-operator"
NAME                    TYPE        CLUSTER-IP     EXTERNAL-IP   PORT(S)        AGE
awx-demo-postgres-18    ClusterIP   None           <none>        5432/TCP       4m4s
awx-demo-service        NodePort    10.109.40.38   <none>        80:31006/TCP   3m56s
```

The web and task pods appear when the database is ready and the database migration has finished. This takes a few minutes. You can follow the progress in the operator logs:

```sh
kubectl logs -f deployments/awx-operator-controller-manager -c awx-manager
```

Once deployed, the instance is reachable on the node port that Kubernetes assigned (`31006` in this example). On a local test cluster this is `http://localhost:<assigned-nodeport>/`.

## Log in

The admin user is `admin`, and the password is in the secret `<name>-admin-password`. To read it, run:

```sh
$ kubectl get secret awx-demo-admin-password -o jsonpath="{.data.password}" | base64 --decode ; echo
yDL2Cx5Za94g9MvBP6B73nzVLlmfgPjR
```

You just completed the most basic install of a Belfry instance. Next, read [Planning a production install](production-planning.md).
