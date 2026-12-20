import React,{useEffect,useRef,useState} from 'react';
import {Plus,Search,SlidersHorizontal,X} from 'lucide-react';
import {api} from './api';
import {useLiveRefresh} from './liveRefresh';
import HomeTicketRows from './HomeTicketRows';
import {ticketDisplayStatus} from './components';
import './home.css';
import './tickets-list.css';

const statuses=[['all','Все'],['open','Открытые'],['done','Выполненные'],['canceled','Отменённые']];
const detailedStatuses=[['new','Новые'],['progress','В работе'],['repair','В ремонте']];
const priorities=[['ENTRAPMENT','Застревание'],['EMERGENCY','Аварийная'],['HIGH','Высокий'],['NORMAL','Обычная'],['LOW','Низкий']];
const statusFilter={
 open:ticket=>!['DONE','CANCELED'].includes(ticket.status),
 done:ticket=>ticket.status==='DONE',
 canceled:ticket=>ticket.status==='CANCELED',
 new:ticket=>['NEW','ASSIGNED'].includes(ticketDisplayStatus(ticket)),
 progress:ticket=>ticketDisplayStatus(ticket)==='IN_PROGRESS',
 repair:ticket=>['REPAIR','STOPPED','LONG_REPAIR'].includes(ticketDisplayStatus(ticket)),
};
const PAGE_SIZE=20;

function localHistory(data,user,{search,state,assignee,priority,mine,page}){
 const lifts=new Map(data.elevators.map(lift=>[lift.id,lift]));
 const people=new Map(data.technicians.map(person=>[person.id,person.full_name]));
 const results=data.tickets.filter(ticket=>{
  if(statusFilter[state]&&!statusFilter[state](ticket))return false;
  if(assignee&&String(ticket.assigned_to)!==assignee||priority&&ticket.priority!==priority)return false;
  const lift=lifts.get(ticket.elevator);
  if(mine&&Number(ticket.assigned_to||(!ticket.second_elevator&&ticket.priority!=='ENTRAPMENT'&&lift?.assigned_technician))!==Number(user.technician))return false;
  const fields=[ticket.id,ticket.address,ticket.title,ticket.description,ticket.entrance_hint,ticket.elevator_label,
   ticket.elevator_factory_number,lift?.entrance,lift?.inventory_number,lift?.factory_number,
   ticket.second_elevator_label,...(ticket.extra_elevator_labels||[]),
   ticket.technician_name,people.get(ticket.assigned_to)];
  return fields.join(' ').toLocaleLowerCase('ru').includes(search.toLocaleLowerCase('ru'));
 }).sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)||b.id-a.id);
 const count=results.length;
 page=Math.min(page,Math.max(1,Math.ceil(count/PAGE_SIZE)));
 return {count,page,page_size:PAGE_SIZE,results:results.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE)};
}

export default function TicketsList({data,user,search,setSearch,canCreate,onCreate,onOpen,initialOpenMine=false}){
 const [state,setState]=useState(initialOpenMine?'open':'all'),[filters,setFilters]=useState(false),[assignee,setAssignee]=useState(''),[priority,setPriority]=useState(''),[mine,setMine]=useState(initialOpenMine);
 const [page,setPage]=useState(1),[remote,setRemote]=useState(null),[error,setError]=useState(null);
 const sequence=useRef(0);
 const server=!!user.ticket_history_api;
 const canMine=user.role==='MECHANIC'&&!!user.technician;
 const query={search:search.trim(),state,assignee,priority,mine:canMine&&mine,page};
 const scope=user.organization_id+':'+user.id;
 const key=JSON.stringify(query);
 const load=async signal=>{
  const id=++sequence.current;
  const params=new URLSearchParams({...query,view:'history',mine:query.mine?'1':'0'});
  try{
   const result=await api('home/feed/?'+params,{organization:user.organization_id,signal});
   if(!signal.aborted&&id===sequence.current){setRemote({key,result});setError(null);}
  }catch(e){if(!signal.aborted&&id===sequence.current){if([401,403].includes(e.status))setRemote(null);setError({key,message:e.message});}}
 };
 useEffect(()=>{
  if(!server)return;
  const abort=new AbortController();
  const refresh=()=>load(abort.signal);
  const timer=setTimeout(refresh,query.search?250:0);
  window.addEventListener('liftcontrol-data-refreshed',refresh);
  return()=>{abort.abort();clearTimeout(timer);window.removeEventListener('liftcontrol-data-refreshed',refresh);};
 },[key,scope,server]);
 useLiveRefresh(load,scope+key,server,30000);
 const feed=server?(remote?.key===key?remote.result:null):localHistory(data,user,query);
 const failure=server&&error?.key===key?error.message:'';
 const change=(setter,value)=>{setter(value);setPage(1);};
 const reset=()=>{setSearch('');setState('all');setAssignee('');setPriority('');setMine(false);setPage(1);};
 const activeFilters=!!(query.search||state!=='all'||assignee||priority||query.mine);
 const canClearAdvanced=!!(assignee||priority||query.mine||detailedStatuses.some(([id])=>id===state));
 return <section className="tickets-workspace home-workspace">
  <header className="tickets-page-heading"><h1>Заявки</h1>{canCreate&&<button type="button" className="primary tickets-new" onClick={onCreate}><Plus size={19}/>Новая заявка</button>}</header>
  <div className="tickets-search-row">
   <label className="tickets-search"><Search size={19} aria-hidden="true"/><input type="search" aria-label="Поиск заявок" placeholder="Адрес, номер или проблема" maxLength={150} value={search} onChange={e=>change(setSearch,e.target.value)}/>
    {search&&<button type="button" aria-label="Очистить поиск заявок" onClick={()=>change(setSearch,'')}><X size={17}/></button>}
   </label>
   <button type="button" className="tickets-filter-toggle" aria-label="Дополнительные фильтры заявок" aria-expanded={filters} onClick={()=>setFilters(value=>!value)}><SlidersHorizontal size={19}/>{canClearAdvanced&&<i/>}</button>
  </div>
  <div className="home-filters tickets-states" role="group" aria-label="Статус заявок">
   {statuses.map(([id,label])=><button type="button" key={id} aria-pressed={state===id} onClick={()=>change(setState,id)}>{label}</button>)}
  </div>
  {filters&&<div className="tickets-extra-filters">
   <label>Статус<select aria-label="Статус" value={state} onChange={e=>change(setState,e.target.value)}>{[...statuses,...detailedStatuses].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   <label>Исполнитель<select aria-label="Исполнитель в списке заявок" value={assignee} onChange={e=>change(setAssignee,e.target.value)}><option value="">Все исполнители</option>{data.technicians.map(person=><option key={person.id} value={person.id}>{person.full_name}</option>)}</select></label>
   <label>Тип заявки<select aria-label="Тип в списке заявок" value={priority} onChange={e=>change(setPriority,e.target.value)}><option value="">Все типы</option>{priorities.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   {canMine&&<label className="tickets-only-mine"><input type="checkbox" checked={mine} onChange={e=>change(setMine,e.target.checked)}/>Только мои заявки</label>}
   {activeFilters&&<button type="button" onClick={reset}>Сбросить фильтры</button>}
  </div>}
  {failure&&<p className="error" role="alert">Не удалось загрузить заявки. {failure} <button type="button" onClick={()=>window.dispatchEvent(new Event('liftcontrol-data-refreshed'))}>Повторить</button></p>}
  {!feed&&!failure&&<p role="status">Загрузка заявок…</p>}
  {feed&&<section className="tickets-history-list" aria-label="Список заявок">
   <HomeTicketRows rows={feed.results} data={data} zone={feed.timezone||user.timezone||'Asia/Chita'} onOpen={onOpen} daily/>
   {!feed.count&&<div className="tickets-empty"><h2>{activeFilters?'Заявки не найдены':'Заявок пока нет'}</h2>{activeFilters&&<button type="button" onClick={reset}>Сбросить фильтры</button>}</div>}
   {feed.count>feed.page_size&&<nav className="home-pagination tickets-pagination" aria-label="Страницы заявок">
    <button type="button" disabled={feed.page<=1} onClick={()=>setPage(feed.page-1)}>Предыдущая</button>
    <span>{feed.page} / {Math.ceil(feed.count/feed.page_size)}</span>
    <button type="button" disabled={feed.page*feed.page_size>=feed.count} onClick={()=>setPage(feed.page+1)}>Следующая</button>
   </nav>}
  </section>}
 </section>;
}
