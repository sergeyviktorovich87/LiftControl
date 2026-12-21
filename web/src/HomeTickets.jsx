import React,{useEffect,useRef,useState} from 'react';
import {Plus,ChevronRight,RefreshCw,TriangleAlert} from 'lucide-react';
import {api,record} from './api';
import {DutyAssignmentBanner} from './DutyAssignment';
import {useLiveRefresh} from './liveRefresh';
import {createHomeRead} from './homeRead.mjs';
import {shareSnapshot} from './refreshSnapshots.mjs';
import HomeTicketRows from './HomeTicketRows';
import LegacyHomeTickets from './LegacyHomeTickets';
import HomeSidebar from './HomeSidebar';
import useBackLayer,{backNavigation} from './useBackLayer';
import './home.css';
import './home-daily.css';

export default function HomeTickets(props){
 return props.user.home_feed_api===1?<DailyHome key={props.user.id+':'+props.user.organization_id} {...props}/>:<LegacyHomeTickets {...props}/>;
}
function FeedBackLayer({onBack}){useBackLayer(onBack);return null;}

function DailyHome({user,data,onOpen,onCreate,onAll,onLift}){
 const [feed,setFeed]=useState(null),[condition,setCondition]=useState(null),[error,setError]=useState(''),[conditionError,setConditionError]=useState(''),[busy,setBusy]=useState(false);
 const [view,setView]=useState('today'),[filter,setFilter]=useState('all'),[mine,setMine]=useState(false),[page,setPage]=useState(1);
 const reads=useRef(null);
 if(!reads.current)reads.current={feed:createHomeRead(),condition:createHomeRead()};
 const scope=user.id+':'+user.organization_id;
 const requestKey=[scope,view,filter,mine,page].join(':');
 const latestKey=useRef(requestKey);latestKey.current=requestKey;
 const load=(invalidate=false)=>latestKey.current===requestKey&&reads.current.feed.run(requestKey,async(signal,active)=>{
  const current=options=>latestKey.current===requestKey&&active(options);
  if(feed?.requestKey!==requestKey)setBusy(true);
  const params=new URLSearchParams({view,state:filter,page:String(page),mine:mine?'1':'0'});
  try{
   const value=await api('home/feed/?'+params,{signal,organization:user.organization_id});
   if(current()){setFeed(old=>shareSnapshot(old,{...value,requestKey,criteria:{view,filter,mine}}));setError('');}
  }catch(e){
   const denied=[401,403].includes(e.status);
   if(denied&&current({allowTrailing:true}))setFeed(null);
   if(current({allowTrailing:denied,allowTimeout:true})){setError(signal.aborted?'Сервер не ответил. Повторите обновление.':e.message);record('error','home/feed',e.status||'network');}
  }finally{if(current({allowTimeout:true}))setBusy(false);}
 },{invalidate});
 const loadCondition=(invalidate=false)=>reads.current.condition.run(scope,async(signal,current)=>{
  try{
   const value=await api('home/condition/',{signal,organization:user.organization_id});
   if(current()){setCondition(old=>shareSnapshot(old,value));setConditionError('');}
  }catch(e){
   const denied=[401,403].includes(e.status);
   if(denied&&current({allowTrailing:true}))setCondition(null);
   if(current({allowTrailing:denied,allowTimeout:true}))setConditionError('Не удалось обновить состояние лифтов.');
  }
 },{invalidate});
 useEffect(()=>{const read=reads.current.condition;loadCondition();return()=>read.cancel();},[scope]);
 useEffect(()=>{const read=reads.current.feed;load();return()=>read.cancel();},[requestKey]);
 const delay=(feed?.preferences?.refresh_seconds||30)*1000;
 useLiveRefresh(()=>load(),scope,true,delay);
 useLiveRefresh(()=>loadCondition(),scope,true,delay);
 useEffect(()=>{const handler=()=>{load(true);loadCondition(true);};const events=['liftcontrol-home-settings-changed','liftcontrol-data-refreshed'];events.forEach(event=>window.addEventListener(event,handler));return()=>events.forEach(event=>window.removeEventListener(event,handler));},[requestKey]);
 useEffect(()=>{if(!feed?.until)return;const remaining=Date.parse(feed.until)-Date.parse(feed.through);if(remaining<=0)return;const timer=setTimeout(()=>load(true),Math.min(remaining+100,2147483647));return()=>clearTimeout(timer);},[feed?.until,feed?.through,requestKey]);
 const shown=feed?.criteria||{view,filter,mine};
 const counts=feed?.counts||{},rows=feed?.results||[];
 const transitioning=!!feed&&feed.requestKey!==requestKey;
 const pending=busy&&(!feed||transitioning);
 const zone=feed?.timezone||user.timezone||'Asia/Chita';
 const date=feed?.through?new Date(feed.through):new Date();
 const choose=next=>{setFilter(next);setPage(1);};
 const resetView=next=>{setView(next);setFilter('all');setMine(false);setPage(1);};
 const switchView=next=>{if(next==='today'&&shown.view!=='today'&&backNavigation.back())return;resetView(next);};
 useEffect(()=>{const home=()=>resetView('today');window.addEventListener('liftcontrol-home-requested',home);return()=>window.removeEventListener('liftcontrol-home-requested',home);},[]);
 const refresh=()=>{load();loadCondition();};
 const since=feed?.since?new Date(feed.since).toLocaleString('ru-RU',{timeZone:zone,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'';
 const title=shown.view==='older'?'Ранее незакрытые заявки':shown.view==='alarms'?'Открытые застревания':'Заявки за сегодня';
 return <section className="home-workspace home-daily">{view!=='today'&&<FeedBackLayer onBack={()=>resetView('today')}/>}<DutyAssignmentBanner user={user}/>
  <div className="page-heading home-heading"><div><h1>Главная</h1><p>Сегодня, {date.toLocaleDateString('ru-RU',{timeZone:zone,day:'numeric',month:'long'})}</p></div><div className="actions">{feed?.through&&<small className="daily-updated">Обновлено в {date.toLocaleTimeString('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit'})}</small>}{user.can_create_ticket&&<button type="button" className="primary daily-create" onClick={onCreate}><Plus size={18}/>Новая заявка</button>}</div></div>
  {counts.alarms>0&&<button type="button" className="home-alarms" aria-pressed={shown.view==='alarms'} onClick={()=>switchView(shown.view==='alarms'?'today':'alarms')}><TriangleAlert size={19}/><span><b>Открытые застревания</b><small>По всей организации, независимо от даты</small></span><strong>{counts.alarms}</strong><ChevronRight size={17}/></button>}
  <div className="home-daily-grid">
   <section className="daily-main" aria-label="Лента заявок">
    <header className="daily-list-title"><div><h2>{title}</h2><p>{shown.view==='today'?(since?'Рабочий день организации с '+since:'По рабочему времени организации'):'Незавершённые обращения сохраняются до закрытия'}</p></div><button type="button" className="icon-button" aria-label="Обновить заявки" disabled={busy} onClick={refresh}><RefreshCw size={18}/></button></header>
    {shown.view!=='today'&&<button className="daily-return" onClick={()=>switchView('today')}>Вернуться к заявкам за сегодня</button>}
    <div className="home-filters" role="group" aria-label="Фильтры заявок">{(shown.view==='today'?[['all','Все'],['open','Открытые'],['done','Выполненные']]:[['all','Все']]).map(([id,label])=><button key={id} type="button" aria-label={label} aria-pressed={shown.filter===id&&!shown.mine} onClick={()=>{setMine(false);choose(id);}}>{label}{shown.view==='today'&&<span aria-hidden="true">{counts[id]||0}</span>}</button>)}{user.technician&&<button type="button" aria-label="Мои" aria-pressed={shown.mine} onClick={()=>{setMine(!shown.mine);setPage(1);}}>Мои</button>}</div>
    {shown.view==='today'&&counts.older>0&&<button type="button" className="daily-older" onClick={()=>switchView('older')}>Не закрыты с прошлых дней · {counts.older}<ChevronRight size={16}/></button>}
    <div className="daily-feed-feedback">
     {error?<div className="daily-feed-failure"><span role="alert">Не удалось {transitioning?'открыть список':'обновить ленту'}.{feed?' Показан прежний список.':''}</span><button type="button" title={error} onClick={refresh}>Повторить</button></div>:<span role="status">{pending?(feed?'Загрузка нового списка…':'Загрузка заявок…'):''}</span>}
    </div>
    <div className="daily-list" aria-label={title} aria-busy={busy}>
     <HomeTicketRows rows={rows} data={data} zone={zone} showNextStep={shown.mine} onOpen={onOpen} daily/>
     {feed&&!rows.length&&<div className="home-empty"><h3>{shown.view==='today'&&shown.filter==='all'&&!shown.mine?'Заявок за сегодня нет':'В этом списке заявок нет'}</h3><p>Новые данные появятся автоматически.</p></div>}
    </div>
    <footer className="home-list-footer"><span role="status">Найдено: {feed?.count??'—'}</span>{feed?.count>10&&<nav className="home-pagination" aria-label="Страницы заявок"><button disabled={feed.page===1||transitioning} onClick={()=>setPage(feed.page-1)}>Назад</button><span>{feed.page} / {Math.ceil(feed.count/10)}</span><button disabled={feed.page*10>=feed.count||transitioning} onClick={()=>setPage(feed.page+1)}>Далее</button></nav>}<button type="button" className="home-history" onClick={onAll}>Все заявки и история<ChevronRight size={16}/></button></footer>
   </section>
   <HomeSidebar user={user} state={condition} error={conditionError} onRetry={()=>loadCondition()} onOpen={onOpen} onLift={onLift} data={data}/>
  </div>
 </section>;
}
