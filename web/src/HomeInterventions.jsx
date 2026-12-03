import React,{useState} from 'react';
import {ChevronRight,ClipboardList} from 'lucide-react';
import './home-interventions.css';

const labels={unassigned:'Без исполнителя',unaccepted:'Не принята',overdue:'Срок ремонта прошёл',stopped:'Лифт остановлен'};
const PAGE=3;

function elapsed(since, through) {
 if(!since||!through)return '';
 const minutes=Math.floor((Date.parse(through)-Date.parse(since))/60000);
 if(!Number.isFinite(minutes)||minutes<0)return '';
 if(minutes<1)return 'меньше минуты';
 const hours=Math.floor(minutes/60),days=Math.floor(hours/24);
 if(days)return days+' д.'+(hours%24?' '+(hours%24)+' ч.':'');
 return hours?hours+' ч.'+(minutes%60?' '+(minutes%60)+' мин.':''):minutes+' мин.';
}
const dueDate=value=>value.split('-').reverse().join('.');

export default function HomeInterventions({rows,through,error,onOpen,onRetry}){
 const [expanded,setExpanded]=useState(false);
 if(!Array.isArray(rows)&&!error)return null;
 const count=rows?.length||0;
 return <section className="home-interventions" aria-labelledby="home-interventions-title">
  <header><ClipboardList size={20} aria-hidden="true"/><h2 id="home-interventions-title">Нужно вмешаться</h2>{count>0&&<span>{count}</span>}</header>
  {error&&<div className="home-interventions-empty" role="status">{rows?'Показаны последние данные. Не удалось обновить.':'Список не загрузился.'} <button type="button" onClick={onRetry}>Обновить</button></div>}
  {!count&&!error&&<p className="home-interventions-empty">Нет заявок без принятия и лифтов, требующих вмешательства.</p>}
  {count>0&&<ul>{(expanded?rows:rows.slice(0,PAGE)).map(row=>{
   const age=elapsed(row.since,through);
   const ageLabel=row.kind==='stopped'?'Простой':row.kind==='overdue'?'Ремонт или простой':'Ожидание';
   return <li key={row.kind+':'+(row.ticket_id||'lift-'+row.lift_id)}>
    <button type="button" className="home-intervention-row" onClick={()=>onOpen({id:row.lift_id,ticket_id:row.ticket_id})}>
     <span className="home-intervention-main"><b>{row.address||'Адрес не указан'}{row.location?' · '+row.location:''}</b><small>{[row.ticket_id?'№'+row.ticket_id:null,row.title].filter(Boolean).join(' · ')}</small></span>
     <span className="home-intervention-detail"><b data-kind={row.kind}>{labels[row.kind]}</b><small>{[row.responsible||(row.kind==='unassigned'?null:'Ответственный не указан'),age?ageLabel+': '+age:null,row.due?'План: '+dueDate(row.due):null].filter(Boolean).join(' · ')}</small></span>
     <ChevronRight size={17} aria-hidden="true"/>
    </button>
   </li>;
  })}</ul>}
  {count>PAGE&&<button className="home-interventions-more" type="button" aria-expanded={expanded} onClick={()=>setExpanded(value=>!value)}>{expanded?'Свернуть':'Показать все · '+count}</button>}
 </section>;
}
