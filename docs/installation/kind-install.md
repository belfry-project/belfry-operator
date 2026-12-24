# Belfry operator on Kind

## Kind Install

Install Kind as described in the [Kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/#installation). You also need `kubectl`.

### Create the Kind cluster

Create a file called `kind.config`

```yaml
apiVersion: kind.x-k8s.io/v1alpha4
kind: Cluster
nodes:
- role: control-plane
  extraPortMappings:
  - containerPort: 32000
    hostPort: 32000
    listenAddress: "0.0.0.0" # Optional, defaults to "0.0.0.0"
    protocol: tcp # Optional, defaults to tcp
- role: worker
```

Then create a cluster using that config

```sh
kind create cluster --config=kind.config
```

Set cluster context for kubectl

```sh
kubectl cluster-info --context kind-kind
```

This example uses a NodePort, so you do not need an ingress controller.

## Belfry

Set the namespace context

```sh
kubectl config set-context --current --namespace=awx
```

Create a file named `kustomization.yaml` in an empty directory. Include the following. Find the latest tag on the [releases page](https://github.com/belfry-project/belfry-operator/releases).

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - github.com/belfry-project/belfry-operator/config/default?ref=<tag>

# Set the image tag to match the ref above
images:
  - name: ghcr.io/belfry-project/belfry-operator
    newTag: <tag>

# The namespace in which to install Belfry
namespace: awx
```

Run the following to apply the yaml

```sh
kubectl apply -k .
```

Create a file called `awx-cr.yaml` with the following contents and any configuration changes you may wish to add.

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
spec:
  service_type: nodeport
  nodeport_port: 32000
```

Create the AWX resource (the resource kind is still called `AWX`)

```sh
kubectl create -f awx-cr.yaml
```

Belfry should now be reachable after a few minutes at <http://localhost:32000/>. The admin password is in the secret `awx-demo-admin-password`, see [Basic Install](basic-install.md#log-in).

!!! note
    If you configured a custom `nodeport_port`, you can find it by running `kubectl -n awx get svc awx-demo-service`

## Cleanup

When you are done, you can delete all of this by running

```sh
kind delete cluster
```
