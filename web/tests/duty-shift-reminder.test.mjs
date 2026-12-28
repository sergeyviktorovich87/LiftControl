import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../../backend/static/web/service-worker.js',import.meta.url),'utf8');
const item={id:2,url:'/?organization=1#duty',title:'Подтвердите выход на связь',duty_context:{recipient:8,shift_id:3,inbox_id:2,updated_at:'2026-12-26T00:00:00Z'}};
function fixture({recipient=8,denied=false,expired=false}={}){
 const events={},shown=[],requests=[],opened=[];
 const ctx={URL,AbortController,setTimeout,clearTimeout,Date:{now:()=>expired?120000:100000},fetch:async(url,opts)=>{
  requests.push([url,opts]);if(url.includes('/inbox/'))return {ok:!denied,status:denied?403:200,json:async()=>item};
  if(url.includes('/me/'))return {ok:true,status:200,json:async()=>({id:recipient,organization_id:1,csrf:'test'})};
  return {ok:true,status:200};
 },clients:{matchAll:async()=>[],openWindow:async url=>opened.push(url)},self:{location:{origin:'https://test.invalid'},addEventListener:(key,handler)=>events[key]=handler,
 registration:{getNotifications:async()=>[],showNotification:async(...data)=>{shown.push(data);}}}};
 vm.runInNewContext(source,ctx);
 const fire=(name,event)=>new Promise((resolve,reject)=>events[name]({...event,waitUntil:p=>p.then(resolve,reject)}));
 return {shown,requests,opened,push:()=>fire('push',{data:{json:()=>({target:'duty-shift-reminder',organization_id:1,event_id:2,inbox_id:2,reminder_until:120})}}),
  click:action=>fire('notificationclick',{action,notification:{data:shown[0][1].data,close(){}}})};
}
test('only authorized hydrated duty notification renders and exact action accepts',async()=>{
 const x=fixture();await x.push();assert.equal(x.shown.length,1);assert.equal(x.shown[0][1].actions[0].title,'Подтвердить связь');
 await x.click('accept-duty');const request=x.requests.find(([url])=>url==='/api/duty/3/acknowledge/');assert.ok(request);assert.deepEqual(JSON.parse(request[1].body).push_context,item.duty_context);assert.match(x.opened[0],/pushResult=duty-accepted/);
});
test('wrong login cannot post; ordinary click only opens schedule; denied/expired do not display',async()=>{
 const x=fixture({recipient:9});await x.push();await x.click('accept-duty');assert.equal(x.requests.length,2);assert.match(x.opened[0],/pushResult=review/);
 const y=fixture();await y.push();await y.click('open');assert.equal(y.requests.length,1);assert.equal(y.opened[0],item.url);
 for(const opts of [{denied:true},{expired:true}]){const z=fixture(opts);await z.push();assert.equal(z.shown.length,0);}
});
