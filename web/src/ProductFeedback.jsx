import React,{useEffect,useRef,useState} from 'react';
import {api} from './api';

const labels={NEW:'Новое',WORKING:'В работе',REVIEW:'На проверке'};
const next={NEW:['WORKING'],WORKING:['REVIEW'],REVIEW:['WORKING']};
const pendingByScope=new Map();
const recoverable=e=>!e.status||e.status>=500||[408,409,429].includes(e.status);
const sha=async input=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',input)),byte=>byte.toString(16).padStart(2,'0')).join('');

function readPending(key){
 if(pendingByScope.has(key))return pendingByScope.get(key);
 try{return JSON.parse(sessionStorage.getItem(key))||null;}catch{return null;}
}
function writePending(key,value){
 pendingByScope.set(key,value);
 try{if(value)sessionStorage.setItem(key,JSON.stringify(value));else sessionStorage.removeItem(key);}catch{}
}

export default function ProductFeedback({user}){
 const storage='liftcontrol-feedback-pending:'+user.id+':'+user.organization_id;
 const [scope,setScope]=useState('mine'),[result,setResult]=useState(null),[page,setPage]=useState(1),[revision,reload]=useState(0);
 const [kind,setKind]=useState('BUG'),[description,setDescription]=useState(''),[file,setFile]=useState(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[listError,setListError]=useState(''),[notice,setNotice]=useState('');
 const [reviewed,setReviewed]=useState(null);
 const [pending,setPending]=useState(()=>readPending(storage));
 const input=useRef(null),writing=useRef(false),active=useRef(true);
 const admin=user.role==='ADMIN';
 const options={organization:user.organization_id};
 const refresh=()=>reload(n=>n+1);
 useEffect(()=>{active.current=true;return()=>{active.current=false;};},[]);
 useEffect(()=>{
  const abort=new AbortController();
  setListError('');
  api('feedback/?scope='+scope+'&page='+page,{organization:user.organization_id,signal:abort.signal})
   .then(data=>{if(!abort.signal.aborted)setResult({scope,page,data});})
   .catch(e=>{if(!abort.signal.aborted){if([401,403].includes(e.status))setResult(null);setListError(e.message);}});
  return()=>abort.abort();
 },[scope,page,revision,user.organization_id]);
 const view=result?.scope===scope&&result.page===page?result.data:null;
 const choose=s=>{setScope(s);setPage(1);};

 async function submit(event){
  event.preventDefault();
  if(writing.current)return;
  const text=description.trim();
  if(!text)return;
  if(file&&(!file.size||file.size>3*1024**2)){setError('Выберите фото размером до 3 МБ.');return;}
  writing.current=true;setBusy(true);setError('');setNotice('');setReviewed(null);
  let retrying=false;
  try{
   const digest=await sha(new TextEncoder().encode(JSON.stringify([kind,text,file?await sha(await file.arrayBuffer()):null])));
   if(!active.current)return;
   // Do not store the person's text or photo. The digest only ties this
   // tab's pending UUID to a reselected payload after an ambiguous error.
   const saved=readPending(storage);retrying=!!saved;
   if(saved&&saved.digest!==digest){
    setError('Неясно, дошло ли предыдущее обращение. Проверьте «Мои обращения». Для повтора введите тот же текст и выберите то же фото.');
    return;
   }
   const attempt=saved||{id:crypto.randomUUID(),digest};
   writePending(storage,attempt);setPending(attempt);
   const body=new FormData();
   body.set('kind',kind);body.set('description',text);if(file)body.set('photo',file,'photo');
   await api('feedback/',{...options,method:'POST',idempotencyKey:attempt.id,body});
   writePending(storage,null);
   if(!active.current)return;
   setPending(null);setDescription('');setFile(null);if(input.current)input.current.value='';
   setNotice('Обращение принято.');setPage(1);refresh();
  }catch(e){
   if(!recoverable(e)&&!retrying){writePending(storage,null);if(active.current)setPending(null);}
   if(active.current)setError(recoverable(e)?'Отправка не подтверждена. Проверьте «Мои обращения» или повторите ту же отправку.':e.message);
  }finally{writing.current=false;if(active.current)setBusy(false);}
 }
 async function inspectPending(){
  if(writing.current)return;
  const snapshot=readPending(storage);
  if(!snapshot)return;
  writing.current=true;setBusy(true);setError('');setNotice('');setReviewed(null);
  try{
   const data=await api('feedback/?scope=mine&page=1',options);
   if(active.current&&readPending(storage)?.id===snapshot.id){
    setPage(1);setResult({scope:'mine',page:1,data});setListError('');setReviewed(snapshot.id);
   }
  }catch(e){if(active.current){if([401,403].includes(e.status))setResult(null);setError(e.message);}}
  finally{writing.current=false;if(active.current)setBusy(false);}
 }
 function startNew(){
  if(writing.current||!reviewed||readPending(storage)?.id!==reviewed)return;
  writePending(storage,null);
  setPending(null);setReviewed(null);setError('');setKind('BUG');setDescription('');setFile(null);
  if(input.current)input.current.value='';
  setNotice('Можно заполнить новое обращение.');
 }
 async function transition(id,state){
  if(writing.current||!admin)return;
  writing.current=true;setBusy(true);setError('');setNotice('');
  try{await api('feedback/'+id+'/',{...options,method:'PATCH',body:{state}});if(active.current)refresh();}
  catch(e){if(active.current){if([401,403].includes(e.status))setResult(null);setError(e.message);}}
  finally{writing.current=false;if(active.current)setBusy(false);}
 }

 return <>
  <div className="page-heading"><h1>Предложения и ошибки</h1></div>
  <div className="tabs" aria-label="Обращения">
   <button type="button" aria-pressed={scope==='mine'} onClick={()=>choose('mine')}>Мои обращения</button>
   {admin&&<button type="button" aria-pressed={scope==='queue'} onClick={()=>choose('queue')}>Очередь организации</button>}
  </div>
  {scope==='mine'&&<section className="panel settings-panel"><form onSubmit={submit}>
   <fieldset disabled={busy}>
    <legend>Новое обращение</legend>
    <p><label>Тип <select value={kind} onChange={event=>setKind(event.target.value)}><option value="BUG">Ошибка</option><option value="IDEA">Предложение</option></select></label></p>
    <p><label>Описание <textarea required maxLength={2000} value={description} onChange={event=>setDescription(event.target.value)}/></label></p>
    <p><label>Фото (необязательно, до 3 МБ) <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" onChange={event=>setFile(event.target.files?.[0]||null)}/></label></p>
    <button className="primary" type="submit">{pending?'Повторить отправку':'Отправить обращение'}</button>
   </fieldset>
  </form></section>}
  {scope==='mine'&&pending&&<section className="panel settings-panel" aria-label="Предыдущая отправка">
   <p>Не удалось подтвердить предыдущую отправку. Можно повторить её с тем же описанием и фото.</p>
   <button type="button" disabled={busy} onClick={inspectPending}>Проверить «Мои обращения»</button>
   {reviewed===pending.id&&<>
    <p>Проверьте список ниже. Прежняя отправка могла успеть сохраниться или ещё завершаться. Новое обращение не отменит её; если отправить те же сведения, может появиться дубль.</p>
    <button type="button" disabled={busy} onClick={startNew}>Понимаю, начать новое обращение</button>
   </>}
  </section>}
  {error&&<p role="alert" className="error">{error}</p>}
  {notice&&<p role="status">{notice}</p>}
  <section className="panel" aria-label={scope==='mine'?'Список моих обращений':'Очередь организации'}>
   {listError&&<p className="error" role="alert">{listError} <button type="button" onClick={refresh}>Повторить загрузку</button></p>}
   {!view&&!listError&&<p role="status">Загрузка обращений…</p>}
   {view?.results.map(row=><article key={row.id} className="settings-panel">
    <strong>{row.kind==='IDEA'?'Предложение':'Ошибка'} · {labels[row.state]||'—'}</strong>
    <p style={{overflowWrap:'anywhere',whiteSpace:'pre-wrap'}}>{row.description}</p>
    {row.photo_url&&<a href={row.photo_url} target="_blank" rel="noopener noreferrer">Открыть фото</a>}
    {scope==='queue'&&admin&&next[row.state]?.map(state=><button type="button" key={state} disabled={busy} onClick={()=>transition(row.id,state)}>{labels[state]}</button>)}
   </article>)}
   {view?.results.length===0&&<p>Обращений нет.</p>}
   {page>1&&<button type="button" onClick={()=>setPage(n=>n-1)}>Предыдущая страница</button>}
   {view?.next&&<button type="button" onClick={()=>setPage(n=>n+1)}>Следующая страница</button>}
  </section>
 </>;
}
