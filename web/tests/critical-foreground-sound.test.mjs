import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const read=path=>readFileSync(new URL(path,import.meta.url),'utf8');
const app=read('../src/notificationSounds.js');
const src=read('../../backend/static/web/service-worker.js');
const hook=app.slice(app.indexOf('  const reset='),app.indexOf('  navigator.serviceWorker?.addEventListener'));
const worker=src.slice(src.indexOf('async function foreground('),src.indexOf('function compact('))
 +src.slice(src.indexOf('function display('),src.indexOf('async function ticketPushContent('));
function fixture(){
 let requests=[],shown=[];
 const document={hidden:false},prefs={enabled:true,important:'alarm',volume:50};
 const view=Function('api','soundSettings','audio','document','user','playTone','record','navigator',
  'const abort={signal:{aborted:false}};let cursor=null,busy=false,soundEpoch=0;'+hook+';return {poll,respond,reset};')(
  ()=>new Promise(resolve=>requests.push(resolve)),()=>prefs,{state:'running'},document,
  {id:1,organization_id:2},()=>assert.fail('Bootstrap cannot play audio'),()=>{},{});
 class MessageChannel{
  constructor(){this.port1={close(){}};this.port2={postMessage:data=>this.port1.onmessage({data})};}
 }
 const clients={matchAll:async()=>[{postMessage:(data,ports)=>view.respond({data,ports})}]};
 const registration={getNotifications:async()=>[],showNotification:async(_title,props)=>shown.push(props)};
 const push=Function('clients','MessageChannel','queueDisplay','cursor','receipt','self','notificationActions','PUSH_ICON',
  worker+';return display;')(clients,MessageChannel,async(_key,fn)=>fn(),async()=>0,async()=>{}, {registration},()=>[],'test');
 return {view,prefs,requests,document,async display({critical=true,org=2}={}){
  await push('test',1,{organization_id:org},'Тестовая тревога','Текст','/#tickets',critical);
  return shown.at(-1);
 }};
}

test('critical system sound is retained until current foreground bootstrap succeeds',async()=>{
 const x=fixture();
 let system=await x.display();
 assert.equal(system.silent,false);
 assert.equal(system.requireInteraction,true);
 assert.deepEqual(system.vibrate,[600,120,600,120,600]);
 const obsolete=x.view.poll();
 x.view.reset();
 x.requests.shift()({after:18,events:[]});
 await obsolete;
 assert.equal((await x.display()).silent,false,'old-visibility response cannot claim readiness');
 const fresh=x.view.poll();
 assert.equal((await x.display()).silent,false);
 x.requests.shift()({after:19,events:[]});await fresh;
 assert.equal((await x.display()).silent,true);
 x.view.reset();
 assert.equal((await x.display()).silent,false);
 assert.equal((await x.display({critical:false})).silent,true,'ordinary handling is unchanged');
});

test('disabled important sound, zero volume and foreign organization cannot silence urgent tray',async()=>{
 const x=fixture(),poll=x.view.poll();x.requests.shift()({after:1,events:[]});await poll;
 x.prefs.important='off';
 assert.equal((await x.display()).silent,false);
 x.prefs.important='alarm';x.prefs.volume=0;
 assert.equal((await x.display()).silent,false);
 x.prefs.volume=50;x.prefs.enabled=false;
 assert.equal((await x.display()).silent,false);
 x.prefs.enabled=true;
 assert.equal((await x.display({org:3})).silent,false);
});
