import React,{useState} from 'react';
import {Check,ChevronsUpDown,X} from 'lucide-react';
import {entranceLabel} from './LiftDocuments';

const formatCount=count=>count===1?'1 лифт':count+' лифта';
function entranceGroup(lift) {
 if(lift.entrance_kind==='LIFT')return 'Лифты дома';
 const text=entranceLabel(lift);
 const number=text.match(/^подъезд\s+№?\s*(\d+)(?=\s|\(|$)/iu)?.[1];
 return number?'Подъезд '+number:text;
}
function liftName(lift) {
 return lift.entrance_kind==='LIFT'&&lift.entrance?entranceLabel(lift):
  lift.display_number||lift.factory_number||lift.inventory_number||'Лифт №'+lift.id;
}
export default function TicketLiftPicker({lifts,selected,onChange,limit}) {
 const [group,setGroup]=useState('');
 const groups=new Map();
 for(const lift of lifts){
  const name=entranceGroup(lift);
  if(!groups.has(name))groups.set(name,[]);
  groups.get(name).push(lift);
 }
 if(!groups.size)return <p className="ticket-hint">В доме нет доступных лифтов.</p>;
 const active=groups.has(group)?group:entranceGroup(lifts.find(lift=>lift.id===selected[0])||lifts[0]);
 const rows=groups.get(active);
 const remove=id=>onChange(selected.filter(value=>value!==id));
 const toggle=id=>selected.includes(id)?remove(id):onChange(limit===1?[id]:[...selected,id]);
 const pair=rows.map(row=>row.id);
 const allSelected=pair.every(id=>selected.includes(id));
 return <section className="ticket-elevator-picker" aria-label="Лифт в выбранном доме">
  <div className="ticket-elevator-heading"><strong>Лифты</strong><span aria-live="polite">{selected.length?formatCount(selected.length)+' в заявке':'Лифты не выбраны'}</span></div>
  {groups.size>1&&<div className="ticket-entrances" role="group" aria-label="Подъезды">{[...groups.keys()].map(name=><button type="button" key={name} aria-pressed={active===name} onClick={()=>setGroup(name)}>{name}</button>)}</div>}
  <div className="ticket-elevator-heading"><b>{active}</b>{limit===2&&rows.length===2&&
   <button type="button" className="ticket-pair" onClick={()=>onChange(allSelected?[]:pair)}>{allSelected?'Снять выбор':'Выбрать оба'}</button>}</div>
  <div className="ticket-elevator-grid" role="group" aria-label={active}>
   {rows.map(lift=>{
    const checked=selected.includes(lift.id);
    const subtype=lift.entrance_kind==='LIFT'?'':entranceLabel(lift).slice(active.length).trim().replace(/^\(|\)$/g,'');
    return <button type="button" key={lift.id} className="ticket-elevator-card" aria-pressed={checked} disabled={limit>1&&selected.length>=limit&&!checked} onClick={()=>toggle(lift.id)}>
     <span className="ticket-elevator-icons"><ChevronsUpDown size={18} aria-hidden="true"/><span className="ticket-elevator-check">{checked&&<Check size={12} aria-hidden="true"/>}</span></span>
     <strong>{liftName(lift)}</strong><small>{[subtype||lift.model,lift.capacity_kg&&lift.capacity_kg+' кг'].filter(Boolean).join(' · ')}</small>
    </button>;
   })}
  </div>
  {selected.length>0&&<div className="ticket-selected-lifts" aria-label="Выбранные лифты">{selected.map(id=>{
   const lift=lifts.find(row=>row.id===id);
   return lift&&<button type="button" key={id} aria-label={'Убрать '+liftName(lift)} onClick={()=>remove(id)}>{liftName(lift)}<X size={13}/></button>;
  })}</div>}
  {limit===1&&<p className="ticket-hint">Для застревания выберите один лифт.</p>}
 </section>;
}
