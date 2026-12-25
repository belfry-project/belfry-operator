# Service Account

If you need to set annotations on the `ServiceAccount` of the instance (named `<name>`):

| Name                        | Description                       | Default |
| --------------------------- | --------------------------------- | ------- |
| service_account_annotations | Annotations to the ServiceAccount | Not set |

Example configuration of ServiceAccount annotations

```yaml
spec:
  service_account_annotations: |
    eks.amazonaws.com/role-arn: arn:aws:iam::<ACCOUNT_ID>:role/<IAM_ROLE_NAME>
```

## Token of the web pod

The web pod and the task pod run with the `ServiceAccount` of the instance. The task pod uses it to start pods for container groups. The web pod never calls the Kubernetes API (no container groups, no receptor, no metrics from the API), but it reads the token as the identity of the pod when you test a credential that uses it: HashiCorp Vault with Kubernetes authentication (a role name and no token, user name or AppRole) sends the token of the pod to Vault, and that test runs in the web pod. A job run does the same lookup from the task pod. Because of that the token stays in the web pod by default.

If you do not use such a credential, you can keep the token out of the web pod:

| Name                                | Description                                          | Default |
| ----------------------------------- | ---------------------------------------------------- | ------- |
| web_automount_service_account_token | Mount the service account token into the web pod     | `true`  |

```yaml
spec:
  web_automount_service_account_token: false
```

With `false` the web pod has `automountServiceAccountToken: false`. The test of a Vault credential with Kubernetes authentication then fails in the web UI (a job run still works); other credential tests, logins and jobs are not affected. Tokens that you project into the pod yourself with extra volumes are not affected.
