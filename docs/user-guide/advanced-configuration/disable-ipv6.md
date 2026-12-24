# Disable IPv6

The nginx configuration of the web container listens on IPv6 as well, which makes installs and upgrades fail in environments where IPv6 is not allowed. To disable the IPv6 listener, set the `ipv6_disabled` flag on the AWX resource spec.

The following variables are customizable:

| Name          | Description            | Default |
| ------------- | ---------------------- | ------- |
| ipv6_disabled | Flag to disable ipv6   | false   |

```yaml
spec:
  ipv6_disabled: true
```
