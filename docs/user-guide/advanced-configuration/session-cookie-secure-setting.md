# Session Cookie Secure Setting

With `session_cookie_secure`, you can pass the value for `SESSION_COOKIE_SECURE` to `/etc/tower/settings.py`. With the Secure flag the browser only sends the session cookie over https.

| Name                  | Description           | Default |
| --------------------- | --------------------- | ------- |
| session_cookie_secure | Session Cookie Secure | `auto`  |

The values are:

- `auto` (the default): the operator sets the flag when the resource shows that the instance is only reached over https, and leaves it off otherwise. See the table below.
- `true` or `false` (also `'True'`, `'yes'`, `'no'`): used as given. This always wins over `auto`.

Example configuration of the `session_cookie_secure` setting:

```yaml
  spec:
    session_cookie_secure: 'false'
```

The same table and rules apply to [`csrf_cookie_secure`](csrf-cookie-secure-setting.md); the two settings are decided separately. The status of the resource shows what the operator made of them and why (`status.sessionCookieSecure`, `status.csrfCookieSecure`), for example `true (auto: the route uses TLS)`.

## What `auto` does

The operator only looks at the resource. It sets the flag when the resource sets up at least one way in and every way in that it sets up uses https:

| Resource | `auto` gives | Why |
| --- | --- | --- |
| `ingress_type: route` | Secure | A route always has TLS and sends http to https |
| `ingress_type: ingress` with `ingress_tls_secret` and `hostname` | Secure | The ingress has TLS |
| `ingress_type: ingress` with `ingress_hosts`, every host has a `tls_secret` | Secure | The ingress has TLS for every host |
| `ingress_type: ingress` with `ingress_hosts`, one host has no `tls_secret` | not Secure | That host is reached over http |
| `ingress_type: ingress` without `ingress_tls_secret` | not Secure | No TLS in the resource. TLS that ends in front of the ingress (an external load balancer, or a controller that is set up with annotations only) cannot be seen from the resource |
| `ingress_type: ingress` with TLS, and an annotation `ssl-redirect: "false"` in `ingress_annotations` | not Secure | The ingress also serves http |
| `service_type: LoadBalancer` with `loadbalancer_protocol: https` and no ingress or route | Secure | The service only has an https port |
| `service_type: LoadBalancer` with `loadbalancer_protocol: http` (the default) | not Secure | http |
| `service_type: NodePort` | not Secure | http |
| `ingress_type: none` and `service_type: ClusterIP` (the defaults) | not Secure | The resource sets up no way in; you use your own ingress, or `kubectl port-forward` |
| Two ways in, one of them http (for example a route and a NodePort, or an ingress with TLS and a load balancer with http) | not Secure | One http way in is enough to turn it off, so nobody is locked out of it |
| `true` | Secure | You said so |
| `false` | not Secure | You said so |

When `auto` gives "not Secure" and you know that all users reach the instance over https (TLS ends in front of the ingress), set `session_cookie_secure: 'true'` and `csrf_cookie_secure: 'true'`.

## Upgrading

Before this setting had a default of `auto`, the default was `false`. When you upgrade, an instance that has not set the values changes in exactly the cases that the table marks as Secure: a route, an ingress with TLS for every host, and a load balancer with `loadbalancer_protocol: https`. The configuration of the web and task pods changes, so they restart once; people who use https stay logged in or log in again, and nothing changes for http-only installations.

Set the value to `false` when you also reach the instance over plain http in such a case (for example through an ingress controller that serves http next to https), because a browser does not send a Secure cookie over http and the login then does not work. A client that talks to the in-cluster service over http (`<name>-service`) and logs in with a session also needs `false`; clients that use a token or basic authentication are not affected. Safari does not send Secure cookies to `http://localhost`, so with `kubectl port-forward` use Firefox or Chrome, or set `false`.
