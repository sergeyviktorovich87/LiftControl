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
 const handlers={},shown=[],receipts=[],closed=[],opened=[],visible=new Map();let calls=0;
 const context={self:{location:{origin:'https://lift.example'},registration:{showNotification:async(title,options)=>{calls++;if(calls<=failShow)throw Error('OS temporarily unavailable');const notice={title,...options};shown.push(notice);visible.set(notice.tag,notice);},getNotifications:async({tag}={})=>Array.from(visible.values()).filter(notice=>!tag||notice.tag===tag).map(notice=>({...notice,close:()=>{closed.push(notice.tag);visible.delete(notice.tag);}}))},addEventListener:(name,fn)=>handlers[name]=fn},clients:{matchAll:async()=>[],openWindow:async url=>opened.push(url)},URL,Response,AbortController,AbortSignal,atob,setTimeout,clearTimeout,fetch:async(url,options)=>{if(url==='/api/push/received/'){receipts.push(JSON.parse(options.body));return new Response('{}');}return network(url,options);}};
 vm.runInNewContext(source,context);
 const push=async data=>{let done;handlers.push({data:{json:()=>data},waitUntil:value=>done=value});return done;};
 return {push,handlers,shown,receipts,closed,opened,visible,get calls(){return calls;}};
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
 assert.equal(p.shown[1].title,'🟢 В работе');assert.equal(p.shown[1].body,currentTicket.body);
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
 assert.equal(p.shown[2].title,'🟢 В работе');assert.equal(p.shown[2].body,currentTicket.body);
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

test('entry, focus and resume preserve exact ticket tags across organizations; clear only other tray items',async()=>{
 const {bindTrayCleanup}=await import('../src/notificationTray.js');
 const page=new EventTarget(),tab=new EventTarget(),closed=[],log=[];
 // A legacy ticket lacks a recipient marker; an emergency still needs ACK.
 // Exact stable tags alone suffice: page focus is not an authoritative ticket state change.
 const tickets=[{tag:'org-1-ticket-4',requireInteraction:true,data:{commands:[{name:'acknowledge-entrapment'}]}},{tag:'org-2-ticket-7',data:{recipient_id:99}}];
 let pending=[...tickets,{tag:'org-1-inbox-10'},{tag:'org-2-task-11'},{tag:'liftcontrol-test'},{tag:'org-1-ticket-4-extra'},{tag:'org-0-ticket-1'}];
 const workers={getRegistration:async()=>({getNotifications:async()=>pending.map(item=>({...item,close:()=>closed.push(item.tag)}))})};
 page.visibilityState='visible';bindTrayCleanup(page,tab,workers,(...args)=>log.push(args));
 await new Promise(setImmediate);assert.deepEqual(closed,pending.slice(2).map(item=>item.tag));assert.deepEqual(log,[['pwa','tray_cleared',5]]);
 pending=tickets;tab.dispatchEvent(new Event('focus'));await new Promise(setImmediate);
 assert.equal(closed.length,5);assert.equal(log.length,1);
 page.visibilityState='hidden';pending=[...tickets,{tag:'org-1-task-12'}];page.dispatchEvent(new Event('visibilitychange'));await new Promise(setImmediate);
 assert.equal(closed.length,5);
 page.visibilityState='visible';page.dispatchEvent(new Event('visibilitychange'));await new Promise(setImmediate);
 assert.equal(closed[5],'org-1-task-12');assert.deepEqual(log[1],['pwa','tray_cleared',1]);
});

test('confirmed profile keeps only ticket notices of same recipient still authorized across organizations, logout clears all',async()=>{
 const {createTraySessionCleanup}=await import('../src/notificationTray.js');
 const closed=[],log=[];
 let shown=[{tag:'org-1-ticket-4',data:{recipient_id:6},requireInteraction:true},{tag:'org-2-ticket-7',data:{recipient_id:6}},{tag:'org-2-ticket-8',data:{recipient_id:99}},{tag:'org-3-ticket-9',data:{recipient_id:6}},{tag:'org-1-ticket-10'},{tag:'org-4-ticket-11',data:{recipient_id:6}},{tag:'org-2-inbox-2'}];
 const workers={getRegistration:async()=>({getNotifications:async()=>shown.map(n=>({...n,close:()=>{closed.push(n.tag);shown=shown.filter(x=>x!==n);}}))})};
 const reconcile=createTraySessionCleanup(workers,(...args)=>log.push(args));
 // Unknown state is not confirmed logout and is a no-op.
 await reconcile(undefined);assert.deepEqual(closed,[]);
 await reconcile({id:6,organization_id:1,role:'MECHANIC',organizations:[{id:1,role:'MECHANIC'},{id:2,role:'ADMIN'},{id:4,role:'ADJUSTER'}]});
 assert.deepEqual(closed,['org-2-ticket-8','org-3-ticket-9','org-1-ticket-10','org-4-ticket-11']);
 assert.deepEqual(shown.map(x=>x.tag),['org-1-ticket-4','org-2-ticket-7','org-2-inbox-2']);
 await reconcile(null);assert.equal(shown.length,0);assert.deepEqual(log,[['pwa','tray_session_cleared',4],['pwa','tray_session_cleared',3]]);
});
test('older asynchronous tray session cleanup cannot close notices for a newer confirmed account',async()=>{
 const {createTraySessionCleanup}=await import('../src/notificationTray.js');let finish;
 const slow=new Promise(resolve=>finish=resolve),closed=[];
 const notice={tag:'org-1-ticket-4',data:{recipient_id:9},close:()=>closed.push(true)};
 let calls=0;const workers={getRegistration:async()=>({getNotifications:()=>++calls===1?slow:Promise.resolve([notice])})};
 const reconcile=createTraySessionCleanup(workers,()=>{});const old=reconcile({id:6,organization_id:1,role:'MECHANIC'});
 await new Promise(setImmediate);await reconcile({id:9,organization_id:1,role:'MECHANIC'});finish([notice]);await old;
 assert.deepEqual(closed,[]);
});

test('stalled OS tray query cannot hold confirmed logout or later close a new account notice',async()=>{
 const {createTraySessionCleanup}=await import('../src/notificationTray.js');let finish;
 const stalled=new Promise(resolve=>finish=resolve),closed=[],log=[];
 const reconcile=createTraySessionCleanup({getRegistration:async()=>({getNotifications:()=>stalled})},(...args)=>log.push(args),{timeout:10});
 await reconcile(null);assert.deepEqual(log,[['pwa','tray_session_clear','unavailable']]);
 finish([{tag:'org-1-ticket-4',data:{recipient_id:9},close:()=>closed.push(true)}]);await new Promise(setImmediate);assert.deepEqual(closed,[]);
});


test('blocked duty handover is urgent without an acceptance action',async()=>{
 const p=pushWorker(async()=>Response.json({id:28,read:false,urgent:true,
  title:'Застревание: требуется исполнитель',body:'Дежурство окончено',url:'/?organization=1&ticket=4#tickets'}));
 await p.push({target:'inbox',organization_id:1,inbox_id:28,event_id:28});
 assert.equal(p.shown[0].requireInteraction,true);
 assert.equal(p.shown[0].renotify,true);
 assert.deepEqual(Array.from(p.shown[0].actions,item=>item.action),['open']);
});

test('ticket notifications omit optional large artwork; non-ticket icon retained',async()=>{
 const p=pushWorker(async()=>Response.json(currentTicket));await p.push(pushData);
 assert.equal(p.shown[0].icon,undefined);assert.equal(p.shown[0].image,undefined);
 const inbox=pushWorker(async()=>Response.json({id:28,title:'Чат',body:'Текст',url:'/?organization=1#chat'}));
 await inbox.push({target:'inbox',organization_id:1,event_id:28,inbox_id:28});
 const icon=inbox.shown[0].icon;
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


test('authorized presentation is used without reassembling or duplicating address',async()=>{
 const p=pushWorker(async()=>Response.json({...currentTicket,address:'Ленина, 10',notification_title:'Новая заявка · Ленина, 10',notification_body:'Подъезд 2 · Лифт 21\nДвери не закрываются',can_accept:true,updated_at:'stamp'}));
 await p.push(pushData);const n=p.shown[0];assert.equal(n.title,'Новая заявка · Ленина, 10');assert.equal(n.body,'Подъезд 2 · Лифт 21\nДвери не закрываются');assert.deepEqual(Array.from(n.actions,a=>a.action),['accept','open']);
});
test('pending emergency ACK survives accepting in the tray with fresh context',async()=>{
 const p=pushWorker(async(url,options)=>{
  if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST')return Response.json({status:'IN_PROGRESS',priority:'ENTRAPMENT',entrapment_acknowledged:false,can_acknowledge_entrapment:true,updated_at:'new'});
  return Response.json({status:'NEW',priority:'ENTRAPMENT',can_accept:true,can_acknowledge_entrapment:true,can_call:true,updated_at:'old'});
 });await p.push({...pushData,priority:'ENTRAPMENT'});
 assert.deepEqual(Array.from(p.shown[0].actions,x=>x.action),['accept','acknowledge-entrapment']);
 let done;p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:v=>done=v});await done;
 const n=p.shown[1];assert.equal(n.title,'🔴 Застряли люди');assert.equal(n.tag,p.shown[0].tag);assert.equal(n.requireInteraction,true);assert.equal(n.silent,false);assert.equal(n.renotify,true);assert.match(n.body,/Подтверждение вызова не получено/);assert.equal(n.data.commands[0].updated_at,'new');assert.equal(n.actions[0].action,'acknowledge-entrapment');assert.equal(n.icon,undefined);
});
test('unconfirmed response state never claims acceptance and retains pending alarm',async()=>{
 const p=pushWorker(async(url,options)=>{
  if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST')return Response.json({status:'NEW'});
  return Response.json({status:'NEW',priority:'ENTRAPMENT',can_accept:true,can_acknowledge_entrapment:true,updated_at:'stamp'});
 });await p.push({...pushData,priority:'ENTRAPMENT'});let done;p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:v=>done=v});await done;
 assert.match(p.shown[1].body,/Сервер не подтвердил/);assert.doesNotMatch(p.shown[1].body,/Принята в работу/);assert.deepEqual(Array.from(p.shown[1].actions,x=>x.action),['accept','acknowledge-entrapment']);assert.equal(p.shown[1].requireInteraction,true);
});
for(const recipientMatches of [true,false])test(`call shortcut opens only an authenticated ticket, matching account=${recipientMatches}`,async()=>{
 const p=pushWorker(async url=>url.startsWith('/api/push/action-session/')?Response.json({id:recipientMatches?6:9,organization_id:1,csrf:'token'}):Response.json({status:'NEW',priority:'ENTRAPMENT',can_accept:true,can_acknowledge_entrapment:false,can_call:true,contact_phone:'+70000000000',updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT'});const n=p.shown[0];assert.deepEqual(Array.from(n.actions,x=>x.action),['accept','call']);assert.doesNotMatch(JSON.stringify(n),/70000000000/);
 let done;p.handlers.notificationclick({action:'call',notification:{...n,close(){}},waitUntil:v=>done=v});await done;
 assert.deepEqual(p.opened,[`/?organization=1&ticket=4${recipientMatches?'&pushCall=1':''}#tickets`]);
});
test('phone CTA only accepts ordinary phone numbers and never dial/service codes',async()=>{
 const {ticketContactPhone}=await import('../src/ticketContactPhone.mjs');
 assert.equal(ticketContactPhone('+7 (123) 456-78-90'),'+71234567890');
 for(const val of ['tel:+71234567890','https://evil.example/','+71234567890;ext=42','*111#','01','++71234567890','8 123 456 78 90x','+１２３４５６７８９０','1234567890123456'])assert.equal(ticketContactPhone(val),null,val);
});


test('lifecycle capability is explicitly advertised by the active worker',async()=>{
 const p=pushWorker(async()=>Response.json({}));let answer;
 p.handlers.message({data:{type:'ticket-lifecycle-capability'},ports:[{postMessage:x=>answer=x}]});
 assert.equal(answer.ticket_lifecycle,true);
 const {ticketLifecycleCapability}=await import('../src/ticketLifecycleCapability.mjs');
 const active={postMessage:(msg,ports)=>p.handlers.message({data:msg,ports})};
 const reg={active};assert.equal(await ticketLifecycleCapability(reg),active);
 assert.equal(await ticketLifecycleCapability({active:{postMessage(){}}},{timeout:10}),null);
 assert.equal(await ticketLifecycleCapability({},{}),null);
 const old={postMessage:(_msg,ports)=>{reg.active={};ports[0].postMessage({ticket_lifecycle:true});}};reg.active=old;
 assert.equal(await ticketLifecycleCapability(reg),null);
});
const lifecycleData=(changes={})=>({...pushData,ticket_id:undefined,target:'ticket-tray',tray_ticket_id:4,tag:'org-1-ticket-4',...changes});

test('lifecycle update edits one visible recipient ticket silently, close affects only exact tag',async()=>{
 let lifecycle={lifecycle:'update',event_id:15,status:'IN_PROGRESS',assigned_to_name:'Механик'};
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json(lifecycle):Response.json({...currentTicket,can_accept:true,updated_at:'stamp'}));
 await p.push(pushData);await p.push({...pushData,ticket_id:5,event_id:13});
 await p.push({...pushData,organization_id:2,event_id:14});
 const original=p.shown[0];await p.push(lifecycleData({lifecycle:'update',event_id:15,kind:'tray_accepted'}));
 const n=p.shown[3];assert.equal(n.tag,original.tag);assert.equal(n.silent,true);assert.equal(n.requireInteraction,false);assert.equal(n.data.event_id,15);assert.equal(n.actions.length,1);assert.equal(n.title,'🟢 В работе');assert.equal(n.body,currentTicket.body+'\nИсполнитель: Механик');assert.equal(n.icon,undefined);assert.equal(p.visible.size,3);
 await p.push(lifecycleData({lifecycle:'update',event_id:15,kind:'tray_accepted'}));assert.equal(p.shown.length,4);
 lifecycle={lifecycle:'close',event_id:16,status:'DONE'};await p.push(lifecycleData({lifecycle:'close',event_id:16,kind:'tray_completed'}));
 assert.equal(p.shown.length,4);assert.deepEqual(p.closed,['org-1-ticket-4']);assert.equal(p.visible.size,2);
 await p.push({...pushData,event_id:12});assert.equal(p.shown.length,4);
});
test('verified absent lifecycle never creates a new notification, newer canonical close wins',async()=>{
 let response={lifecycle:'update',event_id:15,status:'IN_PROGRESS',assigned_to_name:'Механик'};
 const p=pushWorker(async()=>Response.json(response));
 await p.push(lifecycleData({lifecycle:'update',event_id:15}));assert.equal(p.shown.length,0);assert.equal(p.receipts.length,1);
 response={lifecycle:'close',event_id:20,status:'CANCELED'};await p.push(lifecycleData({lifecycle:'update',event_id:16}));assert.equal(p.shown.length,0);assert.equal(p.receipts.length,2);
 response=currentTicket;await p.push({...pushData,event_id:19});assert.equal(p.shown.length,0);
});
for(const recipient of [undefined,99])test(`lifecycle must not close legacy or different recipient (${recipient})`,async()=>{
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'close',event_id:15,status:'DONE'}):Response.json(currentTicket));
 await p.push(pushData);p.visible.get('org-1-ticket-4').data.recipient_id=recipient;
 await p.push(lifecycleData({lifecycle:'close',event_id:15}));assert.deepEqual(p.closed,[]);assert.equal(p.visible.size,1);
});
test('lifecycle unauthorized/offline cannot close or claim display',async()=>{
 for(const status of [403,503]){
  const p=pushWorker(async url=>url.includes('lifecycle=1')?new Response(null,{status}):Response.json(currentTicket));
  await p.push(pushData);await p.push(lifecycleData({lifecycle:'close',event_id:15}));assert.equal(p.shown.length,1);assert.equal(p.closed.length,0);assert.equal(p.receipts.length,1);
 }
});
test('even an incorrect update response cannot replace a visible pending emergency ACK',async()=>{
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS'}):Response.json({status:'NEW',priority:'ENTRAPMENT',can_acknowledge_entrapment:true,updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT'});await p.push(lifecycleData({lifecycle:'update',event_id:15}));assert.equal(p.shown.length,1);assert.equal(p.receipts.length,1);assert.equal(p.visible.get('org-1-ticket-4').requireInteraction,true);
});

test('lifecycle target/tag mismatch is rejected before authentication or tray mutation',async()=>{
 let reads=0;const p=pushWorker(async()=>{reads++;return Response.json(currentTicket);});
 for(const change of [{target:'task'},{tag:'org-2-ticket-4'},{tray_ticket_id:5},{recipient_id:0}])await p.push(lifecycleData({lifecycle:'close',event_id:15,...change}));
 assert.equal(reads,0);assert.equal(p.shown.length,0);assert.equal(p.receipts.length,0);
});


test('lifecycle preserves authoritative address-first body without duplicate assignee or status',async()=>{
 const body='Ленина, 10\nПодъезд 2 · Лифт 21\nДвери не закрываются\nИсполнитель: Механик';
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS',assigned_to_name:'Механик',notification_title:'🟢 В работе',notification_body:body}):Response.json(currentTicket));
 await p.push(pushData);await p.push(lifecycleData({lifecycle:'update',event_id:15}));
 assert.equal(p.shown[1].title,'🟢 В работе');assert.equal(p.shown[1].body,body);
});
test('local accepted presentation keeps address first and replaces stale assignment only with server name',async()=>{
 const body='Ленина, 10\nПодъезд 2 · Лифт 21\nДвери не закрываются\nНазначена вам\nИсполнитель: Старый механик';
 const p=pushWorker(async(url,options)=>url.startsWith('/api/push/action-session/')?Response.json({id:6,organization_id:1,csrf:'current'}):options.method==='POST'?Response.json({status:'IN_PROGRESS',priority:'NORMAL',technician_name:'Новый механик',address:'Ленина, 10'}):Response.json({...currentTicket,notification_title:'🔵 Не работает',notification_body:body,can_accept:true,updated_at:'stamp'}));
 await p.push(pushData);let done;p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:v=>done=v});await done;
 assert.equal(p.shown[1].title,'🟢 В работе');assert.equal(p.shown[1].body,'Ленина, 10\nПодъезд 2 · Лифт 21\nДвери не закрываются\nИсполнитель: Новый механик');
});
test('retry retains address-first body and appends unconfirmed status',async()=>{
 const body='Ленина, 10\nЛифт 12';
 const p=pushWorker(async(url,options)=>url.startsWith('/api/push/action-session/')?Response.json({id:6,organization_id:1,csrf:'current'}):options.method==='POST'?new Response(null,{status:503}):Response.json({...currentTicket,notification_title:'🔵 Не работает',notification_body:body,can_accept:true,updated_at:'stamp'}));
 await p.push(pushData);let done;p.handlers.notificationclick({action:'accept',notification:{...p.shown[0],close(){}},waitUntil:v=>done=v});await done;
 assert.equal(p.shown[1].title,'🔵 Не работает');assert.ok(p.shown[1].body.startsWith(body));assert.match(p.shown[1].body,/Сервер не подтвердил/);
});

test('lifecycle explicit current ACK true clears pending alarm; false/missing never do',async()=>{
 for(const entrapment_acknowledged of [undefined,false,true]){
  const body='Ленина, 10\nЛифт 21';
  const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS',priority:'ENTRAPMENT',entrapment_acknowledged,can_acknowledge_entrapment:false,notification_title:'🟢 В работе',notification_body:body}):Response.json({status:'NEW',priority:'ENTRAPMENT',can_acknowledge_entrapment:true,updated_at:'stamp'}));
  await p.push({...pushData,priority:'ENTRAPMENT'});await p.push(lifecycleData({lifecycle:'update',event_id:15,kind:'tray_acknowledged'}));
  if(entrapment_acknowledged===true){assert.equal(p.shown.length,2);assert.equal(p.shown[1].title,'🟢 В работе');assert.equal(p.shown[1].body,body);assert.equal(p.shown[1].requireInteraction,false);assert.equal(p.shown[1].silent,true);assert.equal(p.receipts.length,2);}
  else{assert.equal(p.shown.length,1);assert.equal(p.receipts.length,1);assert.equal(p.visible.get('org-1-ticket-4').requireInteraction,true);}
 }
});

test('critical alert with no available ACK action still requires explicit confirmed ACK for lifecycle update',async()=>{
 let acknowledged=false;
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS',priority:'ENTRAPMENT',entrapment_acknowledged:acknowledged,can_acknowledge_entrapment:false,notification_title:'🟢 В работе',notification_body:'Адрес'}):Response.json({status:'NEW',priority:'ENTRAPMENT',updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT'});assert.equal(p.shown[0].requireInteraction,true);assert.equal(p.shown[0].actions[0].action,'open');
 await p.push(lifecycleData({lifecycle:'update',event_id:15}));assert.equal(p.shown.length,1);
 acknowledged=true;await p.push(lifecycleData({lifecycle:'update',event_id:15,kind:'tray_acknowledged'}));assert.equal(p.shown.length,2);assert.equal(p.shown[1].requireInteraction,false);
});

for(const osDismissed of [true,false])test(`accept/lifecycle race still leaves confirmed status (OS dismisses clicked item=${osDismissed})`,async()=>{
 let begin,finish;
 const started=new Promise(resolve=>begin=resolve),saved=new Promise(resolve=>finish=resolve);
 const p=pushWorker(async(url,options)=>{
  if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST'){begin();return saved;}
  if(url.includes('lifecycle=1'))return Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS',notification_title:'🟢 В работе',notification_body:'Ленина, 10'});
  return Response.json({...currentTicket,can_accept:true,updated_at:'stamp',notification_body:'Ленина, 10'});
 });await p.push(pushData);
 const old=p.shown[0],close=()=>p.visible.delete(old.tag);if(osDismissed)close();
 let done;p.handlers.notificationclick({action:'accept',notification:{...old,close},waitUntil:v=>done=v});await started;
 if(!osDismissed)assert.equal(p.visible.size,1,'service worker must not proactively dismiss the ticket while acceptance is unresolved');
 await p.push(lifecycleData({lifecycle:'update',event_id:15}));
 finish(Response.json({status:'IN_PROGRESS',technician_name:'Механик',address:'Ленина, 10'}));await done;
 assert.equal(p.visible.size,1);assert.equal(p.visible.get(old.tag).title,'🟢 В работе');assert.ok(p.visible.get(old.tag).body.startsWith('Ленина, 10'));
});
test('terminal lifecycle tombstone prevents late local acceptance from resurrecting an absent item',async()=>{
 let begin,finish;const started=new Promise(resolve=>begin=resolve),saved=new Promise(resolve=>finish=resolve);
 const p=pushWorker(async(url,options)=>{
  if(url.startsWith('/api/push/action-session/'))return Response.json({id:6,organization_id:1,csrf:'current'});
  if(options.method==='POST'){begin();return saved;}
  if(url.includes('lifecycle=1'))return Response.json({lifecycle:'close',event_id:16,status:'DONE'});
  return Response.json({...currentTicket,can_accept:true,updated_at:'stamp'});
 });await p.push(pushData);const old=p.shown[0];p.visible.delete(old.tag);
 let done;p.handlers.notificationclick({action:'accept',notification:{...old,close(){}},waitUntil:v=>done=v});await started;
 await p.push(lifecycleData({lifecycle:'close',event_id:16}));finish(Response.json({status:'IN_PROGRESS'}));await done;
 assert.equal(p.visible.size,0);assert.equal(p.shown.length,1);
});

for(const contradictory of [{priority:'NORMAL',entrapment_acknowledged:true,can_acknowledge_entrapment:false},{priority:'ENTRAPMENT',entrapment_acknowledged:true,can_acknowledge_entrapment:true},{priority:'ENTRAPMENT',entrapment_acknowledged:true}])test(`contradictory or incomplete ACK proof preserves urgent alert (${JSON.stringify(contradictory)})`,async()=>{
 const p=pushWorker(async url=>url.includes('lifecycle=1')?Response.json({lifecycle:'update',event_id:15,status:'IN_PROGRESS',...contradictory,notification_title:'🟢 В работе'}):Response.json({status:'NEW',priority:'ENTRAPMENT',can_acknowledge_entrapment:true,updated_at:'stamp'}));
 await p.push({...pushData,priority:'ENTRAPMENT'});await p.push(lifecycleData({lifecycle:'update',event_id:15,kind:'tray_acknowledged'}));
 assert.equal(p.shown.length,1);assert.equal(p.receipts.length,1);assert.equal(p.visible.get('org-1-ticket-4').requireInteraction,true);
});
