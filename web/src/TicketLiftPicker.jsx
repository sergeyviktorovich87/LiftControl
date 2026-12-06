import React,{useState} from 'react';
import {Check,ChevronsUpDown} from 'lucide-react';
import {entranceLabel} from './LiftDocuments';

export function formatLiftCount(count) {
 const last=count%10, teens=count%100>=11&&count%100<=14;
 return count+' '+(!teens&&last===1?'лифт':!teens&&last>=2&&last<=4?'лифта':'лифтов');
}
function entranceGroup(lift) {
 if(lift.entrance_kind==='LIFT')return 'Лифты дома';
 const number=entranceLabel(lift).match(/^подъезд\s+№?\s*(\d+)(?=\s|\(|$)/iu)?.[1];
 return number?'Подъезд '+number:'Лифты дома';
}
function liftName(lift) {
 const raw=String(lift.entrance||'').trim();
 if(lift.entrance_kind==='LIFT')return raw||'Не указан';
 const part=raw.replace(/^(?:подъезд\s*)?№?\s*\d+(?=\s|\(|$)/iu,'').trim().replace(/^\((.*)\)$/u,'$1').trim();
 return (part||raw||'Не указан').replace(/^./u,c=>c.toLocaleUpperCase('ru'));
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
 const ids=rows.map(row=>row.id), allSelected=ids.every(id=>selected.includes(id));
 const selectAll=()=>onChange(allSelected?selected.filter(id=>!ids.includes(id)):[...new Set([...selected,...ids])]);
 return <section className="ticket-elevator-picker" aria-label="Лифт в выбранном доме">
  <div className="ticket-elevator-heading"><strong>Лифты</strong><span aria-live="polite">{selected.length?'Выбрано '+formatLiftCount(selected.length):'Лифты не выбраны'}</span></div>
  {groups.size>1&&<div className="ticket-entrances" role="group" aria-label="Подъезды">{[...groups.keys()].map(name=>{
   const count=groups.get(name).filter(lift=>selected.includes(lift.id)).length;
   return <button type="button" key={name} aria-pressed={active===name} onClick={()=>setGroup(name)}>{name}{count>0&&<small> · {count}</small>}</button>;
  })}</div>}
  <div className="ticket-elevator-panel">
   <div className="ticket-elevator-heading"><b>{active}</b>{limit!==1&&rows.length>1&&<button type="button" className="ticket-pair" onClick={selectAll}>{allSelected?'Снять выбор':'Выбрать все'}</button>}</div>
   <div className="ticket-elevator-grid" role="group" aria-label={active}>
    {rows.map(lift=>{
     const checked=selected.includes(lift.id),name=liftName(lift);
     const ambiguous=rows.filter(row=>liftName(row)===name).length>1;
     return <button type="button" key={lift.id} className="ticket-elevator-card" aria-pressed={checked} onClick={()=>toggle(lift.id)} title={ambiguous?lift.display_number:undefined}>
      <span className="ticket-elevator-glyph" aria-hidden="true"><ChevronsUpDown size={13}/><i/></span>
      <strong>{name}{ambiguous&&<small> · {lift.display_number||lift.id}</small>}</strong><span className="ticket-elevator-check">{checked&&<Check size={14} aria-hidden="true"/>}</span>
     </button>;
    })}
   </div>
  </div>
  {limit===1&&<p className="ticket-hint">Для застревания выберите один лифт.</p>}
 </section>;
}
