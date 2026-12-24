#!/bin/bash
# Helpers for the tests of AWX instances with an external database. Source it.
# The external PostgreSQL server is tests/external-db/postgres.yaml.

# Run SQL in a database of the external server: psql_db DATABASE SQL
psql_db() {
  kubectl -n awx exec deployment/external-pg -c postgres -- psql -X -tA -v ON_ERROR_STOP=1 -d "$1" -c "$2"
}

# Create an empty database owned by the awx user: create_database NAME
create_database() {
  psql_db postgres "CREATE DATABASE $1 OWNER awx"
}

# Create the Secret of an external database: db_secret SECRET DATABASE
db_secret() {
  kubectl -n awx apply -f - <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: $1
  namespace: awx
stringData:
  host: external-pg
  port: "5432"
  database: $2
  username: awx
  password: external-pg-test-password
  sslmode: prefer
  type: unmanaged
YAML
}

# Message of the Failure condition of a custom resource: failure_message KIND NAME
failure_message() {
  kubectl -n awx get "$1" "$2" -o jsonpath='{.status.conditions[?(@.type=="Failure")].message}' 2> /dev/null || true
}

# Wait until the Failure condition contains the text: wait_for_failure KIND NAME TEXT
wait_for_failure() {
  local deadline=$((SECONDS + ${TIMEOUT:-900})) message
  while true; do
    message="$(failure_message "$1" "$2")"
    # An empty TEXT waits for any failure
    if [ -n "$message" ] && [[ "$message" == *"$3"* ]]; then
      echo "$1/$2 failed: $message"
      return 0
    fi
    if [ $SECONDS -gt $deadline ]; then
      echo "$1/$2 did not fail with '$3'; Failure message: '$message'" >&2
      kubectl -n awx get "$1" "$2" -o yaml >&2 || true
      return 1
    fi
    sleep 10
  done
}

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# Count of the AWX tables in a database: awx_tables DATABASE
awx_tables() {
  psql_db "$1" "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'main\_%'"
}
