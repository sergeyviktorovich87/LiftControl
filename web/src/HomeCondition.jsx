import React,{useEffect,useState} from 'react';
import {ChevronRight,Wrench,TriangleAlert,RefreshCw} from 'lucide-react';
import {api,PREVIEW} from './api';
import {Dialog,Badge} from './components';
import {useLiveRefresh} from './liveRefresh';
import HomeInterventions from './HomeInterventions';
import './home-condition.css';
const location=row=>[row.entrance?(row.entrance_kind==='LIFT'?'Лифт №':'Подъезд ')+row.entrance:null,row.number].filter(Boolean).join(' · ');
function Block({title,description,rows,kind,onOpen,timezone}){
 const [all,setAll]=useState(false);
 return <section className="home-condition-block" aria-label={title}><header><div><h2>{title}</h2><p>{description}</p></div>{rows.length>5&&<button type="button" onClick={()=>setAll(v=>!v)}>{all?'Свернуть':'Все · '+rows.length}</button>}</header>
 {(all?rows:rows.slice(0,5)).map(row=><button type="button" className="home-condition-row" key={row.id} onClick={()=>onOpen(row)}><span className={'home-condition-icon '+kind}>{kind==='repair'?<Wrench size={20}/>:<TriangleAlert size={20}/>}</span><span className="home-condition-copy"><b>{row.address}</b><small>{location(row)}</small>{kind==='repair'&&<span>{row.reason||'Причина уточняется'}</span>}{kind==='attention'&&<span>Последняя заявка: {new Date(row.latest_at).toLocaleDateString('ru-RU',{timeZone:timezone})}</span>}</span><span className="home-condition-label">{kind==='repair'?{NEW:'Ожидает ремонта',LONG_REPAIR:'Длительный ремонт',STOPPED:'Остановлен',IN_PROGRESS:'В ремонте'}[row.status]:row.count+' заявок'}</span><ChevronRight size={16}/></button>)}
 {!rows.length&&<p className="home-condition-empty">{kind==='repair'?'Лифтов в ремонте нет.':'За последние 7 дней повторных обращений выше порога нет.'}</p>}</section>;
}
export default function HomeCondition({user,data,onOpen,onLift,children}){
 const [state,setState]=useState(null),[error,setError]=useState(''),[revision,setRevision]=useState(0),[selection,setSelection]=useState(null),[history,setHistory]=useState(null),[historyError,setHistoryError]=useState('');
 const scope=user.id+':'+user.organization_id,enabled=!!user.home_condition_api&&!PREVIEW;
 useEffect(()=>{if(!enabled)return;const abort=new AbortController();api('home/condition/',{organization:user.organization_id,signal:abort.signal}).then(value=>{if(!abort.signal.aborted){setState(value);setError('');}}).catch(e=>{if(!abort.signal.aborted)setError(e.message);});return()=>abort.abort();},[enabled,scope,data.tickets,revision]);
 useLiveRefresh(()=>setRevision(v=>v+1),scope,enabled,30000);
 useEffect(()=>{if(!selection)return;const abort=new AbortController();setHistory(null);setHistoryError('');api(`home/attention/${selection.id}/`,{organization:user.organization_id,signal:abort.signal}).then(value=>{if(!abort.signal.aborted)setHistory(value);}).catch(e=>{if(!abort.signal.aborted)setHistoryError(e.message);});return()=>abort.abort();},[selection,scope]);
 const repair=async row=>{try{if(row.ticket_id){const ticket=data.tickets.find(t=>t.id===row.ticket_id)||await api('tickets/'+row.ticket_id+'/',{organization:user.organization_id});onOpen(ticket);}else onLift?.(row.id);}catch(e){setError(e.message);}};
 if(!enabled)return children;
 return <>{user.can_manage&&<HomeInterventions key={scope} rows={state?.interventions} through={state?.through} error={error} onOpen={repair} onRetry={()=>setRevision(v=>v+1)}/>}
 {children}<div className="home-condition-heading"><h2>Состояние лифтов</h2><button type="button" className="icon-button" aria-label="Обновить состояние лифтов" onClick={()=>setRevision(v=>v+1)}><RefreshCw size={17}/></button></div>{error&&<p className="error" role="alert">Не удалось обновить состояние лифтов. {error}<button type="button" onClick={()=>setRevision(v=>v+1)}>Повторить</button></p>}{!state&&!error&&<p role="status">Загрузка состояния лифтов…</p>}{state&&<div className="home-condition-grid"><Block title="В ремонте" description="Переданные в ремонт и остановленные лифты" rows={state.repairs||[]} kind="repair" timezone={user.timezone} onOpen={repair}/><Block title="Требуют внимания" description="6 и более заявок за последние 7 дней" rows={state.attention||[]} kind="attention" timezone={user.timezone} onOpen={setSelection}/></div>}
 {selection&&<Dialog title="Заявки за последние 7 дней" onClose={()=>setSelection(null)}><div className="home-attention-heading"><h3>{selection.address}</h3><p>{location(selection)}</p><small>Без отменённых заявок. Только обращения по этому лифту.</small></div>{!history&&!historyError&&<p role="status">Загрузка заявок…</p>}{historyError&&<p className="error" role="alert">{historyError}<button type="button" onClick={()=>setSelection({...selection})}>Повторить</button></p>}{history?.tickets.map(t=><button className="home-attention-ticket" type="button" key={t.id} onClick={()=>{setSelection(null);onOpen(t);}}><span><b>№{t.id} · {t.title}</b><small>{new Date(t.created_at).toLocaleString('ru-RU',{timeZone:user.timezone})}</small></span><Badge value={t.status}/><ChevronRight size={16}/></button>)}{history&&!history.tickets.length&&<p>Заявок за этот период нет.</p>}</Dialog>}</>;
}
