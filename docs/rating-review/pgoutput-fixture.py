#!/usr/bin/env python3
"""REVIEW ONLY: synthetic pgoutput protocol-v1 fixture. No production connection."""
import datetime as dt
import json
import os
import re
import select
import struct
import subprocess as sp
import sys
import time

COLUMNS = {
    'auth_user': ('id','is_active'),
    'core_organization': ('id','timezone'),
    'core_building': ('id','organization_id','deleted_at'),
    'core_technician': ('id','organization_id','role','active'),
    'core_membership': ('id','organization_id','user_id','technician_id','role','active'),
    'core_elevator': ('id','organization_id','building_id','assigned_technician_id','active','deleted_at'),
}
EPOCH = dt.datetime(2000,1,1,tzinfo=dt.timezone.utc)
SLOT = 'lc_rating_proof_slot'
PUBLICATION = 'lc_rating_proof_pub'

def check(cond, what):
    if not cond:
        raise AssertionError(what)

class Buffer:
    def __init__(self, data):
        self.data, self.pos = data, 0
    def take(self, n):
        check(0 <= n <= len(self.data)-self.pos, 'truncated protocol message')
        v = self.data[self.pos:self.pos+n]; self.pos += n; return v
    def num(self, fmt): return struct.unpack('!'+fmt,self.take(struct.calcsize('!'+fmt)))[0]
    def cstring(self):
        end = self.data.find(b'\0', self.pos)
        check(end >= self.pos, 'unterminated protocol string')
        value = self.take(end-self.pos).decode('utf8'); self.take(1); return value
    def done(self): check(self.pos == len(self.data), 'unconsumed protocol bytes')

def decode_value(oid, raw):
    v = raw.decode('utf8')
    if oid in (20,21,23): return int(v)
    if oid == 16:
        check(v in ('t','f'), 'wrong bool'); return v == 't'
    if oid in (25,1043): return v
    if oid == 1184: return dt.datetime.fromisoformat(v).astimezone(dt.timezone.utc).isoformat()
    raise AssertionError(f'unknown fixture type OID {oid}')

def decode(messages):
    relations, transactions, current = {}, [], None
    def tuple_data(b, cols, key=False):
        n = b.num('H'); keycols=[c for c in cols if c[2]]
        if key and n==len(keycols): cols=keycols
        check(n==len(cols), 'tuple width'); result={}
        for name,oid,is_key in cols:
            kind=b.take(1)
            if kind==b'n': value=None
            elif kind==b't': value=decode_value(oid,b.take(b.num('I')))
            elif kind==b'u' and key and not is_key: value=None
            else: raise AssertionError('unsupported tuple kind: capture gap')
            if not key or is_key: result[name]=value
        check(result.get('id') is not None, 'missing replica key')
        return result
    for data in messages:
        b=Buffer(data); kind=b.take(1)
        if kind==b'B':
            check(current is None, 'nested transaction')
            current={'final_lsn':b.num('Q'),'time':b.num('q'),'xid':b.num('I'),'changes':[]}
        elif kind==b'R':
            oid=b.num('I'); schema=b.cstring(); name=b.cstring(); identity=b.take(1); n=b.num('H'); cols=[]
            for _ in range(n):
                flag=b.num('B'); col=b.cstring(); typ=b.num('I'); b.num('i'); cols.append((col,typ,bool(flag&1)))
            check(schema=='app' and name in COLUMNS and set(x[0] for x in cols)==set(COLUMNS[name]), 'publication exceeded exact allowlist')
            check(len(cols)==len(COLUMNS[name]) and identity==b'd' and [x[0] for x in cols if x[2]]==['id'], 'unexpected replica identity')
            if oid in relations: check(relations[oid]==(name,cols), 'relation metadata changed')
            relations[oid]=(name,cols)
        elif kind in (b'I',b'U',b'D'):
            check(current is not None, 'row without transaction')
            name,cols=relations[b.num('I')]; tag=b.take(1); old=None; new=None
            if tag in (b'K',b'O'):
                check(tag==b'K', 'full old row not expected')
                old=tuple_data(b,cols,key=True); tag=b.take(1) if kind!=b'D' else None
            if kind!=b'D':
                check(tag==b'N','new tuple missing'); new=tuple_data(b,cols)
            else: check(old is not None,'delete key missing')
            current['changes'].append((kind.decode(),name,old,new))
        elif kind==b'C':
            check(current is not None and b.num('B')==0,'commit without begin')
            current['commit_lsn']=b.num('Q'); current['end_lsn']=b.num('Q'); commit_time=b.num('q')
            check(commit_time==current['time'],'begin/commit timestamp mismatch')
            if transactions:
                last=transactions[-1]; check(current['end_lsn']>last['end_lsn'],'WAL order regression')
                check(current['time']>=last['time'],'wall clock regressed: mark uncovered')
            transactions.append(current); current=None
        elif kind==b'T':
            raise AssertionError('TRUNCATE unsupported: mark uncovered')
        else: raise AssertionError(f'unexpected protocol message {kind!r}: mark uncovered')
        b.done()
    check(current is None,'uncommitted tail'); return transactions

def eligible(state):
    out={}; invalid=[]
    for eid,e in state['core_elevator'].items():
        org=e['organization_id']; building=state['core_building'].get(e['building_id']); tech=state['core_technician'].get(e['assigned_technician_id'])
        if not e['active'] or e['deleted_at'] is not None: continue
        if org not in state['core_organization'] or not building or building['organization_id']!=org:
            invalid.append(eid); continue
        if building['deleted_at'] is not None or e['assigned_technician_id'] is None: continue
        if not tech or tech['organization_id']!=org:
            invalid.append(eid); continue
        if not tech['active'] or tech['role']!='MECHANIC': continue
        matches=[m for m in state['core_membership'].values() if m['technician_id']==tech['id']]
        if len(matches)>1 or (matches and matches[0]['organization_id']!=org): invalid.append(eid); continue
        if not matches: continue
        m=matches[0]; user=state['auth_user'].get(m['user_id'])
        if not user: invalid.append(eid); continue
        if m['active'] and m['role']=='MECHANIC' and user['is_active']:
            out[eid]=(org,tech['id'])
    return out, sorted(invalid)

def graph_from_json(s):
    parsed=json.loads(s)
    for rows in parsed.values():
        for row in rows:
            if row.get('deleted_at') is not None: row['deleted_at']=dt.datetime.fromisoformat(row['deleted_at']).astimezone(dt.timezone.utc).isoformat()
    return {name:{row['id']:row for row in parsed[name]} for name in COLUMNS}

def apply(state, tx):
    # All rows in one COMMIT processed before evaluating eligibility. Test only.
    for op,name,old,new in tx['changes']:
        table=state[name]
        if op=='I': check(new['id'] not in table,'duplicate identity'); table[new['id']]=new
        elif op=='D': check(old['id'] in table,'missing delete identity'); del table[old['id']]
        elif op=='U':
            pk=old['id'] if old else new['id']; check(pk in table,'missing update identity'); del table[pk]
            check(new['id'] not in table,'duplicate update identity'); table[new['id']]=new
        else: raise AssertionError('unsupported operation')

def main(container, db):
    check(re.fullmatch(r'[0-9a-f]{64}',container) is not None and re.fullmatch(r'lc_capture_fixture_[a-z0-9_]+',db) is not None,'disposable parameters only')
    check(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','hosted fixture only')
    inspect=json.loads(sp.check_output(['docker','inspect',container],text=True))[0]
    expected=f"{os.environ['GITHUB_RUN_ID']}:{os.environ['GITHUB_RUN_ATTEMPT']}:capture"
    check(inspect['Config']['Labels'].get('lc.rating.audit')==expected and inspect['HostConfig']['NetworkMode']=='none' and not inspect['HostConfig'].get('Binds') and not inspect['HostConfig'].get('PortBindings'),'unsafe fixture container')
    base=['docker','exec','-i',container,'psql','-XAtq','-v','ON_ERROR_STOP=1','-U','postgres','-d',db]
    def sql(stmt): return sp.check_output(base,input=stmt+'\n',text=True).strip()
    def denied(stmt):
        r=sp.run(base,input='\\set VERBOSITY verbose\n'+stmt+'\n',text=True,capture_output=True)
        check(r.returncode!=0 and '42501' in r.stderr,'expected insufficient privilege')
    check(sql("SHOW wal_level;")=='logical','fixture wal_level')
    check(int(sql('SHOW max_slot_wal_keep_size;').rstrip('MB'))==64,'fixture retention cap')
    pub=', '.join('app.'+name+' ('+', '.join(cols)+')' for name,cols in COLUMNS.items())
    sql(f"CREATE PUBLICATION {PUBLICATION} FOR TABLE {pub} WITH (publish='insert, update, delete, truncate');")
    graph_query='SELECT json_build_object('+','.join("'"+name+"',coalesce((SELECT json_agg(row_to_json(q) ORDER BY q.id) FROM (SELECT "+','.join(cols)+" FROM app."+name+") q),'[]'::json)" for name,cols in COLUMNS.items())+');'
    repl=sp.Popen(['docker','exec','-i',container,'stdbuf','-oL','psql','-XAtq','-F','|','-v','ON_ERROR_STOP=1',f'dbname={db} user=postgres replication=database'],stdin=sp.PIPE,stdout=sp.PIPE,text=True)
    try:
        repl.stdin.write(f"CREATE_REPLICATION_SLOT {SLOT} LOGICAL pgoutput (SNAPSHOT 'export');\n"); repl.stdin.flush()
        check(select.select([repl.stdout],[],[],30)[0],'no exported snapshot response')
        parts=repl.stdout.readline().strip().split('|'); check(len(parts)==4 and parts[0]==SLOT and parts[3]=='pgoutput','invalid slot response')
        snap=parts[2]; check(re.fullmatch(r'[0-9A-Fa-f]+-[0-9A-Fa-f]+-[0-9]+',snap) is not None,'invalid snapshot name')
        # A committed write after the anchor must be absent from the imported snapshot, yet present in WAL.
        sql('SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=12 WHERE id=1;')
        snapshot=graph_from_json(sql(f"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET TRANSACTION SNAPSHOT '{snap}'; {graph_query} COMMIT;"))
        check(eligible(snapshot)==({1:(1,11),2:(2,21)},[]),'snapshot after anchor write leaked newer assignment')
        print('PGOUTPUT_EXPORTED_SNAPSHOT_ANCHOR_OK',flush=True)
    finally:
        repl.stdin.close(); repl.wait(timeout=10)
    # Different organizations: first DML begins before second, but commits after it.
    before_writers=dt.datetime.fromisoformat(sql('SELECT clock_timestamp();')).astimezone(dt.timezone.utc)
    proc=sp.Popen(base,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE,text=True)
    try:
        proc.stdin.write("SET application_name='lc_capture_first'; SET ROLE liftapp; BEGIN; UPDATE app.core_elevator SET assigned_technician_id=13 WHERE id=1; SELECT pg_sleep(6); COMMIT;\n"); proc.stdin.flush()
        for _ in range(50):
            if sql("SELECT count(*) FROM pg_stat_activity WHERE application_name='lc_capture_first' AND wait_event='PgSleep';")=='1': break
            time.sleep(.1)
        else: raise AssertionError('first write did not reach controlled wait')
        sql('SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=22 WHERE id=2;')
        second_return=dt.datetime.fromisoformat(sql('SELECT clock_timestamp();')).astimezone(dt.timezone.utc)
        proc.stdin.close(); check(proc.wait(timeout=15)==0,'first writer failed')
    finally:
        if proc.poll() is None: proc.kill(); proc.wait()
    sql("SET ROLE liftapp; BEGIN; UPDATE app.core_technician SET role='ROLLBACK_SENTINEL' WHERE id=13; ROLLBACK;")
    sql("SET ROLE liftapp; BEGIN; UPDATE app.auth_user SET is_active=false,password='PRIVATE_NEW_PASSWORD' WHERE id=13; UPDATE app.core_membership SET active=false WHERE technician_id=22; COMMIT;")
    sql("SET ROLE liftapp; BEGIN; UPDATE app.auth_user SET is_active=true WHERE id=13; UPDATE app.core_membership SET active=true WHERE technician_id=22; COMMIT;")
    sql("SET ROLE liftapp; UPDATE app.core_elevator SET assigned_technician_id=22 WHERE id=1;")
    sql("SET ROLE liftapp; BEGIN; UPDATE app.core_elevator SET assigned_technician_id=13 WHERE id=1; UPDATE app.core_building SET deleted_at='2027-01-02T00:00:00Z' WHERE id=2; COMMIT;")
    sql("SET ROLE liftapp; BEGIN; UPDATE app.core_elevator SET assigned_technician_id=NULL WHERE id=1; DELETE FROM app.core_membership WHERE technician_id=13; DELETE FROM app.core_technician WHERE id=13; DELETE FROM app.auth_user WHERE id=13; COMMIT;")
    denied('SET ROLE liftapp; SELECT * FROM lc_rating_history.generation;')
    denied('SET ROLE liftapp; INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES(1,\'Asia/Yakutsk\',clock_timestamp());')
    denied('SET ROLE liftapp; DELETE FROM lc_rating_history.exposure;')
    denied("SET ROLE liftapp; SELECT * FROM pg_logical_slot_peek_binary_changes('lc_rating_proof_slot',NULL,NULL,'proto_version','1','publication_names','lc_rating_proof_pub');")
    raw=sql(f"SELECT encode(data,'hex') FROM pg_logical_slot_peek_binary_changes('{SLOT}',NULL,NULL,'proto_version','1','publication_names','{PUBLICATION}');")
    messages=[bytes.fromhex(line) for line in raw.splitlines() if line]
    forbidden=(b'PASSWORD_NOT_IN_PUBLICATION',b'PRIVATE_NEW_PASSWORD',b'EMAIL_NOT_IN_PUBLICATION',b'NAME_NOT_IN_PUBLICATION',b'CONTACT_NOT_IN_PUBLICATION',b'NUMBER_NOT_IN_PUBLICATION',b'ROLLBACK_SENTINEL')
    check(all(not any(x in msg for x in forbidden) for msg in messages),'private/rolled-back data in decoded stream')
    transactions=decode(messages); check(len(transactions)>=8,'incomplete commit stream')
    times=[EPOCH+dt.timedelta(microseconds=t['time']) for t in transactions]
    check(before_writers<=times[1]<=second_return<times[2],'WAL commit timestamps do not match server-clock bounds')
    states=[]
    for tx in transactions:
        apply(snapshot,tx); states.append(eligible(snapshot))
    check(states[:3]==[({1:(1,12),2:(2,21)},[]),({1:(1,12),2:(2,22)},[]),({1:(1,13),2:(2,22)},[])],'commit order did not follow actual two-writer commit sequence')
    check(({},[]) in states,'atomic role batch not observed'); check(({},[1]) not in states,'unexpected second org loss during cross-tenant test')
    check(({2:(2,22)},[1]) in states,'cross-tenant mismatch must not score')
    check(snapshot==graph_from_json(sql(graph_query)),'reconstructed committed graph differs from actual scoped source')
    check(eligible(snapshot)==({},[]),'archive/delete did not remove exposure')
    print('PGOUTPUT_COMMIT_ORDER_ROLLBACK_SCOPE_OK',flush=True)
    print('PGOUTPUT_PRIVATE_COLUMN_ALLOWLIST_OK',flush=True)
    sql(f"SELECT pg_drop_replication_slot('{SLOT}'); DROP PUBLICATION {PUBLICATION};")
    check(sql(f"SELECT count(*) FROM pg_replication_slots WHERE slot_name='{SLOT}';")=='0','fixture slot retained')
    print('PGOUTPUT_FIXTURE_CLEANUP_OK',flush=True)

if __name__=='__main__':
    main(*sys.argv[1:])
