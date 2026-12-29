import {canAccessWarehouse} from './workspaceAccess.mjs';
import {ticketDeliveryLabel} from './ticketDeliveryLabel.mjs';
import {shareSnapshot} from './refreshSnapshots.mjs';
import {backNavigation} from './useBackLayer';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {ArrowLeft,MoreHorizontal,Camera,Clock,TriangleAlert,Send,Paperclip,CheckCircle2,Play,Plus,MessageSquare,Wrench} from 'lucide-react';
import TicketCreate from './TicketCreate';
import TicketAction from './TicketAction';
import {correctionBody,correctionForm} from './TicketCorrectionFields';
import {TicketStock} from './Warehouse';
import MessageReceipt from './MessageReceipt';
import Avatar from './Avatar';
import DeliveryDetails from './DeliveryDetails';
import {Badge,Dialog,ticketDisplayStatus} from './components';
import {entranceLabel} from './LiftDocuments';
import {api,record} from './api';
import {prepareImages} from './imageCompression';
import {MAX_FILE_BYTES} from './uploadLimits';
import './ticket-detail.css';
import {ticketContactPhone} from './ticketContactPhone.mjs';
const eventNames={repair_requested:'Передана в ремонт',type_changed:'Тип заявки изменён',created:'Заявка создана',lift_identified:'Уточнён лифт',escalated:'Тревога о застревании',entrapment_acknowledged:'Механик подтвердил застревание',accepted:'Принята в работу',completed:'Выполнена',canceled:'Отменена',reassigned:'Исполнитель изменён',duty_handover_blocked:'Требуется назначить исполнителя',stopped:'Лифт остановлен',resumed:'Ремонт продолжен',long_repair:'Длительный ремонт',corrected:'Сведения уточнены'};
const priorityNames={NORMAL:'Ремонт',HIGH:'Высокий',LOW:'Низкий',EMERGENCY:'Аварийный',ENTRAPMENT:'Застревание'};
const confirmedActions=new Set(['result','repair','type','cancel']);
const openStates=new Set(['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR']);
export default function TicketWorkflow(props){return props.item?.id?<TicketDetail {...props}/>:<TicketCreate {...props}/>;}
function TicketDetail({item,data,user,onClose,onSaved,onOpenLift,onDiscuss,callIntent=false}){
 const [ticket,setTicket]=useState(item),[history,setHistory]=useState({events:[],comments:[]}),[media,setMedia]=useState({results:[],count:0,next:null});
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[info,setInfo]=useState(''),[mediaError,setMediaError]=useState(''),[refreshError,setRefreshError]=useState(false),[mediaBusy,setMediaBusy]=useState(false),[action,setAction]=useState(null),[menu,setMenu]=useState(false),[note,setNote]=useState(''),[files,setFiles]=useState([]);
 const [values,setValues]=useState({repair:'',reason:'',stopReason:'',delayReason:'',expectedDate:'',assigned:item.assigned_to||'',assignReason:'',elevator:'',priority:item.priority||'NORMAL',typeReason:'',remaining:'',peopleReleased:false});
 const working=useRef(false),uploads=useRef(new Map()),sequence=useRef(0),mounted=useRef(true),mediaPending=useRef(null),mediaPages=useRef(1);
 const onDenied=useRef(onClose);
 onDenied.current=onClose;
 const request=useCallback((path,options={})=>api(path,{...options,organization:user.organization_id}),[user.organization_id]);
 const date=value=>value?new Date(value).toLocaleString('ru-RU',{timeZone:user.timezone,dateStyle:'short',timeStyle:'short'}):'—';
 const set=(key,value)=>setValues(old=>({...old,[key]:value}));
 const loadMedia=useCallback((signal,more=false,silent=false)=>{
  if(mediaPending.current)return more?mediaPending.current.then(()=>{if(mounted.current&&!signal?.aborted)return loadMedia(signal,true,silent);}):mediaPending.current;
  const pages=mediaPages.current+(more?1:0);
  if(!silent)setMediaBusy(true);
  const pending=(async()=>{
   try{
    let result,offset=null;
    const rows=new Map();
    for(let page=0;page<pages;page++){
     result=await request(`media/?ticket=${item.id}${offset===null?'':'&offset='+offset}`,{signal});
     for(const row of result.results||[])rows.set(String(row.id),row);
     offset=result.next??null;
     if(offset===null)break;
    }
    if(!mounted.current||signal?.aborted)return;
    mediaPages.current=pages;
    setMedia(old=>shareSnapshot(old,{results:[...rows.values()],count:result.count||0,next:offset,loaded:true}));
    setMediaError('');
   }catch(e){if(!silent&&!signal?.aborted&&mounted.current)setMediaError('Не удалось загрузить медиатеку. '+e.message);}
  })();
  mediaPending.current=pending;
  pending.finally(()=>{mediaPending.current=null;if(!silent&&mounted.current)setMediaBusy(false);});
  return pending;
 },[request,item.id]);
 const refresh=useCallback(async signal=>{
  const id=++sequence.current;
  let denied=false;
  // Observe each endpoint independently: an earlier transient error must
  // not hide access denial, and denial must not wait on a stalled sibling.
  const check=path=>request(path,{signal}).catch(error=>{
   if(!denied&&mounted.current&&!signal?.aborted&&id===sequence.current&&[401,403].includes(error.status)){
    denied=true;onDenied.current();
   }
   throw error;
  });
  const [row,log]=await Promise.all([check(`tickets/${item.id}/`),check(`tickets/${item.id}/history/`)]);
  if(!mounted.current||signal?.aborted||id!==sequence.current)return;
  setTicket(old=>shareSnapshot(old,row));setHistory(old=>shareSnapshot(old,{events:log.events||[],comments:log.comments||[]}));
  if(user.message_receipts_api){request('notifications/receipts/',{method:'POST',signal,body:{target:'ticket',ids:[item.id]}}).catch(()=>{});if(log.comments?.length)request('notifications/receipts/',{method:'POST',signal,body:{target:'ticket_comment',ids:log.comments.slice(-200).map(c=>c.id)}}).catch(()=>{});}
 },[request,item.id,user.message_receipts_api]);
 useEffect(()=>{mounted.current=true;const abort=new AbortController();refresh(abort.signal).catch(e=>{if(!abort.signal.aborted)setError(e.message);});loadMedia(abort.signal);const timer=setInterval(()=>{if(!document.hidden&&!working.current){refresh(abort.signal).catch(()=>{});loadMedia(abort.signal,false,true);}},10000);return()=>{mounted.current=false;abort.abort();clearInterval(timer);};},[refresh,loadMedia]);
 const contactPhone=ticketContactPhone(ticket.contact_phone);
 const canCall=ticket.priority==='ENTRAPMENT'&&openStates.has(ticket.status)&&!!contactPhone;
 const canComment=openStates.has(ticket.status)&&(user.can_manage||user.on_duty||ticket.can_complete);
 const canUpload=!!(user.can_manage||ticket.can_complete||(ticket.status==='NEW'&&ticket.created_by===user.id&&user.can_create_ticket));
 const permissions={markRepair:ticket.can_mark_repair,correct:ticket.can_correct,repair:ticket.priority==='ENTRAPMENT'&&openStates.has(ticket.status)&&ticket.can_change_type,type:ticket.can_change_type,result:ticket.can_complete,attachments:canUpload,stop:ticket.can_stop,delay:ticket.can_record_work??ticket.can_complete,assign:ticket.can_assign??(ticket.status==='NEW'&&(user.can_manage||user.on_duty)),cancel:ticket.can_cancel,identify:ticket.can_identify_lift};
 useEffect(()=>{if(action&&confirmedActions.has(action)&&values.confirmationStamp!==ticket.updated_at){setAction(null);setValues(old=>({...old,peopleReleased:false,falseAlarm:false,repair:'',remaining:'',reason:'',typeReason:''}));setFiles([]);uploads.current.clear();setError('Заявка изменилась. Откройте актуальную карточку и подтвердите действие заново.');}else if(action&&!permissions[action])setAction(null);},[ticket,action,values.confirmationStamp]);
 const eligible=data.technicians.filter(t=>t.active&&t.can_receive_tasks!==false);
 const liftIds=[ticket.elevator,ticket.second_elevator,...(ticket.extra_elevators||[])].filter(Boolean);
 const liftAssignees=liftIds.map(id=>data.elevators.find(lift=>lift.id===id)?.assigned_technician);
 const [firstAssignee]=liftAssignees;
 const pinned=eligible.find(t=>t.id===firstAssignee&&liftAssignees.every(id=>id===firstAssignee));
 const close=()=>{if(!working.current)onClose();};
 const openAction=kind=>{if(working.current||!permissions[kind])return;setMenu(false);setError('');if(confirmedActions.has(kind))set('confirmationStamp',ticket.updated_at);if(kind==='cancel')set('falseAlarm',false);if(kind==='markRepair'||kind==='repair'){
  setValues(old=>({...old,repairAssignee:ticket.assigned_to?'':pinned?.id||'',markRepairReason:'',remaining:'',peopleReleased:false}));
 }if(kind==='correct'){const correction=correctionForm(ticket,data);setValues(old=>({...old,correction,correctionInitial:correction,correctionReason:'',correctionStamp:ticket.updated_at,peopleReleased:false}));}if(kind==='result')setValues(old=>({...old,peopleReleased:false}));if(kind==='type')setValues(old=>({...old,priority:ticket.priority,typeReason:'',remaining:'',peopleReleased:false}));setAction(kind);};
 const reloadCard=async()=>{
  try{await refresh();if(mediaPending.current)await mediaPending.current;await loadMedia();await onSaved();setRefreshError(false);}
  catch(e){record('ticket_refresh','detail',e.status||'error');if(mounted.current)setRefreshError(true);}
 };
 const run=async(fn,{closeAction=false}={})=>{
  if(working.current)return;
  working.current=true;setBusy(true);setError('');setInfo('');setRefreshError(false);
  try{
   let message;
   try{message=await fn();}
   catch(e){if(e.status===409&&confirmedActions.has(action)){setAction(null);setValues(old=>({...old,peopleReleased:false,falseAlarm:false,repair:'',remaining:'',reason:'',typeReason:''}));setFiles([]);uploads.current.clear();await reloadCard();}record('ticket_action',action||'transition',e.status||'error');setError(e.message||'Не удалось сохранить. Введённые данные остались в форме.');return;}
   if(closeAction)setAction(null);
   if(message)setInfo(message);
   record('ticket_action',action||'transition','ok');
   await reloadCard();
  }finally{working.current=false;if(mounted.current)setBusy(false);}
 };
 const retryCard=async()=>{
  if(working.current)return;
  working.current=true;setBusy(true);
  try{await reloadCard();}
  finally{working.current=false;if(mounted.current)setBusy(false);}
 };
 const addFiles=async selected=>{
  if(working.current)return;if(files.length+selected.length>8||selected.some(f=>f.size>MAX_FILE_BYTES)){setError('До 8 вложений за раз, по 100 МБ.');return;}
  working.current=true;setBusy(true);try{const prepared=await prepareImages(selected);setFiles(old=>[...old,...prepared]);setError('');}catch(e){setError(e.message);}finally{working.current=false;setBusy(false);}
 };
 const uploadFiles=async category=>{
  for(const file of files){let saved=uploads.current.get(file);if(!saved){saved={id:crypto.randomUUID(),done:false};uploads.current.set(file,saved);}if(!saved.done){const body=new FormData();body.append('kind','ticket');body.append('target_id',ticket.id);body.append('category',category);if(category==='RESULT')body.append('expected_updated_at',values.confirmationStamp);body.append('upload_id',saved.id);body.append('file',file);await request('media/uploads/',{method:'POST',body});saved.done=true;}setFiles(old=>old.filter(f=>f!==file));}
 };
 const saveAction=()=>run(async()=>{
  const path=`tickets/${ticket.id}/`;
  if(action==='result'){await uploadFiles('RESULT');await request(path+'complete/',{method:'POST',body:{work_description:values.repair.trim(),expected_updated_at:values.confirmationStamp,...(ticket.priority==='ENTRAPMENT'?{people_released:values.peopleReleased}:{})}});set('repair','');return 'Работы сохранены, заявка выполнена.';}
  const repairAssignment=permissions.assign&&values.repairAssignee?{assigned_to:Number(values.repairAssignee)}:{};
  if(action==='markRepair'){await request(path+'mark-repair/',{method:'POST',body:{reason:values.markRepairReason.trim(),...repairAssignment}});return 'Заявка передана в ремонт.';}
  if(action==='correct'){await request(path+'correct/',{method:'POST',body:{...correctionBody(values),reason:values.correctionReason.trim(),expected_updated_at:values.correctionStamp}});return 'Исправления сохранены в истории заявки.';}
  if(action==='attachments'){await uploadFiles('OTHER');return 'Вложения сохранены.';}
  const operations={repair:['transfer-to-repair/',{description:values.remaining.trim(),people_released:values.peopleReleased,...repairAssignment},'Люди освобождены. Заявка переведена в ремонт.'],type:['change-type/',{priority:values.priority,reason:values.typeReason.trim(),people_released:values.peopleReleased},'Тип заявки изменён. История сохранена.'],stop:['stop/',{reason:values.stopReason.trim()},'Остановка сохранена. Заявка остаётся открытой.'],delay:['long-repair/',{reason:values.delayReason.trim(),expected_date:values.expectedDate||null},'Длительный ремонт сохранён.'],assign:['assign/',{assigned_to:Number(values.assigned),reason:values.assignReason.trim()},'Исполнитель изменён с записью причины.'],cancel:['cancel/',{reason:values.reason.trim(),...(values.falseAlarm?{outcome:'false_alarm'}:{})},'Заявка отменена. Причина сохранена.'],identify:['identify-lift/',{elevator:Number(values.elevator)},'Лифт уточнён. История заявки сохранена.']};
  const [route,body,message]=operations[action];await request(path+route,{method:'POST',body:confirmedActions.has(action)?{...body,expected_updated_at:values.confirmationStamp}:body});return message;
 },{closeAction:true});
 const sendComment=()=>{if(!note.trim())return;run(async()=>{await request(`tickets/${ticket.id}/comment/`,{method:'POST',body:{body:note.trim()}});setNote('');return 'Комментарий сохранён.';});};
 const transition=async route=>run(async()=>{try{await request(`tickets/${ticket.id}/${route}/`,{method:'POST',...(route==='acknowledge-entrapment'?{body:{expected_updated_at:ticket.updated_at}}:{})});}catch(e){if(route==='acknowledge-entrapment'&&e.status===409)await reloadCard();throw e;}return route==='accept'?'Заявка принята вами в работу.':route==='resume'?'Ремонт продолжен.':'Застревание подтверждено.';});
 const primary=ticket.can_acknowledge_entrapment&&!ticket.entrapment_acknowledged?['Подтвердить застревание',()=>transition('acknowledge-entrapment')]:ticket.can_accept?['Принять заявку',()=>transition('accept')]:ticket.can_resume?['Продолжить ремонт',()=>transition('resume')]:ticket.can_complete?['Добавить результат',()=>openAction('result')]:null;
 const lift=data.elevators.find(l=>l.id===ticket.elevator),location=[lift?entranceLabel(lift):ticket.entrance_hint?'Подъезд '+ticket.entrance_hint:null,ticket.elevator?'Зав. № '+(ticket.elevator_factory_number||ticket.elevator_label||ticket.elevator):ticket.building||ticket.address?'Лифт не уточнён':null,ticket.second_elevator&&(ticket.second_elevator_label||'Лифт №'+ticket.second_elevator),...(ticket.extra_elevators||[]).map((id,i)=>ticket.extra_elevator_labels?.[i]||'Лифт №'+id),ticket.floor_hint?'Этаж '+ticket.floor_hint:null].filter(Boolean).join(' · ');
 const legacy=(ticket.photos||[]).filter(p=>!p.asset_id||!media.loaded),gallery=[...media.results,...legacy.map(p=>({id:'legacy-'+p.id,url:p.url,preview_url:p.url,content_type:'image/jpeg',name:'Фото заявки '+p.id}))];
 const timeline=[...history.events.filter(e=>!['commented','photo_added'].includes(e.action)).map(e=>({...e,key:'event-'+e.id,type:'event'})),...history.comments.map(c=>({...c,key:'comment-'+c.id,type:'comment'}))].sort((a,b)=>+new Date(b.created_at)-+new Date(a.created_at)||b.key.localeCompare(a.key));
 const assignee=ticket.technician_name||data.technicians.find(t=>t.id===ticket.assigned_to)?.full_name;
 const released=history.events.filter(e=>e.action==='type_changed'&&e.before==='ENTRAPMENT'&&e.after!=='ENTRAPMENT').sort((a,b)=>+new Date(b.created_at)-+new Date(a.created_at))[0];
 const secondary=<>{permissions.correct&&<button disabled={busy} onClick={()=>openAction('correct')}>Исправить заявку</button>}{permissions.type&&<button disabled={busy} onClick={()=>openAction('type')}>Изменить тип заявки</button>}{permissions.stop&&<button disabled={busy} onClick={()=>openAction('stop')}><TriangleAlert size={16}/>Лифт остановлен</button>}{permissions.delay&&<button disabled={busy} onClick={()=>openAction('delay')}><Clock size={16}/>Длительный ремонт</button>}{ticket.can_resume&&permissions.result&&<button disabled={busy} onClick={()=>openAction('result')}>Добавить результат</button>}</>;
 const footer=<footer className="ticket-detail-mobile-bar">{primary&&<button className="primary" disabled={busy} onClick={primary[1]}>{primary[0]}</button>}<button aria-label="Ещё действия" aria-expanded={menu} onClick={()=>setMenu(v=>!v)}><MoreHorizontal size={20}/>Ещё</button></footer>;
 return <>
 <div className="ticket-detail-page"><Dialog wide backIconOnly footer={footer} title={'Заявка #'+ticket.id} beforeClose={()=>!working.current} onClose={close}>
  <div className="ticket-detail-workspace">
   <header className="ticket-detail-heading"><div><button className="ticket-detail-back" onClick={()=>backNavigation.back()}><ArrowLeft size={16}/>К заявкам</button><h1>{ticket.address||'Без адреса'}</h1><p>{location}</p><div className="ticket-mobile-assignee">{ticket.assigned_to&&<Avatar name={assignee||'?'} url={ticket.assignee_avatar_url}/>}<span>{assignee||'Исполнитель не назначен'}{ticket.accepted_at&&' · принял '+date(ticket.accepted_at)}</span></div><div className="ticket-location-actions">{ticket.elevator&&<button onClick={()=>onOpenLift?.(ticket.elevator)}>{ticket.second_elevator?'Открыть '+(ticket.elevator_label||'лифт №'+ticket.elevator):'Открыть карточку лифта'}</button>}{ticket.second_elevator&&<button onClick={()=>onOpenLift?.(ticket.second_elevator)}>Открыть {ticket.second_elevator_label||'лифт №'+ticket.second_elevator}</button>}{(ticket.extra_elevators||[]).map((id,i)=><button key={id} onClick={()=>onOpenLift?.(id)}>Открыть {ticket.extra_elevator_labels?.[i]||'лифт №'+id}</button>)}{permissions.identify&&<button onClick={()=>openAction('identify')}>Уточнить лифт</button>}</div></div><div className="ticket-status-actions"><Badge value={ticketDisplayStatus(ticket)}/><span className={'ticket-priority '+(ticket.priority==='ENTRAPMENT'&&openStates.has(ticket.status)?'is-urgent':'')}>{ticket.priority==='ENTRAPMENT'&&ticket.status==='DONE'?'Застревание завершено':priorityNames[ticket.priority]||ticket.priority}</span><button className="icon-button" aria-label="Действия заявки" aria-expanded={menu} onClick={()=>setMenu(v=>!v)}><MoreHorizontal size={22}/></button></div></header>
   {ticket.priority==='ENTRAPMENT'&&openStates.has(ticket.status)&&<p className="ticket-alert"><TriangleAlert size={18}/>{ticket.entrapment_acknowledged?'Застревание подтверждено механиком.':'Застревание: люди в кабине.'}{!ticket.assigned_to&&' Исполнитель не назначен. Назначьте механика.'}</p>}
   {openStates.has(ticket.status)&&(permissions.repair||permissions.markRepair||ticket.can_complete&&(user.on_duty||user.role==='ADMIN'))&&<section className="ticket-field-actions" aria-label="Действия на месте">{permissions.markRepair&&<button type="button" disabled={busy} onClick={()=>openAction('markRepair')}><Wrench size={19}/>Передать в ремонт</button>}{permissions.repair&&<button type="button" className="primary" disabled={busy} onClick={()=>openAction('repair')}><Wrench size={19}/>Перевести в ремонт</button>}{ticket.can_complete&&<button type="button" className={permissions.repair?'':'primary'} disabled={busy} onClick={()=>openAction('result')}><CheckCircle2 size={19}/>Завершить заявку</button>}{permissions.repair&&<p>После освобождения людей: продолжите ремонт или завершите выполненную работу.</p>}</section>}
   {ticket.priority!=='ENTRAPMENT'&&released&&<p className="ticket-release-note"><CheckCircle2 size={18}/><span><b>Люди освобождены</b><small>Тип изменён на «{priorityNames[ticket.priority]||ticket.priority}» · {date(released.created_at)}</small></span></p>}
   {refreshError?<p className="ticket-detail-notice" role="status">{info?'Сохранено, не удалось обновить карточку':'Не удалось обновить карточку'} <button onClick={retryCard} disabled={busy}>Повторить загрузку карточки</button></p>:info&&<p className="ticket-detail-notice" role="status">{info}</p>}{error&&!action&&<p role="alert" className="error">{error}</p>}
   <div className="ticket-detail-columns"><div className="ticket-detail-main">
    <section className="ticket-detail-section"><h2>{ticket.title}</h2><p className="ticket-description">{ticket.description||'Описание не указано.'}</p><small>Создана {date(ticket.created_at)} · {ticket.created_by_name||'Ранее созданная заявка'}</small>
     <MessageReceipt user={user} target="ticket" id={ticket.id} own={false}>{ticket.delivery&&<p className="ticket-delivery">{ticketDeliveryLabel(ticket.delivery.state)}{(ticket.delivery.read_at||ticket.delivery.received_at)&&' · '+date(ticket.delivery.read_at||ticket.delivery.received_at)}</p>}<DeliveryDetails target="ticket" id={ticket.id} user={user}/></MessageReceipt>
     {callIntent&&<p role="status">{canCall?'Проверьте контакт заявителя. Нажмите «Позвонить», чтобы открыть набор номера.':'Телефон заявителя сейчас недоступен для этой заявки.'}</p>}
     {(ticket.contact_name||ticket.contact_phone)&&<details className="ticket-contact" open={callIntent||undefined}><summary>Контакт заявителя</summary><p>{ticket.contact_name} {ticket.contact_phone}</p>{canCall&&<a href={'tel:'+contactPhone}>Позвонить</a>}</details>}
    </section>
    {ticket.repair&&<section className="ticket-detail-section ticket-result"><h2><CheckCircle2 size={19}/>Выполненные работы</h2><p className="ticket-description">{ticket.repair}</p><small>{history.events.find(e=>e.action==='completed')?.actor&&'Выполнил: '+history.events.find(e=>e.action==='completed').actor+' · '}{date(ticket.completed_at)}</small></section>}
    {canAccessWarehouse(user)&&user.warehouse_api===1&&<TicketStock key={ticket.id} {...{user,ticket}}/>}
    {ticket.stopped_at&&<section className="ticket-detail-section ticket-stopped"><h2>{ticket.status==='DONE'?'Остановка в истории':'Лифт остановлен'}</h2><p className="ticket-description">{ticket.stop_reason}</p><small>{date(ticket.stopped_at)}</small></section>}
    {ticket.status==='LONG_REPAIR'&&<section className="ticket-detail-section"><h2>Длительный ремонт</h2><p className="ticket-description">{ticket.long_repair_reason}</p>{ticket.expected_repair_date&&<small>Ожидаемая дата: {ticket.expected_repair_date.split('-').reverse().join('.')}</small>}</section>}
    {ticket.cancellation_reason&&<section className="ticket-detail-section"><h2>Причина отмены</h2><p className="ticket-description">{ticket.cancellation_reason}</p></section>}
    <section className="ticket-detail-section"><header className="ticket-section-heading"><h2>Фото и видео · {Math.max(media.count,gallery.length)}</h2>{canUpload&&<button disabled={busy} onClick={()=>openAction('attachments')}><Camera size={16}/>Добавить фото</button>}</header>
     <div className="ticket-gallery">{gallery.map(asset=><a key={asset.id} href={asset.url} target="_blank" rel="noreferrer" title={asset.name} data-file-kind={asset.content_type?.startsWith('video/')?'video':undefined}>{asset.preview_url||asset.content_type?.startsWith('image/')?<img src={asset.preview_url||asset.url} alt={asset.name||'Фото заявки'} loading="lazy"/>:<Play size={30}/ >}{asset.content_type?.startsWith('video/')&&<span className="ticket-play"><Play size={18}/></span>}</a>)}</div>{!gallery.length&&!mediaError&&<p className="ticket-empty">Вложений пока нет.</p>}{mediaError&&<p className="ticket-empty">{mediaError}<button onClick={()=>loadMedia()}>Повторить загрузку</button></p>}{media.next!==null&&<button disabled={mediaBusy} onClick={()=>loadMedia(undefined,true)}>Показать ещё</button>}
    </section>
    <section className="ticket-detail-section"><h2>История заявки</h2><div className="ticket-timeline">{timeline.map(row=><article className={'ticket-timeline-row '+(row.type==='comment'?'is-comment':'')} key={row.key}><time dateTime={row.created_at}>{date(row.created_at)}</time><span className="ticket-timeline-dot"/><div>{row.type==='comment'?<MessageReceipt user={user} target="ticket_comment" id={row.id} own={row.author_id===user.id} receipt={row.receipt}><b>{row.kind==='RESULT'?'Результат ремонта · ':''}{row.author}</b><p>{row.body}</p></MessageReceipt>:<MessageReceipt user={user} target="ticket_event" id={row.id} own={false}><b>{eventNames[row.action]||row.action}</b><small>{row.actor||'Система'}</small>{row.action==='type_changed'&&<p>{priorityNames[row.before]||row.before} → {priorityNames[row.after]||row.after}</p>}{row.reason&&<p>{row.reason}</p>}</MessageReceipt>}</div></article>)}</div>{!timeline.length&&<p className="ticket-empty">Записей пока нет.</p>}
     {canComment&&<form className="ticket-comment" onSubmit={e=>{e.preventDefault();sendComment();}}>{canUpload&&<button type="button" aria-label="Прикрепить к заявке" disabled={busy} onClick={()=>openAction('attachments')}><Paperclip size={18}/></button>}<textarea aria-label="Добавить комментарий" placeholder="Добавить комментарий…" maxLength={4000} rows={2} value={note} disabled={busy} onChange={e=>setNote(e.target.value)}/><button aria-label="Отправить комментарий" disabled={busy||!note.trim()}><Send size={18}/></button></form>}
    </section>
   </div><aside className="ticket-detail-aside"><section className="ticket-detail-section"><h2>Исполнитель</h2><div className="ticket-assignee">{ticket.assigned_to&&<Avatar name={assignee||'?'} url={ticket.assignee_avatar_url}/>}<div><b>{assignee||'Не назначен'}</b><small>{ticket.accepted_at?'Принял '+date(ticket.accepted_at):'Ожидает принятия'}</small></div></div>{onDiscuss&&<button onClick={onDiscuss}><MessageSquare size={17}/>Обсудить в чате</button>}</section>
    <section className="ticket-detail-section ticket-detail-next"><h2>{primary?'Следующее действие':openStates.has(ticket.status)?'Ход заявки':'Заявка закрыта'}</h2><p>{ticket.can_complete?'Опишите результат и приложите фото ремонта.':ticket.can_accept?'Примите заявку, когда готовы приступить к работе.':ticket.can_acknowledge_entrapment&&!ticket.entrapment_acknowledged?'Подтвердите получение срочного обращения.':openStates.has(ticket.status)?'Изменения появятся в истории заявки.':'Результаты и история сохранены.'}</p>{primary&&<button className="primary ticket-desktop-primary" disabled={busy} onClick={primary[1]}>{primary[0]}</button>}<div className="ticket-secondary-actions">{secondary}</div></section>
   </aside></div>
   {menu&&<div className="ticket-more-menu"><div className="ticket-mobile-secondary">{secondary}</div>{permissions.assign&&<button onClick={()=>openAction('assign')}>Назначить исполнителя</button>}{permissions.cancel&&<button className="ticket-menu-danger" onClick={()=>openAction('cancel')}>Отменить заявку</button>}{onDiscuss&&<button onClick={()=>{setMenu(false);onDiscuss();}}>Обсудить в чате</button>}<button onClick={()=>setMenu(false)}>Скрыть меню</button></div>}
  </div>
 </Dialog></div>
 {action&&permissions[action]&&<TicketAction {...{action,busy,error,values,set,files,ticket,data}} eligible={eligible} repairCanAssign={permissions.assign} pinned={pinned} location={location} onClose={()=>{if(!working.current)setAction(null);}} onFiles={addFiles} onRemove={file=>setFiles(old=>old.filter(f=>f!==file))} onSave={saveAction}/>}
 </>;
}
