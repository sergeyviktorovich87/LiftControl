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
 const context={self:{location:{origin:'https://lift.example'},registration:{showNotification:async(title,options)=>{calls++;if(calls<=failShow)throw Error('OS temporarily unavailable');shown.push({title,...options});},getNotifications:async({tag}={})=>shown.filter(notice=>!tag||notice.tag===tag).map(notice=>({...notice,close:()=>closed.push(true)}))},addEventListener:(name,fn)=>handlers[name]=fn},clients:{matchAll:async()=>[],openWindow:async url=>opened.push(url)},URL,Response,AbortController,AbortSignal,atob,setTimeout,clearTimeout,fetch:async(url,options)=>{if(url==='/api/push/received/'){receipts.push(JSON.parse(options.body));return new Response('{}');}return network(url,options);}};
 vm.runInNewContext(source,context);
 const push=async data=>{let done;handlers.push({data:{json:()=>data},waitUntil:value=>done=value});return done;};
 return {push,handlers,shown,receipts,closed,opened,get calls(){return calls;}};
}
const pushData={organization_id:1,ticket_id:4,event_id:12,recipient_id:6,status:'NEW',kind:'created',priority:'NORMAL',title:'Новая заявка',body:'Закрытое описание',receipt_token:'signed-token'};
const currentTicket={status:'NEW',priority:'NORMAL',body:'Описание с сервера'};
test('shows the organization-local registration time before ticket details',async()=>{
 const p=pushWorker(async()=>Response.json({...currentTicket,registered_label:'Зарегистрирована: 19.12.2026 в 10:25'}));
 await p.push(pushData);
 assert.equal(p.shown[0].body,'Зарегистрирована: 19.12.2026 в 10:25\nОписание с сервера');
});
test('a received push is shown and confirmed even when IndexedDB is unavailable',async()=>{
 const p=pushWorker(async()=>Response.json(currentTicket));
 await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.shown[0].body,'Описание с сервера');assert.equal(p.receipts.length,1);
 await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.receipts.length,2,'Replays can recover a lost receipt without a second notification');
});
test('network failure produces a generic notification without exposing payload content',async()=>{
 const p=pushWorker(async()=>{throw Error('offline');});await p.push(pushData);assert.equal(p.shown.length,1);assert(!p.shown[0].body.includes('Закрытое'));assert.equal(p.shown[0].title,'Рабочая панель');assert.equal(p.receipts.length,0);
});
test('organization branding is shown only after authorized content fetch',async()=>{
 const branded={...pushData,organization_name:'Эверест'};
 const good=pushWorker(async()=>Response.json({...currentTicket,organization_name:'Эверест'}));
 await good.push(branded);assert.match(good.shown[0].body,/Эверест/);
 const expired=pushWorker(async()=>new Response('{}',{status:403}));
 await expired.push(branded);assert.equal(expired.shown[0].title,'Рабочая панель');assert(!expired.shown[0].body.includes('Закрытое'));
});
test('expired authentication shows only generic content; stale state is suppressed',async()=>{
 const unauthorized=pushWorker(async()=>new Response('{}',{status:403}));await unauthorized.push(pushData);assert.equal(unauthorized.shown.length,1);assert.equal(unauthorized.shown[0].title,'Рабочая панель');assert(!unauthorized.shown[0].body.includes('Закрытое'));assert.equal(unauthorized.receipts.length,0);
 const missing=pushWorker(async()=>new Response('{}',{status:404}));await missing.push(pushData);assert.equal(missing.shown.length,0);
 const stale=pushWorker(async()=>new Response(JSON.stringify({status:'DONE'})));await stale.push(pushData);assert.equal(stale.shown.length,0);assert.equal(stale.closed.length,0);
});
test('dedup cursor is committed after successful display, not before',async()=>{
 const p=pushWorker(async()=>Response.json(currentTicket),{failShow:1});await assert.rejects(p.push(pushData));assert.equal(p.receipts.length,0);await p.push(pushData);assert.equal(p.shown.length,1);assert.equal(p.calls,2);
});
test('concurrent duplicate events produce one notification',async()=>{
 const p=pushWorker(async()=>Response.json(currentTicket));await Promise.all([p.push(pushData),p.push(pushData)]);assert.equal(p.shown.length,1);
});
test('a burst keeps each ticket address, full description and accept action',async()=>{
 const details='Не закрываются двери. '.repeat(100)+'Кабина на третьем этаже.';
 const events=Array.from({length:20},(_,i)=>({...pushData,ticket_id:i+1,event_id:40+i,receipt_token:'signed-'+i}));
 const p=pushWorker(async url=>{
  const route=new URL(url,'https://lift.example');
  const id=Number(route.pathname.split('/')[4]);
  assert.equal(route.searchParams.get('event'),String(events[id-1].event_id));
  assert.equal(route.searchParams.get('recipient'),'6');
  return Response.json({...currentTicket,address:'Ленина, '+id,body:`Лифт 2\n${details}`,can_accept:true,updated_at:'stamp'});
 });
 await Promise.all(events.map(p.push));
 assert.equal(p.shown.length,20);
 assert.equal(new Set(p.shown.map(notice=>notice.tag)).size,20);
 assert.equal(p.receipts.length,20);
 for(const event of events){
  const notice=p.shown.find(item=>item.tag===`org-1-ticket-${event.ticket_id}`);
  assert.equal(notice.title,`Новая заявка · Ленина, ${event.ticket_id}`);
  assert.equal(notice.body,`Лифт 2\n${details}`);
  assert.equal(notice.actions[0].title,'Принять заявку');
 }
});
test('a retry replaces a generic ticket notification with full content',async()=>{
 let requests=0;
 const p=pushWorker(async()=>++requests<=2?new Response(null,{status:503}):
  Response.json({...currentTicket,can_accept:true,updated_at:'stamp'}));
 await p.push(pushData);
 assert.equal(p.receipts.length,0);
 await p.push(pushData);
 assert.equal(requests,3);
 assert.equal(p.shown[0].tag,p.shown[1].tag);
 assert.equal(p.shown[1].body,currentTicket.body);
 assert.equal(p.shown[1].actions[0].title,'Принять заявку');
 assert.equal(p.receipts.length,1);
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

test('ticket acceptance saves in the shade and offers opening the original ticket',async()=>{
 let update;
 const p=pushWorker(async(url,options)=>{
  if(url==='/api/push/action-session/?organization=1')return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST'){update={url,options};return Response.json({status:'IN_PROGRESS'});}
  return Response.json({...currentTicket,title:'Не открываются двери',address:'Ленина, 10',
   can_accept:true,updated_at:'stamp',accept_context:'ticket-scope'});
 });
 await p.push(pushData);
 const notice=p.shown[0];
 assert.match(notice.title,/Ленина, 10/);
 assert.equal(notice.actions.map(action=>action.title).join('|'),'Принять заявку|Открыть заявку');
 let done;
 p.handlers.notificationclick({action:'accept',notification:{...notice,close(){}},waitUntil:value=>done=value});await done;
 assert.equal(update.url,'/api/tickets/4/accept/');
 assert.equal(update.options.headers['X-CSRFToken'],'current');
 assert.deepEqual(JSON.parse(update.options.body),{push_context:{recipient:6,updated_at:'stamp',ticket_context:'ticket-scope'}});
 assert.equal(p.opened.length,0);
 assert.equal(p.shown[1].tag,notice.tag);
 assert.match(p.shown[1].body,/Принята в работу/);
 assert.equal(p.shown[1].actions.length,1);
 p.handlers.notificationclick({action:'open',notification:{...p.shown[1],close(){}},waitUntil:value=>done=value});await done;
 assert.deepEqual(p.opened,['/?organization=1&ticket=4#tickets']);
});

test('temporary accept failure keeps a retry button and never claims success early',async()=>{
 let writes=0;
 const p=pushWorker(async(url,options)=>{
  if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST')return ++writes===1?new Response(null,{status:503}):Response.json({status:'IN_PROGRESS'});
  return Response.json({...currentTicket,can_accept:true,updated_at:'stamp'});
 });
 await p.push(pushData);
 let done;
 p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:value=>done=value});await done;
 assert.equal(p.shown[1].actions[0].title,'Повторить принятие');
 assert.doesNotMatch(p.shown[1].body,/Принята в работу/);
 p.handlers.notificationclick({action:'accept',notification:{...p.shown[1],close(){}},waitUntil:value=>done=value});await done;
 assert.equal(writes,2);
 assert.match(p.shown[2].body,/Принята в работу/);
 assert.doesNotMatch(p.shown[2].body,/Сервер не подтвердил/);
 assert.equal(p.opened.length,0);
});

for(const generic of [false,true])for(const fail of [false,true]){
 test(`late accept ${fail?'retry':'success'} never replaces a newer ${generic?'generic':'detailed'} emergency push`,async()=>{
  let begin,finish;
  const started=new Promise(resolve=>begin=resolve);
  const response=new Promise(resolve=>finish=resolve);
  const p=pushWorker(async(url,options)=>{
   if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
   if(options.method==='POST'){begin();return response;}
   if(url.includes('event=13'))return generic
    ? new Response(null,{status:403})
    : Response.json({status:'IN_PROGRESS',priority:'ENTRAPMENT',body:'Люди в кабине',updated_at:'new'});
   return Response.json({...currentTicket,can_accept:true,updated_at:'old'});
  });
  await p.push(pushData);
  let done;
  p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:value=>done=value});
  await started;
  await p.push({...pushData,event_id:13,status:'IN_PROGRESS',kind:'escalated',priority:'ENTRAPMENT'});
  finish(fail?new Response(null,{status:503}):Response.json({status:'IN_PROGRESS'}));
  await done;
  assert.equal(p.shown.length,2);
  assert.equal(p.shown[1].data.event_id,13);
  assert.equal(p.shown[1].requireInteraction,true);
  assert.equal(p.receipts.length,generic?1:2);
  assert.equal(p.opened.length,0);
 });
}

test('duty entrapment offers both actions and cannot be changed from another account',async()=>{
 const p=pushWorker(async url=>url.startsWith('/api/me/')||url.startsWith('/api/push/action-session/')?Response.json({id:7,csrf:'new',organization_id:1}):
 Response.json({status:'NEW',priority:'ENTRAPMENT',can_accept:true,can_acknowledge_entrapment:true,updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT',recipient_id:6});
 const notice=p.shown[0];assert.equal(notice.actions[0].action,'accept');assert.equal(notice.actions[1].action,'acknowledge-entrapment');
 for(const {action} of notice.actions){
  let done;p.handlers.notificationclick({action,notification:{...notice,close(){}},waitUntil:value=>done=value});await done;
 }
 assert.equal(p.opened.length,2);
 assert.ok(p.opened.every(url=>url.includes('pushResult=review')));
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

test('blocked duty handover is urgent without an acceptance action',async()=>{
 const p=pushWorker(async()=>Response.json({id:28,read:false,urgent:true,
  title:'Застревание: требуется исполнитель',body:'Дежурство окончено',url:'/?organization=1&ticket=4#tickets'}));
 await p.push({target:'inbox',organization_id:1,inbox_id:28,event_id:28});
 assert.equal(p.shown[0].requireInteraction,true);
 assert.equal(p.shown[0].renotify,true);
 assert.deepEqual(Array.from(p.shown[0].actions,item=>item.action),['open']);
});

test('ticket notifications carry a self-contained PNG icon',async()=>{
 const p=pushWorker(async()=>Response.json(currentTicket));await p.push(pushData);
 const icon=p.shown[0].icon;
 assert.equal(icon.split(',')[0],'data:image/png;base64');
 assert.equal(Buffer.from(icon.split(',')[1],'base64').subarray(0,8).toString('hex'),'89504e470d0a1a0a');
});

test('older event cannot replace a visible temporarily generic alarm',async()=>{
 const p=pushWorker(async()=>new Response('{}',{status:403}));
 await p.push({...pushData,event_id:14,kind:'escalated',priority:'ENTRAPMENT'});
 await p.push(pushData);
 assert.equal(p.shown.length,1);
 assert.equal(p.shown[0].data.event_id,14);
 assert.equal(p.shown[0].requireInteraction,true);
 assert.equal(p.receipts.length,0);
});
test('private chat pushes display and route narrowly to both types of dialogue',async()=>{
 const valid=['#chat/private/111','#commissioning-chat/private/111'];
 for(const [suffix,accepted] of [...valid.map(x=>[x,true]),['#chat/private/0',false],['#chat/private/111/archive',false]]) {
  const url='/?organization=1'+suffix;
  const p=pushWorker(async()=>Response.json({id:28,title:'Новое сообщение',body:'Текст',url}));
  await p.push({organization_id:1,target:'inbox',event_id:28,inbox_id:28,receipt_token:'fake'});
  assert.equal(p.shown.length,Number(accepted));
  if(!accepted)continue;
  const notice=p.shown[0];assert.equal(notice.actions[0].title,'Открыть чат');
  let done;p.handlers.notificationclick({notification:{...notice,close:()=>{}},action:'open',waitUntil:x=>done=x});await done;
  assert.deepEqual(p.opened,[url]);
 }
});

for(const unavailable of [401,503])test(`urgent inbox push keeps urgency and waits for details after HTTP ${unavailable}`,async()=>{
 let status=unavailable;
 const p=pushWorker(async()=>new Response(JSON.stringify(status===200?{id:28,read:false,title:'Срочно',body:'Детали с защищённого API',url:'/?organization=1&ticket=4#tickets',urgent:true}:{}),{status}));
 const data={target:'inbox',organization_id:1,event_id:28,inbox_id:28,urgent:true,receipt_token:'signed'};
 await p.push(data);
 assert.equal(p.shown.length,1);
 assert.equal(p.shown[0].requireInteraction,true);
 assert.equal(p.shown[0].title,'Рабочая панель');
 assert.equal(p.shown[0].data.url,'/?organization=1#notifications');
 assert.equal(p.receipts.length,0);
 status=200;
 await p.push(data);
 assert.equal(p.shown.length,2);
 assert.equal(p.shown[1].tag,p.shown[0].tag,'replace the generic preview');
 assert.equal(p.shown[1].data.url,'/?organization=1&ticket=4#tickets');
 assert.match(p.shown[1].body,/Детали с защищённого API/);
 assert.equal(p.receipts.length,1);
 await p.push(data);
 assert.equal(p.shown.length,2,'no redisplay after successful authenticated notification');
 // Transport receipt can be re-posted if the prior attempt did not reach the server.
 assert.equal(p.receipts.length,2);
});

for(const unavailable of [401,503])test(`personal task falls back without acknowledging delivery after HTTP ${unavailable}`,async()=>{
 let status=unavailable;
 const p=pushWorker(async()=>new Response(JSON.stringify(status===200?{status:'NEW',title:'Проверить акт',can_accept:true,updated_at:'stamp'}:{}),{status}));
 const data={...pushData,target:'task',task_id:9,recipient_id:6};
 await p.push(data);
 assert.equal(p.shown.length,1);
 assert.equal(p.shown[0].title,'Рабочая панель');
 assert.doesNotMatch(p.shown[0].body,/Закрытое описание/);
 assert.equal(p.shown[0].actions[0].title,'К заданию');
 assert.equal(p.receipts.length,0);
 status=200;
 await p.push(data);
 assert.equal(p.shown.length,2);
 assert.equal(p.shown[1].tag,p.shown[0].tag);
 assert.match(p.shown[1].body,/Проверить акт/);
 assert.equal(p.shown[1].actions[0].title,'Принять задание');
 assert.equal(p.receipts.length,1);
 await p.push(data);
 assert.equal(p.shown.length,2);
});

test('automatically accepted duty ticket is shown once without obsolete accept command', async()=>{
 const p=pushWorker(async()=>Response.json({status:'IN_PROGRESS',priority:'NORMAL',
   body:'Заявка автоматически принята дежурным.',can_accept:false,accept_context:null,updated_at:'stamp'}));
 await p.push({...pushData,status:'IN_PROGRESS'});
 assert.equal(p.shown.length,1);
 assert.match(p.shown[0].body,/автоматически принята/);
 assert(!p.shown[0].actions.some(action=>action.action==='accept'));
 assert.equal(p.receipts.length,1);
});
