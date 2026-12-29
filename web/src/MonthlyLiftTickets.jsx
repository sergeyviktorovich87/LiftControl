import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ChevronRight,CalendarDays,Building2} from 'lucide-react';
import {Badge,Dialog} from './components';
import {api} from './api';
import {backNavigation} from './useBackLayer';
import './home-condition.css';

const civil=value=>value?.split('-').reverse().join('.');
// Server order is already newest-first; retain it across cursor pages.
function monthlyTimeline(tickets,timezone){
 const dateFormat=new Intl.DateTimeFormat('ru-RU',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'}),monthFormat=new Intl.DateTimeFormat('ru-RU',{timeZone:timezone,month:'short'}),clockFormat=new Intl.DateTimeFormat('ru-RU',{timeZone:timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
 const groups=new Map();
 for(const ticket of tickets){const date=new Date(ticket.created_at),parts=Object.fromEntries(dateFormat.formatToParts(date).map(p=>[p.type,p.value])),key=parts.year+'-'+parts.month+'-'+parts.day;
  if(!groups.has(key))groups.set(key,{key,day:parts.day,month:monthFormat.format(date).replace(/\.$/,''),tickets:[]});
  // Move an existing explicit kind prefix to metadata only; never infer a kind.
  const match=typeof ticket.title==='string'&&ticket.title.match(/^(Неисправность|Обращение):[ \t]*/);
  const prefix=match?.[0]&&ticket.title.slice(match[0].length).trim()?match[0]:'';
  groups.get(key).tickets.push({ticket,clock:clockFormat.format(date),prefix,kind:prefix?match[1]:''})
 }
 return [...groups.values()]
}
export default function MonthlyLiftTickets({lift,user,onClose}){
 const scope=user.organization_id+':'+user.id+':'+lift.id;
 const [result,setResult]=useState(null),[error,setError]=useState(''),[cursor,setCursor]=useState(null),[retry,setRetry]=useState(0),[busy,setBusy]=useState(true);
 const windowRef=useRef(null);
 const reset=()=>{windowRef.current=null;setResult(null);setBusy(true);setCursor(null);setRetry(v=>v+1);};
 useEffect(()=>{
   const abort=new AbortController();
   setBusy(true);setError('');
   const previousWindow=windowRef.current;
   const query=cursor?'?'+new URLSearchParams({before:String(cursor),through:previousWindow?.through||''}):'';
   api('home/attention/'+lift.id+'/monthly/'+query,{organization:user.organization_id,signal:abort.signal})
   .then(value=>{
     if(abort.signal.aborted)return;
     if(cursor&&(!previousWindow||previousWindow.since!==value.since||previousWindow.through!==value.through))return reset();
     windowRef.current={since:value.since,through:value.through};
     setResult(old=>cursor&&old
       ?{...value,tickets:[...new Map([...old.tickets,...value.tickets].map(t=>[t.id,t])).values()]}:value);
   }).catch(e=>{
     if(abort.signal.aborted)return;
     if(cursor&&e.status===409)return reset();
     if([401,403,404].includes(e.status)){
       setResult(null);windowRef.current=null;
       setError('История заявок больше недоступна.');
     }else setError(e.message);
   }).finally(()=>{if(!abort.signal.aborted)setBusy(false);});
   return ()=>abort.abort();
 },[scope,cursor,retry]);
 const groups=useMemo(()=>monthlyTimeline(result?.tickets||[],user.timezone),[result?.tickets,user.timezone]);
 return <Dialog title="Заявки по лифту за месяц" onClose={onClose} backLabel="К работе" backIconOnly className="monthly-lift-dialog" footer={<footer className="form-actions monthly-lift-footer">{result?.next_before&&!error&&<button type="button" disabled={busy} onClick={()=>setCursor(result.next_before)}>Ещё заявки</button>}<button type="button" className="primary" onClick={()=>backNavigation.back()}>Понятно</button></footer>}>
   <section className="monthly-lift-heading">
    <div className="monthly-lift-identity"><span className="monthly-lift-icon" aria-hidden="true"><Building2 size={25}/></span><div className="monthly-lift-address"><h3>{result?.lift.address||lift.address||'История обращений'}</h3>{result&&<p>{result.lift.number}</p>}</div>{result&&<div className="monthly-lift-count" aria-label={'Заявок: '+result.total}><strong>{result.total}</strong><span>заявок</span></div>}</div>
    {result&&<div className="monthly-lift-period"><CalendarDays size={21} aria-hidden="true"/><div><strong>{civil(result.since)} – {civil(result.through)}</strong><small>без отменённых заявок</small></div></div>}
   </section>
   {error&&<p role="alert" className="error monthly-lift-message">Не удалось загрузить заявки. {error} <button type="button" onClick={reset}>Загрузить заново</button></p>}
   {busy&&<p role="status" className="monthly-lift-message">Загрузка заявок…</p>}
   {groups.length>0&&<section aria-label="История заявок" className="monthly-lift-history"><header><h3>История заявок</h3><span>Сначала новые</span></header><ol className="monthly-lift-timeline">{groups.map(group=><li className="monthly-lift-day" key={group.key}>
    <time className="monthly-lift-date" dateTime={group.key} aria-label={civil(group.key)}><b>{group.day}</b><span>{group.month}</span></time><span className="monthly-lift-node" aria-hidden="true"/>
    <div className="monthly-lift-cards">{group.tickets.map(({ticket:t,clock,prefix,kind})=><details className="monthly-lift-ticket" key={t.id}>
      <summary><span className="monthly-lift-ticket-meta"><strong>№{t.id}{kind?' · '+kind:''}{t.priority==='ENTRAPMENT'?' · Застревание':''}</strong><time dateTime={t.created_at}>{clock}</time></span><span className="monthly-lift-ticket-preview"><b className="monthly-lift-ticket-title">{prefix&&<span className="monthly-lift-original-prefix">{prefix}</span>}{prefix?t.title.slice(prefix.length):t.title}</b><ChevronRight size={19} aria-hidden="true"/></span></summary>
      <div className="monthly-lift-ticket-details"><p><Badge value={t.status}/>{t.priority==='ENTRAPMENT'?' · Застревание':''}</p>{t.description&&t.description!==t.title&&<p>{t.description}</p>}{t.resolution&&<p><strong>Что сделано:</strong> {t.resolution}</p>}</div>
    </details>)}</div></li>)}</ol></section>}
   {result?.total===0&&<p className="monthly-lift-message">За этот период заявок нет.</p>}
 </Dialog>;
}
