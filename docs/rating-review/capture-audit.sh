#!/usr/bin/env bash
# Review-only hosted disposable test. No production connection, mounts, secrets, or network.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_RUN_ID:-} =~ ^[0-9]+$ && ${GITHUB_RUN_ATTEMPT:-} =~ ^[0-9]+$ ]]
[[ $# == 1 && -f $1 && ! -L $1 ]]
[[ $(cat "$1") == "LC_CAPTURE_REVIEW:${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" ]]
cd "$(dirname "$0")"
image='postgres:18@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786'
docker pull --platform linux/amd64 "$image" >/dev/null
docker image inspect "$image" | python3 -c 'import json,sys; p=json.load(sys.stdin)[0]; assert p["Architecture"]=="amd64" and p["Os"]=="linux"; assert any(x in ("postgres@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786", "docker.io/library/postgres@sha256:07315615d76e42127d2030b527f049d8a0af49e64f2b6fe6fcde26f9ce4bf786") for x in p["RepoDigests"])'
name="lc-capture-review-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
label="${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}:capture"
db='lc_capture_fixture_review'
if docker container inspect "$name" >/dev/null 2>&1; then echo 'fixture name already used'; exit 1; fi
container=''
cleanup(){ if [[ -n $container ]]; then docker rm -f "$container" >/dev/null 2>&1 || true; fi; }
trap cleanup EXIT
container=$(docker run --rm -d --platform linux/amd64 --name "$name" --label "lc.rating.audit=$label" --network none \
  --tmpfs /var/lib/postgresql:rw,nosuid,nodev,size=512m --tmpfs /var/run/postgresql:rw,nosuid,nodev,size=16m \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e "POSTGRES_DB=$db" "$image" -c listen_addresses='' -c wal_level=logical -c max_slot_wal_keep_size=64MB -c max_replication_slots=2 -c max_wal_senders=2 -c max_wal_size=128MB)
docker inspect "$container" | python3 -c 'import json,sys; x=json.load(sys.stdin)[0]; c=x["HostConfig"]; assert c["NetworkMode"]=="none" and not c.get("PortBindings") and not c.get("Binds") and not c.get("Privileged"); assert x["Config"]["Labels"]["lc.rating.audit"]==sys.argv[1]; assert set(c["Tmpfs"])=={"/var/lib/postgresql","/var/run/postgresql"}; assert all(m["Type"]=="tmpfs" for m in x.get("Mounts",[]))' "$label"
ready=0
for _ in {1..90}; do
  if docker exec "$container" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres -d "$1" >/dev/null' sh "$db"; then ready=1; break; fi
  sleep 1
done
[[ $ready == 1 ]]
psql(){ docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"; }
[[ $(psql -Atc "SELECT current_setting('server_version_num')::integer / 10000") == 18 && $(psql -Atc 'SHOW listen_addresses') == '' ]]
psql < fixture-schema.sql
psql < foundation.sql
psql < interval-guards.sql
psql < interval-fixture.sql
# Owner-only history concurrency independent of app/WAL test.
psql -c "INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (40,'Asia/Yakutsk','2027-01-01 00:00+09')"
first_insert="INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) SELECT id,40,40,40,'2027-01-01 00:00+09' FROM lc_rating_history.generation WHERE organization_id=40"
docker exec -e PGAPPNAME=lc_guard_first "$container" psql -X -v ON_ERROR_STOP=1 -U postgres -d "$db" -c "BEGIN; $first_insert; SELECT pg_sleep(6); COMMIT" >/dev/null & first=$!
seen=0
for _ in {1..40}; do
  if [[ $(psql -Atc "SELECT count(*) FROM pg_stat_activity WHERE application_name='lc_guard_first' AND wait_event='PgSleep'") == 1 ]]; then seen=1; break; fi
  sleep .2
done
[[ $seen == 1 ]]
rc=0; out=$(printf '%s\n' '\set VERBOSITY verbose' "UPDATE lc_rating_history.generation SET paused_at='2027-01-02 00:00+09',pause_reason='fixture' WHERE organization_id=40;" | psql 2>&1) || rc=$?
wait "$first"
[[ $rc != 0 && $out == *23514* ]]
[[ $(psql -Atc 'SELECT paused_at IS NULL FROM lc_rating_history.generation WHERE organization_id=40') == t ]]
echo 'INTERVAL_GUARDS_CONCURRENT_PAUSE_REJECTED_OK'
# No retention benchmark or production role is implied by this fixture.
python3 pgoutput-fixture.py "$container" "$db"
echo 'LC_CAPTURE_REVIEW_DISPOSABLE_PG18_OK'
