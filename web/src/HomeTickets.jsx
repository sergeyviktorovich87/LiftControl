import React,{useEffect,useRef,useState} from 'react';
import {Plus,Search,ChevronRight,RefreshCw,TriangleAlert} from 'lucide-react';
import {api,record} from './api';
import {Badge} from './components';
import {entranceLabel} from './LiftDocuments';
import {DutyAssignmentBanner} from './DutyAssignment';
import {useLiveRefresh} from './liveRefresh';
import {nextTicketStep,openTicket} from './workFocus';
import LegacyHomeTickets from './LegacyHomeTickets';
import HomeSidebar from './HomeSidebar';
import useBackLayer,{backNavigation} from './useBackLayer';
import './home.css';
import './home-daily.css';

export default function HomeTickets(props){
 return props.user.home_feed_api===1?<DailyHome key={props.user.id+':'+props.user.organization_id} {...props}/>:<LegacyHomeTickets {...props}/>;
}
function FeedBackLayer({onBack}){useBackLayer(onBack);return null;}

function DailyHome({user,data,onOpen,onCreate,onRefresh,onAll,onLift}){
 const [feed,setFeed]=useState(null),[condition,setCondition]=useState(null),[error,setError]=useState(''),[conditionError,setConditionError]=useState(''),[busy,setBusy]=useState(false);
 const [view,setView]=useState('today'),[filter,setFilter]=useState('all'),[mine,setMine]=useState(false),[query,setQuery]=useState(''),[search,setSearch]=useState(''),[page,setPage]=useState(1);
 const serial=useRef(0),mounted=useRef(true);
 const scope=user.id+':'+user.organization_id;
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;serial.current++;};},[]);
 useEffect(()=>{const timer=setTimeout(()=>{setSearch(query);setPage(1);},250);return()=>clearTimeout(timer);},[query]);
 const requestKey=[scope,view,filter,mine,search,page].join(':');
 const load=async(signal)=>{
  const id=++serial.current;
  setBusy(true);
  const params=new URLSearchParams({view,state:filter,page:String(page),search,mine:mine?'1':'0'});
  const results=await Promise.allSettled([api('home/feed/?'+params,{signal}),api('home/condition/',{signal})]);
  if(!mounted.current||signal?.aborted||id!==serial.current)return;
  if(results[0].status==='fulfilled'){setFeed({...results[0].value,requestKey});setError('');}
  else{setError(results[0].reason.message);record('error','home/feed',results[0].reason.status||'network');}
  if(results[1].status==='fulfilled'){setCondition(results[1].value);setConditionError('');}
  else setConditionError('Не удалось обновить состояние лифтов.');
  setBusy(false);
 };
 useEffect(()=>{const abort=new AbortController();load(abort.signal);return()=>abort.abort();},[requestKey]);
 const delay=(feed?.preferences?.refresh_seconds||30)*1000;
 useLiveRefresh(load,scope,true,delay);
 useEffect(()=>{const handler=()=>load();const events=['liftcontrol-home-settings-changed','liftcontrol-data-refreshed'];events.forEach(event=>window.addEventListener(event,handler));return()=>events.forEach(event=>window.removeEventListener(event,handler));},[requestKey]);
 useEffect(()=>{if(!feed?.until)return;const remaining=Date.parse(feed.until)-Date.parse(feed.through);if(remaining<=0)return;const timer=setTimeout(()=>load(),Math.min(remaining+100,2147483647));return()=>clearTimeout(timer);},[feed?.until,feed?.through,requestKey]);
 const counts=feed?.counts||{},rows=feed?.requestKey===requestKey?feed.results:[];
 const zone=feed?.timezone||user.timezone||'Asia/Chita';
 const date=feed?.through?new Date(feed.through):new Date();
 const choose=next=>{setFilter(next);setPage(1);};
 const resetView=next=>{setView(next);setFilter('all');setMine(false);setQuery('');setSearch('');setPage(1);};
 const switchView=next=>{if(next==='today'&&view!=='today'&&backNavigation.back())return;resetView(next);};
 useEffect(()=>{const home=()=>resetView('today');window.addEventListener('liftcontrol-home-requested',home);return()=>window.removeEventListener('liftcontrol-home-requested',home);},[]);
 const refresh=()=>{load();onRefresh?.();};
 const title=view==='older'?'Ранее незакрытые заявки':view==='alarms'?'Открытые застревания':'Заявки за сегодня';
 return <section className="home-workspace home-daily">{view!=='today'&&<FeedBackLayer onBack={()=>resetView('today')}/>}<DutyAssignmentBanner user={user}/>
  <div className="page-heading home-heading"><div><h1>Главная</h1><p>Сегодня, {date.toLocaleDateString('ru-RU',{timeZone:zone,day:'numeric',month:'long'})}</p></div><div className="actions">{feed?.through&&<small className="daily-updated">Обновлено в {date.toLocaleTimeString('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit'})}</small>}{user.can_create_ticket&&<button type="button" className="primary daily-create" onClick={onCreate}><Plus size={18}/>Новая заявка</button>}</div></div>
  {counts.alarms>0&&<button type="button" className="home-alarms" aria-pressed={view==='alarms'} onClick={()=>switchView(view==='alarms'?'today':'alarms')}><TriangleAlert size={19}/><span><b>Открытые застревания</b><small>По всей организации, независимо от даты</small></span><strong>{counts.alarms}</strong><ChevronRight size={17}/></button>}
  <div className="home-daily-grid">
   <section className="daily-main" aria-label="Лента заявок">
    <header className="daily-list-title"><div><h2>{title}</h2><p>{view==='today'?'Все обращения с 00:00 по времени организации':'Незавершённые обращения сохраняются до закрытия'}</p></div><button type="button" className="icon-button" aria-label="Обновить заявки" disabled={busy} onClick={refresh}><RefreshCw size={18}/></button></header>
    {view!=='today'&&<button className="daily-return" onClick={()=>switchView('today')}>Вернуться к заявкам за сегодня</button>}
    <label className="home-search"><Search size={18}/><input type="search" aria-label="Поиск заявки" placeholder="Адрес, номер или проблема" value={query} maxLength={150} onChange={event=>setQuery(event.target.value)}/></label>
    <div className="home-filters" role="group" aria-label="Фильтры заявок">{[['all','Все'],['open','Открытые'],['done','Выполненные']].map(([id,label])=><button key={id} type="button" aria-label={label} aria-pressed={filter===id&&!mine} onClick={()=>{setMine(false);choose(id);}}>{label}{view==='today'&&<span aria-hidden="true">{counts[id]||0}</span>}</button>)}{user.technician&&<button type="button" aria-label="Мои" aria-pressed={mine} onClick={()=>{setMine(!mine);setPage(1);}}>Мои</button>}</div>
    {view==='today'&&counts.older>0&&<button type="button" className="daily-older" onClick={()=>switchView('older')}>Не закрыты с прошлых дней · {counts.older}<ChevronRight size={16}/></button>}
    {error&&<p className="error" role="alert">Не удалось обновить ленту. {error} <button onClick={refresh}>Повторить</button></p>}
    {busy&&!feed&&<p role="status">Загрузка заявок…</p>}
    <div className="daily-list" aria-label={title} aria-busy={busy}>
     <div className="daily-columns" aria-hidden="true"><span>Время</span><span>Адрес / лифт</span><span>Обращение</span><span>Исполнитель</span><span>Статус</span><span/></div>
     {rows?.map(ticket=>{
      const lift=data.elevators.find(row=>row.id===ticket.elevator),urgent=ticket.priority==='ENTRAPMENT'&&openTicket(ticket),step=mine?nextTicketStep(ticket):'';
      return <button type="button" className={'home-ticket daily-ticket'+(urgent?' daily-critical':'')} key={ticket.id} onClick={()=>onOpen(ticket)}>
       <time dateTime={ticket.created_at}>{new Date(ticket.created_at).toLocaleString('ru-RU',{timeZone:zone,...(view!=='today'?{day:'2-digit',month:'2-digit'}:{}),hour:'2-digit',minute:'2-digit'})}</time>
       <span className="daily-address"><b>{ticket.address||'Без адреса'}</b><small>№{ticket.id} · {lift?entranceLabel(lift):ticket.building||ticket.address?ticket.elevator_label||'Лифт не уточнён':'Без привязки к лифту'}</small></span>
       <span className="daily-problem">{urgent&&<span className="home-urgent">Застревание</span>}{ticket.title}{step&&<small className="home-next-step">{step}</small>}</span>
       <span className="daily-person">{ticket.technician_name||'Не назначен'}</span><Badge value={ticket.status}/><ChevronRight size={16}/>
      </button>;
     })}
     {!busy&&!error&&!rows?.length&&<div className="home-empty"><h3>{search?'Заявки не найдены':view==='today'&&filter==='all'&&!mine?'Заявок за сегодня нет':'В этом списке заявок нет'}</h3><p>{search?'Измените поисковый запрос.':'Новые данные появятся автоматически.'}</p></div>}
    </div>
    <footer className="home-list-footer"><span role="status">Найдено: {feed?.count||0}</span>{feed?.count>10&&<nav className="home-pagination" aria-label="Страницы заявок"><button disabled={feed.page===1||busy} onClick={()=>setPage(feed.page-1)}>Назад</button><span>{feed.page} / {Math.ceil(feed.count/10)}</span><button disabled={feed.page*10>=feed.count||busy} onClick={()=>setPage(feed.page+1)}>Далее</button></nav>}<button type="button" className="home-history" onClick={onAll}>Все заявки и история<ChevronRight size={16}/></button></footer>
   </section>
   <HomeSidebar user={user} state={condition} error={conditionError} onRetry={refresh} onOpen={onOpen} onLift={onLift} data={data}/>
  </div>
 </section>;
}
