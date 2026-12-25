#!/bin/bash
# An image change with an external database: the web and task pods of the old
# image must be stopped before the migration Job runs, only when migrations may
# be pending; a failed migration must leave them stopped until it succeeds;
# the replicas come back; auto_upgrade: false changes nothing. The instance
# starts on the newer image, goes back to the older one (which has no migration
# the database lacks) and then forward again, with a migration made pending. Needs a kind
# cluster with the operator in namespace awx and the external PostgreSQL server
# (tests/external-db/postgres.yaml).
# Usage: migration-test.sh OLD_IMAGE_VERSION NEW_IMAGE_VERSION
set -euo pipefail
cd "$(dirname "$0")"
upgrade=../upgrade
old_version="$1"
new_version="$2"
repo=ghcr.io/belfry-project/belfry
annotation='awx.ansible.com/replicas-before-migration'

fail() {
  echo "FAIL: $*" >&2
  exit 1
}
psql_db() {
  kubectl -n awx exec deployment/external-pg -c postgres -- psql -X -tA -v ON_ERROR_STOP=1 -d "$1" -c "$2"
}
spec_replicas() { kubectl -n awx get deployment "mig-$1" -o jsonpath='{.spec.replicas}'; }
container_image() {
  kubectl -n awx get deployment "mig-$1" -o jsonpath="{.spec.template.spec.containers[?(@.name==\"mig-$1\")].image}"
}

# Samples, every two seconds: time, web and task pods that are not finished,
# migration Job pods that are not finished, spec.replicas of both Deployments
# and whether one has the annotation with the replicas before the migration
sampler_log=/tmp/sampler.log
start_sampler() {
  : > "$sampler_log"
  (
    while true; do
      kubectl -n awx get pods,deployments -o json 2> /dev/null | jq -r --arg a "$annotation" '
        [ (.items | map(select(.kind == "Pod"
              and (.metadata.labels["app.kubernetes.io/name"] == "mig-web" or .metadata.labels["app.kubernetes.io/name"] == "mig-task")
              and (.status.phase == "Pending" or .status.phase == "Running"))) | length),
          (.items | map(select(.kind == "Pod"
              and ((.metadata.labels["job-name"] // "") | startswith("mig-migration-"))
              and (.status.phase == "Pending" or .status.phase == "Running"))) | length),
          (.items | map(select(.kind == "Deployment" and .metadata.name == "mig-web")) | first | .spec.replicas // -1),
          (.items | map(select(.kind == "Deployment" and .metadata.name == "mig-task")) | first | .spec.replicas // -1),
          (.items | map(select(.kind == "Deployment" and .metadata.annotations[$a] != null)) | length)
        ] | @tsv' 2> /dev/null | sed "s/^/$(date +%s)\t/" >> "$sampler_log" || true
      sleep 2
    done
  ) &
  sampler_pid=$!
}
stop_sampler() { kill "$sampler_pid" 2> /dev/null || true; }
# Columns: time pods job_pods web_replicas task_replicas annotated
trap stop_sampler EXIT

# Wait until the operator has no reconcile running for the instance. A run that
# is still going on, or a further one right after a change, reads what the
# test changes meanwhile (the Jobs it deletes, the database it makes read-only)
# and would create the Job of the previous image again. The Running reason must
# differ from "Running" at five checks in a row (two seconds apart).
wait_operator_idle() {
  local deadline=$((SECONDS + 900)) idle=0
  while [ "$idle" -lt 5 ]; do
    [ $SECONDS -lt $deadline ] || fail "the operator is still working on mig"
    if [ "$(kubectl -n awx get awx mig -o jsonpath='{.status.conditions[?(@.type=="Running")].reason}' 2> /dev/null)" = Running ]; then
      idle=0
    else
      idle=$((idle + 1))
    fi
    sleep 2
  done
}
# Failed migration Jobs of an image: failed_migrations IMAGE
failed_migrations() {
  kubectl -n awx get jobs -o json | jq --arg image "$1" \
    '[.items[] | select((.metadata.name | startswith("mig-migration-")) and .spec.template.spec.containers[0].image == $image) | .status.failed // 0] | add // 0'
}

echo "== External database and an instance of $new_version with replicas"
psql_db postgres "CREATE DATABASE awx_mig OWNER awx"
kubectl -n awx apply -f - <<'YAML'
apiVersion: v1
kind: Secret
metadata:
  name: mig-db
  namespace: awx
stringData:
  host: external-pg
  port: "5432"
  database: awx_mig
  username: awx
  password: external-pg-test-password
  sslmode: prefer
  type: unmanaged
YAML
kubectl -n awx apply -f - <<YAML
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: mig
  namespace: awx
spec:
  service_type: ClusterIP
  postgres_configuration_secret: mig-db
  image: $repo
  image_version: "$new_version"
  web_replicas: 2
  # The operator leaves the replicas of the task Deployment alone
  task_manage_replicas: false
YAML
$upgrade/wait-for-awx.sh "$repo:$new_version" mig
$upgrade/wait-for-status.sh awx mig adminPasswordSecret
kubectl -n awx scale deployment/mig-task --replicas=2
kubectl -n awx rollout status deployment/mig-task --timeout=20m
$upgrade/port-forward.sh mig 8080
password="$($upgrade/admin-password.sh mig)"
curl -sf -u "admin:$password" -H 'Content-Type: application/json' -d '{"name": "migration-org"}' http://localhost:8080/api/v2/organizations/ > /dev/null

echo "== A reconcile that changes nothing causes no downtime"
start_sampler
kubectl -n awx annotate awx mig example.com/touch="$(date +%s)" --overwrite
sleep 90
stop_sampler
awk -F'\t' '$2 < 4 || $4 < 2 || $5 < 2 {bad = 1} END {exit bad}' "$sampler_log" || fail "pods or replicas went down without an image change"
[ -s "$sampler_log" ] || fail "the sampler recorded nothing"
[ "$(spec_replicas web)" = 2 ] || fail "web replicas changed"
[ "$(spec_replicas task)" = 2 ] || fail "task replicas changed"

echo "== Image change without pending migrations: nothing is stopped"
wait_operator_idle
start_sampler
kubectl -n awx patch awx mig --type merge -p "{\"spec\": {\"image_version\": \"$old_version\"}}"
$upgrade/wait-for-awx.sh "$repo:$old_version" mig
$upgrade/wait-for-status.sh awx mig version
sleep 30
stop_sampler
awk -F'\t' '$4 < 2 || $5 < 2 || $6 > 0 {bad = 1} END {exit bad}' "$sampler_log" || fail "replicas went down or were annotated without pending migrations"
[ "$(spec_replicas task)" = 2 ] || fail "task replicas changed"

echo "== Image change with a pending migration that fails: the old pods stay stopped"
# The operator starts a run when a Job that it owns is deleted. That run would
# still see the old image, create its migration Job again and repeat it while the
# database is read-only. So stop the operator while the test sets things up: it
# finds the image change and the read-only database together when it starts.
wait_operator_idle
operator=deployment/awx-operator-controller-manager
kubectl -n awx scale "$operator" --replicas=0
kubectl -n awx wait --for=delete pod -l control-plane=controller-manager --timeout=3m
# A migration that is pending and can run again: the last data migration of conf
psql_db awx_mig "DELETE FROM django_migrations WHERE app = 'conf' AND name = '0016_remove_tacacs_plus_auth_conf'"
# A migration Job that succeeded for an image stays and counts as "migrated" for
# that image (its name is a hash of the image). The database was changed behind
# the operator's back, so remove the finished Jobs, as a clean-up would.
kubectl -n awx get jobs -o name | grep '/mig-migration-' | xargs -r kubectl -n awx delete --wait
# Make the migration fail
psql_db postgres "ALTER ROLE awx SET default_transaction_read_only = on"
start_sampler
kubectl -n awx patch awx mig --type merge -p "{\"spec\": {\"image_version\": \"$new_version\"}}"
kubectl -n awx scale "$operator" --replicas=1
kubectl -n awx rollout status "$operator" --timeout=5m
deadline=$((SECONDS + 1200))
until [ "$(failed_migrations "$repo:$new_version")" -ge 1 ]; do
  [ $SECONDS -lt $deadline ] || fail "the migration Job did not fail"
  sleep 10
done
echo "The migration failed once. State:"
kubectl -n awx get deployments,pods -o wide
for deployment in web task; do
  [ "$(spec_replicas $deployment)" = 0 ] || fail "$deployment was not scaled down"
  [ "$(container_image $deployment)" = "$repo:$old_version" ] || fail "$deployment does not run the old image"
  [ -n "$(kubectl -n awx get deployment "mig-$deployment" -o json | jq -r --arg a "$annotation" '.metadata.annotations[$a] // empty')" ] || fail "$deployment has no replicas annotation"
done
[ "$(kubectl -n awx get deployment mig-web -o json | jq -r --arg a "$annotation" '.metadata.annotations[$a]')" = 2 ] || fail "web replicas not kept"
[ "$(kubectl -n awx get deployment mig-task -o json | jq -r --arg a "$annotation" '.metadata.annotations[$a]')" = 2 ] || fail "task replicas not kept"
echo "Nothing comes back by itself while the migration fails"
sleep 120
[ "$(spec_replicas web)" = 0 ] || fail "web was scaled up while the migration fails"
[ "$(spec_replicas task)" = 0 ] || fail "task was scaled up while the migration fails"
[ "$(kubectl -n awx get pods -l 'app.kubernetes.io/name in (mig-web, mig-task)' --no-headers | wc -l)" = 0 ] || fail "pods of the old image are running"

echo "== The migration succeeds on a retry: the pods start with their replicas"
psql_db postgres "ALTER ROLE awx RESET default_transaction_read_only"
$upgrade/wait-for-awx.sh "$repo:$new_version" mig
$upgrade/wait-for-status.sh awx mig version
# The operator is done when the Deployments have lost the annotation; the
# rollouts of Deployments at 0 replicas succeed at once and the status has a
# version already, so wait for it
deadline=$((SECONDS + 1200))
until [ "$(kubectl -n awx get deployments -o json | jq --arg a "$annotation" '[.items[] | select(.metadata.annotations[$a] != null)] | length')" = 0 ]; do
  [ $SECONDS -lt $deadline ] || fail "the Deployments still have the replicas annotation"
  sleep 5
done
sleep 5
stop_sampler
# No pod of the Deployments while a migration Job pod ran
awk -F'\t' '$2 > 0 && $3 > 0 {bad = 1} END {exit bad}' "$sampler_log" || fail "web or task pods ran while the migration Job ran"
awk -F'\t' '$3 > 0 {seen = 1} END {exit !seen}' "$sampler_log" || fail "the sampler never saw the migration Job"
[ "$(spec_replicas web)" = 2 ] || fail "web replicas are $(spec_replicas web)"
[ "$(spec_replicas task)" = 2 ] || fail "task replicas are $(spec_replicas task)"
kubectl -n awx rollout status deployment/mig-task --timeout=10m
for deployment in web task; do
  [ -z "$(kubectl -n awx get deployment "mig-$deployment" -o json | jq -r --arg a "$annotation" '.metadata.annotations[$a] // empty')" ] || fail "$deployment still has the replicas annotation"
done
[ "$(psql_db awx_mig "SELECT count(*) FROM django_migrations WHERE app = 'conf' AND name = '0016_remove_tacacs_plus_auth_conf'")" = 1 ] || fail "the migration was not applied"
[ "$(psql_db awx_mig "SELECT count(*) FROM main_organization WHERE name = 'migration-org'")" = 1 ] || fail "data is gone"

echo "== auto_upgrade: false does not touch the running instance"
wait_operator_idle
start_sampler
kubectl -n awx patch awx mig --type merge -p "{\"spec\": {\"auto_upgrade\": false, \"image_version\": \"$old_version\"}}"
sleep 120
stop_sampler
[ "$(container_image web)" = "$repo:$new_version" ] || fail "the image changed with auto_upgrade: false"
awk -F'\t' '$4 < 2 || $5 < 2 || $6 > 0 || $3 > 0 {bad = 1} END {exit bad}' "$sampler_log" || fail "pods were stopped or a migration ran with auto_upgrade: false"

echo "all checks passed"
