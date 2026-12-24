# Time limit of web requests

A request to the web interface or the API may take 120 seconds. After that the request is stopped and the client gets a `503` answer. Jobs are not affected: they run in the background and have their own time limit.

To change the limit, set an annotation on the `AWX` resource, in seconds with an `s` at the end:

```yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
  annotations:
    aap.ansible.io/client-request-timeout: 300s
```

The operator sets NGINX to this value and uWSGI up to 5 seconds lower. A query to the database is stopped a few seconds before that. The web pods restart when the value changes.

Your ingress controller or load balancer has a time limit of its own, often 60 seconds. If that is lower, it ends the request first: raise it to the same value.

A web pod handles five requests at the same time by default. A high limit lets slow requests keep these places longer, so add web pods if the interface becomes slow for others (`web_replicas`).

!!! note
    Belfry 1.0.0 to 1.3.3 stopped a request after 10 seconds, and the annotation set only a third of its value. AWX 24.6.1 with awx-operator 2.19.1 waited 120 seconds.
