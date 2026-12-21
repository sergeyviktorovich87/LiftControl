import {mergePrivateMessages,nextReceiptPage} from './liveRecovery.mjs';
import React,{useCallback,useEffect,useLayoutEffect,useRef,useState,useSyncExternalStore} from 'react';
import {ArrowLeft,Camera,ChevronRight,FileText,LockKeyhole,Paperclip,Plus,Search,Send,X} from 'lucide-react';
import HomeNavigationButton from './HomeNavigationButton';
import ChatMedia from './ChatMedia';
import Avatar from './Avatar';
import {PresenceMark} from './Presence';
import {Dialog} from './components';
import {api} from './api';
import {prepareImages} from './imageCompression';
import {MAX_FILE_BYTES,MAX_MULTIPART_FILES} from './uploadLimits.js';

const listen=fn=>{window.addEventListener('hashchange',fn);return()=>window.removeEventListener('hashchange',fn);};
const readHash=()=>window.location.hash;
const roleLabel={ADMIN:'Администратор',DIRECTOR:'Директор',DISPATCHER:'Диспетчер',MECHANIC:'Механик',ADJUSTER:'Наладчик'};
const time=(user,value)=>new Date(value).toLocaleTimeString('ru-RU',{timeZone:user.timezone,hour:'2-digit',minute:'2-digit'});
const date=(user,value)=>new Date(value).toLocaleDateString('ru-RU',{timeZone:user.timezone,day:'numeric',month:'long'});
const badge=n=>n>99?'99+':n;
const isDenied=e=>[401,403,404].includes(e.status);

function People({title,people,error,loading,close,onPick,userId,isGroup=false}){
 const [query,setQuery]=useState('');
 const matching=people.filter(p=>(!onPick||p.id!==userId)&&p.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 return <Dialog title={title} onClose={close}>
  <p className="muted">{onPick?'Выберите сотрудника с доступом к этому разделу.':isGroup?'В списке действующие сотрудники организации с доступом к чату. Системные администраторы без членства здесь не показаны. Кто прочитал сообщение, видно отдельно.':'В личном диалоге два участника. Кто прочитал сообщение, видно отдельно.'}</p>
  {onPick&&<input className="private-person-search" aria-label="Найти сотрудника" placeholder="Имя сотрудника" value={query} onChange={e=>setQuery(e.target.value)}/>}
  {error&&<p className="error" role="alert">{error}</p>}
  <div className="private-people" aria-busy={loading}>
   {matching.map(p=>{const content=<><Avatar className="messenger-initial" name={p.name} url={p.avatar_url}/><span><b>{p.name}{p.id===userId&&' (вы)'} <PresenceMark id={p.id}/></b><small>{roleLabel[p.role]||''}</small></span></>;
    return onPick?<button className="private-person" key={p.id} onClick={()=>onPick(p)}>{content}<ChevronRight size={17}/></button>:<div className="private-person" key={p.id}>{content}</div>;
   })}
   {!loading&&!error&&!matching.length&&<p className="muted">{query?'Никого не найдено':'Нет доступных сотрудников'}</p>}
  </div>
 </Dialog>;
}

export default function ChatWorkspace({user,commissioning=false,onBack,onHome,openPrivate,onRead,...group}){
 const enabled=user.private_chat_api===1;
 const route=commissioning?'commissioning/chat-private/':'chat-private/';
 const section=commissioning?'Пусконаладка':'Эксплуатация';
 const page=commissioning?'commissioning-chat':'chat';
 const hash=useSyncExternalStore(listen,readHash);
 const match=hash.match(new RegExp('^#'+page+'/private(?:/([1-9][0-9]*))?$'));
 const id=match?.[1]?Number(match[1]):null;
 const request=useCallback((path='',options={})=>api(route+path,{...options,organization:user.organization_id}),[route,user.organization_id]);
 const [listing,setListing]=useState({dialogs:[],unread:0}),[listingError,setListingError]=useState(''),[listingReady,setListingReady]=useState(false);
 const [people,setPeople]=useState([]),[memberTotal,setMemberTotal]=useState(),[peopleLoading,setPeopleLoading]=useState(false);
 const [peopleError,setPeopleError]=useState(''),[modal,setModal]=useState(null),[createBusy,setCreateBusy]=useState(false);
 const alive=useRef(false),listingBusy=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const refresh=useCallback(async()=>{
  if(listingBusy.current)return;
  listingBusy.current=true;
  try{const rows=await request();if(alive.current){setListing(rows);setListingError('');}}
  catch(e){if(alive.current){if(isDenied(e))setListing({dialogs:[],unread:0});setListingError(e.message);}}
  finally{listingBusy.current=false;if(alive.current)setListingReady(true);}
 },[request]);
 useEffect(()=>{
  if(!enabled)return;
  const tick=()=>{if(!document.hidden)refresh();};
  tick();const timer=setInterval(tick,12000);
  document.addEventListener('visibilitychange',tick);window.addEventListener('online',tick);
  return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',tick);window.removeEventListener('online',tick);};
 },[enabled,refresh]);
 const loadPeople=useCallback(async()=>{
  setPeopleLoading(true);setPeopleError('');
  try{const result=await request('participants/');if(alive.current){setPeople(result.participants);setMemberTotal(result.total);}}
  catch(e){if(alive.current){setPeople([]);setMemberTotal(undefined);setPeopleError(e.message);}}
  finally{if(alive.current)setPeopleLoading(false);}
 },[request]);
 useEffect(()=>{if(enabled)loadPeople();},[enabled,loadPeople]);
 useEffect(()=>{setModal(null);},[hash]);
 const showPeople=mode=>{setModal(mode);loadPeople();};
 const create=async person=>{
  if(createBusy)return;
  setCreateBusy(true);
  try{const {dialog}=await request('',{method:'POST',body:{user_id:person.id}});if(alive.current){setModal(null);openPrivate(dialog.id);refresh();}}
  catch(e){if(alive.current)setPeopleError(e.message);}
  finally{if(alive.current)setCreateBusy(false);}
 };
 const notifyRead=useCallback(()=>{refresh();onRead?.();},[refresh,onRead]);
 if(!match)return <><ChatMedia {...group} user={user} commissioning={commissioning} onBack={onBack} onHome={onHome} onRead={onRead}
  onOpenPrivate={enabled?()=>openPrivate():null} onParticipants={enabled?()=>showPeople('group'):null} privateUnread={listing.unread} memberTotal={memberTotal}/>
  {modal==='group'&&<People isGroup title="Сотрудники с доступом" people={people} userId={user.id} loading={peopleLoading} error={peopleError} close={()=>setModal(null)}/>}</>;
 if(!enabled)return <section className="messenger" aria-label="Личный чат недоступен"><header className="messenger-header">
  <button type="button" className="icon-button messenger-back" onClick={()=>openPrivate(false)} aria-label="В общий чат"><ArrowLeft/></button>{onHome&&<HomeNavigationButton compact onHome={onHome}/>}
  <div className="messenger-title"><h1>Личный чат недоступен</h1></div></header></section>;
 if(id)return <PrivateDialog key={`${user.organization_id}:${user.id}:${route}:${id}`} request={request} id={id} user={user} section={section} onBack={()=>openPrivate()} onHome={onHome} onRead={notifyRead}/>;
 return <section className="messenger" aria-label="Личные чаты">
  <header className="messenger-header">
   <button type="button" className="icon-button messenger-back" onClick={()=>openPrivate(false)} aria-label="В общий чат"><ArrowLeft/></button>{onHome&&<HomeNavigationButton compact onHome={onHome}/>}
   <span className="messenger-avatar"><LockKeyhole size={21}/></span>
   <div className="messenger-title"><h1>Личные чаты</h1><small title={user.organization+' · '+section}>{user.organization} · {section}</small></div>
   <button className="messenger-private-launch" type="button" onClick={()=>showPeople('new')}><Plus size={19}/>Написать</button>
  </header>
  <div className="messenger-body"><div className="messenger-scroll"><div className="messenger-feed private-dialog-list" aria-busy={!listingReady}>
   {listingError&&<p className="error" role="alert">{listingError}</p>}
   {!listing.dialogs.length&&listingReady&&!listingError&&<p className="empty">Личных диалогов пока нет</p>}
   {listing.dialogs.map(d=><button type="button" className="private-person private-dialog-row" key={d.id} onClick={()=>openPrivate(d.id)}>
    <Avatar className="messenger-initial" name={d.participant.name} url={d.participant.avatar_url}/><span><b>{d.participant.name} <PresenceMark id={d.participant.id}/></b><small>{d.last_message?(d.last_message.has_attachments?'Сообщение с вложением':'Сообщение'):'Нет сообщений'}</small></span>
    {d.last_message&&<time>{date(user,d.last_message.created_at)}</time>}{d.unread>0&&<b className="private-count" aria-label={'Непрочитанных: '+d.unread}>{badge(d.unread)}</b>}
   </button>)}
  </div></div></div>
  {modal==='new'&&<People title="Новый личный диалог" people={people} userId={user.id} loading={peopleLoading||createBusy} error={peopleError} close={()=>setModal(null)} onPick={create}/>}
 </section>;
}

function PrivateDialog({request,id,user,section,onBack,onHome,onRead}){
 const endpoint=id+'/';
 const [dialog,setDialog]=useState(null),[people,setPeople]=useState([]),[showPeople,setShowPeople]=useState(false);
 const [rows,setRows]=useState([]),[before,setBefore]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [text,setText]=useState(''),[files,setFiles]=useState([]),[search,setSearch]=useState(false),[query,setQuery]=useState(''),[found,setFound]=useState([]),[searchMore,setSearchMore]=useState(null),[searchPending,setSearchPending]=useState(false);
 const operation=useRef(null),active=useRef(false),read=useRef(new Set()),pending=useRef(false),bottom=useRef(true),cursor=useRef(null),catchingUp=useRef(true);
 const receiptScan=useRef(0),receiptFlight=useRef(null),accessGeneration=useRef(0);
 const isCurrent=useCallback(generation=>active.current&&accessGeneration.current===generation,[]);
 const viewport=useRef(null),tail=useRef(null),history=useRef(null),upload=useRef(null),field=useRef(null);
 const rowsRef=useRef(rows);rowsRef.current=rows;
 const queryRef=useRef(query);queryRef.current=query;
 const errorHandler=useCallback((e,generation)=>{
  if(!isCurrent(generation))return;
  setError(e.message);
  if(!isDenied(e))return;
  accessGeneration.current++;
  cursor.current=null;
  receiptScan.current=0;
  receiptFlight.current?.abort();
  receiptFlight.current=null;
  read.current.clear();
  catchingUp.current=true;
  history.current=null;
  bottom.current=true;
  setBefore(null);setDialog(null);setRows([]);setFound([]);setPeople([]);
  setSearch(false);setQuery('');setSearchMore(null);setSearchPending(false);setShowPeople(false);
 },[isCurrent]);
 const refresh=useCallback(async()=>{
  if(pending.current||document.hidden)return;
  const generation=accessGeneration.current;
  pending.current=true;
  try{
   const meta=await request(endpoint);
   if(!isCurrent(generation))return;
   const previous=cursor.current;
   const newest=meta.dialog.last_message?.id||0;
   const batch=[];
   let next=previous;
   let complete=true;
   if(previous===null){
    const page=await request(endpoint+'messages/');
    if(!isCurrent(generation))return;
    setBefore(page.next_before);
    batch.push(...page.messages);
    next=page.messages.at(-1)?.id||0;
   }else{
    if(newest>previous){
     catchingUp.current=true;
     for(let round=0;round<4;round++){
      const gap=await request(endpoint+'messages/?after='+next);
      if(!isCurrent(generation))return;
      const last=gap.messages.at(-1)?.id;
      if(!last||last<=next){throw new Error('Не удалось продолжить загрузку сообщений. Повторите попытку.');}
      batch.push(...gap.messages);
      next=last;
      complete=!gap.next_after;
      if(complete)break;
     }
    }
   }
   // Publish a batch and its cursor together before refreshing optional receipts.
   cursor.current=next;
   catchingUp.current=!complete;
   if(batch.length)setRows(current=>mergePrivateMessages(current,batch));
   // Receipt reads are independent of new-message and history reads. Their
   // responses can change only known rows, never the message cursor.
   const receiptAfter=previous!==null&&complete&&!receiptFlight.current
    ?nextReceiptPage(rowsRef.current,user.id,previous,receiptScan.current):null;
   if(receiptAfter!==null){
    const flight=new AbortController();
    const deadline=setTimeout(()=>flight.abort(),10000);
    receiptFlight.current=flight;
    void (async()=>{
     try{
      const receipts=await request(endpoint+'messages/?after='+receiptAfter,{signal:flight.signal});
      if(!isCurrent(generation))return;
      const last=receipts.messages.at(-1)?.id;
      receiptScan.current=last&&last<previous?last:0;
      const updates=receipts.messages.filter(m=>m.id<=previous&&m.read_at);
      if(updates.length)setRows(current=>mergePrivateMessages(current,updates,true));
     }catch(e){if(isDenied(e))errorHandler(e,generation);}
     finally{clearTimeout(deadline);if(receiptFlight.current===flight)receiptFlight.current=null;}
    })();
   }
   setDialog(meta.dialog);setPeople(meta.participants);setError('');
  }catch(e){errorHandler(e,generation);}finally{pending.current=false;}
 },[endpoint,request,errorHandler,isCurrent,user.id]);
 useEffect(()=>{active.current=true;refresh();const timer=setInterval(refresh,7000);
  document.addEventListener('visibilitychange',refresh);window.addEventListener('online',refresh);
  return()=>{active.current=false;receiptFlight.current?.abort();receiptFlight.current=null;clearInterval(timer);document.removeEventListener('visibilitychange',refresh);window.removeEventListener('online',refresh);};
 },[refresh]);
 useLayoutEffect(()=>{
  const el=viewport.current;
  if(history.current&&el){el.scrollTop=history.current.top+(el.scrollHeight-history.current.height);history.current=null;}
  else if(bottom.current&&!query)tail.current?.scrollIntoView({block:'end'});
 },[rows.length,query]);
 useLayoutEffect(()=>{
  if(field.current){field.current.style.height='auto';field.current.style.height=Math.min(field.current.scrollHeight,140)+'px';}
 },[text,Boolean(dialog)]);
 const mark=useCallback(()=>{
  const el=viewport.current;
  if(!el||catchingUp.current||document.hidden||query||!dialog)return;
  const viewportRect=el.getBoundingClientRect();
  const ids=[...el.querySelectorAll('[data-incoming-message]')].filter(node=>{
   const rect=node.getBoundingClientRect();
   return rect.bottom>viewportRect.top&&rect.top<viewportRect.bottom&&rect.height>0;
  }).map(node=>Number(node.dataset.incomingMessage)).filter(id=>!read.current.has(id)).slice(0,100);
  if(!ids.length)return;
  const generation=accessGeneration.current;
  ids.forEach(id=>read.current.add(id));
  request(endpoint+'read/',{method:'POST',body:{ids}}).then(()=>{if(isCurrent(generation))onRead();}).catch(e=>{
   if(!isCurrent(generation))return;
   ids.forEach(id=>read.current.delete(id));errorHandler(e,generation);
  });
 },[query,dialog,request,endpoint,onRead,errorHandler,isCurrent]);
 useEffect(()=>{mark();document.addEventListener('visibilitychange',mark);window.addEventListener('resize',mark);
  return()=>{document.removeEventListener('visibilitychange',mark);window.removeEventListener('resize',mark);};
 },[mark,rows]);
 const someHistory=async()=>{
  if(!before||pending.current)return;
  const generation=accessGeneration.current;
  pending.current=true;
  try{
   const page=await request(endpoint+'messages/?before='+before);if(!isCurrent(generation))return;
   const el=viewport.current;if(el)history.current={top:el.scrollTop,height:el.scrollHeight};bottom.current=false;
   setBefore(page.next_before);setRows(all=>mergePrivateMessages(all,page.messages));
  }catch(e){errorHandler(e,generation);}finally{pending.current=false;}
 };
 useEffect(()=>{
  setFound([]);setSearchMore(null);setSearchPending(Boolean(query.trim()));
  if(!query.trim())return;
  const generation=accessGeneration.current;
  const controller=new AbortController();
  const live=()=>isCurrent(generation)&&!controller.signal.aborted;
  const timer=setTimeout(()=>request(endpoint+'search/',{method:'POST',body:{query},signal:controller.signal})
   .then(page=>{if(live()){setFound(page.messages);setSearchMore(page.next_before);}})
   .catch(e=>{if(live()&&e.name!=='AbortError')errorHandler(e,generation);})
   .finally(()=>{if(live())setSearchPending(false);}),250);
  return()=>{clearTimeout(timer);controller.abort();};
 },[query,request,endpoint,errorHandler,isCurrent]);
 const olderMatches=async()=>{
  if(!searchMore||searchPending)return;
  const term=query,generation=accessGeneration.current;
  setSearchPending(true);
  try{const page=await request(endpoint+'search/',{method:'POST',body:{query:term,before:searchMore}});
   if(isCurrent(generation)&&term===queryRef.current){setFound(current=>[...page.messages,...current]);setSearchMore(page.next_before);}
  }catch(e){if(isDenied(e)||term===queryRef.current)errorHandler(e,generation);}finally{if(isCurrent(generation)&&term===queryRef.current)setSearchPending(false);}
 };
 const choose=async e=>{
  const selected=[...e.target.files];e.target.value='';
  if(selected.some(f=>!f.size||f.size>MAX_FILE_BYTES)||files.length+selected.length>MAX_MULTIPART_FILES){setError('До 5 файлов не больше 100 МБ каждый.');return;}
  const generation=accessGeneration.current;
  setBusy(true);setError('');try{const ready=await prepareImages(selected);if(isCurrent(generation)){operation.current=null;setFiles(v=>[...v,...ready]);}}
  catch(e){errorHandler(e,generation);}finally{if(active.current)setBusy(false);}
 };
 const send=async e=>{
  e.preventDefault();if(!dialog||busy||(!text.trim()&&!files.length))return;
  const generation=accessGeneration.current;
  setBusy(true);setError('');
  try{
   let body={body:text.trim(),client_id:operation.current??=crypto.randomUUID(),expected_sender:user.id};
   if(files.length){const form=new FormData();for(const [k,v] of Object.entries(body))form.append(k,String(v));for(const file of files)form.append('files',file);body=form;}
   const {message}=await request(endpoint+'messages/',{method:'POST',body});
   if(!isCurrent(generation))return;
   operation.current=null;setText('');setFiles([]);setSearch(false);setQuery('');if(upload.current)upload.current.value='';bottom.current=true;
   setRows(current=>mergePrivateMessages(current,[message]));onRead();
  }catch(e){errorHandler(e,generation);}finally{if(active.current)setBusy(false);}
 };
 const showing=query.trim()?found:rows;
 return <section className="messenger private-chat" aria-label="Личный диалог">
  <header className="messenger-header"><button type="button" className="icon-button messenger-back" aria-label="К личным чатам" onClick={onBack}><ArrowLeft/></button>{onHome&&<HomeNavigationButton compact disabled={busy} onHome={()=>{if((!text.trim()&&!files.length)||window.confirm('Несохранённое сообщение будет потеряно. Перейти домой?'))onHome();}}/>}
   {dialog?<Avatar className="messenger-avatar" name={dialog.participant.name} url={dialog.participant.avatar_url}/>:<span className="messenger-avatar"><LockKeyhole size={22}/></span>}
   <div className="messenger-title"><h1 title={dialog?.participant.name}>{dialog?.participant.name||'Личный диалог'}</h1><PresenceMark id={dialog?.participant.id}/>
    {dialog&&<button type="button" className="messenger-subtitle" title={user.organization+' · '+section} aria-label="Участники личного диалога" onClick={()=>setShowPeople(true)}><span>Личный · {user.organization} · {section} · 2 уч.</span><ChevronRight size={13}/></button>}
   </div>
   <button type="button" className="icon-button" aria-label="Поиск по личному диалогу" aria-expanded={search} disabled={!dialog} onClick={()=>{setSearch(v=>!v);setQuery('');}}><Search/></button>
  </header>
  {search&&<div className="messenger-search"><Search size={18}/><input autoFocus aria-label="Текст для поиска" placeholder="Текст сообщения" maxLength={160} value={query} onChange={e=>setQuery(e.target.value)}/><button type="button" className="icon-button" aria-label="Закрыть поиск" onClick={()=>{setSearch(false);setQuery('');}}><X size={18}/></button></div>}
  <div className="messenger-body"><div className="messenger-scroll" ref={viewport} onScroll={()=>{const node=viewport.current;bottom.current=node.scrollHeight-node.clientHeight-node.scrollTop<65;mark();}}><div className="messenger-feed">
   {!query&&before&&<button className="messenger-history" type="button" onClick={someHistory}>Предыдущие сообщения</button>}
   {query&&searchMore&&<button className="messenger-history" disabled={searchPending} type="button" onClick={olderMatches}>Предыдущие результаты</button>}
   {showing.map((m,i)=>{const own=m.author===user.id;return <React.Fragment key={m.id}>
    {(i===0||date(user,showing[i-1].created_at)!==date(user,m.created_at))&&<div className="messenger-day"><span>{date(user,m.created_at)===date(user,Date.now())?'Сегодня':date(user,m.created_at)}</span></div>}
    <div className={'messenger-row'+(own?' own':'')}><div><article className="messenger-bubble" data-incoming-message={own||query?undefined:m.id}>
     {!!m.attachments.length&&<div className="chat-attachments">{m.attachments.map(f=>f.mime.startsWith('video/')?<video key={f.id} src={f.url} controls playsInline preload="metadata"/>:
      <a key={f.id} className={f.mime.startsWith('image/')?undefined:'messenger-file'} href={f.url} target="_blank" rel="noreferrer">{f.mime.startsWith('image/')?<img src={f.url} alt="Фото в личном диалоге" loading="lazy"/>:<><FileText size={17}/>{f.name}</>}</a>)}</div>}
     {m.body&&<p>{m.body}</p>}<footer><time>{time(user,m.created_at)}</time></footer>
    </article>{own&&<span className={'message-receipt'+(m.read_at?' read':'')} title={m.read_at?new Date(m.read_at).toLocaleString('ru-RU',{timeZone:user.timezone}):undefined}>{m.read_at?'Прочитано':'Отправлено'}</span>}</div></div>
   </React.Fragment>;})}
   {dialog&&!showing.length&&!searchPending&&<p className="empty">{query?'Сообщения не найдены':'Начните личный диалог'}</p>}<div ref={tail}/>
  </div></div></div>
  {error&&<p className="error" role="alert">{error}</p>}
  {dialog&&<form className="messenger-compose" onSubmit={send}>
   {files.length>0&&<div className="pending-attachments">{files.map((f,i)=><span key={i}>{f.name}<button type="button" aria-label={'Убрать '+f.name} disabled={busy} onClick={()=>{operation.current=null;setFiles(v=>v.filter((_,idx)=>idx!==i));}}><X size={14}/></button></span>)}</div>}
   <div className="messenger-input-row"><label className="icon-button messenger-attach" title="Прикрепить файлы"><Paperclip size={22}/><input ref={upload} type="file" multiple aria-label="Прикрепить файлы" onChange={choose} disabled={busy}/></label>
    <textarea ref={field} rows={1} value={text} disabled={busy} maxLength={4000} placeholder="Личное сообщение…" aria-label="Личное сообщение" onChange={e=>{operation.current=null;setText(e.target.value);}}/>
    <label className="icon-button messenger-attach messenger-camera" title="Снять фото"><Camera size={22}/><input type="file" aria-label="Снять фото" accept="image/*" capture="environment" onChange={choose} disabled={busy}/></label>
    <button className="messenger-send" aria-label="Отправить личное сообщение" disabled={busy||(!text.trim()&&!files.length)}><Send size={20}/></button>
   </div>
  </form>}
  {showPeople&&dialog&&<People title="Участники личного диалога" people={people} userId={user.id} close={()=>setShowPeople(false)}/>}
 </section>;
}
