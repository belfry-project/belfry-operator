# Image and version configuration

## Available variables to use images from private registries

These variables are customizable for the image management.

| Name                          | Description                   | Default                                    |
| ----------------------------- | ----------------------------- | ------------------------------------------ |
| image                         | Path of the image to pull     | ghcr.io/belfry-project/belfry              |
| image_version                 | Image version to pull         | value of DEFAULT_AWX_VERSION or latest     |
| image_pull_policy             | The pull policy to adopt      | IfNotPresent                               |
| image_pull_secrets            | The pull secrets to use       | `[]`                                       |
| ee_images                     | A list of EEs to register     | ghcr.io/belfry-project/belfry-ee:DEFAULT_AWX_VERSION |
| ee_pull_credentials_secret    | The pull secret for ee_images | Not set                                    |
| redis_image                   | Path of the image to pull     | docker.io/redis                            |
| redis_image_version           | Image version to pull         | 8.10.3                                     |
| control_plane_ee_image        | Image version to pull         | ghcr.io/belfry-project/belfry-ee:DEFAULT_AWX_VERSION |
| init_container_image          | Path of the image to pull     | ghcr.io/belfry-project/belfry-ee           |
| init_container_image_version  | Image version to pull         | value of DEFAULT_AWX_VERSION or latest     |
| init_projects_container_image | Image version to pull         | quay.io/almalinuxorg/10-minimal:10  |

Example of customization could be:

```yaml
---
spec:
  ...
  image: myorg/my-custom-awx
  image_version: latest
  image_pull_policy: Always
  image_pull_secrets:
    - pull_secret_name
  ee_images:
    - name: my-custom-awx-ee
      image: myorg/my-custom-awx-ee
  control_plane_ee_image: myorg/my-custom-awx-ee:latest
  init_container_image: myorg/my-custom-awx-ee
  init_container_image_version: latest
  init_projects_container_image: myorg/my-mirrored-10-minimal:10
```

!!! warning
    The `image` and `image_version` are intended for local mirroring scenarios. Please note that using a Belfry version other than the one of the operator release is **not** supported. For the default values, check the [main.yml](https://github.com/belfry-project/belfry-operator/blob/main/roles/installer/defaults/main.yml) file.

## Default execution environments from private registries

In order to register default execution environments from private registries, the Custom Resource needs to know about the pull credentials. Those credentials should be stored as a secret and specified as `ee_pull_credentials_secret` at the CR spec level. Instance initialization registers a `Container registry` type credential on the deployed instance and assign it to the registered default execution environments.

The secret should be formatted as follows:

```yaml
---
apiVersion: v1
kind: Secret
metadata:
  name: <secret-name>
  namespace: <target namespace>
stringData:
  url: <registry url. i.e. quay.io>
  username: <username to connect as>
  password: <password to connect with>
  ssl_verify: <Optional attribute. Whether to verify the ssl connection. Accepted values "True" (default), "False">
type: Opaque
```

## Control plane ee from private registry

The images listed in `ee_images` will be added as globally available Execution Environments. The `control_plane_ee_image` will be used to run project updates. In order to use a private image for any of these you'll need to use `image_pull_secrets` to provide a list of k8s pull secrets to access it. Currently the same secret is used for any of these images supplied at install time.

Create the pull secret, and list it in `image_pull_secrets`:

```sh
kubectl create secret docker-registry <resourcename>-cp-pull-credentials --docker-server=<your-registry-server> --docker-username=<your-name> --docker-password=<your-pword> --docker-email=<your-email>
```

```yaml
spec:
  image_pull_secrets:
    - <resourcename>-cp-pull-credentials
```

The older field `image_pull_secret` (a single name) is deprecated. Use `image_pull_secrets`.

If you need more control (for example, to set a namespace or a label on the new secret) then you can customize the Secret before storing it

Example spec file extra-config

```yaml
---
apiVersion: v1
kind: Secret
metadata:
  name: <resourcename>-cp-pull-credentials
  namespace: <target namespace>
data:
  .dockerconfigjson: <base64 docker config>
type: kubernetes.io/dockerconfigjson
```
