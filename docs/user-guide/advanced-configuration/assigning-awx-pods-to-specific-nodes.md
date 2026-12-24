# Assigning pods to specific nodes

You can constrain the Belfry pods created by the operator to run on a certain subset of nodes. `node_selector` and `postgres_selector` constrains
the Belfry pods to run only on the nodes that match all the specified key/value pairs. `tolerations` and `postgres_tolerations` allow the AWX
pods to be scheduled onto nodes with matching taints.
The ability to specify topologySpreadConstraints is also allowed through `topology_spread_constraints`
If you want to use affinity rules for your Belfry pods you can use the `affinity` option.

If you want to constrain the web and task pods individually, you can do so by specifying the deployment type before the specific setting. For
example, specifying `task_tolerations` will allow the task pod to be scheduled onto nodes with matching taints.

| Name                             | Description                              | Default                          |
| -------------------------------- | ---------------------------------------- | -------------------------------- |
| node_selector                    | Belfry pods' nodeSelector                   | Not set                          |
| web_node_selector                | Belfry web pods' nodeSelector               | Not set                          |
| task_node_selector               | Belfry task pods' nodeSelector              | Not set                          |
| topology_spread_constraints      | Belfry pods' topologySpreadConstraints      | Not set                          |
| web_topology_spread_constraints  | Belfry web pods' topologySpreadConstraints  | Not set                          |
| task_topology_spread_constraints | Belfry task pods' topologySpreadConstraints | Not set                          |
| affinity                         | Belfry pods' affinity rules                 | {}                               |
| web_affinity                     | Belfry web pods' affinity rules             | {}                               |
| task_affinity                    | Belfry task pods' affinity rules            | {}                               |
| tolerations                      | Belfry pods' tolerations                    | Not set                          |
| web_tolerations                  | Belfry web pods' tolerations                | Not set                          |
| task_tolerations                 | Belfry task pods' tolerations               | Not set                          |
| annotations                      | Belfry pods' annotations                    | Not set                          |
| postgres_selector                | Postgres pods' nodeSelector              | Not set                          |
| postgres_tolerations             | Postgres pods' tolerations               | Not set                          |

Example of customization could be:

```yaml
---
spec:
  ...
  node_selector: |
    disktype: ssd
    kubernetes.io/arch: amd64
    kubernetes.io/os: linux
  topology_spread_constraints: |
    - maxSkew: 100
      topologyKey: "topology.kubernetes.io/zone"
      whenUnsatisfiable: "ScheduleAnyway"
      labelSelector:
        matchLabels:
          app.kubernetes.io/name: "<resourcename>"
  tolerations: |
    - key: "dedicated"
      operator: "Equal"
      value: "AWX"
      effect: "NoSchedule"
  task_tolerations: |
    - key: "dedicated"
      operator: "Equal"
      value: "AWX_task"
      effect: "NoSchedule"
  postgres_selector: |
    disktype: ssd
    kubernetes.io/arch: amd64
    kubernetes.io/os: linux
  postgres_tolerations: |
    - key: "dedicated"
      operator: "Equal"
      value: "AWX"
      effect: "NoSchedule"
  affinity:
    nodeAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 1
        preference:
          matchExpressions:
          - key: another-node-label-key
            operator: In
            values:
            - another-node-label-value
            - another-node-label-value
    podAntiAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        podAffinityTerm:
          labelSelector:
            matchExpressions:
            - key: security
              operator: In
              values:
              - S2
          topologyKey: topology.kubernetes.io/zone
```

## Special Note on DB-Migration Job Scheduling

For the **db-migration job**, which applies database migrations at cluster startup, you can specify scheduling settings using the `task_*` configurations such as `task_node_selector`, `task_tolerations`, etc.  
If these task-specific settings are not defined, the job will automatically use the global settings like `node_selector` and `tolerations`.
