// Embed the public fallback icon so notification display does not depend on a second network fetch.
const PUSH_ICON='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAEP0lEQVR42u2aT2hcRRzHPzPzNmbf22T/xKr1JAXxoKIYNIoiQg96KFoLigcjiB4KhRaLtqlIYmmpWsXgQVoUD5UaRRQFkSKYolK1YrSIHlSkIJ60MYkm2d3svDfj4W1ik93YCO+1m80MPPYw8x4zn/nN7/ed32/FZX1XW9Zwk6zx5gA4AA6AA+AAOAAOgAPgADgADoADsCabl/QHhRCpTtha29oAdBgCFhD138TQAhYlVaKQvaR3v5jPI0jPCirVCjWtE4PgJbVwHWqK3QWOH32P7lyOMIr+NYSmtgxKSYQQ8dhz7D2AUood+57i7Q/fp5gvEJ3jvQtiAaV8Hj/rp2YBHZlMon4gcR9QrdXIdmY5PHKEE2MnyQU5jDENoGq1GrfccCPr113CsU9H0aFGCNmw86GJyPkB+3fuoavJt1oOwPwCT4x9xcg7b5IrlhpMVSnFzMSfbLlrE3dvvJNH9zzG1PRfZLzFuzt/tHoKJYa2P5FKhPHSMtVcENBVLFEsFJsCwFo6MhkAivkCUsllARTzhdTCa2oAjDGEUURUf5RSWGMw9QWGUbSw2PkxUsgGAPN9q1oJSiGZmJqkWqshZWuJT5n+4gUz5VmeHxjimiuvYrZcRrUQhFRn4nkeU9N/03/vfWzrf4SDA0NEJjb9tCXzBQfgeR7TZ37njr5beWnwALOVMjdd38urB4YZn5zAtrsFlCtlenv7eOPFQygpCbI+Anhg02YGtu5AVyot4Q9SiwJah9x+8218ceprKtVqHAWsxRpD77XXseGKDVTn5toXQC4IGH7tEK+89XqDelNKEYbhgg5oSwDWWoIgoGcZJfjH+Jn2TIgsFUMrFTJKqYVjcrYQMtasXgD/p01MTTaVwjVdozvoal8A1lqklPRvvh/P8zDGxBqhDkJIwZffjiV+C2wZAEIIypUKFxdLPLd7sKH/2CejfPz5Z6mpx5bQpIHvc/DlYQ6PHAFgtlIG4OSpMe7Z+hBKKkhJObYEAGMMl66/nCdf2M8Hxz8iyPqc/u1Xtj09QLazE2+Jc2w7ANZaLPH9YNcze/np9C/senYvP/z8I0HWJzLpRYKWiQLGGLKdWcYnJ9j44BbCKGJdqYe5WrpqsaUu58YYMpkMYRQhhUjN858XCxBCLHqa9TUba61FSRln1Jd5f1UACKMIrTU6DImicPFOW4vWesGx6TBEhxoQ2LOUnxASHep6tWmVAejy43tAswLG0qRoKV/A8ySealSCYaQpdOdXT1JUECc59+0cYHD748tO3Fobe/goYvTou7HwazbUxiD8izpTSY6mUBssANCdW7l+n39nJa0j09F6laHYcSnKlTIP797ecKn5L2uh7vhWCvib778j8P3EIoRI8u/y1lqmZ2dSU20AfjabqBWkdgTS1AotXRxNs4rT9krQAXAAHAAHwAFwABwAB8ABcAAcAAfAAThP7R+lGcjuvDjktgAAAABJRU5ErkJggg==';
/* Network-only business data. IndexedDB contains successful-display cursors only. */
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()));
self.addEventListener('activate',event=>event.waitUntil(clients.claim()));
self.addEventListener('message',event=>{if(event.data?.type==='ticket-lifecycle-capability')event.ports?.[0]?.postMessage({ticket_lifecycle:true});});
const displayJobs=new Map(),memoryCursors=new Map();
function ticketURL(data){
 const personal=data.target==='task',o=Number(data.organization_id),t=Number(personal?data.task_id:data.ticket_id);
 return Number.isSafeInteger(o)&&o>0&&Number.isSafeInteger(t)&&t>0?`/?organization=${o}&${personal?'task':'ticket'}=${t}#${personal?'tasks':'tickets'}`:null;
}
function safeURL(raw){
 if(typeof raw!=='string'||!raw.startsWith('/?organization='))return false;
 try{const u=new URL(raw,self.location.origin);
  if(/^#(?:chat|commissioning-chat)\/private\/[1-9][0-9]*$/.test(u.hash))return u.origin===self.location.origin&&u.pathname==='/'&&[...u.searchParams].length===1&&/^[1-9][0-9]*$/.test(u.searchParams.get('organization')||'');
  return u.origin===self.location.origin&&/^[1-9][0-9]*$/.test(u.searchParams.get('organization')||'')&&[...u.searchParams].every(([key,value])=>['organization','ticket','task'].includes(key)&&/^[1-9][0-9]*$/.test(value))&&/^#(?:tickets(?:\/open-mine)?|tasks|notifications|parts|chat|commissioning-chat|commissioning\/project\/[1-9][0-9]*|vacations\/request\/[1-9][0-9]*|duty)$/.test(u.hash);}catch{return false;}
}
function cursor(key,value){return new Promise(resolve=>{
 const fallback=()=>{if(value!==undefined)memoryCursors.set(key,Math.max(memoryCursors.get(key)||0,value));resolve(memoryCursors.get(key)||0);};
 let open;try{open=indexedDB.open('liftcontrol-push-cursors',1);}catch{fallback();return;}
 open.onupgradeneeded=()=>open.result.createObjectStore('events');open.onerror=fallback;
 open.onsuccess=()=>{const db=open.result;let tx;try{tx=db.transaction('events',value===undefined?'readonly':'readwrite');const store=tx.objectStore('events'),get=store.get(key);let result=0;get.onsuccess=()=>{result=Math.max(get.result||0,memoryCursors.get(key)||0);if(value!==undefined){result=Math.max(result,value);store.put(result,key);}};tx.oncomplete=()=>{db.close();memoryCursors.set(key,result);resolve(result);};tx.onerror=()=>{db.close();fallback();};tx.onabort=()=>{db.close();fallback();};}catch{db.close();fallback();}};
 });}
async function privateFetch(url){const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),4000);try{return await fetch(url,{credentials:'same-origin',cache:'no-store',signal:abort.signal});}finally{clearTimeout(timer);}}
async function receipt(data){if(typeof data.receipt_token!=='string')return;const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),4000);try{await fetch('/api/push/received/',{method:'POST',credentials:'omit',cache:'no-store',signal:abort.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({token:data.receipt_token})});}catch{}finally{clearTimeout(timer);}}
async function foreground(company){
 let windows=[];try{windows=await clients.matchAll({type:'window'});}catch{return false;}
 const states=await Promise.all(windows.map(client=>new Promise(resolve=>{
  let channel;try{channel=new MessageChannel();}catch{resolve(false);return;}
  const timer=setTimeout(()=>{channel.port1.close();resolve(false);},300);channel.port1.onmessage=e=>{clearTimeout(timer);channel.port1.close();resolve(e.data?.active===true);};
  try{client.postMessage({type:'liftcontrol-sound-state',organization:company},[channel.port2]);}catch{clearTimeout(timer);channel.port1.close();resolve(false);}
 })));return states.some(Boolean);
}
function compact(text){return String(text||'').replace(/\s+/g,' ').trim();}
function acceptedBody(previous,name,address){
 // Legacy/local fallback only. Authoritative notification_body is used exactly.
 // Do not retain obsolete assigned-to-you or assignee labels after acceptance.
 const lines=String(previous||'').split('\n').filter(line=>!/^\s*Исполнитель\s*:/iu.test(line)&&!/^\s*Назначена вам\s*[.!]?\s*$/iu.test(line));
 const location=compact(address),person=compact(name);
 if(location){const existing=lines.findIndex(line=>compact(line)===location);if(existing>=0)lines.splice(existing,1);lines.unshift(location);}
 if(person)lines.push('Исполнитель: '+person);
 return lines.join('\n').trim();
}
function authoritativeText(value){return typeof value==='string'&&value.trim()?value:null;}

function notificationActions(url,commands){
 const route=new URL(url,self.location.origin);
 const labels={'#chat':'Открыть чат','#commissioning-chat':'Открыть чат','#tickets':'Открыть заявку','#tickets/open-mine':'Открыть мои заявки','#tasks':'К заданию','#duty':'К графику','#parts':'К запчастям'};
 const actions=commands.slice(0,2).map(command=>({action:command.name,title:command.label}));
 if(actions.length<2)actions.push({action:'open',title:/^#(?:chat|commissioning-chat)\/private\//.test(route.hash)?'Открыть чат':labels[route.hash]||'Открыть'});
 return actions;
}
function queueDisplay(tag,show){
 const previous=displayJobs.get(tag)||Promise.resolve();
 const job=previous.catch(()=>{}).then(show);
 displayJobs.set(tag,job);job.finally(()=>{if(displayJobs.get(tag)===job)displayJobs.delete(tag);}).catch(()=>{});
 return job;
}
function display(tag,id,data,title,body,url,critical,{commands=[],confirm=true,fullBody=false,expiresAt=Infinity}={}){
 return queueDisplay(tag,async()=>{
  if(Date.now()>=expiresAt)return;
  const shown=await cursor(tag);
  if(shown>=id){if(shown===id)await receipt(data);return;}
  // A newer temporary preview has no receipt cursor; check the visible OS item too.
  // Use strict greater-than so a retry can enrich the same notification.
  const visible=await self.registration.getNotifications({tag}).catch(()=>[]);
  if(visible.some(item=>Number(item.data?.event_id)>id))return;
  // A visible tab can disappear before its sound poll. Never transfer an
  // already-authorized critical alert to an unconfirmed foreground sound.
  const active=!critical&&await foreground(Number(data.organization_id));
  if(Date.now()>=expiresAt)return;
  await self.registration.showNotification(title.slice(0,120),{body:fullBody?body:body.slice(0,1000),actions:notificationActions(url,commands),...(typeof url==='string'&&url.endsWith('#tickets')?{}:{icon:PUSH_ICON}),tag,silent:active,renotify:critical,requireInteraction:critical,...(active?{}:{vibrate:critical?[600,120,600,120,600]:[250,100,250]}),data:{url,event_id:id,commands,recipient_id:data.recipient_id}});
  // Leave temporary previews unconfirmed so the delivery worker can retry them.
  if(confirm){await cursor(tag,id);await receipt(data);}
 });
}
async function ticketPushContent(url){
 for(let attempt=0;attempt<2;attempt++){
  try{
   const response=await privateFetch(url);
   if(response.ok)return {current:await response.json()};
   if(response.status===404)return {skip:true};
   if(response.status===401||response.status===403)return {confirm:false};
   if(response.status!==429&&response.status<500)break;
  }catch{}
 }
 return {confirm:false};
}
// Lifecycle is deliberately limited to an already-visible ticket for the same
// recipient. Browser-only userVisibleOnly fallback notices are OS-controlled;
// never synthesize an application notification for an absent tag.
async function ticketLifecycle(data,company,id){
 const recipient=data.recipient_id,ticket=data.tray_ticket_id;
 if(data.target!=='ticket-tray'||!['update','close'].includes(data.lifecycle)||!Number.isSafeInteger(ticket)||ticket<1||!Number.isSafeInteger(recipient)||recipient<1)return;
 const tag=`org-${company}-ticket-${ticket}`,url=`/?organization=${company}&ticket=${ticket}#tickets`;
 if(data.tag!==tag)return;
 const {current}=await ticketPushContent(`/api/push/ticket/${ticket}/?organization=${company}&event=${id}&recipient=${recipient}&lifecycle=1`);
 if(!current||!['update','close'].includes(current.lifecycle)||!Number.isSafeInteger(current.event_id)||current.event_id<id)return;
 if(current.lifecycle==='close'&&!['DONE','CANCELED'].includes(current.status))return;
 if(current.lifecycle==='update'&&current.status!=='IN_PROGRESS')return;
 await queueDisplay(tag,async()=>{
  const version=current.event_id,shown=await cursor(tag);
  if(shown>version)return;
  const visible=await self.registration.getNotifications({tag});
  if(visible.some(item=>Number(item.data?.event_id)>version))return;
  const targets=visible.filter(item=>item.tag===tag&&item.data?.url===url&&item.data?.recipient_id===recipient);
  // Don't advance the shared tag cursor on a verified no-op for a visible
  // legacy/different-recipient notification we are deliberately leaving alone.
  if(visible.length&&!targets.length){await receipt(data);return;}
  // An absent update may have raced a tray accept click which the OS already
  // dismissed. Acknowledge the no-op but let the verified POST result display.
  // Terminal close is different: persist the tombstone even when absent.
  if(current.lifecycle==='update'&&!targets.length){await receipt(data);return;}
  if(current.lifecycle==='close'){for(const item of targets)item.close();}
  else if(targets.length){
   if(targets.every(item=>item.data?.lifecycle==='update'&&Number(item.data.event_id)===version)){await cursor(tag,version);await receipt(data);return;}
   // If a server contract regresses, don't remove an explicit pending alarm.
   if(!(current.priority==='ENTRAPMENT'&&current.entrapment_acknowledged===true&&current.can_acknowledge_entrapment===false)&&targets.some(item=>item.requireInteraction===true||item.data?.commands?.some(cmd=>['acknowledge-entrapment','review-ack'].includes(cmd.name))))return;
   const before=targets[0];
   const originalBody=authoritativeText(current.notification_body)??acceptedBody(before.data.originalBody??before.body,current.assigned_to_name,current.address);
   const title=authoritativeText(current.notification_title)??'🟢 В работе';
   const commands=current.priority==='ENTRAPMENT'&&current.can_call===true?[{name:'call',label:'Позвонить',recipient}]:[];
   await self.registration.showNotification(title,{
    body:originalBody,tag,silent:true,renotify:false,requireInteraction:false,
    actions:notificationActions(url,commands),data:{url,event_id:version,recipient_id:recipient,commands,originalBody,lifecycle:'update'},
   });
  }
  await cursor(tag,version);await receipt(data);
 });
}
async function handlePush(data){
 if(!data)return;
 const company=Number(data.organization_id),id=Number(data.event_id);
 if(!Number.isSafeInteger(company)||company<1||!Number.isSafeInteger(id)||id<1)return;
 if(data.lifecycle!==undefined)return ticketLifecycle(data,company,id);
 const dutyReminder=data.target==='duty-shift-reminder';
 const reminder=data.target==='open-ticket-reminder'||dutyReminder;
 const expiresAt=reminder?data.reminder_until*1000:Infinity;
 if(reminder&&(!Number.isSafeInteger(data.reminder_until)||Date.now()>=expiresAt))return;
 if(data.target==='planning'||data.target==='inbox'||reminder){
  const inbox=Number(data.inbox_id);if(!Number.isSafeInteger(inbox)||inbox<1)return;
  const commands=[];
  let title='Рабочая панель',body='Новое уведомление. Откройте приложение для просмотра.',url=`/?organization=${company}#notifications`,urgent=data.urgent===true,confirm=false;
  try{const response=await privateFetch(`/api/${data.target==='planning'?'planning/notifications':'push/inbox'}/${inbox}/?organization=${company}`);
   if(response.status===404)return;
   // Expired browser sessions can also return 403. Keep the notification
   // generic on 401/403: never disclose the encrypted business body here.
   if(response.ok){const item=await response.json();if(item.read||item.id!==inbox||!safeURL(item.url)||Number(new URL(item.url,self.location.origin).searchParams.get('organization'))!==company)return;url=item.url;urgent=item.urgent===true;
    const heading=compact(item.title)||title,preview=compact(item.body);
    title=preview?heading+' · '+preview:heading;
    body=[preview,compact(item.organization_name)].filter(Boolean).join(' · ')||body;confirm=true;
    if(dutyReminder){const ctx=item.duty_context;if(!ctx||ctx.inbox_id!==inbox||!Number.isSafeInteger(ctx.shift_id)||ctx.shift_id<1||!Number.isSafeInteger(ctx.recipient)||ctx.recipient<1||typeof ctx.updated_at!=='string')return;commands.push({...ctx,name:'accept-duty',label:'Подтвердить связь'});}}
  }catch{}
  if(reminder&&!confirm)return;
  await display(`org-${company}-${data.target}-${inbox}`,id,data,title,body,url,urgent,{commands,confirm,expiresAt});return;
 }
 const url=ticketURL(data);if(!url)return;
 const personal=data.target==='task',objectId=Number(personal?data.task_id:data.ticket_id),tag=`org-${company}-${personal?'task':'ticket'}-${objectId}`;
 const commands=[],recipient=data.recipient_id;
 let title='Рабочая панель',body='Новое уведомление. Откройте приложение для просмотра.';
 let critical=!personal&&data.priority==='ENTRAPMENT'&&['created','reassigned','escalated'].includes(data.kind);
 if(!personal){
  if(!Number.isSafeInteger(recipient)||recipient<1)return;
  const {current,skip,confirm}=await ticketPushContent(`/api/push/ticket/${objectId}/?organization=${company}&event=${id}&recipient=${recipient}`);
  if(skip)return;
  if(!current){
   // Without current state, a delayed ordinary acceptance must not replace an alarm.
   if(data.kind==='accepted'&&data.priority==='ENTRAPMENT')return;
   return display(tag,id,data,title,body,url,critical,{confirm});
  }
  // An authoritative, still-pending dispatch remains urgent after accepting work;
  // the hydrated actions always reflect the latest state, not the queued payload.
  if((current.status!==data.status&&!(critical&&current.active_entrapment_alarm===true))
     ||(data.priority&&current.priority!==data.priority))return;
  const heading=critical?'Застревание':compact(data.title)||'Заявка';
  title=typeof current.notification_title==='string'&&current.notification_title.trim()?current.notification_title:[heading,compact(current.address)||compact(current.title)].filter(Boolean).join(' · ');
  body=typeof current.notification_body==='string'&&current.notification_body.trim()?current.notification_body:[current.registered_label,current.body,compact(current.organization_name)].filter(Boolean).join('\n')||body;
  if(current.updated_at){
   if(current.can_accept)commands.push({name:'accept',label:'Принять заявку',recipient,
    updated_at:current.updated_at,ticket_context:current.accept_context||undefined});
   if(current.can_acknowledge_entrapment)commands.push({name:'acknowledge-entrapment',label:'Подтвердить вызов',recipient,updated_at:current.updated_at});
   // Emergency ACK always wins over a dial shortcut. Phone remains in the authorized ticket API.
   else if(current.priority==='ENTRAPMENT'&&current.can_call===true)commands.push({name:'call',label:'Позвонить',recipient});
  }
  return display(tag,id,data,title,body,url,critical,{commands,fullBody:true});
 }
 let confirmTask=false;
 try{const result=await privateFetch(`/api/tasks/${objectId}/?organization=${company}`);
  if(result.status===404)return;
  if(result.ok){const current=await result.json();if(current.status!==data.status)return;confirmTask=true;const heading=compact(data.title)||title,subject=compact(current.title);
   title=[heading,subject].filter(Boolean).join(' · ');
   body=[subject,compact(data.body),compact(data.organization_name)].filter(Boolean).join(' · ')||body;
   if(Number.isSafeInteger(recipient)&&recipient>0&&current.updated_at&&current.can_accept)
    commands.push({name:'accept',label:'Принять задание',recipient,updated_at:current.updated_at});
  }
 }catch{}
 await display(tag,id,data,title,body,url,false,{commands,confirm:confirmTask});
}
self.addEventListener('push',event=>event.waitUntil((async()=>{let data;try{data=event.data?.json();}catch{return;}await handlePush(data);})()));
async function openPush(url){
 const windows=await clients.matchAll({type:'window',includeUncontrolled:true});
 const target=new URL(url,self.location.origin).href;
 const matching=windows.find(tab=>new URL(tab.url).href===target);
 if(matching)return matching.focus();
 // Do not replace an existing client: it may hold an unsaved ticket or chat outbox.
 return clients.openWindow(url);
}
async function handleClick(notification,action){
 const {url:raw,commands,command:legacyCommand}=notification.data||{};
 const command=commands?.find(item=>item.name===action)||legacyCommand;
 const url=safeURL(raw)?raw:'/#notifications';
 if(command&&action==='call'&&command.name===action&&safeURL(raw)){
  const route=new URL(raw,self.location.origin),company=route.searchParams.get('organization');
  if(route.hash!=='#tickets'||!route.searchParams.get('ticket')||!Number.isSafeInteger(command.recipient)||command.recipient<1)return openPush(url);
  try{const response=await privateFetch('/api/push/action-session/?organization='+company);
   if(response.ok){const me=await response.json();if(me.id===command.recipient&&String(me.organization_id)===company){route.searchParams.set('pushCall','1');return openPush(route.pathname+route.search+route.hash);}}
  }catch{}
  return openPush(url);
 }
 if(command&&action==='accept-duty'&&command.name===action&&safeURL(raw)){
  const route=new URL(raw,self.location.origin),company=route.searchParams.get('organization');
  if(route.hash!=='#duty'||!Number.isSafeInteger(command.shift_id)||command.shift_id<1)return openPush(url);
  let result='review';
  try{const response=await privateFetch('/api/me/?organization='+company);
   if(response.ok){const me=await response.json();if(me.id===command.recipient&&String(me.organization_id)===company&&me.csrf){
    const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),8000);
    try{const saved=await fetch('/api/duty/'+command.shift_id+'/acknowledge/',{method:'POST',credentials:'same-origin',cache:'no-store',signal:abort.signal,headers:{'Content-Type':'application/json','X-CSRFToken':me.csrf,'X-Organization-ID':company},body:JSON.stringify({push_context:{recipient:command.recipient,shift_id:command.shift_id,inbox_id:command.inbox_id,updated_at:command.updated_at}})});if(saved.ok)result='duty-accepted';}finally{clearTimeout(timer);}
   }}
  }catch{}
  route.searchParams.set('pushResult',result);return openPush(route.pathname+route.search+route.hash);
 }
 if(!command||action!==command.name||!safeURL(raw)||!['accept','acknowledge-entrapment'].includes(action))return openPush(url);
 const route=new URL(raw,self.location.origin),personal=route.hash==='#tasks';
 const id=route.searchParams.get(personal?'task':'ticket'),company=route.searchParams.get('organization');
 if(!id||!(route.hash==='#tickets'||personal&&action==='accept'))return openPush(url);
 const acceptFromTray=!personal&&action==='accept';
 let result='review',retry=false,verified=false,confirmedTicket=null;
 try{
  const path=acceptFromTray?'/api/push/action-session/':'/api/me/';
  const response=await privateFetch(path+'?organization='+company);
  retry=response.status===429||response.status>=500;
  if(response.ok){
   const me=await response.json();
   if(me.id===command.recipient&&String(me.organization_id)===company&&me.csrf){
    verified=true;
    const context={recipient:me.id,updated_at:command.updated_at};
    if(acceptFromTray&&command.ticket_context)context.ticket_context=command.ticket_context;
    const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),8000);
    try{
     const saved=await fetch('/api/'+(personal?'tasks/':'tickets/')+id+'/'+action+'/',{
      method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':me.csrf,'X-Organization-ID':company},
      body:JSON.stringify({push_context:context}),signal:abort.signal
     });
     retry=saved.status===429||saved.status>=500;
     if(saved.ok){
      if(acceptFromTray){confirmedTicket=await saved.json();if(confirmedTicket?.status==='IN_PROGRESS')result='accepted';else retry=true;}
      else result=action==='accept'?'accepted':'acknowledged';
     }
    }finally{clearTimeout(timer);}
   }
  }
 }catch{retry=true;}
 if(acceptFromTray&&(result==='accepted'||retry)){
  const followup=retry?[{...command,label:'Повторить принятие'}]:[];
  const ack=commands?.find(item=>item.name==='acknowledge-entrapment');
  const call=commands?.find(item=>item.name==='call');
  const unresolved=confirmedTicket?.priority==='ENTRAPMENT'&&confirmedTicket.entrapment_acknowledged===false;
  if(ack&&retry)followup.push(ack);
  else if(unresolved&&confirmedTicket.can_acknowledge_entrapment===true&&typeof confirmedTicket.updated_at==='string')followup.push({name:'acknowledge-entrapment',label:'Подтвердить вызов',recipient:command.recipient,updated_at:confirmedTicket.updated_at});
  else if(unresolved||ack&&result==='accepted'&&confirmedTicket?.entrapment_acknowledged!==true){
   // No current actionable ACK proof. Review the authenticated card explicitly.
   followup.push({name:'review-ack',label:'Открыть заявку'});
  }
  else if(call&&verified)followup.push(call);
  const status=retry?'Сервер не подтвердил принятие. Можно повторить.':unresolved||followup.some(item=>item.name==='review-ack')?'✓ Принята в работу. Подтверждение вызова не получено.':'';
  try{
   await queueDisplay(notification.tag,async()=>{
    const eventId=Number(notification.data.event_id);
    if(!Number.isSafeInteger(eventId)||eventId<1)return;
    // A newer push may have arrived while the action request was pending.
    // Generic previews are deliberately not persisted in the receipt cursor.
    if(await cursor(notification.tag)>eventId)return;
    const visible=await self.registration.getNotifications({tag:notification.tag});
    if(visible.some(item=>Number(item.data?.event_id)>eventId))return;
    const previousBody=verified?(notification.data.originalBody??notification.body):'';
    const originalBody=result==='accepted'?authoritativeText(confirmedTicket?.notification_body)??acceptedBody(previousBody,confirmedTicket?.technician_name,confirmedTicket?.address):previousBody;
    const urgent=followup.some(item=>['acknowledge-entrapment','review-ack'].includes(item.name))||retry&&notification.requireInteraction===true;
    const title=!verified?'Рабочая панель':urgent?'🔴 Застряли люди':result==='accepted'?'🟢 В работе':notification.title||'Рабочая панель';
    await self.registration.showNotification(title,{
     body:[originalBody,status].filter(Boolean).join('\n\n'),tag:notification.tag,
     silent:!urgent,requireInteraction:urgent,renotify:urgent,...(urgent?{vibrate:[600,120,600,120,600]}:{}),actions:notificationActions(url,followup),
     data:{url,event_id:notification.data.event_id,recipient_id:notification.data.recipient_id,commands:followup,originalBody},
    });
   });
   return;
  }catch{}
 }
 route.searchParams.set('pushResult',result);
 return openPush(route.pathname+route.search+route.hash);
}
self.addEventListener('notificationclick',event=>{
 // A click can be auto-dismissed by the browser. Do not proactively hide a
 // valid in-tray ticket accept: keep it available for lifecycle replacement.
 const data=event.notification.data||{};
 const trayAccept=event.action==='accept'&&safeURL(data.url)&&data.url.endsWith('#tickets')&&data.commands?.some(command=>command.name==='accept');
 if(!trayAccept)event.notification.close();
 event.waitUntil(handleClick(event.notification,event.action));
});
self.addEventListener('pushsubscriptionchange',event=>event.waitUntil((async()=>{
 // Renew while the app is closed when the browser still has a valid session.
 // Account binding and CSRF are checked just as in a visible app; no anonymous
 // subscription transfer and no credentials are cached in the worker.
 try{
  const response=await privateFetch('/api/push/public-key/');if(!response.ok)return;const config=await response.json();if(!config.enabled||!config.public_key)return;
  const raw=atob((config.public_key+'='.repeat((4-config.public_key.length%4)%4)).replace(/-/g,'+').replace(/_/g,'/')),key=Uint8Array.from(raw,c=>c.charCodeAt(0));
  let sub=event.newSubscription||await self.registration.pushManager.getSubscription();
  if(sub?.options?.applicationServerKey&&String(new Uint8Array(sub.options.applicationServerKey))!==String(key)){await sub.unsubscribe();sub=null;}
  if(!sub)sub=await self.registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
  const current=await privateFetch('/api/me/');if(!current.ok)return;const user=await current.json();if(!user.id||!user.csrf||!user.organization_id)return;
  await fetch('/api/push/subscription/',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':user.csrf,'X-Organization-ID':String(user.organization_id)},body:JSON.stringify({...sub.toJSON(),previous_endpoint:event.oldSubscription?.endpoint,expected_user:user.id,ticket_lifecycle:true})});
 }catch{}
})()));

/* Network-only app navigation. Never cache authenticated HTML, API, or uploads.
 * Existing push handling above remains unchanged. */
const offlinePage='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#f2f5f3"><title>Рабочая панель — нет связи</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef2ee;font:16px system-ui;color:#18372b}main{max-width:340px;padding:28px}a{display:inline-block;padding:12px 18px;background:#237451;color:white;border-radius:10px;text-decoration:none}</style></head><body><main><h1>Нет связи с сервером</h1><p>Проверьте интернет. Данные не загружены. Офлайн-отправка заявок не поддерживается.</p><a href="/">Повторить подключение</a></main></body></html>';
/* Android share entry: the posted text stays in this page's short-lived
 * session storage. No server request or publication is made here. */
const LC_SHARE_KEY='liftcontrol.chat-share.v1';
function sharePage(status,message,script='',nonce=''){
 return new Response('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Черновик · Рабочая панель</title><main><h1>Рабочая панель</h1><p>'+message+'</p><a href="/#chat">Открыть чат</a></main>'+script+'</html>',{
  status,headers:{
   'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
   'Content-Security-Policy':"default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"+(nonce?"; script-src 'nonce-"+nonce+"'":"")
  }
 });
}
async function receiveChatShare(request){
 const fallback=()=>sharePage(422,'Не удалось принять текст. Скопируйте его и вставьте в чате механиков.');
 if(request.headers.get('sec-fetch-site')==='cross-site')return fallback();
 if(!/^application\/x-www-form-urlencoded(?:;|$)/i.test(request.headers.get('content-type')||''))return fallback();
 const tooLong=()=>sharePage(413,'Текст длиннее 4000 символов. Скопируйте нужную часть и вставьте в чат.');
 try{
  // Read a bounded body rather than letting an arbitrary POST buffer to completion.
  const reader=request.body?.getReader();
  if(!reader)return fallback();
  const decoder=new TextDecoder();
  let size=0,raw='';
  for(;;){
   const {done,value}=await reader.read();
   if(done)break;
   size+=value.byteLength;
   if(size>65536){void reader.cancel().catch(()=>{});return tooLong();}
   raw+=decoder.decode(value,{stream:true});
  }
  const items=new URLSearchParams(raw+decoder.decode());
  const text=(items.get('text')||'').trim(),url=(items.get('url')||'').trim(),title=(items.get('title')||'').trim();
  const body=[text||title,url&&(text||title).includes(url)?'':url].filter(Boolean).join('\n');
  if(!body)return fallback();
  if(body.length>4000)return tooLong();
  const nonce=crypto.randomUUID();
  const draft=JSON.stringify(JSON.stringify({body,created:Date.now()})).replace(/</g,'\\u003c');
  const script='<script nonce="'+nonce+'">try{sessionStorage.setItem('+JSON.stringify(LC_SHARE_KEY)+','+draft+');location.replace("/#chat");}catch{}</script>';
  return sharePage(200,'Открываем черновик. Если он не появился, скопируйте текст и вставьте в чате.',script,nonce);
 }catch{return fallback();}
}

self.addEventListener('fetch',event=>{
 const request=event.request;
 const target=new URL(request.url);
 if(request.method==='POST'&&request.mode==='navigate'&&target.origin===self.location.origin&&target.pathname==='/share-to-chat/'){
  event.respondWith(receiveChatShare(request));return;
 }
 if(request.method!=='GET'||request.mode!=='navigate')return;
 const url=new URL(request.url);
 if(url.origin!==self.location.origin||!['/','/login/'].includes(url.pathname))return;
 event.respondWith(fetch(request,{cache:'no-store'}).catch(()=>new Response(offlinePage,{
  status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}
 })));
});
