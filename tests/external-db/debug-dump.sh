#!/bin/bash
# Show why a pg_dump of an external database fails: the operator hides its
# output (no_log). Runs pg_dump in a pod like the backup's management pod
# (same labels, so the NetworkPolicies are the same) against the database of
# an AWX instance's secret, with the output. Only for failed test runs.
# Usage: debug-dump.sh INSTANCE DB_SECRET
set -uo pipefail
instance="$1"
secret="$2"
image="$(kubectl -n awx get deployment external-pg -o jsonpath='{.spec.template.spec.containers[0].image}')"
field() { kubectl -n awx get secret "$secret" -o jsonpath="{.data.$1}" | base64 -d; }
kubectl -n awx apply -f - <<YAML
apiVersion: v1
kind: Pod
metadata:
  name: debug-dump
  namespace: awx
  labels:
    app.kubernetes.io/managed-by: awx-operator
    app.kubernetes.io/part-of: $instance
    app.kubernetes.io/component: db-management
spec:
  restartPolicy: Never
  containers:
    - name: debug
      image: $image
      command: ["sleep", "infinity"]
YAML
kubectl -n awx wait pod/debug-dump --for=condition=Ready --timeout=5m
kubectl -n awx exec debug-dump -- env PGPASSWORD="$(field password)" \
  pg_dump --clean --create -h "$(field host)" -U "$(field username)" -d "$(field database)" -p "$(field port)" -F custom -Z 0 -f /tmp/dump.db 2>&1 | head -40
echo "pg_dump exit code: ${PIPESTATUS[0]}"
kubectl -n awx delete pod debug-dump --wait=false
