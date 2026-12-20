import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const source=readFileSync(new URL('../../backend/static/web/service-worker.js',import.meta.url),'utf8');

function fixture(response){
 const events={},shown=[];let calls=0,now=100000;
 const ctx={URL,AbortController,setTimeout,clearTimeout,Date:{now:()=>now},fetch:async()=>{
  calls++;if(response instanceof Error)throw response;return response;
 },clients:{matchAll:async()=>[]},self:{location:{origin:'https://test.invalid'},addEventListener:(key,handler)=>events[key]=handler,
 registration:{getNotifications:async()=>[],showNotification:async(...data)=>{shown.push(data);}}}};
 vm.runInNewContext(source,ctx);
 const push=data=>new Promise((resolve,reject)=>events.push({data:{json:()=>data},waitUntil:p=>p.then(resolve,reject)}));
 return {push,shown,calls:()=>calls,advance:x=>{now=x;}};
}

const reminder={target:'open-ticket-reminder',organization_id:1,event_id:2,inbox_id:2,reminder_until:120};
const valid={ok:true,status:200,json:async()=>({id:2,url:'/?organization=1#tickets/open-mine',title:'Current reminder'})};

test('a late push is discarded before reading content',async()=>{
 const x=fixture(valid);x.advance(120000);await x.push(reminder);
 assert.equal(x.calls(),0);assert.equal(x.shown.length,0);
});
test('offline, unauthenticated and denied reminder do not fall back, inbox still does',async()=>{
 for(const error of [new Error('offline'),{ok:false,status:401},{ok:false,status:403},{ok:false,status:503}]){
  const x=fixture(error);await x.push(reminder);
  assert.equal(x.shown.length,0);
  await x.push({...reminder,target:'inbox',urgent:true});
  assert.equal(x.shown.length,1);
 }
});
test('only a current authorized reminder displays, including delayed authoritative response expiry',async()=>{
 const x=fixture(valid);await x.push(reminder);
 assert.equal(x.shown.length,1);
 const y=fixture({...valid,json:async()=>{y.advance(120000);return valid.json();}});
 await y.push(reminder);assert.equal(y.shown.length,0);
});
