import React,{useEffect,useState} from 'react';
import {Wrench,TriangleAlert,ChevronRight} from 'lucide-react';
import {api} from './api';
import MonthlyLiftTickets from './MonthlyLiftTickets';
import {Badge,Dialog} from './components';
import './home-condition.css';
const daysLabel=value=>new Intl.NumberFormat('ru-RU',{style:'unit',unit:'day',unitDisplay:'long'}).format(value);
const where=row=>[row.entrance?(row.entrance_kind==='LIFT'?'Лифт №':'Подъезд ')+row.entrance:null,row.number].filter(Boolean).join(' · ');
function Block({title,description,rows,repair,onOpen,zone}){
 const [expanded,setExpanded]=useState(()=>window.matchMedia('(min-width:1051px)').matches);
 useEffect(()=>{const media=window.matchMedia('(min-width:1051px)');const change=()=>setExpanded(media.matches);media.addEventListener('change',change);return()=>media.removeEventListener('change',change);},[]);
 if(!rows?.length)return null;
 const Icon=repair?Wrench:TriangleAlert;
 return <section className={'daily-condition '+(repair?'repair':'attention')} aria-label={title}>
  <button className="daily-condition-heading" type="button" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}><Icon size={23}/><span><b>{title} · {rows.length}</b><small>{description}</small></span><ChevronRight className={expanded?'expanded':''} size={18}/></button>
  <div className={'daily-condition-body '+(expanded?'expanded':'')}>
   {rows.map(row=><button className="home-condition-row" type="button" key={row.id} onClick={()=>onOpen(row)}><span className="home-condition-copy"><b>{row.address}</b><small>{where(row)}</small>{repair&&<><span>{row.reason||'Причина уточняется'}</span>{row.since&&<small>В ремонте с {new Date(row.since).toLocaleDateString('ru-RU',{timeZone:zone,day:'2-digit',month:'2-digit'})}</small>}</>}</span>{!repair&&<span className="home-condition-label">{row.count} заявок</span>}<ChevronRight size={15}/></button>)}
  </div>
 </section>;
}
export default function HomeSidebar({user,state,error,onRetry,onOpen,onLift,data}){
 const [selection,setSelection]=useState(null),[history,setHistory]=useState(null),[historyError,setHistoryError]=useState('');
 const days=history?.preferences?.attention_days||state?.preferences?.attention_days||7;
 useEffect(()=>{const home=()=>setSelection(null);window.addEventListener('liftcontrol-home-requested',home);return()=>window.removeEventListener('liftcontrol-home-requested',home);},[]);
 useEffect(()=>{if(!selection||user.monthly_lift_tickets_api)return;const abort=new AbortController();setHistory(null);setHistoryError('');api(`home/attention/${selection.id}/`,{organization:user.organization_id,signal:abort.signal}).then(value=>{if(!abort.signal.aborted)setHistory(value);}).catch(err=>{if(!abort.signal.aborted)setHistoryError(err.message);});return()=>abort.abort();},[selection,user.organization_id,user.monthly_lift_tickets_api]);
 const repair=async row=>{try{if(row.ticket_id){const ticket=data.tickets.find(t=>t.id===row.ticket_id)||await api(`tickets/${row.ticket_id}/`);onOpen(ticket);}else onLift?.(row.id);}catch(err){setHistoryError(err.message);}};
 return <aside className="daily-sidebar" aria-label="Состояние лифтов">
  {error&&<p className="error" role="alert">{error}<button onClick={onRetry}>Повторить</button></p>}
  {!state&&!error&&<p role="status">Загрузка состояния лифтов…</p>}
  <Block title="В ремонте" description="Пока ремонт не завершён" rows={state?.repairs} repair onOpen={repair} zone={user.timezone}/>
  <Block title="Лифты с повторными заявками" description={`От ${state?.preferences?.attention_count||6} заявок за ${daysLabel(state?.preferences?.attention_days||7)}`} rows={state?.attention} onOpen={setSelection}/>
  {historyError&&!selection&&<p className="error" role="alert">{historyError}</p>}
  {selection&&(user.monthly_lift_tickets_api?<MonthlyLiftTickets key={user.organization_id+':'+user.id+':'+selection.id} lift={selection} user={user} onClose={()=>setSelection(null)}/>:<Dialog title={`Заявки за ${daysLabel(days)}`} onClose={()=>setSelection(null)}><div className="home-attention-heading"><h3>{selection.address}</h3><p>{where(selection)}</p><small>По этому лифту, без отменённых заявок.</small></div>{!history&&!historyError&&<p role="status">Загрузка заявок…</p>}{historyError&&<p className="error" role="alert">{historyError}</p>}{history?.tickets.map(ticket=><button type="button" className="home-attention-ticket" key={ticket.id} onClick={()=>onOpen(ticket)}><span><b>№{ticket.id} · {ticket.title}</b><small>{new Date(ticket.created_at).toLocaleString('ru-RU',{timeZone:user.timezone})}</small></span><Badge value={ticket.status}/><ChevronRight size={16}/></button>)}</Dialog>)}
 </aside>;
}
