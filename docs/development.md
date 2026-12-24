# Development Guide

There are development yaml examples in the [`dev/`](https://github.com/belfry-project/belfry-operator/tree/main/dev) directory and Makefile targets that can be used to build, deploy and test changes made to the operator.

Run `make help` to see all available targets and options.


## Prerequisites

You will need to have the following tools installed:

* [git](https://git-scm.com/book/en/v2/Getting-Started-Installing-Git)
* [podman](https://podman.io/docs/installation) or [docker](https://docs.docker.com/get-docker/)
* [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl/)
* `oc` (if using OpenShift)

You will also need a container registry account. This guide uses [quay.io](https://quay.io), but any container registry will work.


## Registry Setup

### Create a Quay.io Repository

1. Go to [quay.io](https://quay.io) and create a repository named `belfry-operator` under your username.
2. Login at the CLI:
```sh
podman login quay.io
```

### Pull Secret (optional)

If your repository is private, you'll need to configure a pull secret so the cluster can pull your operator image:

1. In your Quay.io repository, go to Settings → Robot Accounts.
2. Create a robot account with write permissions.
3. Click the robot account name, then click "Kubernetes Secret" and copy the YAML.
4. Save it to `dev/pull-secret.yml` in your checkout (or set `PULL_SECRET_FILE` to another path). The file contains credentials and `dev/pull-secret.yml` is not in `.gitignore`, so do not commit it.
5. Change the `name` field to `redhat-operators-pull-secret`. This is the name that the operator deployment in `config/manager/manager.yaml` refers to in `imagePullSecrets`.

Example:
```yaml
apiVersion: v1
kind: Secret
metadata:
  name: redhat-operators-pull-secret
type: kubernetes.io/dockerconfigjson
data:
  .dockerconfigjson: <base64-encoded-credentials>
```

If a pull secret file is found at `dev/pull-secret.yml` (or the path set by `PULL_SECRET_FILE`), `make up` applies it automatically. Otherwise, you can make your quay.io repos public or create a global pull secret on your cluster.


## Build and Deploy

Make sure you are logged into your cluster (`oc login` or `kubectl` configured), then run:

```sh
QUAY_USER=username make up
```

This will:
1. Login to container registries
2. Create the target namespace
3. Build the operator image and push it to your registry
4. Deploy the operator via kustomize
5. Apply dev secrets and create a dev AWX instance

### Customization Options

| Variable | Default | Description |
|----------|---------|-------------|
| `QUAY_USER` | _(required)_ | Your quay.io username |
| `NAMESPACE` | `awx` | Target namespace |
| `DEV_TAG` | `dev` | Image tag for dev builds |
| `CONTAINER_TOOL` | `podman` | Container engine (`podman` or `docker`) |
| `PLATFORM` | _(auto-detected)_ | Target platform (e.g., `linux/amd64`) |
| `MULTI_ARCH` | `false` | Build multi-arch image (`linux/arm64,linux/amd64`) |
| `DEV_IMG` | `quay.io/<QUAY_USER>/belfry-operator` | Override full image path (skips QUAY_USER) |
| `BUILD_IMAGE` | `true` | Set to `false` to skip image build (use existing image) |
| `CREATE_CR` | `true` | Set to `false` to skip creating the dev AWX instance |
| `DEV_CUSTOM_CONFIG` | `dev/secrets/custom-secret-key.yml dev/secrets/admin-password-secret.yml` | Files (secrets, configmaps) applied after the deploy |
| `IMAGE_PULL_POLICY` | `Always` | Set to `Never` for local builds without push |
| `BUILD_ARGS` | _(empty)_ | Extra args passed to container build (e.g., `--no-cache`) |
| `DEV_CR` | `dev/awx-cr/awx-openshift-cr.yml` | Path to the dev CR to apply |
| `PULL_SECRET_FILE` | `dev/pull-secret.yml` | Path to pull secret YAML |
| `PODMAN_CONNECTION` | _(empty)_ | Remote podman connection name |

Examples:

```bash
# Use a specific namespace and tag
QUAY_USER=username NAMESPACE=awx DEV_TAG=mytag make up

# Use docker instead of podman
CONTAINER_TOOL=docker QUAY_USER=username make up

# Build for a specific platform (e.g., when on ARM building for x86)
PLATFORM=linux/amd64 QUAY_USER=username make up

# Deploy without building (use an existing image)
BUILD_IMAGE=false DEV_IMG=quay.io/myuser/belfry-operator DEV_TAG=latest make up

# Build without pushing (local cluster like kind/minikube)
IMAGE_PULL_POLICY=Never QUAY_USER=username make up
```

### Accessing the Deployment

On **OpenShift**:
```sh
oc get route
```

On **k8s with ingress**:
```sh
kubectl get ing
```

On **k8s with nodeport**:
```sh
kubectl get svc
```
The URL is then `http://<Node-IP>:<NodePort>`.

> **Note**: NodePort will only work if you expose that port on your underlying k8s node, or are accessing it from localhost.

### Default Credentials

The admin user is `admin`. The operator generates the password and stores it in the secret `<deployment-name>-admin-password`. The dev CR (`dev/awx-cr/awx-openshift-cr.yml`) is named `awx` and uses an OpenShift Route:

```sh
kubectl get secret awx-admin-password -n awx -o jsonpath="{.data.password}" | base64 --decode ; echo
```

The files in `dev/secrets/` are applied by `make up`, but the dev CR does not use them unless you uncomment the secret fields in it.


## Clean up

To tear down your development deployment:

```sh
make down
```

### Teardown Options

| Variable | Default | Description |
|----------|---------|-------------|
| `KEEP_NAMESPACE` | `false` | Set to `true` to keep the namespace for reuse |
| `DELETE_PVCS` | `true` | Set to `false` to preserve PersistentVolumeClaims |
| `DELETE_SECRETS` | `true` | Set to `false` to preserve secrets |

Examples:

```bash
# Keep the namespace for faster redeploy
KEEP_NAMESPACE=true make down

# Keep PVCs (preserve database data between deploys)
DELETE_PVCS=false make down
```


## Testing

### Linting

Run linting checks (required for all PRs):

```sh
make lint
```

This runs `ansible-lint` on roles, playbooks, and config samples, and checks that `no_log` statements use the `{{ no_log }}` variable.

### Molecule Tests

The operator includes a [Molecule](https://ansible.readthedocs.io/projects/molecule/)-based test environment for integration testing. The scenarios run against an existing Kubernetes cluster (`default`) or create a kind cluster (`kind`).

Install Molecule and the collections the scenarios use (CI uses Python 3.14):

```sh
python -m pip install -r molecule/requirements.txt
ansible-galaxy collection install -r molecule/requirements.yml
```

#### Testing in Kind (recommended)

[Kind](https://kind.sigs.k8s.io/docs/user/quick-start/) is the recommended way to test locally:

```sh
molecule test -s kind
```

#### Testing on an existing cluster

The `default` scenario runs against the cluster in your `KUBECONFIG` (or `~/.kube/config`) and deploys into the namespace `osdk-test` (set `TEST_OPERATOR_NAMESPACE` to change it):

```sh
molecule test -s default
```

The test instance is named `example-awx`. While it exists, you can read the generated admin password with:

```sh
kubectl get secret example-awx-admin-password -n osdk-test -o jsonpath="{.data.password}" | base64 --decode ; echo
```

#### Active Development

Use `molecule converge` instead of `molecule test` to keep the environment running after tests complete — useful for iterating on changes.


## Bundle Generation

If you have the Operator Lifecycle Manager (OLM) installed, you can generate and deploy an operator bundle:

```bash
# Generate bundle manifests and validate
make bundle

# Build and push the bundle image
make bundle-build bundle-push

# Build and push a catalog image
make catalog-build catalog-push
```

After pushing the catalog, create a `CatalogSource` in your cluster pointing to the catalog image. Once the CatalogSource is in a READY state, the operator will be available in OperatorHub.
