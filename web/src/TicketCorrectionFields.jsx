import React from 'react';
import {Field} from './components';
import TicketLocation from './TicketLocation';

export function correctionForm(ticket,data){
 const building=ticket.building||data.elevators.find(lift=>lift.id===ticket.elevator)?.building||'';
 return {
  title:ticket.title,description:ticket.description||'',priority:ticket.priority,
  building,elevator:ticket.elevator||'',secondElevator:ticket.second_elevator||'',
  extraElevators:ticket.extra_elevators||[],noAddress:!building&&!ticket.elevator,unknown:!!building&&!ticket.elevator,
  entrance_hint:ticket.entrance_hint||'',floor_hint:ticket.floor_hint||'',
  contact_name:ticket.contact_name||'',contact_phone:ticket.contact_phone||'',
  assigned_to:ticket.assigned_to||'',
 };
}

const mergeGroups=[
 ['Название',['title']],['Описание',['description']],
 ['Контакты заявителя',['contact_name','contact_phone']],
 ['Адрес, лифты, исполнитель и приоритет',['building','elevator','secondElevator','extraElevators','noAddress','unknown','entrance_hint','floor_hint','assigned_to','priority']],
];
const sameCorrection=(a,b,fields)=>fields.every(key=>JSON.stringify(a[key])===JSON.stringify(b[key]));
export function reconcileCorrection(initial,draft,latest,operationalChange){
 const merged={...latest},conflicts=[];
 for(const [label,fields] of mergeGroups){
  if(sameCorrection(initial,draft,fields)||sameCorrection(draft,latest,fields))continue;
  if(!sameCorrection(initial,latest,fields)||(operationalChange&&fields.includes('priority'))){conflicts.push(label);continue;}
  for(const key of fields)merged[key]=draft[key];
 }
 return {merged,conflicts};
}

const priorities=[['NORMAL','Ремонт (обычная заявка)'],['ENTRAPMENT','Застревание'],['EMERGENCY','Аварийная'],['HIGH','Высокий приоритет'],['LOW','Низкий приоритет']];
export const correctionLocationLocked=ticket=>!!ticket.stopped_at&&!['DONE','CANCELED'].includes(ticket.status);

export function correctionBody(values){
 const form=values.correction, initial=values.correctionInitial;
 const fields=['title','description','priority','entrance_hint','floor_hint','contact_name','contact_phone'];
 const body=Object.fromEntries(fields.filter(key=>form[key]!==initial[key]).map(key=>[key,form[key]]));
 if(['building','elevator','secondElevator','extraElevators'].some(key=>JSON.stringify(form[key])!==JSON.stringify(initial[key]))){
  Object.assign(body,{building:form.building||null,elevator:form.elevator||null,
   second_elevator:form.secondElevator||null,extra_elevators:form.extraElevators});
 }
 if(String(form.assigned_to)!==String(initial.assigned_to))body.assigned_to=form.assigned_to?Number(form.assigned_to):null;
 if(values.peopleReleased)body.people_released=true;
 return body;
}

export default function TicketCorrectionFields({values,set,ticket,data,eligible}){
 const form=values.correction;
 const setForm=update=>set('correction',update(form));
 const change=(key,value)=>setForm(current=>({...current,[key]:value}));
 const {building,elevator,secondElevator,extraElevators}=values.correctionInitial;
 const originalLocation={
  building:building?{id:building,address:ticket.address||'Адрес №'+building}:null,
  lifts:[elevator,secondElevator,...extraElevators].filter(Boolean).map(id=>({
   id,entrance_kind:'LIFT',entrance:'Лифт №'+id+' (архив)',
  })),
 };
 const needsRelease=values.correctionInitial.priority==='ENTRAPMENT'&&form.priority!=='ENTRAPMENT';
 return <>
  <TicketLocation {...{form,data,setForm}} originalLocation={originalLocation} locked={correctionLocationLocked(ticket)}/>
  {ticket.can_change_type&&<Field label="Тип заявки / приоритет"><select value={form.priority} onChange={event=>change('priority',event.target.value)}>
   {priorities.map(([value,label])=><option key={value} value={value}>{label}</option>)}
  </select></Field>}
  {form.priority==='ENTRAPMENT'&&form.secondElevator&&<p className="notice">Для застревания оставьте один лифт или отметьте, что лифт пока неизвестен.</p>}
  {needsRelease&&<label className="ticket-release-check"><input type="checkbox" checked={values.peopleReleased} onChange={e=>set('peopleReleased',e.target.checked)}/>Люди освобождены из кабины</label>}
  {ticket.can_assign&&<Field label="Исполнитель"><select value={form.assigned_to} onChange={e=>change('assigned_to',e.target.value)}>
   <option value="" disabled={ticket.status!=='NEW'||form.priority==='ENTRAPMENT'}>{form.elevator&&!form.secondElevator&&form.priority!=='ENTRAPMENT'?'По закреплению лифта':'Не назначен'}</option>
   {form.assigned_to&&!eligible.some(person=>person.id===Number(form.assigned_to))&&<option value={form.assigned_to}>{ticket.technician_name||'Текущий исполнитель'}</option>}
   {eligible.map(person=><option key={person.id} value={person.id}>{person.full_name}</option>)}
  </select></Field>}
  <Field label="Название"><input required maxLength={200} value={form.title} onChange={e=>change('title',e.target.value)}/></Field>
  <Field label="Описание"><textarea rows={4} maxLength={2000} value={form.description} onChange={e=>change('description',e.target.value)}/></Field>
  <div className="ticket-two-fields">
   <Field label="Имя заявителя"><input maxLength={150} value={form.contact_name} onChange={e=>change('contact_name',e.target.value)}/></Field>
   <Field label="Телефон заявителя"><input type="tel" maxLength={50} value={form.contact_phone} onChange={e=>change('contact_phone',e.target.value)}/></Field>
  </div>
  <Field label="Причина исправления"><textarea required minLength={5} maxLength={500} value={values.correctionReason} onChange={e=>set('correctionReason',e.target.value)} placeholder="Например, заявитель уточнил адрес"/></Field>
 </>;
}
