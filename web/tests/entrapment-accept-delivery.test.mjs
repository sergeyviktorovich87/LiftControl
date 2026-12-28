import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const source=readFileSync(new URL('../../backend/static/web/service-worker.js',import.meta.url),'utf8');

function fixture({acceptedStatus=404, alarmStatus=200}={}){
 const events={},shown=[],displayed=new Map();
 const details={status:'IN_PROGRESS',priority:'ENTRAPMENT',active_entrapment_alarm:true,
                updated_at:'2026-12-01T10:00:00+00:00',can_accept:false,can_acknowledge_entrapment:true};
 const ctx={URL,AbortController,setTimeout,clearTimeout,fetch:async(url)=>{
  const id=new URL(url,'https://test.invalid').searchParams.get('event');
  const status=id==='11'?acceptedStatus:alarmStatus;
  return {ok:status===200,status,json:async()=>details};
 },clients:{matchAll:async()=>[]},self:{location:{origin:'https://test.invalid'},
 addEventListener:(key,handler)=>events[key]=handler,
 registration:{getNotifications:async({tag})=>displayed.has(tag)?[displayed.get(tag)]:[],
 showNotification:async(title,options)=>{shown.push({title,options});displayed.set(options.tag,options);}}}};
 vm.runInNewContext(source,ctx);
 const push=data=>new Promise((resolve,reject)=>events.push({data:{json:()=>data},waitUntil:p=>p.then(resolve,reject)}));
 return {push,shown};
}

const pending={organization_id:1,ticket_id:4,recipient_id:7,event_id:10,kind:'created',
               priority:'ENTRAPMENT',status:'NEW'};
const accepted={...pending,event_id:11,kind:'accepted',status:'IN_PROGRESS'};

for (const kind of ['created','reassigned','escalated']) test(`delayed acceptance does not mask or replace a still-current ${kind} entrapment`,async()=>{
 const alarm={...pending,kind};
 for(const queue of [[accepted,alarm],[alarm,accepted]]){
  for(const acceptedStatus of [404,503]){
   const x=fixture({acceptedStatus});
   for(const event of queue)await x.push(event);
   assert.equal(x.shown.length,1);
   const item=x.shown[0];
   assert.equal(item.options.data.event_id,10);
   assert.equal(item.options.requireInteraction,true);
   const commands=Array.from(item.options.actions,action=>action.action);
   assert.ok(commands.includes('acknowledge-entrapment'));
   assert.ok(!commands.includes('accept'),'actions reflect the current ticket');
  }
 }
});

for (const kind of ['created','reassigned','escalated']) test(`server-stale ${kind} entrapment is not restored after acceptance`,async()=>{
 const x=fixture({alarmStatus:404});
 await x.push(accepted);
 await x.push({...pending,kind});
 assert.equal(x.shown.length,0);
});
