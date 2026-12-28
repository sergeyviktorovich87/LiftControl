#!/usr/bin/env bash
# Disposable hosted CI only. No VPS, no host ports, no bind/volume mounts, no credentials.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_RUN_ID:-} =~ ^[0-9]+$ && ${GITHUB_RUN_ATTEMPT:-} =~ ^[0-9]+$ ]]
[[ $# == 1 && -f $1 && ! -L $1 ]]
[[ $(cat "$1") == "LC_RATING_REVIEW:${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" ]]
cd "$(dirname "$0")"
image='postgres:18@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786'
docker pull --platform linux/amd64 "$image" >/dev/null
# A tag alone never satisfies the pin.
docker image inspect "$image" | python3 -c 'import json,sys; p=json.load(sys.stdin)[0]; assert p["Architecture"]=="amd64" and p["Os"]=="linux"; assert any(x in ("postgres@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786", "docker.io/library/postgres@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786") for x in p["RepoDigests"])'
container=''
cleanup(){ if [[ -n $container ]]; then docker rm -f "$container" >/dev/null 2>&1 || true; fi; }
trap cleanup EXIT
for variant in legacy fresh; do
  db="lc_rating_fixture_${variant}"
  fresh=false; [[ $variant != fresh ]] || fresh=true
  name="lc-rating-review-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}-${variant}"
  label="${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}:${variant}"
  # Refuse reuse. No docker volumes or externally reachable listener.
  if docker container inspect "$name" >/dev/null 2>&1; then echo 'fixture name already used'; exit 1; fi
  container=$(docker run --rm -d --platform linux/amd64 --name "$name" --label "lc.rating.audit=$label" --network none \
    --tmpfs /var/lib/postgresql:rw,nosuid,nodev,size=512m --tmpfs /var/run/postgresql:rw,nosuid,nodev,size=16m \
    -e POSTGRES_HOST_AUTH_METHOD=trust -e "POSTGRES_DB=$db" "$image" -c listen_addresses='')
  docker inspect "$container" | python3 -c 'import json,sys; x=json.load(sys.stdin)[0]; c=x["HostConfig"]; assert c["NetworkMode"]=="none" and not c.get("PortBindings") and not c.get("Binds") and not c.get("Privileged"); assert x["Config"]["Labels"]["lc.rating.audit"]==sys.argv[1]; assert set(c["Tmpfs"])=={"/var/lib/postgresql","/var/run/postgresql"}; assert all(m["Type"]=="tmpfs" for m in x.get("Mounts",[]))' "$label"
  # Official image starts a temporary server during init. Wait until actual PID1 is postgres.
  ready=0
  for _ in {1..90}; do
    if docker exec "$container" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres -d "$1" >/dev/null' sh "$db"; then ready=1; break; fi
    sleep 1
  done
  [[ $ready == 1 ]]
  psql(){ docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"; }
  [[ $(psql -Atc "SELECT current_setting('server_version_num')::integer / 10000") == 18 ]]
  [[ $(psql -Atc "SHOW listen_addresses") == '' ]]
  psql -v "fresh=$fresh" < setup.sql
  expect_guard_failure(){
    local expected=$1 out rc=0
    out=$(psql < foundation.sql 2>&1) || rc=$?
    [[ $rc != 0 && $out == *"$expected"* ]]
    [[ $(psql -Atc "SELECT to_regnamespace('lc_rating_history') IS NULL") == t ]]
  }
  # Elevated attributes and NOINHERIT SET ROLE memberships fail closed.
  psql -c 'ALTER ROLE liftapp CREATEDB'; expect_guard_failure 'unexpected elevated or member role: liftapp'
  psql -c 'ALTER ROLE liftapp NOCREATEDB; CREATE ROLE fixture_bridge NOINHERIT; GRANT pg_maintain TO fixture_bridge WITH INHERIT FALSE, SET TRUE; GRANT fixture_bridge TO liftapp WITH INHERIT FALSE, SET TRUE'
  expect_guard_failure 'unexpected elevated or member role: liftapp'
  psql -c 'REVOKE fixture_bridge FROM liftapp; DROP ROLE fixture_bridge; ALTER DEFAULT PRIVILEGES FOR ROLE postgres GRANT SELECT ON TABLES TO liftapp'
  expect_guard_failure 'unexpected global default ACL'
  psql -c 'ALTER DEFAULT PRIVILEGES FOR ROLE postgres REVOKE SELECT ON TABLES FROM liftapp'
  if [[ $fresh == true ]]; then
    psql -c 'GRANT pg_maintain TO liftmigrator WITH INHERIT FALSE, SET TRUE'; expect_guard_failure 'unexpected elevated or member role: liftmigrator'; psql -c 'REVOKE pg_maintain FROM liftmigrator'
  fi
  psql < foundation.sql
  psql -v "fresh=$fresh" < fixture.sql
  # Separate connections, first holds uncommitted unique-index row.
  duplicate(){
    local id=$1 insert=$2 first mark out rc=0 seen=0
    mark="$id-$variant"
    docker exec -e "PGAPPNAME=$mark" "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$db" -c "BEGIN; $insert; SELECT pg_sleep(8); COMMIT" >/dev/null & first=$!
    for _ in {1..40}; do
      if [[ $(psql -Atc "SELECT count(*) FROM pg_stat_activity WHERE application_name='$mark' AND wait_event='PgSleep'") == 1 ]]; then seen=1; break; fi
      sleep .2
    done
    [[ $seen == 1 ]]
    out=$(printf '\\set VERBOSITY verbose\n%s;\n' "$insert" | psql 2>&1) || rc=$?
    wait "$first"
    [[ $rc != 0 && $out == *23505* ]]
    echo "CONCURRENT_DUPLICATE_23505_${id}_${variant}"
  }
  duplicate generation "INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (30,'Asia/Yakutsk','2027-01-01 00:00+09')"
  duplicate exposure "INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) SELECT id,30,30,30,'2027-01-01 00:00+09' FROM lc_rating_history.generation WHERE organization_id=30"
  # Real schema/row/ACL dump and restore in the SAME disposable cluster, no file copies outside container.
  fingerprint_sql="SELECT row_to_json(q)::text FROM (SELECT * FROM lc_rating_history.generation ORDER BY id) q; SELECT row_to_json(q)::text FROM (SELECT * FROM lc_rating_history.exposure ORDER BY id) q; SELECT nspowner::regrole,a.grantee,a.privilege_type,a.is_grantable FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(nspacl,acldefault('n',nspowner))) a WHERE nspname='lc_rating_history' ORDER BY a.grantee,a.privilege_type; SELECT relname,relowner::regrole,a.grantee,a.privilege_type,a.is_grantable FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(relacl,acldefault((CASE WHEN relkind='S' THEN 's' ELSE 'r' END)::\"char\",relowner))) a WHERE relnamespace='lc_rating_history'::regnamespace AND relkind IN ('r','S') ORDER BY relname,a.grantee,a.privilege_type; SELECT last_value,is_called FROM lc_rating_history.generation_id_seq; SELECT last_value,is_called FROM lc_rating_history.exposure_id_seq; SELECT id,label FROM app.core_elevator ORDER BY id;"
  before=$(psql -Atc "$fingerprint_sql")
  restored="${db}_restored"
  docker exec "$container" sh -c 'pg_dump -U postgres -Fc "$1" > /tmp/lc-rating.dump && createdb -U postgres "$2" && pg_restore --exit-on-error -U postgres -d "$2" /tmp/lc-rating.dump' sh "$db" "$restored"
  after=$(docker exec "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$restored" -Atc "$fingerprint_sql")
  [[ $before == "$after" ]]
  [[ $(docker exec "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$restored" -Atc "SELECT NOT has_schema_privilege('liftapp','lc_rating_history','USAGE,CREATE') AND NOT has_table_privilege('liftapp','lc_rating_history.exposure','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') AND NOT has_sequence_privilege('liftapp','lc_rating_history.exposure_id_seq','USAGE,SELECT,UPDATE')") == t ]]
  echo "REVIEW_FOUNDATION_DUMP_RESTORE_OK_${variant}"
  cleanup; container=''
done
echo 'LC_RATING_FOUNDATION_DISPOSABLE_PG18_OK'
