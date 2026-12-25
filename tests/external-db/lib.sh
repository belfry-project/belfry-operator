#!/bin/bash
# Helpers for the tests of AWX instances with an external database. Source it.
# The external PostgreSQL server is tests/external-db/postgres.yaml.

# The external server the helpers below talk to: external-pg (PostgreSQL 18) or
# external-pg15 (PostgreSQL 15)
PG_DEPLOY=external-pg

# Run SQL in a database of the external server: psql_db DATABASE SQL
psql_db() {
  kubectl -n awx exec "deployment/$PG_DEPLOY" -c postgres -- psql -X -tA -v ON_ERROR_STOP=1 -d "$1" -c "$2"
}

# Run SQL in a database as the awx user, so that the objects belong to it as
# those of AWX do: psql_awx DATABASE SQL
psql_awx() {
  kubectl -n awx exec "deployment/$PG_DEPLOY" -c postgres -- env PGPASSWORD=external-pg-test-password \
    psql -X -tA -v ON_ERROR_STOP=1 -h 127.0.0.1 -U awx -d "$1" -c "$2"
}

# Create an empty database owned by the awx user: create_database NAME
create_database() {
  psql_db postgres "CREATE DATABASE $1 OWNER awx"
}

# Create the Secret of an external database on the current server (the host
# is the Service of PG_DEPLOY): db_secret SECRET DATABASE
db_secret() {
  kubectl -n awx apply -f - <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: $1
  namespace: awx
stringData:
  host: $PG_DEPLOY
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

# Wait until an AWXRestore is complete. Before it restores the data of an
# external database, the instance it creates must not have any Deployment or
# migration Job, so check at every poll that, if the instance has any, the
# data is already in the database:
# wait_for_restore RESTORE INSTANCE DATABASE ORGANIZATION
wait_for_restore() {
  local deadline=$((SECONDS + ${TIMEOUT:-900})) objects rows
  while true; do
    if [ "$(kubectl -n awx get awxrestore "$1" -o jsonpath='{.status.restoreComplete}' 2> /dev/null)" = true ]; then
      echo "awxrestore/$1 is complete"
      return 0
    fi
    # Objects that are being deleted belong to an earlier instance of that name
    objects="$(kubectl -n awx get deployments,jobs,pods -o json 2> /dev/null | jq -r --arg i "$2" \
      '.items[] | select(.metadata.deletionTimestamp == null) | "\(.kind)/\(.metadata.name)" | select(test("/" + $i + "-(web|task|migration)"))' || true)"
    if [ -n "$objects" ]; then
      rows="$(psql_db "$3" "SELECT count(*) FROM main_organization WHERE name = '$4'" 2> /dev/null || echo 0)"
      [ "$rows" = 1 ] || fail "$objects exist for $2 before the data is in $3"
    fi
    if [ $SECONDS -gt $deadline ]; then
      kubectl -n awx get awxrestore "$1" -o yaml >&2 || true
      fail "awxrestore/$1 did not complete"
    fi
    sleep 1
  done
}

# Wait until no Deployment, pod or migration Job of an instance is left. The pods
# of a deleted instance end after its Deployments are gone, and wait_for_restore
# must not take them for the pods of a restore that starts next:
# wait_instance_gone INSTANCE
wait_instance_gone() {
  local deadline=$((SECONDS + 600))
  while kubectl -n awx get deployments,jobs,pods -o name 2> /dev/null | grep -qE "/$1-(web|task|migration)"; do
    [ $SECONDS -lt $deadline ] || fail "objects of $1 are left"
    sleep 5
  done
}

# Wait until the operator has no reconcile running for an AWX resource. A run
# that is still going on (also a further one right after a change was applied)
# takes the place of the run a test wants to start and reads what the test
# changes meanwhile. The Running reason must differ from "Running" at five
# checks in a row (two seconds apart): wait_operator_idle INSTANCE
wait_operator_idle() {
  local deadline=$((SECONDS + 900)) idle=0
  while [ "$idle" -lt 5 ]; do
    [ $SECONDS -lt $deadline ] || fail "the operator is still working on $1"
    if [ "$(kubectl -n awx get awx "$1" -o jsonpath='{.status.conditions[?(@.type=="Running")].reason}' 2> /dev/null)" = Running ]; then
      idle=0
    else
      idle=$((idle + 1))
    fi
    sleep 2
  done
}
