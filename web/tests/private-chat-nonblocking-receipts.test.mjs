import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {mergePrivateMessages,nextReceiptPage} from '../src/liveRecovery.mjs';

const source=readFileSync(new URL('../src/PrivateChat.jsx',import.meta.url),'utf8');
const body=source.split('function PrivateDialog(')[1].split('const refresh=useCallback(async()=>{')[1].split(' },[endpoint,request,errorHandler,isCurrent,user.id]);')[0];
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};
const ref=current=>({current});
test('private chat publishes new messages and polls again while an older read receipt waits',async()=>{
 const late=deferred(),calls=[];
 const mine={id:10,author:1,body:'Исходящее',read_at:null};
 const state={endpoint:'7/',user:{id:1},document:{hidden:false},pending:ref(false),accessGeneration:ref(0),cursor:ref(10),catchingUp:ref(false),rowsRef:ref([mine]),receiptScan:ref(0),receiptFlight:ref(null),nextReceiptPage,mergePrivateMessages,
  isCurrent:g=>g===state.accessGeneration.current,isDenied:e=>[401,403,404].includes(e.status),
  errorHandler:(_e,g)=>{if(state.isCurrent(g)){state.accessGeneration.current++;state.cursor.current=null;state.rowsRef.current=[];}},
  setRows:f=>{state.rowsRef.current=f(state.rowsRef.current);},setBefore(){},setDialog(){},setPeople(){},setError(){},
  request:async path=>{calls.push(path);if(path==='7/')return {dialog:{last_message:{id:newest}},participants:[]};if(path.endsWith('after=9'))return late.promise;if(path.endsWith('after=10'))return {messages:[{id:11,author:2}]};if(path.endsWith('after=11'))return {messages:[{id:12,author:2}]};throw Error(path);}};
 let newest=11;
 const refresh=Function(...Object.keys(state),'return async()=>{'+body+'}')(...Object.values(state));
 let poll=refresh();
 try{
  for(let i=0;i<8;i++)await Promise.resolve();
  assert.deepEqual(state.rowsRef.current.map(m=>m.id),[10,11]);
  assert.equal(state.cursor.current,11);
  newest=12;await refresh();
  assert.deepEqual(state.rowsRef.current.map(m=>m.id),[10,11,12]);
  assert.equal(calls.filter(p=>p.endsWith('after=9')).length,1);
  late.reject(Object.assign(Error('Нет доступа'),{status:403}));
  for(let i=0;i<8;i++)await Promise.resolve();
  assert.equal(state.cursor.current,null);
  assert.deepEqual(state.rowsRef.current,[]);
 }finally{late.resolve({messages:[mine]});await poll;}
});

test('server order stays stable and late snapshots cannot erase an observed read receipt',()=>{
 const rows=[{id:10,author:1,read_at:'2026-12-21T00:00:00Z'},{id:12,author:2}];
 const merged=mergePrivateMessages(rows,[{id:11,author:1},{id:10,author:1,read_at:null}]);
 assert.deepEqual(merged.map(m=>m.id),[10,11,12]);
 assert.equal(merged[0].read_at,rows[0].read_at);
 const update=mergePrivateMessages(merged,[{id:11,read_at:'2026-12-21T00:01:00Z'},{id:13,read_at:'2026-12-21T00:01:00Z'}],true);
 assert.deepEqual(update.map(m=>m.id),[10,11,12]);
 assert.equal(update[1].author,1);
 assert.ok(update[1].read_at);
});
