# Security Context

It is possible to modify some `SecurityContext` properties of the various deployments and stateful sets if needed.

| Name                               | Description                                                              | Default |
| ---------------------------------- | ------------------------------------------------------------------------ | ------- |
| security_context_settings          | Pod-level `securityContext` of the web and task pods                     | {}      |
| postgres_security_context_settings | Container-level `securityContext` of the managed PostgreSQL container    | {}      |

`security_context_settings` is copied into the `securityContext` of the pod spec, so it takes pod-level fields (see [Configure a Security Context](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/)) such as `runAsNonRoot`, `runAsUser`, `fsGroup` and `seccompProfile`. Container-level fields such as `allowPrivilegeEscalation` and `capabilities` are not valid there. `postgres_security_context_settings` is copied into the `securityContext` of the `postgres` container, so it takes container-level fields.

Example:

```yaml
spec:
  security_context_settings:
    runAsNonRoot: true
    seccompProfile:
      type: RuntimeDefault
  postgres_security_context_settings:
    runAsNonRoot: true
    allowPrivilegeEscalation: false
    capabilities:
      drop:
        - ALL
```

!!! note
    When `projects_persistence` is `true` on Kubernetes, the operator already sets `fsGroup: 1000` in the pod `securityContext` of the task pod. Do not set `fsGroup` in `security_context_settings` in that case.
