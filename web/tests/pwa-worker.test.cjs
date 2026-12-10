const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../../backend/static/web/service-worker.js'),'utf8');
function worker(fetch){
 const handlers={};
 vm.runInNewContext(source,{self:{location:{origin:'https://lift.example'},addEventListener:(name,fn)=>handlers[name]=fn},URL,Response,fetch});
 return handlers;
}
function dispatch(handlers,pathname,method='GET',mode='navigate',origin='https://lift.example'){
 let promise;
 handlers.fetch({request:{url:origin+pathname,method,mode},respondWith:value=>promise=value});
 return promise;
}
test('offline home displays a non-cached offline page',async()=>{
 const handlers=worker(async()=>{throw Error('offline');});
 const response=await dispatch(handlers,'/?organization=5');
 assert.equal(response.status,503);
 assert.equal(response.headers.get('cache-control'),'no-store');
 assert.match(await response.text(),/Нет связи с сервером/);
 assert.equal(typeof handlers.push,'function');
});
test('online navigation uses the network and preserves server response',async()=>{
 const handlers=worker(async(request,options)=>{assert.equal(options.cache,'no-store');return new Response('fresh',{status:200});});
 assert.equal(await (await dispatch(handlers,'/')).text(),'fresh');
});
test('API, files, cross-origin and mutations are not intercepted',()=>{
 const handlers=worker(()=>{throw Error('unexpected fetch');});
 for(const args of [['/api/tickets/'],['/media/x.pdf'],['/static/web/assets/app.js'],['/login/','POST'],['/','GET','cors'],['/','GET','navigate','https://other.example']]){
  assert.equal(dispatch(handlers,...args),undefined);
 }
});

function pushWorker(network,{failShow=0}={}){
 const handlers={},shown=[],receipts=[],closed=[],opened=[];let calls=0;
 const context={self:{location:{origin:'https://lift.example'},registration:{showNotification:async(title,options)=>{calls++;if(calls<=failShow)throw Error('OS temporarily unavailable');shown.push({title,...options});},getNotifications:async()=>[{close:()=>closed.push(true)}]},addEventListener:(name,fn)=>handlers[name]=fn},clients:{matchAll:async()=>[],openWindow:async url=>opened.push(url)},URL,Response,AbortController,AbortSignal,atob,setTimeout,clearTimeout,fetch:async(url,options)=>{if(url==='/api/push/received/'){receipts.push(JSON.parse(options.body));return new Response('{}');}return network(url,options);}};
 vm.runInNewContext(source,context);
 const push=async data=>{let done;handlers.push({data:{json:()=>data},waitUntil:value=>done=value});return done;};
 return {push,handlers,shown,receipts,closed,opened,get calls(){return calls;}};
}
const pushData={organization_id:1,ticket_id:4,event_id:12,status:'NEW',kind:'created',priority:'NORMAL',title:'Новая заявка',body:'Закрытое описание',receipt_token:'signed-token'};
test('a received push is shown and confirmed even when IndexedDB is unavailable',async()=>{
 const p=pushWorker(async()=>new Response(JSON.stringify({status:'NEW',priority:'NORMAL'})));
 await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.shown[0].body,'Закрытое описание');assert.equal(p.receipts.length,1);
 await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.receipts.length,2,'Replays can recover a lost receipt without a second notification');
});
test('network failure produces a generic notification without exposing payload content',async()=>{
 const p=pushWorker(async()=>{throw Error('offline');});await p.push(pushData);assert.equal(p.shown.length,1);assert(!p.shown[0].body.includes('Закрытое'));assert.equal(p.shown[0].title,'Рабочая панель');
});
test('organization branding is shown only after authorized content fetch',async()=>{
 const branded={...pushData,organization_name:'Эверест'};
 const good=pushWorker(async()=>new Response(JSON.stringify({status:'NEW',priority:'NORMAL'})));
 await good.push(branded);assert.match(good.shown[0].body,/Эверест/);
 const expired=pushWorker(async()=>new Response('{}',{status:403}));
 await expired.push(branded);assert.equal(expired.shown[0].title,'Рабочая панель');assert(!expired.shown[0].body.includes('Закрытое'));
});
test('expired authentication shows only generic content; stale state is suppressed',async()=>{
 const unauthorized=pushWorker(async()=>new Response('{}',{status:403}));await unauthorized.push(pushData);assert.equal(unauthorized.shown.length,1);assert.equal(unauthorized.shown[0].title,'Рабочая панель');assert(!unauthorized.shown[0].body.includes('Закрытое'));
 const missing=pushWorker(async()=>new Response('{}',{status:404}));await missing.push(pushData);assert.equal(missing.shown.length,0);
 const stale=pushWorker(async()=>new Response(JSON.stringify({status:'DONE'})));await stale.push(pushData);assert.equal(stale.shown.length,0);assert.equal(stale.closed.length,0);
});
test('dedup cursor is committed after successful display, not before',async()=>{
 const p=pushWorker(async()=>new Response(JSON.stringify({status:'NEW'})),{failShow:1});await assert.rejects(p.push(pushData));assert.equal(p.receipts.length,0);await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.calls,2);
});
test('concurrent duplicate events produce one notification',async()=>{
 const p=pushWorker(async()=>new Response(JSON.stringify({status:'NEW'})));await Promise.all([p.push(pushData),p.push(pushData)]);assert.equal(p.shown.length,1);
});
test('chat and commissioning inbox pushes use authenticated current content',async()=>{
 const p=pushWorker(async url=>{assert.match(url,/\/api\/push\/inbox\/18/);return new Response(JSON.stringify({id:18,read:false,title:'Чат наладчиков',body:'Новая запись',url:'/?organization=1#commissioning-chat'}));});await p.push({target:'inbox',organization_id:1,inbox_id:18,event_id:18});assert.equal(p.shown[0].title,'Чат наладчиков · Новая запись');assert.equal(p.shown[0].data.url,'/?organization=1#commissioning-chat');
});
test('notification click cannot navigate to another origin',async()=>{
 const p=pushWorker(async()=>new Response('{}'));let done;p.handlers.notificationclick({notification:{close(){},data:{url:'https://evil.example/'}},waitUntil:value=>done=value});await done;assert.deepEqual(p.opened,['/#notifications']);
});

test('subscription rotation re-registers with current account and CSRF while app is closed',async()=>{
 let saved;const publicKey=Buffer.alloc(65,4).toString('base64url');
 const p=pushWorker(async(url,options)=>{if(url==='/api/push/public-key/')return new Response(JSON.stringify({enabled:true,public_key:publicKey}));if(url==='/api/me/')return new Response(JSON.stringify({id:3,organization_id:2,csrf:'csrf-current'}));if(url==='/api/push/subscription/'){saved={body:JSON.parse(options.body),headers:options.headers};return new Response('{}');}throw Error('unexpected path');});
 let done;p.handlers.pushsubscriptionchange({newSubscription:{toJSON:()=>({endpoint:'https://fcm.googleapis.com/fcm/send/new'})},waitUntil:value=>done=value});await done;assert.equal(saved.body.expected_user,3);assert.equal(saved.headers['X-CSRFToken'],'csrf-current');assert.equal(saved.headers['X-Organization-ID'],'2');
});

test('stale event cannot hide a newer state or claim it was shown',async()=>{
 const p=pushWorker(async()=>new Response(JSON.stringify({status:'IN_PROGRESS',priority:'NORMAL'})));
 await p.push({...pushData,event_id:20,status:'IN_PROGRESS',kind:'accepted'});
 await p.push({...pushData,event_id:19});
 await p.push({...pushData,event_id:18,status:'IN_PROGRESS',kind:'accepted'});
 assert.equal(p.shown.length,1);assert.equal(p.closed.length,0);assert.equal(p.receipts.length,1);
});

test('release followed by repair suppresses old entrapment at the same status',async()=>{
 const p=pushWorker(async()=>new Response(JSON.stringify({status:'NEW',priority:'NORMAL'})));
 await p.push({...pushData,priority:'ENTRAPMENT',title:'Люди в кабине'});
 assert.equal(p.shown.length,0);assert.equal(p.receipts.length,0);
});

test('ticket action binds the click to the current recipient, organization and item version',async()=>{
 let update;
 const p=pushWorker(async(url,options)=>{
  if(url==='/api/me/?organization=1')return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST'){update={url,options};return Response.json({status:'IN_PROGRESS'});}
  return Response.json({status:'NEW',title:'Не открываются двери',address:'Ленина, 10',can_accept:true,updated_at:'stamp'});
 });
 await p.push({...pushData,recipient_id:6});
 const notice=p.shown[0];assert.match(notice.title,/Ленина, 10/);assert.equal(notice.actions[0].action,'accept');
 let done;p.handlers.notificationclick({action:'accept',notification:{...notice,close(){}},waitUntil:value=>done=value});await done;
 assert.equal(update.url,'/api/tickets/4/accept/');assert.equal(update.options.headers['X-CSRFToken'],'current');
 assert.deepEqual(JSON.parse(update.options.body),{push_context:{recipient:6,updated_at:'stamp'}});
 assert.match(p.opened[0],/pushResult=accepted/);
});
test('duty acknowledgement takes precedence and cannot be applied from another account',async()=>{
 const p=pushWorker(async url=>url.startsWith('/api/me/')?Response.json({id:7,csrf:'new',organization_id:1}):
 Response.json({status:'NEW',priority:'ENTRAPMENT',can_accept:true,can_acknowledge_entrapment:true,updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT',recipient_id:6});
 const notice=p.shown[0];assert.equal(notice.actions[0].action,'acknowledge-entrapment');
 let done;p.handlers.notificationclick({action:notice.actions[0].action,notification:{...notice,close(){}},waitUntil:value=>done=value});await done;
 assert.match(p.opened[0],/pushResult=review/);
});
test('only an assigned personal task offers acceptance',async()=>{
 for(const allowed of [false,true]){
  const p=pushWorker(async()=>Response.json({status:'NEW',can_accept:allowed,updated_at:'stamp'}));
  await p.push({...pushData,target:'task',task_id:9,recipient_id:6});
  assert.equal(p.shown[0].actions[0].title,allowed?'Принять задание':'К заданию');
 }
});

test('visible app entry and resume clear all tray notifications, backgrounding preserves them',async()=>{
 const {bindTrayCleanup}=await import('../src/notificationTray.js');
 const page=new EventTarget(),tab=new EventTarget(),closed=[],log=[];
 let pending=['ticket','chat','other-company'];
 const workers={getRegistration:async()=>({getNotifications:async()=>pending.map(id=>({close:()=>closed.push(id)}))})};
 page.visibilityState='visible';bindTrayCleanup(page,tab,workers,(...args)=>log.push(args));
 await new Promise(setImmediate);assert.deepEqual(closed,pending);
 page.visibilityState='hidden';pending=['task'];page.dispatchEvent(new Event('visibilitychange'));await new Promise(setImmediate);
 assert.equal(closed.length,3);
 page.visibilityState='visible';page.dispatchEvent(new Event('visibilitychange'));await new Promise(setImmediate);
 assert.equal(closed[3],'task');assert.equal(log.length,2);
});
