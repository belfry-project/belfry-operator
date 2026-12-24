# Network and TLS Configuration

## Service Type

The operator creates one Service per instance, named `<name>-service`. It sends traffic to the web pods on port 80 (container port 8052). If the `service_type` is not specified, the `ClusterIP` type is used.

The `service_type` supported options are: `ClusterIP`, `LoadBalancer` and `NodePort`.

The following variables are customizable for any `service_type`

| Name                | Description             | Default |
| ------------------- | ----------------------- | ------- |
| service_labels      | Add custom labels       | Not set |
| service_annotations | Add service annotations | Not set |

```yaml
---
spec:
  ...
  service_type: ClusterIP
  service_annotations: |
    environment: testing
  service_labels: |
    environment: testing
```

### LoadBalancer

The following variables are customizable only when `service_type=LoadBalancer`

| Name                  | Description                              | Default |
| --------------------- | ---------------------------------------- | ------- |
| loadbalancer_protocol | Protocol to use for Loadbalancer ingress | http    |
| loadbalancer_port     | Port used for Loadbalancer ingress       | 80      |
| loadbalancer_ip       | Assign Loadbalancer IP                   | Not set |
| loadbalancer_class    | LoadBalancer class to use                | Not set |

```yaml
---
spec:
  ...
  service_type: LoadBalancer
  loadbalancer_ip: '192.168.10.25'
  loadbalancer_protocol: https
  loadbalancer_port: 443
  loadbalancer_class: service.k8s.aws/nlb
  service_annotations: |
    environment: testing
  service_labels: |
    environment: testing
```

When setting up a Load Balancer for HTTPS you will be required to set the `loadbalancer_port` to move the port away from `80`.

The HTTPS Load Balancer also uses SSL termination at the Load Balancer level and sends traffic to the web pods over HTTP (port 8052).

### NodePort

The following variables are customizable only when `service_type=NodePort`

| Name          | Description            | Default |
| ------------- | ---------------------- | ------- |
| nodeport_port | Port used for NodePort | Not set (Kubernetes assigns a free port from its NodePort range, 30000-32767 by default) |

```yaml
---
spec:
  ...
  service_type: NodePort
  nodeport_port: 30080
```

## Ingress Type

By default, the operator does not force a specific ingress type on you. When `ingress_type` is not specified, it defaults to `none` and no Ingress or Route is created.

The `ingress_type` supported options are: `none`, `ingress` and `route`. For example, to create no Ingress or Route, set this in the spec of the AWX resource:

```yaml
---
spec:
  ...
  ingress_type: none
```

### Generic Ingress Controller

The following variables are customizable when `ingress_type=ingress`. The `ingress` type creates an Ingress resource named `<name>-ingress`, as [documented](https://kubernetes.io/docs/concepts/services-networking/ingress/), for the Ingress Controller you run in your cluster. The Ingress sends all traffic for the path to the service `<name>-service` on port 80. The web interface also uses WebSockets (paths `/websocket/` and `/api/websocket/`), so the Ingress Controller must pass WebSocket connections.

| Name                               | Description                                                                        | Default                                       |
| ---------------------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------- |
| ingress_annotations                | Ingress annotations                                                                | Not set                                       |
| ingress_tls_secret _(deprecated)_  | Secret that contains the TLS information. Used only when `ingress_hosts` is not set | Not set                                       |
| ingress_class_name                 | The `ingressClassName` of the Ingress                                              | Not set (the cluster's default IngressClass is used, if there is one) |
| hostname _(deprecated)_            | The host of the Ingress rule. Used only when `ingress_hosts` is not set            | Not set (the rule matches every host)         |
| ingress_hosts                      | Define one or multiple FQDN with optional Secret that contains the TLS information | Not set                                       |
| ingress_path                       | Define the ingress path to the service                                             | /                                             |
| ingress_path_type                  | Define the type of the path (for LBs)                                              | Prefix                                        |
| ingress_api_version                | Define the Ingress resource apiVersion                                             | 'networking.k8s.io/v1'                        |

To list the Ingress Classes of your cluster, run `kubectl get ingressclass`. In production, set `ingress_class_name` explicitly, so that the Ingress does not depend on which class happens to be the default.

Each entry in `ingress_hosts` creates a rule for `hostname`. If the entry has a `tls_secret`, the Ingress gets a TLS section for that host with that secret. The secret must be of type `kubernetes.io/tls` and exist in the namespace of the instance, or be created by a tool such as cert-manager (set the annotations for it with `ingress_annotations`).

```yaml
---
spec:
  ...
  ingress_type: ingress
  ingress_hosts:
    - hostname: awx-demo.example.com
    - hostname: awx-demo.sample.com
      tls_secret: sample-tls-secret
  ingress_annotations: |
    environment: testing
```

### Specialized Ingress Controller configuration

Some Ingress Controllers need a special configuration to fully support Belfry. Add the following value with the `ingress_controller` variable, if you are using one of these:

| Ingress Controller name               | value   |
| ------------------------------------- | ------- |
| [Contour](https://projectcontour.io/) | contour |

```yaml
---
spec:
  ...
  ingress_type: ingress
  ingress_hosts:
    - hostname: awx-demo.example.com
    - hostname: awx-demo.sample.com
      tls_secret: sample-tls-secret
  ingress_controller: contour
```

### Route

The following variables are customizable when `ingress_type=route`. The Route is named `<name>`. The secret in `route_tls_secret` must contain the keys `tls.crt` and `tls.key`, and may contain `ca.crt`. It is used with `Edge` termination.

| Name                            | Description                                   | Default                                                 |
| ------------------------------- | --------------------------------------------- | ------------------------------------------------------- |
| route_host                      | Common name the route answers for             | Not set (OpenShift generates `<instance-name>-<namespace>-<routerCanonicalHostname>`) |
| route_tls_termination_mechanism | TLS Termination mechanism (Edge, Passthrough) | Edge                                                    |
| route_tls_secret                | Secret that contains the TLS information      | Not set                                                 |
| route_api_version               | Define the Route resource apiVersion          | 'route.openshift.io/v1'                                 |

```yaml
---
spec:
  ...
  ingress_type: route
  route_host: awx-demo.example.com
  route_tls_termination_mechanism: Passthrough
  route_tls_secret: custom-route-tls-secret-name
```
