# Metrics

There are three sources of metrics and usage data: the operator, Belfry itself, and the optional `metrics-utility` jobs.

## Operator metrics

The operator serves its metrics over HTTPS on port 8443. The Service `awx-operator-controller-manager-metrics-service` exposes the port. The endpoint requires authentication and authorization through the Kubernetes API (`--metrics-secure` and `--metrics-require-rbac`). A client that scrapes it needs a ServiceAccount token and the ClusterRole `awx-operator-metrics-reader`, which allows `GET` on `/metrics`.

The kustomization in `config/prometheus` has a `ServiceMonitor` for the Prometheus Operator. It is not part of the default install. To include it, add `../prometheus` to the `resources` of `config/default/kustomization.yaml` in a copy of the repository. The `ServiceMonitor` does not verify the certificate of the endpoint (`insecureSkipVerify: true`).

The health probes of the operator listen on port 6789 (`/healthz` and `/readyz`).

## Belfry metrics

Belfry serves its own metrics in the Prometheus format on the path `/api/v2/metrics/` of the web service. See the [Belfry manual](https://belfry-project.github.io/docs/belfry/) for the API.

## metrics-utility

The operator can run the `metrics-utility` command from a CronJob to collect usage data. It is off by default. The jobs run the command in the image set by `metrics_utility_image` (default: the Belfry image of the instance), so check that the image you use has the command before you turn this on.

| Name                                      | Description                                                        | Default            |
| ----------------------------------------- | ------------------------------------------------------------------ | ------------------ |
| metrics_utility_enabled                   | Create the CronJobs for the collection and the report              | `false`            |
| metrics_utility_image                     | Image of the jobs                                                  | `image` of the instance |
| metrics_utility_image_version             | Image version of the jobs                                          | `image_version` of the instance |
| metrics_utility_image_pull_policy         | Image pull policy of the jobs                                      | `IfNotPresent`     |
| metrics_utility_configmap                 | ConfigMap with the settings of `metrics-utility`                   | `awx-metrics-utility-configmap` |
| metrics_utility_secret                    | Secret with more settings, for example credentials                 | Not set            |
| metrics_utility_cronjob_gather_schedule   | Schedule of the collection job                                     | `@hourly`          |
| metrics_utility_cronjob_report_schedule   | Schedule of the report job                                         | `@monthly`         |
| metrics_utility_ship_target               | Where the data goes. With `directory`, it goes to a volume         | `directory`        |
| metrics_utility_pvc_claim                 | Volume claim for the data when the target is `directory`           | `awx-metrics-utility` |
| metrics_utility_pvc_claim_size            | Size of the claim that the operator creates                        | `5Gi`              |
| metrics_utility_pvc_claim_storage_class   | Storage class of the claim that the operator creates               | Not set            |
| metrics_utility_console_enabled           | Ship the data to the Red Hat Hybrid Cloud Console                  | `false`            |

When one of the two `*_enabled` settings is `true`, the operator also adds a NetworkPolicy that allows the egress of these jobs.
