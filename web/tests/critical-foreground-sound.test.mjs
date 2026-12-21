import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const src=readFileSync(new URL('../../backend/static/web/service-worker.js',import.meta.url),'utf8');
const worker=src.slice(src.indexOf('async function foreground('),src.indexOf('function compact('))
 +src.slice(src.indexOf('function display('),src.indexOf('async function ticketPushContent('));
function fixture(reply){
 let calls=0,visible=true,shown;
 class MessageChannel{
  constructor(){this.port1={close(){}};this.port2={postMessage:data=>this.port1.onmessage({data})};}
 }
 const clients={matchAll:async()=>[{postMessage:(_data,ports)=>{
  calls++;ports[0].postMessage(reply);visible=false;
 }}]};
 const registration={getNotifications:async()=>[],showNotification:async(_title,props)=>{shown=props;}};
 const push=Function('clients','MessageChannel','queueDisplay','cursor','receipt','self','notificationActions','PUSH_ICON',
  worker+';return display;')(clients,MessageChannel,async(_key,fn)=>fn(),async()=>0,async()=>{}, {registration},()=>[],'test');
 return async critical=>{
  await push('test',1,{organization_id:2},'Тестовая тревога','Текст','/#tickets',critical);
  return {calls,visible,shown};
 };
}
test('critical tray alert remains audible if an initialized foreground tab would hide as soon as it answers',async()=>{
 const display=fixture({active:true,criticalReady:true});
 const ordinary=await display(false);
 assert.equal(ordinary.calls,1);
 assert.equal(ordinary.visible,false,'the foreground disappears after replying');
 assert.equal(ordinary.shown.silent,true,'ordinary handoff is unchanged');
 const critical=await display(true);
 assert.equal(critical.shown.silent,false);
 assert.equal(critical.calls,1,'critical never depends on the foreground handshake');
 assert.equal(critical.shown.requireInteraction,true);
 assert.deepEqual(critical.shown.vibrate,[600,120,600,120,600]);
});
test('critical system sound does not depend on old or new page protocol',async()=>{
 for(const reply of [{active:true},{active:true,criticalReady:false},{active:false,criticalReady:true},{}]){
  const {shown,calls}=await fixture(reply)(true);
  assert.equal(shown.silent,false);
  assert.equal(calls,0);
 }
});
