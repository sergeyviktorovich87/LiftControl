import {backNavigation} from './useBackLayer';
import React,{useEffect,useRef,useState} from 'react';
import {Camera,Paperclip,X,TriangleAlert} from 'lucide-react';
import {Dialog,Field} from './components';
import {api,record} from './api';
import {prepareImages} from './imageCompression';
import {MAX_FILE_BYTES} from './uploadLimits';
import {formatLiftCount} from './TicketLiftPicker';
import TicketLocation from './TicketLocation';
import './tickets.css';
const pendingTicketCreates=new Map();
const uncertainCreate=e=>!e.status||e.status>=500||[408,409,429].includes(e.status);
const ticketDraftDigest=async body=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(body)))),byte=>byte.toString(16).padStart(2,'0')).join('');
function pendingTicket(key){
 if(pendingTicketCreates.has(key))return pendingTicketCreates.get(key);
 try {
  const saved=JSON.parse(sessionStorage.getItem(key));
  if(saved&&/^[0-9a-f-]{36}$/i.test(saved.id)&&/^[0-9a-f]{64}$/.test(saved.digest)&&Number.isFinite(Date.parse(saved.occurred_at)))return saved;
 }catch{}
 return null;
}
function setPendingTicket(key,value){
 pendingTicketCreates.set(key,value);
 try{if(value)sessionStorage.setItem(key,JSON.stringify(value));else sessionStorage.removeItem(key);}catch{}
}

export default function TicketCreate({item={},data,user,onClose,onSaved}){
 const lift=data.elevators.find(e=>e.id===item.elevator);
 const recoveryKey='liftcontrol-ticket-create:'+user.id+':'+user.organization_id;
 const [unresolved,setUnresolved]=useState(()=>pendingTicket(recoveryKey));

 const [form,setForm]=useState({building:lift?.building||'',elevator:lift?.id||'',secondElevator:'',extraElevators:[],unknown:false,noAddress:false,title:'',description:'',priority:'NORMAL',kind:'fault',entrance_hint:'',floor_hint:'',contact_name:'',contact_phone:'',assigned_to:''});
 // The initial form includes automatic lift defaults. Keep the snapshot only in memory.
 const initialForm=useRef(form);
 const [files,setFiles]=useState([]),[busy,setBusy]=useState(false),[error,setError]=useState(''),[stage,setStage]=useState('');
 const op=useRef(null),priorUncertainty=useRef(false),working=useRef(false),created=useRef(null),uploads=useRef(new Map()),[locked,setLocked]=useState(false);
 const clearUnresolved=id=>{
  if(pendingTicket(recoveryKey)?.id!==id)return;
  setPendingTicket(recoveryKey,null);setUnresolved(null);
 };
 const useSeparateTicket=()=>{
  if(working.current)return;
  const previous=pendingTicket(recoveryKey);
  if(previous)clearUnresolved(previous.id);
  if(!created.current){op.current=null;priorUncertainty.current=false;setLocked(false);setError('');}
 };
 const set=(key,value)=>{if(!locked)setForm(f=>({...f,[key]:value}));};
 const lifts=data.elevators.filter(e=>e.active&&e.building===Number(form.building));
 const route=user.ticket_routing;
 const dutyRouting=route?(route.reason==='shift'||route.reason!=='lift'&&route.available):user.duty_shift?.assignment_mode==='DUTY';
 const missingDuty=route&&['day_off','after_hours'].includes(route.reason)&&!route.available;
 const selected=[form.elevator,form.secondElevator,...form.extraElevators].filter(Boolean);
 const differentAssignees=selected.length>1&&new Set(selected.map(id=>lifts.find(l=>l.id===id)?.assigned_technician??null)).size>1;
 const setType=(kind,priority)=>setForm(f=>({...f,kind,priority,...(priority==='ENTRAPMENT'&&f.secondElevator?{secondElevator:'',extraElevators:[]}:{})}));

 const eligible=data.technicians.filter(t=>t.active&&t.can_receive_tasks!==false);
 const add=async selected=>{if((locked&&!created.current)||working.current)return;if(selected.length+files.length>8||selected.some(f=>f.size>MAX_FILE_BYTES)){setError('До 8 вложений по 100 МБ.');return;}working.current=true;setBusy(true);try{const images=await prepareImages(selected);setFiles(old=>[...old,...images]);setError('');}catch(e){setError(e.message);}finally{working.current=false;setBusy(false);}};
 useEffect(()=>{const warning=e=>{if(op.current){e.preventDefault();e.returnValue='';}};window.addEventListener('beforeunload',warning);return()=>window.removeEventListener('beforeunload',warning);},[]);
 const hasUnsavedChanges=()=>files.some(file=>!uploads.current.get(file)?.done)||
  (!created.current&&JSON.stringify(form)!==JSON.stringify(initialForm.current));
 const close=()=>{if(working.current)return;if(created.current){op.current=null;void onSaved();}onClose();};
 const removeFile=file=>{
  const upload=uploads.current.get(file);
  if(working.current||upload?.done||(upload&&!upload.removable))return;
  uploads.current.delete(file);
  setFiles(old=>old.filter(entry=>entry!==file));setError('');
 };
 const submit=async event=>{event.preventDefault();if(working.current||(!created.current&&!user.can_create_ticket))return;working.current=true;setBusy(true);setError('');
  try{
   if(!op.current){
    if(!form.noAddress&&(!form.building||!form.unknown&&!form.elevator))throw Error('Выберите дом и укажите лифт либо отметьте, что он пока неизвестен.');
    const description=form.description.trim();if(!description&&form.priority!=='ENTRAPMENT')throw Error('Опишите, что случилось.');
    const title=form.title.trim()||(form.kind==='other'?'Обращение':form.priority==='ENTRAPMENT'?'Застревание':'Неисправность')+(description?': '+description.split('\n')[0].slice(0,170):'');
    const body={building:form.noAddress?null:Number(form.building),elevator:form.noAddress||form.unknown?null:Number(form.elevator),...(!form.noAddress&&!form.unknown&&form.secondElevator?{second_elevator:form.secondElevator}:{}),...(!form.noAddress&&!form.unknown&&form.extraElevators.length?{extra_elevators:form.extraElevators}:{}),title,description,priority:form.priority,entrance_hint:form.noAddress?'':form.entrance_hint.trim(),floor_hint:form.noAddress?'':form.floor_hint.trim(),contact_name:form.contact_name.trim(),contact_phone:form.contact_phone.trim(),...(!dutyRouting&&form.assigned_to?{assigned_to:Number(form.assigned_to)}:{})};
    const digest=await ticketDraftDigest(body);
    const previous=pendingTicket(recoveryKey);
    if(previous&&previous.digest!==digest){
     setUnresolved(previous);
     throw Error('Предыдущая отправка ещё не подтверждена. Проверьте список «Заявки» либо выберите «Оформить отдельную заявку», если это другой вызов.');
    }
    priorUncertainty.current=!!previous;
    const identity=previous||{id:crypto.randomUUID(),occurred_at:new Date().toISOString(),digest};
    // Keep only an opaque UUID, time and fingerprint in this tab, never
    // the ticket contents, a contact or any attachment.
    setPendingTicket(recoveryKey,identity);setUnresolved(identity);
    op.current={id:identity.id,type:'create',occurred_at:identity.occurred_at,body};setLocked(true);
   }
   if(!created.current){
    setStage('Создание заявки…');
    const attempt=op.current;
    try{
     const result=await api('mobile/sync/',{method:'POST',organization:user.organization_id,body:attempt});
     if(!result.ticket?.id)throw Error('Сервер не подтвердил номер заявки. Повторите отправку той же заявки.');
     created.current=result.ticket;clearUnresolved(attempt.id);
    }catch(e){
     if(!priorUncertainty.current&&!uncertainCreate(e)){clearUnresolved(attempt.id);op.current=null;setLocked(false);}
     else priorUncertainty.current=true;
     throw e;
    }
   }
   for(const [index,file]of files.entries()){
    let upload=uploads.current.get(file);if(upload?.done)continue;if(!upload){upload={id:crypto.randomUUID(),done:false,removable:false};uploads.current.set(file,upload);}
    setStage(`Заявка №${created.current.id} создана. Загрузка вложения ${index+1} из ${files.length}…`);
    const body=new FormData();body.append('kind','ticket');body.append('target_id',created.current.id);body.append('category','OTHER');body.append('upload_id',upload.id);body.append('file',file);try{await api('media/uploads/',{method:'POST',body});upload.done=true;}
    catch(e){upload.removable=[400,413,415,422].includes(e.status);throw e;}
   }
   record('tickets','create','ok');record('tickets','lift-count',String(selected.length));op.current=null;await onSaved();onClose();
  }catch(e){record('tickets','create',e.status||'error');setError((created.current?`Заявка №${created.current.id} уже создана. Повтор отправит только незагруженные файлы. `:'')+(e.message||'Не удалось сохранить заявку.'));}finally{working.current=false;setBusy(false);setStage('');}
 };
 return <div className="ticket-create"><Dialog wide title="Новая заявка" beforeClose={()=>!working.current} confirmChanges={!created.current} hasUnsavedChanges={hasUnsavedChanges} onClose={close}><form className="ticket-create-form" onSubmit={submit}>
  <p className="ticket-intro">Укажите, что случилось. Заявку можно создать без адреса.</p>
  {unresolved&&!created.current&&<section className="notice" role="status"><p>Предыдущая отправка не подтверждена и могла дойти. Проверьте список «Заявки». Для повтора укажите те же сведения. Если это другой вызов, его можно оформить отдельно.</p><button type="button" disabled={busy} onClick={useSeparateTicket}>Оформить отдельную заявку</button></section>}
  {!user.can_create_ticket&&<p className="notice">Создание доступно диспетчеру или дежурному механику.</p>}
  <fieldset disabled={busy||locked||!user.can_create_ticket}>
   <section className="ticket-form-section ticket-assignee"><Field label="Исполнитель"><select disabled={dutyRouting} required={!missingDuty&&!dutyRouting&&differentAssignees} value={dutyRouting?'':form.assigned_to} onChange={e=>set('assigned_to',e.target.value)}><option value="">{dutyRouting?'Все новые заявки — '+user.duty_shift.technician_name:missingDuty?'Без исполнителя — дежурный недоступен':form.priority==='ENTRAPMENT'?'Автоматически — текущий дежурный механик':form.noAddress?'Без исполнителя':differentAssignees?'Выберите исполнителя':'Закреплённый механик'}</option>{eligible.map(t=><option key={t.id} value={t.id}>{t.full_name}</option>)}</select></Field>{dutyRouting&&<p className="ticket-hint">{route?.reason==='day_off'?'Сегодня выходной по графику.':route?.reason==='after_hours'?'Сейчас нерабочее время организации.':'В этой смене все заявки назначаются дежурному.'}</p>}{missingDuty&&<p className="notice">Нет доступного дежурного. Выберите исполнителя вручную или сохраните заявку без назначения.</p>}</section>
   <TicketLocation {...{form,data,setForm}} />
   <section className="ticket-form-section"><h3>Что случилось</h3><div className="ticket-kind" role="group" aria-label="Тип обращения">{[['fault','Неисправность'],['entrapment','Застревание'],['other','Другой вопрос']].map(([kind,label])=><button key={kind} type="button" aria-pressed={form.kind===kind} className={kind==='entrapment'?'ticket-urgent-choice':''} onClick={()=>setType(kind,kind==='entrapment'?'ENTRAPMENT':'NORMAL')}>{kind==='entrapment'&&<TriangleAlert size={16}/ >}{label}</button>)}</div>
    {form.kind==='entrapment'&&<p className="ticket-urgent-note">Люди в кабине. Причину можно уточнить позже. По умолчанию исполнитель — текущий дежурный механик.</p>}
    <Field label={form.priority==='ENTRAPMENT'?'Описание · необязательно':'Описание *'}><textarea required={form.priority!=='ENTRAPMENT'} maxLength={2000} rows={4} placeholder="Что произошло и что сообщил заявитель" value={form.description} onChange={e=>set('description',e.target.value)}/></Field>
   </section>
   <details className="ticket-form-section"><summary>Контакт заявителя · необязательно</summary><div className="ticket-two-fields"><Field label="Имя заявителя"><input maxLength={150} value={form.contact_name} onChange={e=>set('contact_name',e.target.value)}/></Field><Field label="Телефон заявителя"><input type="tel" maxLength={50} value={form.contact_phone} onChange={e=>set('contact_phone',e.target.value)}/></Field></div></details>
   <details className="ticket-form-section"><summary>Дополнительно</summary><Field label="Приоритет"><select value={form.priority} onChange={e=>setType(e.target.value==='ENTRAPMENT'?'entrapment':form.kind==='entrapment'?'fault':form.kind,e.target.value)}>{[['NORMAL','Обычный'],['HIGH','Высокий'],['ENTRAPMENT','Застревание'],['EMERGENCY','Аварийный'],['LOW','Низкий']].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field><Field label="Краткое название — необязательно"><input maxLength={200} value={form.title} onChange={e=>set('title',e.target.value)}/></Field></details>
  </fieldset>
  <fieldset className="ticket-form-section" disabled={busy||(locked&&!created.current)||(!user.can_create_ticket&&!created.current)}><legend>Вложения</legend>
    <div className="actions"><label className="button attachment-picker"><Camera size={17}/>Снять фото<input type="file" aria-label="Снять фото заявки" capture="environment" accept="image/jpeg,image/png,image/webp" onChange={e=>{add([...e.target.files]);e.target.value='';}}/></label><label className="button attachment-picker"><Paperclip size={17}/>Прикрепить файл<input type="file" aria-label="Вложения новой заявки" multiple accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm" onChange={e=>{add([...e.target.files]);e.target.value='';}}/></label></div><small className="ticket-hint">Фото и видео · до 8 файлов по 100 МБ</small>
    {files.length>0&&<ul className="ticket-file-list">{files.map((file,index)=>{
     const upload=uploads.current.get(file);
     return <li key={upload?.id||index}><span>{file.name}{upload?.done?' · загружен':''}</span>{(!upload||upload.removable)&&<button type="button" aria-label={'Убрать '+file.name} onClick={()=>removeFile(file)}><X size={15}/></button>}</li>;
    })}</ul>}
  </fieldset>
  {error&&<p className="error" role="alert">{error}</p>}{stage&&<p role="status">{stage}</p>}
  <footer className="ticket-create-footer">{selected.length>1&&<p className="ticket-lift-summary">Одна заявка · {formatLiftCount(selected.length)}</p>}<small>* Обязательные поля</small><button type="button" disabled={busy} onClick={()=>backNavigation.back()}>{created.current?'Закрыть':'Отмена'}</button><button className="primary" disabled={busy||(!user.can_create_ticket&&!created.current)}>{busy?'Сохранение…':created.current?(files.some(file=>!uploads.current.get(file)?.done)?'Повторить сохранение':'Готово'):locked?'Повторить сохранение':'Создать заявку'}</button></footer>
 </form></Dialog></div>;
}
