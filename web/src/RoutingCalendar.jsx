import React,{useEffect,useState} from 'react';
import {api,record} from './api';
import {Field} from './components';

const weekdays=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];

function DateExceptions({label,dates,onChange}){
 const [value,setValue]=useState('');
 return <div><Field label={label}><input type="date" value={value} onChange={e=>setValue(e.target.value)}/></Field>
  <button type="button" disabled={!value||dates.includes(value)} onClick={()=>{onChange([...dates,value].sort());setValue('');}}>Добавить дату</button>
  <ul>{dates.map(day=><li key={day}>{day.split('-').reverse().join('.')} <button type="button" onClick={()=>onChange(dates.filter(d=>d!==day))} aria-label={'Убрать '+day}>Убрать</button></li>)}</ul>
 </div>;
}

export default function RoutingCalendar({user}){
 const [saved,setSaved]=useState(null),[draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const load=async signal=>{
  try{const value=await api('duty/routing/',{organization:user.organization_id,signal});if(!signal?.aborted){setSaved(value);setDraft(value);setMessage('');}}
  catch(e){if(!signal?.aborted)setMessage(e.message);}
 };
 useEffect(()=>{const abort=new AbortController();load(abort.signal);return()=>abort.abort();},[user.organization_id]);
 const edit=(key,value)=>{setDraft(current=>({...current,[key]:value}));setMessage('');};
 const save=async e=>{e.preventDefault();setBusy(true);try{
  const value=await api('duty/routing/',{organization:user.organization_id,method:'PUT',body:{previous:saved,policy:draft}});
  setSaved(value);setDraft(value);setMessage('Правило применяется к новым заявкам.');record('duty','routing','saved');
 }catch(e){setMessage(e.message);}finally{setBusy(false);}};
 return <details className="plan-panel routing-calendar"><summary>Кому назначать заявки</summary>
 {draft&&<form onSubmit={save}><fieldset disabled={busy}>
  <label className="plan-check"><input type="checkbox" checked={draft.enabled} onChange={e=>edit('enabled',e.target.checked)}/>Вне рабочего времени и в выходные — дежурному</label>
  {draft.enabled&&<>
   <p>В рабочее время заявки идут по закреплению лифта. Дежурного для остальных часов берём из опубликованной смены с учётом подмены.</p>
   <div className="plan-fields"><Field label="Начало рабочего дня"><input type="time" required value={draft.start} onChange={e=>edit('start',e.target.value)}/></Field>
   <Field label="Конец рабочего дня"><input type="time" required value={draft.end} onChange={e=>edit('end',e.target.value)}/></Field></div>
   <p>Часовой пояс организации · {user.timezone}</p><fieldset><legend>Еженедельные выходные</legend><div className="actions">{weekdays.map((day,i)=><label key={day}><input type="checkbox" checked={draft.weekends.includes(i)} onChange={e=>edit('weekends',e.target.checked?[...draft.weekends,i].sort():draft.weekends.filter(d=>d!==i))}/>{day}</label>)}</div></fieldset>
   <DateExceptions label="Дополнительные выходные и праздники" dates={draft.days_off} onChange={v=>edit('days_off',v)}/>
   <DateExceptions label="Перенесённые рабочие дни" dates={draft.working_dates} onChange={v=>edit('working_dates',v)}/>
   <p>Если в графике нет доступного дежурного, диспетчер может выбрать механика вручную. Без выбора заявка сохранится без исполнителя.</p>
  </>}<button className="primary" disabled={busy||JSON.stringify(saved)===JSON.stringify(draft)}>Сохранить правило</button>
 </fieldset></form>}
 {message&&<p role="status">{message}</p>}{(!draft||message)&&<button type="button" disabled={busy} onClick={()=>load()}>Загрузить сохранённое правило</button>}
 </details>;
}
