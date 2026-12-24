# Scaling the Web and Task Pods independently

You can scale replicas up or down for each deployment by using the `web_replicas` or `task_replicas` respectively. You can scale all pods across both deployments by using `replicas` as well. The logic behind these CRD keys acts as such:

- `replicas` (default `1`) sets the number of replicas of both the `<name>-web` and the `<name>-task` deployment.
- If `web_replicas` or `task_replicas` is set, it overrides `replicas` for that deployment.

| Name          | Description                                 | Default |
| ------------- | ------------------------------------------- | ------- |
| replicas      | Replicas of the web and the task deployment | 1       |
| web_replicas  | Replicas of the web deployment              | Not set (uses `replicas`) |
| task_replicas | Replicas of the task deployment             | Not set (uses `replicas`) |

The operator creates no PodDisruptionBudget and sets no anti-affinity between the replicas. To spread replicas over nodes or zones, use `affinity` or `topology_spread_constraints`. With more than one replica, also read [Planning a production install](../../installation/production-planning.md) about the projects storage.

These new replicas can be constrained in a similar manner to previous single deployments by appending the particular deployment name in front of the constraint used. More about those new constraints can be found in the [Assigning AWX pods to specific nodes](./assigning-awx-pods-to-specific-nodes.md) page.

## Horizontal Pod Autoscaling

The operator is capable of working with Kubernetes' HPA capabilities.  See [Horizontal Pod Autoscaler](./horizontal-pod-autoscaler.md)
documentation for more information.
