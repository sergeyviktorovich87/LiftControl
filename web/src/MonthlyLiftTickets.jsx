import React,{useEffect,useRef,useState} from 'react';
import {Badge,Dialog} from './components';
import {api} from './api';
import {backNavigation} from './useBackLayer';
import './home-condition.css';

const civil=value=>value?.split('-').reverse().join('.');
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
 return <Dialog title="Заявки по лифту за месяц" onClose={onClose} backLabel="К работе">
   <div className="home-attention-heading"><h3>{result?.lift.address||lift.address||'История обращений'}</h3>
   {result&&<><p>{result.lift.number}</p><p><strong>Заявок: {result.total}</strong></p><small>{civil(result.since)} – {civil(result.through)} · без отменённых заявок</small></>}</div>
   {error&&<p role="alert" className="error">Не удалось загрузить заявки. {error} <button type="button" onClick={reset}>Загрузить заново</button></p>}
   {busy&&<p role="status">Загрузка заявок…</p>}
   {result?.tickets.map(t=><details key={t.id}><summary><strong>№{t.id} · {t.title}</strong> · <time dateTime={t.created_at}>{new Date(t.created_at).toLocaleString('ru-RU',{timeZone:user.timezone})}</time></summary>
     <p><Badge value={t.status}/>{t.priority==='ENTRAPMENT'?' · Застревание':''}</p>
     {t.description&&t.description!==t.title&&<p>{t.description}</p>}{t.resolution&&<p><strong>Что сделано:</strong> {t.resolution}</p>}</details>)}
   {result?.total===0&&<p>За этот период заявок нет.</p>}
   <footer className="form-actions">{result?.next_before&&!error&&<button type="button" disabled={busy} onClick={()=>setCursor(result.next_before)}>Ещё заявки</button>}<button type="button" className="primary" onClick={()=>backNavigation.back()}>Понятно</button></footer>
 </Dialog>;
}
