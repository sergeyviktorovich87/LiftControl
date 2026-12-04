// Compatibility with servers which do not advertise home_feed_api.
import HomeCondition from './HomeCondition';
import {DutyAssignmentBanner} from './DutyAssignment';
import React,{useMemo,useState} from 'react';
import {Plus,Search,ChevronRight,RefreshCw,TriangleAlert} from 'lucide-react';
import {Badge} from './components';
import {entranceLabel} from './LiftDocuments';
import './home.css';
import {mechanicOwns,nextTicketStep,openTicket} from './workFocus';
const priority={ENTRAPMENT:0,EMERGENCY:1,HIGH:2,NORMAL:3,LOW:4};
export default function LegacyHomeTickets({user,data,onOpen,onCreate,onRefresh,onAll,onLift,refreshing=false}){
 const [filter,setFilter]=useState(null),[query,setQuery]=useState(''),[page,setPage]=useState(0);
 const canMine=user.role==='MECHANIC'&&!!user.technician;
 const defaultFilter=canMine&&!user.on_duty?'mine':'all';
 const currentFilter=filter==='mine'&&!canMine?'all':filter??defaultFilter;
 const technicians=useMemo(()=>new Map(data.technicians.map(t=>[t.id,t.full_name])),[data.technicians]);
 const elevators=useMemo(()=>new Map(data.elevators.map(l=>[l.id,l])),[data.elevators]);
 const {alarmCount,mineCount,openCount}=useMemo(()=>data.tickets.reduce((counts,ticket)=>{
  if(!openTicket(ticket))return counts;
  counts.openCount++;
  if(ticket.priority==='ENTRAPMENT')counts.alarmCount++;
  if(mechanicOwns(ticket,elevators.get(ticket.elevator),user.technician))counts.mineCount++;
  return counts;
 },{alarmCount:0,mineCount:0,openCount:0}),[data.tickets,elevators,user.technician]);
 const selectedFilter=currentFilter==='alarms'&&!alarmCount?defaultFilter:currentFilter;
 const choose=id=>{setFilter(id);setQuery('');setPage(0);};
 const tickets=useMemo(()=>data.tickets.filter(ticket=>{
  if(!openTicket(ticket))return false;
  if(selectedFilter==='alarms'&&ticket.priority!=='ENTRAPMENT')return false;
  if(selectedFilter==='new'&&ticket.status!=='NEW')return false;
  if(selectedFilter==='progress'&&!['IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status))return false;
  const lift=elevators.get(ticket.elevator);
  if(selectedFilter==='mine'&&!mechanicOwns(ticket,lift,user.technician))return false;
  const text=[ticket.id,ticket.title,ticket.address,ticket.elevator_label,ticket.elevator_factory_number,lift?.entrance,technicians.get(ticket.assigned_to)].filter(v=>v!==undefined&&v!==null).join(' ').toLocaleLowerCase('ru');
  return text.includes(query.trim().toLocaleLowerCase('ru'));
 }).sort((a,b)=>{
  const urgency=(priority[a.priority]??3)-(priority[b.priority]??3);
  return urgency||Number(b.status==='NEW')-Number(a.status==='NEW')||new Date(b.created_at)-new Date(a.created_at)||b.id-a.id;
 }),[data.tickets,selectedFilter,query,elevators,technicians,user.technician]);
 const last=Math.max(0,Math.ceil(tickets.length/5)-1),currentPage=Math.min(page,last),rows=tickets.slice(currentPage*5,(currentPage+1)*5);
 const date=value=>new Date(value).toLocaleString('ru-RU',{timeZone:user.timezone||'Asia/Chita',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
 return <section className="home-workspace"><DutyAssignmentBanner user={user}/>
  <div className="page-heading home-heading"><div><span className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</span><h1>Главная</h1><p>Заявки и текущая работа</p></div><div className="actions">{user.can_create_ticket&&<button type="button" className="primary" onClick={onCreate}><Plus size={18}/>Новая заявка</button>}</div></div>
  {alarmCount>0&&<button type="button" className="home-alarms" aria-pressed={selectedFilter==='alarms'} onClick={()=>choose(selectedFilter==='alarms'?defaultFilter:'alarms')}><TriangleAlert size={19} aria-hidden="true"/><span><b>Открытые застревания</b><small>По всей организации</small></span><strong aria-label={'Всего: '+alarmCount}>{alarmCount}</strong><ChevronRight size={17} aria-hidden="true"/></button>}
  <HomeCondition user={user} data={data} onOpen={onOpen} onLift={onLift}>
  <div className="home-toolbar"><label className="home-search"><Search size={18} aria-hidden="true"/><input type="search" aria-label="Поиск активной заявки" placeholder="Адрес, номер или проблема" value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}}/></label>
   <div className="home-filters" role="group" aria-label="Фильтры заявок">{[...(canMine?[['mine','Мои']]:[]),['all','Все'],['new','Новые'],['progress','В работе']].map(([id,label])=><button key={id} type="button" aria-pressed={selectedFilter===id} onClick={()=>{setFilter(id);setPage(0);}}>{label}{id==='mine'&&mineCount>0&&<span className="home-mine-count" aria-hidden="true">{mineCount}</span>}</button>)}</div>
   <button type="button" className="icon-button home-refresh" aria-label="Обновить заявки" title="Обновить заявки" disabled={refreshing} onClick={onRefresh}><RefreshCw size={18}/></button>
  </div>
  <div className="home-list" aria-label="Активные заявки">
   <div className="home-list-heading" aria-hidden="true"><span>Заявка / адрес</span><span>Проблема</span><span>Исполнитель</span><span>Статус</span><span/></div>
   {rows.map(ticket=>{
    const lift=elevators.get(ticket.elevator),urgent=ticket.priority==='ENTRAPMENT';
    const step=selectedFilter==='mine'?nextTicketStep(ticket):'';
    return <button type="button" className={'home-ticket'+(urgent?' home-ticket-critical':'')} key={ticket.id} onClick={()=>onOpen(ticket)}>
     <span className="home-ticket-address"><b>№{ticket.id} · {ticket.address||'Адрес не указан'}</b><small>{[lift?entranceLabel(lift):null,ticket.elevator_label||ticket.elevator_factory_number||'Лифт не уточнён'].filter(Boolean).join(' · ')}</small>{urgent&&<span className="home-urgent">Застревание</span>}</span>
     <span className="home-ticket-problem">{ticket.title}{step&&<small className="home-next-step">{step}</small>}</span>
     <span className="home-ticket-person">{ticket.technician_name||technicians.get(ticket.assigned_to)||'Не назначен'}</span>
     <span className="home-ticket-status"><Badge value={ticket.status}/><time dateTime={ticket.created_at}>{ticket.created_at?date(ticket.created_at):''}</time></span>
     <ChevronRight className="home-ticket-arrow" size={17} aria-hidden="true"/>
    </button>;
   })}
   {!rows.length&&<div className="home-empty"><h2>{!openCount&&!query?'Активных заявок нет':selectedFilter==='mine'&&!query?'У вас нет открытых заявок':'Заявки не найдены'}</h2><p>{!openCount&&!query?'Новые обращения появятся здесь автоматически.':selectedFilter==='mine'&&!query?'Заявки других механиков доступны во вкладке «Все».':'Измените поиск или выберите другой фильтр.'}</p>{openCount>0&&selectedFilter==='mine'&&!query?<button type="button" onClick={()=>choose('all')}>Показать все заявки</button>:(query||openCount>0&&selectedFilter!=='all')&&<button type="button" onClick={()=>choose('all')}>Сбросить фильтры</button>}</div>}
  </div>
  <footer className="home-list-footer"><span role="status">{tickets.length>5?`${currentPage*5+1}–${Math.min(tickets.length,(currentPage+1)*5)} из ${tickets.length}`:`Активных заявок: ${tickets.length}`}</span>{last>0&&<nav className="home-pagination" aria-label="Страницы заявок"><button type="button" disabled={currentPage===0} onClick={()=>setPage(currentPage-1)}>Назад</button><span>{currentPage+1} / {last+1}</span><button type="button" disabled={currentPage===last} onClick={()=>setPage(currentPage+1)}>Далее</button></nav>}<button type="button" className="home-history" onClick={onAll}>Все заявки и история <ChevronRight size={16}/></button></footer>
  </HomeCondition>
 </section>;
}
