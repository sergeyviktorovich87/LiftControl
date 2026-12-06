// Compatibility with servers which do not advertise home_feed_api.
import HomeCondition from './HomeCondition';
import {DutyAssignmentBanner} from './DutyAssignment';
import React,{useMemo,useState} from 'react';
import {Plus,ChevronRight,RefreshCw,TriangleAlert} from 'lucide-react';
import HomeTicketRows,{ticketDay} from './HomeTicketRows';
import './home.css';
import {mechanicOwns,openTicket} from './workFocus';
const priority={ENTRAPMENT:0,EMERGENCY:1,HIGH:2,NORMAL:3,LOW:4};
export default function LegacyHomeTickets({user,data,onOpen,onCreate,onRefresh,onAll,onLift,refreshing=false}){
 const [filter,setFilter]=useState(null),[page,setPage]=useState(0);
 const canMine=user.role==='MECHANIC'&&!!user.technician;
 const defaultFilter=canMine&&!user.on_duty?'mine':'all';
 const currentFilter=filter==='mine'&&!canMine?'all':filter??defaultFilter;
 const zone=user.timezone||'Asia/Chita';
 const calendar=useMemo(()=>new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}),[zone]);
 const days=useMemo(()=>new Map(data.tickets.map(ticket=>[ticket.id,ticketDay(ticket,calendar)])),[data.tickets,calendar]);
 const elevators=useMemo(()=>new Map(data.elevators.map(l=>[l.id,l])),[data.elevators]);
 const {alarmCount,mineCount,openCount}=useMemo(()=>data.tickets.reduce((counts,ticket)=>{
  if(!openTicket(ticket))return counts;
  counts.openCount++;
  if(ticket.priority==='ENTRAPMENT')counts.alarmCount++;
  if(mechanicOwns(ticket,elevators.get(ticket.elevator),user.technician))counts.mineCount++;
  return counts;
 },{alarmCount:0,mineCount:0,openCount:0}),[data.tickets,elevators,user.technician]);
 const selectedFilter=currentFilter==='alarms'&&!alarmCount?defaultFilter:currentFilter;
 const choose=id=>{setFilter(id);setPage(0);};
 const tickets=useMemo(()=>data.tickets.filter(ticket=>{
  if(!openTicket(ticket))return false;
  if(selectedFilter==='alarms'&&ticket.priority!=='ENTRAPMENT')return false;
  if(selectedFilter==='new'&&ticket.status!=='NEW')return false;
  if(selectedFilter==='progress'&&!['IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status))return false;
  const lift=elevators.get(ticket.elevator);
  if(selectedFilter==='mine'&&!mechanicOwns(ticket,lift,user.technician))return false;
  return true;
 }).sort((a,b)=>{
  const day=days.get(b.id).localeCompare(days.get(a.id));
  const urgency=(priority[a.priority]??3)-(priority[b.priority]??3);
  return day||urgency||Number(b.status==='NEW')-Number(a.status==='NEW')||new Date(b.created_at)-new Date(a.created_at)||b.id-a.id;
 }),[data.tickets,selectedFilter,elevators,user.technician,days]);
 const last=Math.max(0,Math.ceil(tickets.length/5)-1),currentPage=Math.min(page,last),rows=tickets.slice(currentPage*5,(currentPage+1)*5);
 return <section className="home-workspace"><DutyAssignmentBanner user={user}/>
  <div className="page-heading home-heading"><div><span className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</span><h1>Главная</h1><p>Заявки и текущая работа</p></div><div className="actions">{user.can_create_ticket&&<button type="button" className="primary" onClick={onCreate}><Plus size={18}/>Новая заявка</button>}</div></div>
  {alarmCount>0&&<button type="button" className="home-alarms" aria-pressed={selectedFilter==='alarms'} onClick={()=>choose(selectedFilter==='alarms'?defaultFilter:'alarms')}><TriangleAlert size={19} aria-hidden="true"/><span><b>Открытые застревания</b><small>По всей организации</small></span><strong aria-label={'Всего: '+alarmCount}>{alarmCount}</strong><ChevronRight size={17} aria-hidden="true"/></button>}
  <HomeCondition user={user} data={data} onOpen={onOpen} onLift={onLift}>
  <div className="home-toolbar">
   <div className="home-filters" role="group" aria-label="Фильтры заявок">{[...(canMine?[['mine','Мои']]:[]),['all','Все'],['new','Новые'],['progress','В работе']].map(([id,label])=><button key={id} type="button" aria-pressed={selectedFilter===id} onClick={()=>{setFilter(id);setPage(0);}}>{label}{id==='mine'&&mineCount>0&&<span className="home-mine-count" aria-hidden="true">{mineCount}</span>}</button>)}</div>
   <button type="button" className="icon-button home-refresh" aria-label="Обновить заявки" title="Обновить заявки" disabled={refreshing} onClick={onRefresh}><RefreshCw size={18}/></button>
  </div>
  <div className="home-list" aria-label="Активные заявки">
   <HomeTicketRows rows={rows} data={data} zone={zone} showNextStep={selectedFilter==='mine'} onOpen={onOpen}/>
   {!rows.length&&<div className="home-empty"><h2>{!openCount?'Активных заявок нет':selectedFilter==='mine'?'У вас нет открытых заявок':'Заявки не найдены'}</h2><p>{!openCount?'Новые обращения появятся здесь автоматически.':selectedFilter==='mine'?'Заявки других механиков доступны во вкладке «Все».':'Выберите другой фильтр.'}</p>{openCount>0&&selectedFilter!=='all'&&<button type="button" onClick={()=>choose('all')}>{selectedFilter==='mine'?'Показать все заявки':'Сбросить фильтры'}</button>}</div>}
  </div>
  <footer className="home-list-footer"><span role="status">{tickets.length>5?`${currentPage*5+1}–${Math.min(tickets.length,(currentPage+1)*5)} из ${tickets.length}`:`Активных заявок: ${tickets.length}`}</span>{last>0&&<nav className="home-pagination" aria-label="Страницы заявок"><button type="button" disabled={currentPage===0} onClick={()=>setPage(currentPage-1)}>Назад</button><span>{currentPage+1} / {last+1}</span><button type="button" disabled={currentPage===last} onClick={()=>setPage(currentPage+1)}>Далее</button></nav>}<button type="button" className="home-history" onClick={onAll}>Все заявки и история <ChevronRight size={16}/></button></footer>
  </HomeCondition>
 </section>;
}
