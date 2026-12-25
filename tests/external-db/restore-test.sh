#!/bin/bash
# AWXRestore and external databases: a restore must not overwrite a database
# that has data unless it is confirmed, can restore into another database, and
# must be retried safely. Needs a kind cluster with the operator in namespace
# awx and the external PostgreSQL server (tests/external-db/postgres.yaml).
# Usage: restore-test.sh BELFRY_IMAGE
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=lib.sh
. ./lib.sh
upgrade=../upgrade
image="$1"

echo "== An AWXMeshIngress can be deleted when its AWX instance does not exist"
# The finalizer deprovisions the mesh ingress in the task pod of the instance.
# When the instance was deleted before there is no such pod, and the deletion
# used to wait for it for ever. The creation run fails (the instance does not
# exist) after the operator has set the finalizer.
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1alpha1
kind: AWXMeshIngress
metadata:
  name: orphan-mesh
  namespace: awx
spec:
  deployment_name: no-such-awx
YAML
wait_for_failure awxmeshingress orphan-mesh "does not exist"
[[ "$(kubectl -n awx get awxmeshingress orphan-mesh -o jsonpath='{.metadata.finalizers}')" == *awx-mesh-ingress-finalizer* ]] || fail "the mesh ingress has no finalizer"
# The run that failed is over: the delete must start the finalizer run
wait_mesh_idle() {
  local idle=0 deadline=$((SECONDS + 300))
  while [ "$idle" -lt 5 ]; do
    [ $SECONDS -lt $deadline ] || fail "the operator is still working on $1"
    if [ "$(kubectl -n awx get awxmeshingress "$1" -o jsonpath='{.status.conditions[?(@.type=="Running")].reason}' 2> /dev/null)" = Running ]; then
      idle=0
    else
      idle=$((idle + 1))
    fi
    sleep 2
  done
}
wait_mesh_idle orphan-mesh
kubectl -n awx delete awxmeshingress orphan-mesh --wait --timeout=3m || fail "the mesh ingress of a deleted instance cannot be deleted"
kubectl -n awx get awxmeshingress orphan-mesh > /dev/null 2>&1 && fail "the mesh ingress is still there"
# The log says that the deprovisioning was skipped
logs="$(kubectl -n awx logs deployment/awx-operator-controller-manager -c awx-manager --tail=-1 2> /dev/null || true)"
[[ "$logs" == *"Skipping the deprovisioning"* ]] || fail "the operator log does not say that the deprovisioning was skipped"

echo "== Databases and the first instance, with data and a backup"
create_database awx_src
create_database awx_dst
create_database awx_dst_retry
db_secret src-db awx_src
kubectl -n awx apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: src
  namespace: awx
spec:
  service_type: ClusterIP
  postgres_configuration_secret: src-db
YAML
$upgrade/wait-for-awx.sh "$image" src
$upgrade/wait-for-status.sh awx src adminPasswordSecret
$upgrade/port-forward.sh src 8080
password="$($upgrade/admin-password.sh src)"
curl -sf -u "admin:$password" -H 'Content-Type: application/json' -d '{"name": "safety-org"}' http://localhost:8080/api/v2/organizations/ > /dev/null
psql_awx awx_src "CREATE TABLE survivor_marker (id int)"
psql_db awx_src "SELECT count(*) FROM main_organization WHERE name = 'safety-org'" | grep -qx 1

kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXBackup
metadata:
  name: src-backup
  namespace: awx
spec:
  deployment_name: src
YAML
$upgrade/wait-for-status.sh awxbackup src-backup backupDirectory
# Data that is not in the backup: a restore over this database removes it
psql_awx awx_src "CREATE TABLE after_backup_marker (id int)"
# Nothing may use the database when it is restored over
$upgrade/delete-instance.sh src

echo "== A restore that would write to the original database is refused"
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: refused
  namespace: awx
spec:
  deployment_name: dst
  backup_name: src-backup
YAML
wait_for_failure awxrestore refused "already has"
message="$(failure_message awxrestore refused)"
for text in awx_src external-pg spec_overrides.postgres_configuration_secret confirm_overwrite_external_database; do
  [[ "$message" == *"$text"* ]] || fail "the message does not mention $text: $message"
done
kubectl -n awx get awx dst > /dev/null 2>&1 && fail "the refused restore created the AWX resource"
psql_db awx_src "SELECT count(*) FROM survivor_marker" > /dev/null || fail "the database was changed"
[ "$(psql_db awx_src "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data was changed"
kubectl -n awx delete awxrestore refused --wait

echo "== force_drop_db does not confirm it"
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: refused-force
  namespace: awx
spec:
  deployment_name: dst
  backup_name: src-backup
  force_drop_db: true
YAML
wait_for_failure awxrestore refused-force "already has"
psql_db awx_src "SELECT count(*) FROM after_backup_marker" > /dev/null || fail "the database was changed"
kubectl -n awx delete awxrestore refused-force --wait

echo "== Restore into another, empty database"
db_secret dst-db awx_dst
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: other-db
  namespace: awx
spec:
  deployment_name: dst
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: dst-db
YAML
wait_for_restore other-db dst awx_dst safety-org
[ "$(psql_db awx_dst "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data is not in the other database"
psql_db awx_src "SELECT count(*) FROM survivor_marker" > /dev/null || fail "the original database was changed"
[ "$(kubectl -n awx get secret dst-db -o jsonpath='{.data.database}' | base64 -d)" = awx_dst ] || fail "the secret in spec_overrides was replaced"
# The backup's database secret (the original database) is not applied
kubectl -n awx get secret src-db > /dev/null 2>&1 && fail "the restore applied the database secret of the backup"
$upgrade/wait-for-status.sh awx dst postgresConfigurationSecret dst-db
$upgrade/wait-for-status.sh awx dst adminPasswordSecret
$upgrade/delete-instance.sh dst
wait_instance_gone dst

echo "== A restore that failed halfway is retried"
db_secret retry-db awx_dst_retry
# A copy of the backup with a truncated dump, which pg_restore cannot read
dir="$(kubectl -n awx get awxbackup src-backup -o jsonpath='{.status.backupDirectory}')"
claim="$(kubectl -n awx get awxbackup src-backup -o jsonpath='{.status.backupClaim}')"
broken="$dir-truncated"
kubectl -n awx apply -f - <<YAML
apiVersion: v1
kind: Pod
metadata:
  name: truncate-backup
  namespace: awx
spec:
  restartPolicy: Never
  containers:
    - name: truncate
      image: $(kubectl -n awx get deployment external-pg -o jsonpath='{.spec.template.spec.containers[0].image}')
      command: ["bash", "-c", "set -e; cp -r '$dir' '$broken'; head -c 4096 '$dir/tower.db' > '$broken/tower.db'"]
      volumeMounts:
        - name: backup
          mountPath: /backups
  volumes:
    - name: backup
      persistentVolumeClaim:
        claimName: $claim
YAML
kubectl -n awx wait pod/truncate-backup --for=jsonpath='{.status.phase}'=Succeeded --timeout=5m
kubectl -n awx delete pod truncate-backup --wait
kubectl -n awx apply -f - <<YAML
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: retried
  namespace: awx
spec:
  deployment_name: dst
  backup_pvc: $claim
  backup_dir: $broken
  spec_overrides:
    postgres_configuration_secret: retry-db
YAML
wait_for_failure awxrestore retried "Restoring the database"
message="$(failure_message awxrestore retried)"
[[ "$message" != *external-pg-test-password* ]] || fail "the error message has the password"
$upgrade/wait-for-status.sh awxrestore retried restoreDatabase external-pg:5432/awx_dst_retry
[ "$(kubectl -n awx get awxrestore retried -o jsonpath='{.status.restoreComplete}')" != true ] || fail "the truncated restore succeeded"
# What the failed restore left: AWX tables, as when pg_restore stops halfway
psql_awx awx_dst_retry "CREATE TABLE IF NOT EXISTS main_left_behind (id int)"
[ "$(awx_tables awx_dst_retry)" -gt 0 ] || fail "no AWX tables to retry over"
# The same AWXRestore, now with the good backup: no confirmation is needed
kubectl -n awx patch awxrestore retried --type merge -p "{\"spec\": {\"backup_dir\": \"$dir\"}}"
wait_for_restore retried dst awx_dst_retry safety-org
[ "$(psql_db awx_dst_retry "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the retry did not restore the data"
[ -z "$(psql_db awx_dst_retry "SELECT to_regclass('public.main_left_behind')")" ] || fail "the retry did not empty the database"
$upgrade/wait-for-status.sh awx dst adminPasswordSecret
$upgrade/delete-instance.sh dst
wait_instance_gone dst

echo "== Restore into PostgreSQL 15, as a user without CREATEDB"
# pg_restore 18 sends SET transaction_timeout, which servers before 17 refuse
PG_DEPLOY=external-pg15
[ "$(psql_db postgres "SHOW server_version_num")" -lt 170000 ] || fail "the second server is not older than PostgreSQL 17"
[ "$(psql_db postgres "SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = 'awx'")" = f ] || fail "the awx user can create databases"
create_database awx_old
db_secret old-db awx_old
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: old-server
  namespace: awx
spec:
  deployment_name: dst
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: old-db
YAML
wait_for_restore old-server dst awx_old safety-org
[ "$(awx_tables awx_old)" -gt 50 ] || fail "the AWX tables are not in the PostgreSQL 15 database"
$upgrade/wait-for-status.sh awx dst adminPasswordSecret

echo "== force_drop_db without CREATEDB is refused before anything is written"
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: force-old
  namespace: awx
spec:
  deployment_name: dst
  backup_name: src-backup
  force_drop_db: true
  confirm_overwrite_external_database: true
  spec_overrides:
    postgres_configuration_secret: old-db
YAML
wait_for_failure awxrestore force-old "CREATEDB"
message="$(failure_message awxrestore force-old)"
[[ "$message" == *"Nothing was written"* ]] || fail "the message does not say that nothing was written: $message"
[[ "$message" == *"Without force_drop_db"* ]] || fail "the message does not name the alternative: $message"
[ "$(psql_db postgres "SELECT count(*) FROM pg_database WHERE datname = 'awx_old'")" = 1 ] || fail "the database was dropped"
[ "$(psql_db awx_old "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data was changed"
kubectl -n awx delete awxrestore force-old old-server --wait
$upgrade/delete-instance.sh dst
wait_instance_gone dst
PG_DEPLOY=external-pg

echo "== Replace the database of a running instance on purpose, with confirmation"
# The instance runs against the database again. The restore idles it first, so
# its operator does not scale the pods up or migrate while the data is replaced.
db_secret src-db awx_src
kubectl -n awx apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: src
  namespace: awx
spec:
  service_type: ClusterIP
  postgres_configuration_secret: src-db
YAML
$upgrade/wait-for-awx.sh "$image" src
$upgrade/wait-for-status.sh awx src adminPasswordSecret
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: overwrite
  namespace: awx
spec:
  deployment_name: src
  backup_name: src-backup
  confirm_overwrite_external_database: true
YAML
deadline=$((SECONDS + 1200))
until [ "$(kubectl -n awx get awxrestore overwrite -o jsonpath='{.status.restoreComplete}')" = true ]; do
  [ $SECONDS -lt $deadline ] || fail "the confirmed restore did not complete"
  sleep 2
done
[ -z "$(psql_db awx_src "SELECT to_regclass('public.after_backup_marker')")" ] || fail "the confirmed restore did not replace the database"
[ -n "$(psql_db awx_src "SELECT to_regclass('public.survivor_marker')")" ] || fail "the confirmed restore did not restore the table of the backup"
[ "$(psql_db awx_src "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the confirmed restore did not restore the data"
$upgrade/wait-for-awx.sh "$image" src
$upgrade/wait-for-status.sh awx src adminPasswordSecret
[ -z "$(kubectl -n awx get awx src -o jsonpath='{.spec.idle_deployment}')" ] || fail "the instance is still idle"
kubectl -n awx rollout status deployment/src-web --timeout=15m

echo "== Restore an instance at once after it was deleted while the operator worked on it"
# The run of the deleted instance is still going on when the restore creates
# the new AWX resource of the same name. It must stop: the operator starts no
# run for the new one before, and the restore waits for that run.
create_database awx_again
db_secret again-db awx_again
kubectl -n awx patch awx src --type merge -p '{"spec": {"nginx_worker_processes": 2}}'
deadline=$((SECONDS + 120))
until [ "$(kubectl -n awx get awx src -o jsonpath='{.status.conditions[?(@.type=="Running")].reason}')" = Running ]; do
  [ $SECONDS -lt $deadline ] || fail "the operator did not start to work on src"
  sleep 1
done
old_uid="$(kubectl -n awx get awx src -o jsonpath='{.metadata.uid}')"
kubectl -n awx delete awx src --wait --timeout=2m
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: at-once
  namespace: awx
spec:
  deployment_name: src
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: again-db
YAML
deadline=$((SECONDS + 900))
until [ "$(kubectl -n awx get awxrestore at-once -o jsonpath='{.status.restoreComplete}')" = true ]; do
  [ $SECONDS -lt $deadline ] || fail "the restore right after the deletion did not complete"
  sleep 5
done
[ "$(kubectl -n awx get awx src -o jsonpath='{.metadata.uid}')" != "$old_uid" ] || fail "src is still the old resource"
[ "$(psql_db awx_again "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data is not in the new database"
$upgrade/wait-for-awx.sh "$image" src

echo "== Restore an instance at once after it was deleted while the operator waits for a migration Job"
# An image change makes the operator start the Job that checks for pending
# migrations, and wait for it. No pod can be created, so the Job cannot finish:
# the operator waits for it, as for any slow migration. The Job is removed with
# the resource, so the run of the deleted instance would wait for the end of its
# retries (10 minutes) and the operator would start no run for the new resource
# before. It must stop within a minute.
create_database awx_again2
db_secret again2-db awx_again2
# The operator may still work on the restored instance (it migrates the database
# first). A run that is going on would wait for a Job that the quota keeps from
# starting, and the image change below would not get a run before it ends.
wait_operator_idle src
kubectl -n awx apply -f - <<'YAML'
apiVersion: v1
kind: ResourceQuota
metadata:
  name: no-new-pods
  namespace: awx
spec:
  hard:
    pods: "0"
YAML
# The resource needs image and image_version together
kubectl -n awx patch awx src --type merge -p "{\"spec\": {\"image\": \"${image%:*}\", \"image_version\": \"wait-for-migration-test\"}}"
deadline=$((SECONDS + 300))
# Capture the output before grep: grep -q ends the pipe early, and pipefail
# would then report a failure for a match
while true; do
  jobs="$(kubectl -n awx get jobs -o name || true)"
  [[ "$jobs" == *"/src-migcheck-"* ]] && break
  [ $SECONDS -lt $deadline ] || fail "the operator did not start the Job that checks for pending migrations"
  sleep 2
done
pods="$(kubectl -n awx get pods -o name || true)"
[[ "$pods" != *"/src-migcheck-"* ]] || fail "the Job of the check has a pod"
old_uid="$(kubectl -n awx get awx src -o jsonpath='{.metadata.uid}')"
kubectl -n awx delete awx src --wait --timeout=2m
kubectl -n awx delete resourcequota no-new-pods
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: at-once-migration
  namespace: awx
spec:
  deployment_name: src
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: again2-db
YAML
# The operator works on the new resource: its run has started
deadline=$((SECONDS + 300))
until [ "$(kubectl -n awx get awx src -o jsonpath='{.status.conditions[?(@.type=="Running")].reason}' 2> /dev/null)" = Running ]; do
  [ $SECONDS -lt $deadline ] || fail "the operator did not start a run for the new resource while the run of the deleted one waits for a migration Job"
  sleep 2
done
[ "$(kubectl -n awx get awx src -o jsonpath='{.metadata.uid}')" != "$old_uid" ] || fail "src is still the old resource"
deadline=$((SECONDS + 900))
until [ "$(kubectl -n awx get awxrestore at-once-migration -o jsonpath='{.status.restoreComplete}')" = true ]; do
  [ $SECONDS -lt $deadline ] || fail "the restore right after the deletion did not complete"
  sleep 5
done
[ "$(psql_db awx_again2 "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data is not in the new database"
$upgrade/wait-for-awx.sh "$image" src

echo "== A restore into an external database, in a namespace with only an instance with a managed database"
# The management pod of a restore for a new name has no AWX resource and so no
# NetworkPolicy of its own. The policies of an instance with a managed database
# only allow its own PostgreSQL, and DNS. The policies of the earlier
# instances are gone with them.
wait_operator_idle src
$upgrade/delete-instance.sh src
wait_instance_gone src
kubectl -n awx apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: mgd
  namespace: awx
spec:
  service_type: ClusterIP
YAML
$upgrade/wait-for-awx.sh "$image" mgd
$upgrade/wait-for-status.sh awx mgd adminPasswordSecret
wait_operator_idle mgd
# What makes the case: no policy of a management pod allows the database port
# without a destination
open_db_rules="$(kubectl -n awx get networkpolicy -o json | jq '[.items[]
  | select(.spec.podSelector.matchLabels["app.kubernetes.io/component"] == "db-management")
  | .spec.egress[]? | select(.to == null) | .ports[]? | select(.port == 5432)] | length')"
[ "$open_db_rules" = 0 ] || fail "a policy allows the database port for the management pods already ($open_db_rules rules)"
create_database awx_np
db_secret np-db awx_np
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: np-restore
  namespace: awx
spec:
  deployment_name: np
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: np-db
YAML
# The policy of the pod exists while the restore works. It selects that pod
# only and allows DNS and the port of the Secret, and nothing else.
policy=np-restore-restore-db-access
deadline=$((SECONDS + 300))
until kubectl -n awx get networkpolicy "$policy" > /dev/null 2>&1; do
  [ $SECONDS -lt $deadline ] || fail "the restore made no NetworkPolicy for its management pod"
  sleep 1
done
spec="$(kubectl -n awx get networkpolicy "$policy" -o json | jq -c '.spec')"
[ "$(jq -r '.policyTypes | join(",")' <<< "$spec")" = Egress ] || fail "the policy is not an egress policy: $spec"
[ "$(jq -r '.podSelector.matchLabels["awx.ansible.com/db-management-id"]' <<< "$spec")" != null ] || fail "the policy does not select one pod: $spec"
[ "$(jq -r '[.egress[].ports[].port] | sort | map(tostring) | join(",")' <<< "$spec")" = 53,53,5353,5353,5432 ] || fail "the policy allows other ports than DNS and 5432: $spec"
[ "$(jq -r '[.egress[] | select(.to != null)] | length' <<< "$spec")" = 0 ] || fail "the policy of an external database has destinations: $spec"
wait_for_restore np-restore np awx_np safety-org
[ "$(psql_db awx_np "SELECT count(*) FROM main_organization WHERE name = 'safety-org'")" = 1 ] || fail "the data is not in the database"
deadline=$((SECONDS + 60))
while kubectl -n awx get networkpolicy "$policy" > /dev/null 2>&1; do
  [ $SECONDS -lt $deadline ] || fail "the policy of the management pod is still there after the restore"
  sleep 2
done

echo "== The policy of the management pod is removed after a restore that failed"
# A database host that does not exist: the restore fails after it made the policy
kubectl -n awx apply -f - <<'YAML'
apiVersion: v1
kind: Secret
metadata:
  name: np-bad-db
  namespace: awx
stringData:
  host: no-such-db-host
  port: "5432"
  database: awx_np_bad
  username: awx
  password: external-pg-test-password
  sslmode: prefer
  type: unmanaged
YAML
kubectl apply -f - <<'YAML'
apiVersion: awx.ansible.com/v1beta1
kind: AWXRestore
metadata:
  name: np-fail
  namespace: awx
spec:
  deployment_name: npfail
  backup_name: src-backup
  spec_overrides:
    postgres_configuration_secret: np-bad-db
YAML
wait_for_failure awxrestore np-fail "cannot check whether"
# A failed restore is tried again after a pause; the policy is there only while
# a run works, so look for a moment when it is not
policy=np-fail-restore-db-access
deadline=$((SECONDS + 180))
while kubectl -n awx get networkpolicy "$policy" > /dev/null 2>&1; do
  [ $SECONDS -lt $deadline ] || fail "the policy of the management pod is still there after the restore failed"
  sleep 1
done
# The policy belongs to the AWXRestore: it goes with it, also when a run is going on
kubectl -n awx delete awxrestore np-fail --wait
deadline=$((SECONDS + 120))
while kubectl -n awx get networkpolicy "$policy" > /dev/null 2>&1; do
  [ $SECONDS -lt $deadline ] || fail "the policy is still there after the restore was deleted"
  sleep 2
done

echo "all checks passed"
