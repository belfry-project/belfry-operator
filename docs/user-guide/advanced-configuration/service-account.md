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
