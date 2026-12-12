import React,{useEffect,useState} from 'react';
import {api,record} from './api';
import {Field} from './components';

const weekdays=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];

function DateExceptions({label,dates,onChange}){
 const [value,setValue]=useState('');
 return <div className="work-schedule-exceptions">
  <Field label={label}><input type="date" value={value} onChange={event=>setValue(event.target.value)}/></Field>
  <button type="button" disabled={!value||dates.includes(value)} onClick={()=>{
   onChange([...dates,value].sort());
   setValue('');
  }}>Добавить дату</button>
  {dates.length>0&&<ul>{dates.map(day=><li key={day}><time dateTime={day}>{day.split('-').reverse().join('.')}</time> <button type="button" onClick={()=>onChange(dates.filter(date=>date!==day))} aria-label={'Убрать '+day}>Убрать</button></li>)}</ul>}
 </div>;
}

export default function RoutingCalendar({user,onSaved}){
 const [saved,setSaved]=useState(null),[draft,setDraft]=useState(null);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState(null);

 const load=async signal=>{
  setBusy(true);
  try{
   const value=await api('duty/routing/',{organization:user.organization_id,signal});
   if(signal?.aborted)return;
   setSaved(value);
   setDraft(value);
   setMessage(null);
  }catch(error){
   if(!signal?.aborted)setMessage({text:error.message,reload:true});
  }finally{
   if(!signal?.aborted)setBusy(false);
  }
 };
 useEffect(()=>{
  const abort=new AbortController();
  load(abort.signal);
  return()=>abort.abort();
 },[user.organization_id]);

 const edit=(key,value)=>{
  setDraft(current=>({...current,[key]:value}));
  setMessage(current=>current?.reload?current:null);
 };
 const save=async event=>{
  event.preventDefault();
  setBusy(true);
  try{
   const value=await api('duty/routing/',{organization:user.organization_id,method:'PUT',body:{previous:saved,policy:draft}});
   setSaved(value);
   setDraft(value);
   setMessage({text:'Рабочий график сохранён. Правило применяется к новым заявкам.'});
   record('duty','routing','saved');
  }catch(error){
   setMessage({text:error.message,reload:error.status===409,error:true});
   record('duty','routing',error.status||'error');
   return;
  }finally{
   setBusy(false);
  }
  onSaved?.();
 };

 return <div className="work-schedule">
  {!draft&&busy&&<p role="status">Загрузка рабочего графика…</p>}
  {draft&&<form onSubmit={save}><fieldset className="work-schedule-fields" disabled={busy}>
   <fieldset className="work-schedule-week">
    <legend>Рабочие дни</legend>
    <div className="work-schedule-days">{weekdays.map((day,index)=><button type="button" key={day} aria-pressed={!draft.weekends.includes(index)} onClick={()=>{
     const weekends=draft.weekends.includes(index)?draft.weekends.filter(value=>value!==index):[...draft.weekends,index].sort();
     edit('weekends',weekends);
    }}>{day}</button>)}</div>
   </fieldset>
   <div className="work-schedule-hours">
    <Field label="Начало рабочего дня"><input type="time" required value={draft.start} onChange={event=>edit('start',event.target.value)}/></Field>
    <Field label="Конец рабочего дня"><input type="time" required value={draft.end} onChange={event=>edit('end',event.target.value)}/></Field>
   </div>
   <p className="muted">Часовой пояс организации · {user.timezone}</p>
   <fieldset className="work-schedule-week">
    <legend>Исключения из графика</legend>
    <DateExceptions label="Дополнительные выходные и праздники" dates={draft.days_off} onChange={value=>edit('days_off',value)}/>
    <DateExceptions label="Перенесённые рабочие дни" dates={draft.working_dates} onChange={value=>edit('working_dates',value)}/>
   </fieldset>
   <div className="work-schedule-routing">
    <h3>Назначение новых заявок</h3>
    <p>В рабочее время обычные заявки идут закреплённому механику лифта.</p>
    <label className="work-schedule-switch"><input type="checkbox" checked={draft.enabled} onChange={event=>edit('enabled',event.target.checked)}/>Вне рабочего времени — все заявки дежурному</label>
    {draft.enabled&&<p>Правило действует также в выходные и праздники. Если дежурного нет, можно назначить исполнителя вручную или оставить заявку без исполнителя.</p>}
    <a href="#duty">Настроить назначение на отдельную смену</a>
   </div>
   <button className="primary" disabled={busy||message?.reload||JSON.stringify(saved)===JSON.stringify(draft)}>Сохранить график</button>
  </fieldset></form>}
  {message&&<p className={message.error||message.reload?'error':'notice'} role={message.error||message.reload?'alert':'status'}>{message.text}</p>}
  {message?.reload&&<button type="button" disabled={busy} onClick={()=>load()}>Загрузить сохранённый график</button>}
 </div>;
}
