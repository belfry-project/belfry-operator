# Trusting a Custom Certificate Authority

If you need to trust a custom Certificate Authority, set `bundle_cacert_secret` in the AWX resource.

Trusting a custom Certificate Authority allows Belfry to access network services configured with SSL certificates issued locally, such as cloning a project from an internal Git server via HTTPS. Without it, you see errors like `unable to verify the first certificate`.

| Name                 | Description                       | Default |
| -------------------- | --------------------------------- | ------- |
| bundle_cacert_secret | Certificate Authority secret name | Not set |

The operator looks for the data field `bundle-ca.crt` in the specified secret.

Example of customization could be:

```yaml
---
spec:
  ...
  bundle_cacert_secret: <resourcename>-custom-certs
```

Create the secret with `kustomization.yaml` file:

```yaml
...
secretGenerator:
  - name: <resourcename>-custom-certs
    files:
      - bundle-ca.crt=<path+filename>
    options:
      disableNameSuffixHash: true
...
```

Create the secret with CLI:

```sh
kubectl create secret generic <resourcename>-custom-certs \
  --from-file=bundle-ca.crt=<PATH/TO/YOUR/CA/PEM/FILE>
```
