import React,{useMemo} from 'react';
import {ChevronRight} from 'lucide-react';
import {Badge,ticketDisplayStatus} from './components';
import {entranceLabel} from './LiftDocuments';
import {nextTicketStep,openTicket} from './workFocus';

export function ticketDay(ticket, calendar) {
 if(ticket.day)return ticket.day;
 const stamp=Date.parse(ticket.created_at);
 if(!Number.isFinite(stamp))return '';
 const parts=Object.fromEntries(calendar.formatToParts(stamp).map(part=>[part.type,part.value]));
 return [parts.year,parts.month,parts.day].join('-');
}

function fallbackDayNumbers(tickets, calendar) {
 const numbers=new Map(), counts=new Map();
 const ordered=tickets.filter(ticket=>Number.isFinite(Date.parse(ticket.created_at))).sort((a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at)||a.id-b.id);
 for(const ticket of ordered){
  const day=ticketDay(ticket,calendar);
  const number=(counts.get(day)||0)+1;
  counts.set(day,number);
  numbers.set(ticket.id,number);
 }
 return numbers;
}

export default function HomeTicketRows({rows,data,zone,showNextStep,onOpen,daily=false,dutyPeriod=false}) {
 const calendar=useMemo(()=>new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}),[zone]);
 const clock=useMemo(()=>new Intl.DateTimeFormat('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit'}),[zone]);
 const dateLabel=useMemo(()=>new Intl.DateTimeFormat('ru-RU',{timeZone:'UTC',day:'numeric',month:'long',year:'numeric'}),[]);
 const lifts=useMemo(()=>new Map(data.elevators.map(lift=>[lift.id,lift])),[data.elevators]);
 const people=useMemo(()=>new Map(data.technicians.map(person=>[person.id,person.full_name])),[data.technicians]);
 const needsFallback=rows?.some(ticket=>ticket.day_number==null);
 const fallback=useMemo(()=>needsFallback?fallbackDayNumbers(data.tickets,calendar):new Map(),[needsFallback,data.tickets,calendar]);
 const groups=new Map();
 for(const ticket of rows||[]){
  const day=ticketDay(ticket,calendar);
  if(!groups.has(day))groups.set(day,[]);
  groups.get(day).push(ticket);
 }
 return [...groups].map(([day,tickets])=><section key={day} className="home-ticket-day">
  <h3>{day?<time dateTime={day}>{dateLabel.format(new Date(day+'T00:00:00Z'))}</time>:'Дата не указана'}</h3>
  <div className="home-ticket-cards">
   {tickets.map(ticket=>{
    const lift=lifts.get(ticket.elevator);
    const secondLift=lifts.get(ticket.second_elevator);
    const place=lift?entranceLabel(lift):ticket.entrance_hint?'Подъезд '+ticket.entrance_hint:ticket.elevator?ticket.elevator_label||'Лифт №'+ticket.elevator:ticket.address||ticket.building?'Лифт не уточнён':'';
    const urgent=ticket.priority==='ENTRAPMENT'&&openTicket(ticket);
    const step=showNextStep?nextTicketStep(ticket):'';
    const stamp=Date.parse(ticket.created_at);
    const status=ticketDisplayStatus(ticket);
    const statusLabel=status==='REPAIR'?'Лифт в ремонте':
     daily&&!urgent&&!ticket.accepted_at&&['NEW','ASSIGNED'].includes(status)?'Не принята':undefined;
    return <button type="button" className={'home-ticket'+(daily?' daily-ticket':'')+(urgent?' home-ticket-critical':'')} key={ticket.id} onClick={()=>onOpen(ticket)}>
     <span className="home-ticket-numbers"><span className="home-ticket-day-number"><small>{dutyPeriod?'За период':'За день'}</small><b>{ticket.day_number??fallback.get(ticket.id)??'—'}</b></span><span className="home-ticket-id"><small>Заявка</small><b>№{ticket.id}</b></span></span>
     <span className="home-ticket-address"><b>{ticket.address||'Без адреса'}</b>{place&&<span className="home-ticket-place">{place}{ticket.second_elevator&&' · '+[secondLift?entranceLabel(secondLift):ticket.second_elevator_label||'Лифт №'+ticket.second_elevator,...(ticket.extra_elevators||[]).map((id,i)=>lifts.has(id)?entranceLabel(lifts.get(id)):ticket.extra_elevator_labels?.[i]||'Лифт №'+id)].join(' · ')}</span>}</span>
     <span className="home-ticket-problem">{urgent&&<span className="home-urgent">Застревание</span>}{ticket.title||ticket.description}{step&&<small className="home-next-step">{step}</small>}<small className="home-ticket-person">{ticket.technician_name||people.get(ticket.assigned_to)||'Не назначен'}</small></span>
     <span className="home-ticket-status">{Number.isFinite(stamp)&&<time dateTime={ticket.created_at}>{clock.format(stamp)}</time>}<Badge value={status}>{statusLabel}</Badge></span>
     <ChevronRight className="home-ticket-arrow" size={16} aria-hidden="true"/>
    </button>;
   })}
  </div>
 </section>);
}
