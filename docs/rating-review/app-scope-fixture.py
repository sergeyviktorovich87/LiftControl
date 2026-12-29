#!/usr/bin/env python3
"""Synthetic audit proving both atomic app capture and the unavoidable bypass limitation."""
import datetime as dt
import json
import os
import re
import subprocess as sp
import sys
import time

MUTEX_SQL='SELECT pg_advisory_xact_lock(1280528961,1);'
SOURCE_LOCKS='LOCK TABLE app.auth_user,app.core_building,app.core_elevator,app.core_membership,app.core_organization,app.core_technician IN SHARE ROW EXCLUSIVE MODE;'

def check(cond, what):
    if not cond: raise AssertionError(what)

def assignment(org, eid, new_id, *, after_sleep=0, rollback=False, appname='lc_fixture_assign'):
    # Test only, all inputs synthetic integers; actual Django must parameterize.
    check(type(org) is type(eid) is type(new_id) is int and min(org,eid,new_id)>0,'fixture IDs only')
    check(type(after_sleep) is int and 0<=after_sleep<=15,'fixture delay only')
    check(re.fullmatch(r'lc_fixture_[a-z_]+',appname) is not None,'fixture name only')
    return f"""SET application_name='{appname}';
BEGIN; SET LOCAL ROLE liftapp; SET LOCAL lock_timeout='10s';
{MUTEX_SQL}
DO $operation$
DECLARE before_id bigint;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM app.lc_fixture_gate WHERE singleton AND capturing) THEN RAISE EXCEPTION 'capture gate paused' USING ERRCODE='55000'; END IF;
 SELECT e.assigned_technician_id INTO before_id FROM app.core_elevator e JOIN app.core_building b ON b.id=e.building_id AND b.organization_id=e.organization_id AND b.deleted_at IS NULL WHERE e.id={eid} AND e.organization_id={org} AND e.active AND e.deleted_at IS NULL FOR UPDATE OF e;
 IF NOT FOUND THEN RAISE EXCEPTION 'source outside scope' USING ERRCODE='23503'; END IF;
 IF NOT EXISTS(SELECT 1 FROM app.core_technician t JOIN app.core_membership m ON m.technician_id=t.id AND m.organization_id=t.organization_id AND m.active AND m.role='MECHANIC' JOIN app.auth_user u ON u.id=m.user_id AND u.is_active WHERE t.id={new_id} AND t.organization_id={org} AND t.active AND t.role='MECHANIC') THEN RAISE EXCEPTION 'target outside eligible scope' USING ERRCODE='23503'; END IF;
 IF before_id IS DISTINCT FROM {new_id} THEN
  UPDATE app.core_elevator SET assigned_technician_id={new_id} WHERE id={eid} AND organization_id={org};
  INSERT INTO app.lc_fixture_outbox(txid,elevator_id,organization_id,before_id,after_id,observed_at)
  VALUES(pg_current_xact_id(),{eid},{org},before_id,{new_id},clock_timestamp());
 END IF;
END $operation$;
SELECT pg_sleep({after_sleep});
{'ROLLBACK' if rollback else 'COMMIT'};
"""

def main(container, db):
    check(re.fullmatch(r'[0-9a-f]{64}',container) is not None and re.fullmatch(r'lc_app_scope_fixture_[a-z0-9_]+',db) is not None,'disposable parameters only')
    check(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','hosted fixture only')
    inspect=json.loads(sp.check_output(['docker','inspect',container],text=True))[0]
    expected=f"{os.environ['GITHUB_RUN_ID']}:{os.environ['GITHUB_RUN_ATTEMPT']}:app-scope"
    check(inspect['Config']['Labels'].get('lc.rating.audit')==expected and inspect['HostConfig']['NetworkMode']=='none' and not inspect['HostConfig'].get('Binds') and not inspect['HostConfig'].get('PortBindings'),'unsafe fixture container')
    base=['docker','exec','-i',container,'psql','-XAtq','-v','ON_ERROR_STOP=1','-U','postgres','-d',db]
    def sql(stmt): return sp.check_output(base,input=stmt+'\n',text=True).strip()
    def denied(stmt,code):
        r=sp.run(base,input='\\set VERBOSITY verbose\n'+stmt+'\n',text=True,capture_output=True)
        check(r.returncode!=0 and code in r.stderr,f'expected denial {code}')
    def wait_for(query,label):
        for _ in range(60):
            if sql(query)=='1': return
            time.sleep(.1)
        raise AssertionError(label)
    def start(stmt):
        p=sp.Popen(base,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE,text=True)
        p.stdin.write(stmt); p.stdin.close(); return p
    def finish(p):
        check(p.wait(timeout=20)==0,'fixture concurrent assignment failed: '+p.stderr.read())
    def assigned(eid):return int(sql(f'SELECT assigned_technician_id FROM app.core_elevator WHERE id={eid};'))
    def events():return int(sql('SELECT count(*) FROM app.lc_fixture_outbox;'))
    def ts(stmt):return dt.datetime.fromisoformat(sql(stmt)).astimezone(dt.timezone.utc)
    check(sql('SHOW wal_level;')=='replica','logical replication must not be required')
    check(assigned(1)==11 and events()==0,'unexpected synthetic baseline')
    sql(assignment(1,1,12,rollback=True))
    check(assigned(1)==11 and events()==0,'rollback not atomic')
    denied(assignment(1,1,22),'23503')
    check(assigned(1)==11 and events()==0,'scope failure mutated state')
    print('APP_OUTBOX_ATOMIC_ROLLBACK_SCOPE_OK',flush=True)
    first=start(assignment(1,1,12,after_sleep=7,appname='lc_fixture_first'))
    second=None
    try:
        wait_for("SELECT count(*) FROM pg_stat_activity WHERE application_name='lc_fixture_first' AND wait_event='PgSleep';",'first mutation not controlled')
        # App observation already taken but invisible elsewhere until COMMIT.
        check(assigned(1)==11 and events()==0,'uncommitted source/outbox visible')
        before_commit=ts('SELECT clock_timestamp();')
        second=start(assignment(1,1,13,appname='lc_fixture_second'))
        wait_for("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid WHERE a.application_name='lc_fixture_second' AND l.locktype='advisory' AND NOT l.granted;",'second mutation not waiting on advisory lock')
        check(sql("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid WHERE a.application_name='lc_fixture_second' AND l.relation='app.core_elevator'::regclass;")=='0','second writer touched source before advisory lock')
        # Existing emergency code updates only physical state, never assignment eligibility.
        # Different row here: same-row locks remain ordinary PostgreSQL behavior.
        sql("SET ROLE liftapp; SET statement_timeout='2s'; UPDATE app.core_elevator SET stopped_at=clock_timestamp(),stop_reason='synthetic stop' WHERE id=2;")
        check(sql("SELECT stopped_at IS NOT NULL FROM app.core_elevator WHERE id=2;")=='t','unrelated physical-state update did not succeed')
        finish(first); finish(second)
    finally:
        for p in (first,second):
            if p is not None and p.poll() is None: p.kill(); p.wait()
    check(assigned(1)==13 and events()==2,'two committed assignments missing')
    chain=sql("SELECT before_id||'>'||after_id FROM app.lc_fixture_outbox ORDER BY observed_at;").splitlines()
    check(chain==['11>12','12>13'],'wrong lock-before-read chain')
    observed=ts('SELECT min(observed_at) FROM app.lc_fixture_outbox;')
    check(observed<before_commit,'observation not before known pre-commit boundary')
    print('APP_OUTBOX_LOCK_BEFORE_SOURCE_OK',flush=True)
    print('APP_OUTBOX_OBSERVATION_IS_PRECOMMIT_NOT_COMMIT_TIME',flush=True)
    print('UNRELATED_EMERGENCY_STATE_UPDATE_NO_CAPTURE_LOCK_OK',flush=True)
    # Strong counterexample: an uninstrumented old binary/raw SQL can write A→B→A.
    # Reconciliation sees identical final graph and identical outbox, so cannot prove coverage.
    baseline=sql('SELECT id,organization_id,assigned_technician_id,active FROM app.core_elevator ORDER BY id;')
    event_baseline=sql('SELECT txid,elevator_id,organization_id,before_id,after_id,observed_at FROM app.lc_fixture_outbox ORDER BY observed_at;')
    sql('SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=11 WHERE id=1;')
    check(assigned(1)==11,'bypass first transition not executed')
    sql('SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=13 WHERE id=1;')
    check(sql('SELECT id,organization_id,assigned_technician_id,active FROM app.core_elevator ORDER BY id;')==baseline,'bypass final graph not restored')
    check(sql('SELECT txid,elevator_id,organization_id,before_id,after_id,observed_at FROM app.lc_fixture_outbox ORDER BY observed_at;')==event_baseline,'bypass unexpectedly logged')
    print('NO_GO_TRANSIENT_BYPASS_INVISIBLE_TO_RECONCILIATION_CONFIRMED',flush=True)
    # Even explicitly revoking app outbox DML is undone by actual historic updater grant.
    sql('REVOKE UPDATE,DELETE ON app.lc_fixture_outbox FROM liftapp;')
    denied('SET ROLE liftapp; DELETE FROM app.lc_fixture_outbox;','42501')
    sql('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA app TO liftapp;')
    check(sql('SET ROLE liftapp; BEGIN; DELETE FROM app.lc_fixture_outbox; SELECT count(*) FROM app.lc_fixture_outbox; ROLLBACK;')=='0','legacy grant did not re-open outbox deletion')
    check(events()==2,'fixture tamper rollback lost events')
    print('NO_GO_APP_OUTBOX_MUTABILITY_AFTER_LEGACY_GRANT_CONFIRMED',flush=True)
    # Owner pause sampled after mutex + sorted source lock acquisition. Never claim
    # exact old image rollback; this merely simulates the gate ordering.
    sql(f"BEGIN; SET LOCAL lock_timeout='5s'; {MUTEX_SQL} {SOURCE_LOCKS} UPDATE app.lc_fixture_gate SET capturing=false WHERE singleton; UPDATE lc_rating_history.generation SET paused_at=clock_timestamp(),pause_reason='fixture downgrade' WHERE paused_at IS NULL; COMMIT;")
    denied(assignment(1,1,12),'55000')
    check(events()==2 and assigned(1)==13,'paused capture operation mutated source')
    # A legacy source write while coverage is closed does not add a false interval.
    sql('SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=12 WHERE id=1;')
    check(assigned(1)==12 and events()==2 and sql('SELECT count(*) FROM lc_rating_history.generation WHERE paused_at IS NULL;')=='0','pause gap not retained')
    # Runtime can tamper with app gate: no claim this is owner control.
    check(sql('SET ROLE liftapp; BEGIN; UPDATE app.lc_fixture_gate SET capturing=true WHERE singleton; SELECT capturing FROM app.lc_fixture_gate; ROLLBACK;')=='t','app gate unexpectedly immutable')
    denied('SET ROLE liftapp; SELECT * FROM lc_rating_history.generation;','42501')
    denied("SET ROLE liftapp; INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES(1,'Asia/Yakutsk',clock_timestamp());",'42501')
    denied('SET ROLE liftapp; DELETE FROM lc_rating_history.exposure;','42501')
    # Establish a prospective new generation only after actual pause and re-baseline.
    sql(f"BEGIN; SET LOCAL lock_timeout='5s'; {MUTEX_SQL} {SOURCE_LOCKS} INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) SELECT id,timezone,clock_timestamp() FROM app.core_organization; UPDATE app.lc_fixture_gate SET capturing=true WHERE singleton; COMMIT;")
    check(sql('SELECT count(*) FROM lc_rating_history.generation old JOIN lc_rating_history.generation new USING(organization_id) WHERE old.paused_at IS NOT NULL AND new.paused_at IS NULL AND old.paused_at<new.started_at;')=='2','uncovered gap missing')
    check(sql('SELECT count(*) FROM lc_rating_history.exposure;')=='0','unverified fake exposure created')
    print('APP_SCOPE_SYNTHETIC_PAUSE_GAP_AND_OWNER_ISOLATION_OK',flush=True)
    print('NO_GO_APP_GATE_MUTABILITY_CONFIRMED',flush=True)
    print('LC_APP_SCOPE_LIMITATIONS_PROVEN',flush=True)

if __name__=='__main__': main(*sys.argv[1:])
