import MessageReceipt from './MessageReceipt';
import HomeNavigationButton from './HomeNavigationButton';
import Avatar from './Avatar';
import {PresenceMark} from './Presence';
import {MAX_FILE_BYTES,MAX_MULTIPART_FILES} from './uploadLimits.js';
import MediaLibrary from './MediaLibrary';
import React,{useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {ArrowDown,ArrowLeft,Camera,ChevronRight,Clipboard,ClipboardList,Copy,Download,FileText,Menu,MessageSquare,MoreVertical,Package,Paperclip,Pin,Reply,Search,Send,X} from 'lucide-react';
import {api,download,PREVIEW,record} from './api';
import {Dialog,Field} from './components';
import {prepareImages} from './imageCompression';
import './chat.css';
import {appendChatText,CHAT_TEXT_MAX,takeChatShare} from './chatShare';

const referenceField={ticket:'linked_ticket',part:'linked_part',warehouse:'warehouse_item'};

function mergeChatRows(rows,changes,deleted=new Set()){
 const next=new Map(rows.filter(row=>!deleted.has(row.id)).map(row=>[row.id,row]));
 for(const row of changes)if(!deleted.has(row.id))next.set(row.id,row);
 return [...next.values()].sort((a,b)=>a.id-b.id);
}

export default function ChatMedia({user,data,initialReference,onReferenceChange,onOpenReference,initialMessage,onMessageOpened,onRead,commissioning=false,onBack,onHome,onOpenMenu,menuButton,drafts,outbox,onOpenPrivate,onParticipants,privateUnread=0,memberTotal}){
 const draftKey=(commissioning?'commissioning:':'')+user.id+':'+user.organization_id;
 const [messages,setMessages]=useState([]),[body,setBody]=useState(()=>drafts?.get(draftKey)||''),[reference,setReference]=useState(initialReference||null),[files,setFiles]=useState([]),[busy,setBusy]=useState(false),[error,setError]=useState(''),[exporting,setExporting]=useState(false),[showMedia,setShowMedia]=useState(false);
 const [actionMessage,setActionMessage]=useState(null);
 useEffect(()=>{setReference(initialReference||null);},[initialReference]);
 const [linkTickets,setLinkTickets]=useState(null),[linkTicketsError,setLinkTicketsError]=useState(false);
 const [reply,setReply]=useState(null),[pinned,setPinned]=useState(null),[menu,setMenu]=useState(false),[linkPicker,setLinkPicker]=useState(false),[searching,setSearching]=useState(false),[query,setQuery]=useState(''),[below,setBelow]=useState(0);
 const end=useRef(),input=useRef(),textInput=useRef(),viewport=useRef(),messageId=useRef(initialMessage||new URLSearchParams(location.search).get('message')),focused=useRef(false);
 const atBottom=useRef(true),loaded=useRef(false),previousMax=useRef(0),reading=useRef(false),readThrough=useRef(0),operationId=useRef(null);
 const route=commissioning?'commissioning/chat/':'chat/';
 const [shared,setShared]=useState(null),[pasteMessage,setPasteMessage]=useState('');
 const bodyRef=useRef(body);bodyRef.current=body;
 useLayoutEffect(()=>{
  const field=textInput.current;
  if(!field)return;
  field.style.height='auto';
  field.style.height=Math.min(field.scrollHeight,140)+'px';
 },[body]);

 const applyBody=value=>{
  operationId.current=null;bodyRef.current=value;setBody(value);
  if(drafts){if(value)drafts.set(draftKey,value);else drafts.delete(draftKey);}
 };
 useEffect(()=>{
  if(commissioning||PREVIEW)return;
  let text;
  try{text=takeChatShare(sessionStorage);}catch{record('chat_share','chat/','storage_error');return;}
  if(!text)return;
  record('chat_share','chat/','received');
  if(bodyRef.current.trim()){setShared(text);return;}
  applyBody(text);
  setPasteMessage('Текст в черновике. Чат: '+user.organization+'.');
 },[]);
 const insertText=text=>{
  try{
   const next=appendChatText(bodyRef.current,text);
   if(next===null){setPasteMessage('Скопируйте текст, затем нажмите «Вставить текст».');return false;}
   applyBody(next);setPasteMessage('Текст вставлен в черновик.');textInput.current?.focus();
   return true;
  }catch(e){setPasteMessage(e.message);return false;}
 };
 const paste=async()=>{
  try{record('chat_clipboard',route,insertText(await navigator.clipboard.readText())?'inserted':'rejected');}
  catch{record('chat_clipboard',route,'unavailable');setPasteMessage('Удерживайте поле сообщения и выберите «Вставить».');textInput.current?.focus();}
 };

 const selectedMessage=()=>messageId.current;
 useEffect(()=>{
  if(!linkPicker||commissioning)return;
  const abort=new AbortController();
  setLinkTickets(null);setLinkTicketsError(false);
  api('tickets/',{organization:user.organization_id,signal:abort.signal})
   .then(rows=>{if(!abort.signal.aborted)setLinkTickets(rows);})
   .catch(()=>{if(!abort.signal.aborted)setLinkTicketsError(true);});
  return()=>abort.abort();
 },[linkPicker,commissioning,user.organization_id]);
 const changeReference=value=>{setReference(value);onReferenceChange?.(value);};
 const [hasOlder,setHasOlder]=useState(false),historyScroll=useRef(null);
 useLayoutEffect(()=>{const pos=historyScroll.current,node=viewport.current;if(pos&&node){node.scrollTop=pos.top+node.scrollHeight-pos.height;historyScroll.current=null;}},[messages]);
 const messagesRef=useRef(messages);messagesRef.current=messages;
 const syncCursor=useRef(null),oldest=useRef(0),syncing=useRef(false),authority=useRef(0),detail=useRef(null);
 const confirmed=useRef(new Set()),pendingReceipts=useRef(new Set()),confirming=useRef(false);
 const syncEnabled=!PREVIEW&&user.chat_sync_api===1;
 const acknowledge=async rows=>{
  if(PREVIEW||!user.message_receipts_api)return;
  for(const row of rows)if(!confirmed.current.has(row.id))pendingReceipts.current.add(row.id);
  if(confirming.current)return;
  confirming.current=true;
  const generation=authority.current;
  try{while(authority.current===generation&&pendingReceipts.current.size){
   const ids=[...pendingReceipts.current].slice(0,200);
   await api('notifications/receipts/',{method:'POST',organization:user.organization_id,
    body:{target:commissioning?'commissioning_chat':'chat',ids}});
   if(authority.current!==generation)return;
   for(const id of ids){confirmed.current.add(id);pendingReceipts.current.delete(id);}
  }}finally{confirming.current=false;}
 };
 const deny=useCallback(()=>{
  authority.current++;detail.current=null;
  pendingReceipts.current.clear();confirmed.current.clear();
  syncCursor.current=null;oldest.current=0;
  setMessages([]);setPinned(null);setHasOlder(false);
 },[]);
 const requestDetail=useCallback(async id=>{
  if(detail.current?.id===id||messagesRef.current.some(row=>row.id===id))return;
  const token={id,generation:authority.current,invalid:false};
  detail.current=token;
  const current=()=>detail.current===token&&!token.invalid&&authority.current===token.generation&&Number(selectedMessage())===id;
  try{
   const row=await api(route+id+'/',{organization:user.organization_id});
   if(!current())return;
   setMessages(rows=>token.invalid||authority.current!==token.generation||Number(selectedMessage())!==id||
    rows.some(existing=>existing.id===id)?rows:mergeChatRows(rows,[row]));
   setError('');
   void acknowledge([row]).catch(e=>record('chat_receipts',route,e.status||'network'));
  }catch(e){
   if(!current())return;
   if(e.status===401||e.status===403)deny();
   else if(e.status===404){messageId.current=null;return;}
   setError(e.message);
  }finally{if(detail.current===token)detail.current=null;}
 },[route,user.id,user.organization_id,user.message_receipts_api,commissioning,deny]);
 const refresh=useCallback(async({older=false}={})=>{
  if(syncing.current)return;
  syncing.current=true;
  const generation=authority.current;
  const options={organization:user.organization_id};
  try{
   const selected=selectedMessage();
   let arrivals=[],jumpId=null;
   if(syncEnabled){
    const changes=new Map(),deleted=new Set();let checkpoint=null;
    const sync=async body=>{
     const result=await api(route+'sync/',{...options,method:'POST',body});
     for(const id of result.deleted)deleted.add(id);
     for(const row of result.messages)changes.set(row.id,row);
     return result;
    };
    if(older){
     if(!oldest.current)return;
     const page=await sync({before:oldest.current});
     if(authority.current!==generation)return;
     if(page.oldest)oldest.current=page.oldest;
     setHasOlder(page.more);
     const node=viewport.current;
     if(node){historyScroll.current={top:node.scrollTop,height:node.scrollHeight};atBottom.current=false;}
    }else{
     const loadedRows=messagesRef.current;
     const knownRows=loadedRows.map(row=>[row.id,row.sync_version||'']);
     const pendingDetail=detail.current;
     if(pendingDetail&&!pendingDetail.invalid&&pendingDetail.generation===generation&&
        !loadedRows.some(row=>row.id===pendingDetail.id))knownRows.push([pendingDetail.id,'']);
     const known=Object.fromEntries(knownRows.slice(0,200));
     let page=await sync(syncCursor.current===null?{head:true,known}:{after:syncCursor.current,known});
     if(authority.current!==generation)return;
     setPinned(page.pinned);
     if(syncCursor.current===null){
      oldest.current=page.oldest;
      setHasOlder(page.more);
     }else{
      while(page.more)page=await sync({after:page.cursor});
      if(!oldest.current&&changes.size)oldest.current=Math.min(...changes.keys());
     }
     for(let i=200;i<knownRows.length;i+=200){
      await sync({known:Object.fromEntries(knownRows.slice(i,i+200))});
     }
     checkpoint=page.cursor;
    }
    if(authority.current!==generation)return;
    const pending=detail.current;
    if(pending&&(deleted.has(pending.id)||changes.has(pending.id)))pending.invalid=true;
    if(deleted.has(Number(selectedMessage())))messageId.current=null;
    setMessages(rows=>mergeChatRows(rows,changes.values(),deleted));
    if(checkpoint!==null)syncCursor.current=checkpoint;
    arrivals=[...changes.values()].filter(row=>!deleted.has(row.id));
    const selectedId=/^[1-9][0-9]*$/.test(selected||'')?Number(selected):null;
    if(selectedId&&Number(selectedMessage())===selectedId&&!deleted.has(selectedId)&&!changes.has(selectedId))jumpId=selectedId;
   }else{
    let rows=await api(route,options);
    if(/^[1-9][0-9]*$/.test(selected||'')&&!rows.some(row=>row.id===Number(selected)))rows=[await api(route+selected+'/',options),...rows];
    if(authority.current!==generation)return;
    setMessages(rows);arrivals=rows;
    if(!PREVIEW&&user.chat_design_api){const pin=await api(route+'pinned/',options);if(authority.current!==generation)return;setPinned(pin.message);}
   }
   if(!older){
    const incoming=arrivals.filter(row=>row.id>previousMax.current&&row.author!==user.id).length;
    if(loaded.current&&!atBottom.current&&incoming)setBelow(n=>n+incoming);
    previousMax.current=Math.max(previousMax.current,...arrivals.map(row=>row.id));
   }
   if(authority.current!==generation)return;
   if(!detail.current)setError('');
   void acknowledge(arrivals).catch(e=>record('chat_receipts',route,e.status||'network'));
   if(jumpId)void requestDetail(jumpId);
  }catch(e){if(authority.current===generation){if(e.status===401||e.status===403)deny();setError(e.message);}}
  finally{syncing.current=false;}
 },[route,user.id,user.organization_id,user.chat_design_api,user.message_receipts_api,syncEnabled,deny,requestDetail]);
 useEffect(()=>{if(initialMessage)onMessageOpened?.();},[]);
 useEffect(()=>{
  refresh();
  const timer=setInterval(()=>{if(!document.hidden)refresh();},5000);
  const reconnect=()=>refresh();
  const visible=()=>{if(!document.hidden)refresh();};
  window.addEventListener('online',reconnect);
  document.addEventListener('visibilitychange',visible);
  return()=>{clearInterval(timer);window.removeEventListener('online',reconnect);document.removeEventListener('visibilitychange',visible);};
 },[refresh,outbox?.revision]);
 const scrollBottom=()=>{messageId.current=null;atBottom.current=true;setBelow(0);end.current?.scrollIntoView({block:'nearest'});};
 const openMessage=id=>{
  if(detail.current&&detail.current.id!==id)detail.current=null;
  messageId.current=id;focused.current=false;atBottom.current=false;
  const generation=authority.current;
  if(!messagesRef.current.some(row=>row.id===id)){void requestDetail(id);return;}
  requestAnimationFrame(()=>{if(authority.current===generation&&Number(selectedMessage())===id)document.getElementById('chat-message-'+id)?.scrollIntoView({block:'center',behavior:'smooth'});});
 };
 useEffect(()=>{const selected=selectedMessage();if(!messages.length)return;if(selected&&!focused.current){const node=document.getElementById('chat-message-'+selected);if(node){node.scrollIntoView({block:'center'});focused.current=true;atBottom.current=false;}}else if(!loaded.current||atBottom.current)end.current?.scrollIntoView({block:'nearest'});loaded.current=true;},[messages.length]);
 useEffect(()=>{
  const through=messages.reduce((last,row)=>Math.max(last,row.id),0);
  if(user.message_receipts_api||PREVIEW||!user.notification_counts_api||document.hidden||reading.current||through<=readThrough.current)return;
  reading.current=true;api('notifications/read-chat/',{method:'POST',body:{through,target:commissioning?'commissioning_chat':'chat'}}).then(()=>{readThrough.current=through;onRead?.();}).catch(()=>{}).finally(()=>{reading.current=false;});
 },[messages,commissioning,onRead,user.notification_counts_api]);
 const choose=async e=>{const selected=[...e.target.files];operationId.current=null;e.target.value='';if(selected.some(file=>file.size>MAX_FILE_BYTES)){setError('Размер файла должен быть до 100 МБ.');return;}if(selected.length+files.length>MAX_MULTIPART_FILES){setError('До 5 вложений на сообщение.');return;}setBusy(true);setError('');try{const prepared=await prepareImages(selected);setFiles(prev=>[...prev,...prepared]);}catch(e){setError(e.message);}finally{setBusy(false);}};
 const send=async e=>{e?.preventDefault();if(busy||!body.trim()&&!files.length&&!reference)return;setBusy(true);setError('');try{
  const operation=commissioning?(operationId.current??=globalThis.crypto?.randomUUID?.()):null;
  let payload={body:body.trim()};if(operation)payload.operation_id=operation;if(reply)payload.reply_to=reply.id;if(reference)payload[referenceField[reference.kind]]=reference.code??reference.id;
  if(outbox&&!PREVIEW){
    outbox.add(payload,files);
    drafts.delete(draftKey);
    applyBody('');setPasteMessage('');setFiles([]);setReply(null);changeReference(null);
    requestAnimationFrame(scrollBottom);
    return;
  }
  if(files.length){const form=new FormData();for(const [key,value] of Object.entries(payload))form.append(key,String(value));for(const f of files)form.append('files',f);payload=form;}
  await api(route,{method:'POST',body:payload});operationId.current=null;drafts?.delete(draftKey);applyBody('');setPasteMessage('');setFiles([]);setReply(null);changeReference(null);if(input.current)input.current.value='';atBottom.current=true;await refresh();requestAnimationFrame(scrollBottom);
 }catch(e){setError(e.message);}finally{setBusy(false);}};
 const pin=async message=>{try{await api(route+message.id+'/pin/',{method:'POST',body:{pinned:!message.pinned}});await refresh();}catch(e){setError(e.message);}};
 const copy=async message=>{try{await navigator.clipboard.writeText(message.body||'');}catch{setError('Не удалось скопировать текст.');}};
 const day=date=>new Date(date).toLocaleDateString('ru-RU',{timeZone:user.timezone,day:'numeric',month:'long',year:'numeric'});
 const visible=messages.filter(m=>!query||[m.body,m.author_name,m.reference?.title,m.reference?.article].some(v=>String(v||'').toLocaleLowerCase().includes(query.toLocaleLowerCase())));
 return <section className="messenger" aria-label="Чат">
  <header className="messenger-header">{onBack&&<button type="button" className="icon-button messenger-back" onClick={onBack} aria-label={commissioning?'К объектам наладки':'Назад к предыдущему разделу'}><ArrowLeft/></button>}{onHome&&<HomeNavigationButton compact disabled={busy} onHome={()=>{if(!files.length||window.confirm('Несохранённые вложения будут потеряны. Перейти домой?'))onHome();}}/>}{onOpenMenu?<button type="button" ref={menuButton} className="icon-button messenger-nav" aria-label="Открыть боковое меню" onClick={onOpenMenu}><Menu/></button>:!onHome&&<span className="messenger-avatar"><MessageSquare size={23}/></span>}<div className="messenger-title"><h1>{commissioning?'Чат наладчиков':'Чат'}</h1>{onParticipants?<button type="button" className="messenger-subtitle" title={user.organization} onClick={onParticipants} aria-label="Сотрудники с доступом к общему чату"><span>{user.organization}{memberTotal!==undefined&&' · '+memberTotal+' сотр.'}</span><ChevronRight size={13}/></button>:<small>{user.organization}</small>}</div>{onOpenPrivate&&<button type="button" className="messenger-private-launch" onClick={onOpenPrivate}>Личные{privateUnread>0&&<b aria-label={'Непрочитанных: '+privateUnread}>{privateUnread>99?'99+':privateUnread}</b>}</button>}<button type="button" className="icon-button messenger-search-button" aria-label="Поиск в чате" aria-expanded={searching} onClick={()=>{setSearching(v=>!v);setQuery('');}}><Search/><span className="messenger-search-label">Поиск по чату</span></button><div className="messenger-menu"><button type="button" className="icon-button" aria-label="Меню чата" aria-expanded={menu} onClick={()=>setMenu(v=>!v)}><MoreVertical/></button>{menu&&<div className="messenger-dropdown">{<button onClick={()=>{setShowMedia(v=>!v);setMenu(false);}}><Paperclip size={17}/>Вложения чата</button>}{!commissioning&&user.can_export_chat&&<button onClick={()=>{setExporting(true);setMenu(false);}}><Download size={17}/>Выгрузить чат</button>}<button onClick={()=>{refresh();setMenu(false);}}>Обновить</button></div>}</div></header>
  {searching&&<div className="messenger-search"><Search size={18}/><input autoFocus value={query} onChange={e=>setQuery(e.target.value)} placeholder="Текст или автор сообщения" aria-label="Поиск по загруженным сообщениям"/><small>{visible.length}</small><button className="icon-button" aria-label="Закрыть поиск" onClick={()=>{setSearching(false);setQuery('');}}><X size={18}/></button></div>}
  {pinned&&<button type="button" className="messenger-pinned" onClick={()=>openMessage(pinned.id)}><Pin size={18}/><span><b>Закреплено</b> · {pinned.body||pinned.reference?.title||'Вложение'}</span></button>}
  {showMedia&&<div className="messenger-library"><button onClick={()=>setShowMedia(false)}>Закрыть вложения</button>{commissioning?<><div className="messenger-photo-library">{messages.flatMap(m=>(m.attachments||[]).map(a=><a key={m.id+':'+a.id} href={a.url} target="_blank" rel="noreferrer">{!a.content_type||a.content_type.startsWith('image/')?<img src={a.preview_url||a.url} alt="Фото в чате наладчиков" loading="lazy"/>:<span className="messenger-file"><FileText size={17}/>{a.name||'Вложение'}</span>}</a>))}</div>{!messages.some(m=>m.attachments?.length)&&<p className="muted">Вложений пока нет</p>}</>:<MediaLibrary user={user} source="chat"/>}</div>}
  <div className="messenger-body"><div ref={viewport} className="messenger-scroll" onScroll={()=>{const node=viewport.current;atBottom.current=node.scrollHeight-node.clientHeight-node.scrollTop<80;if(atBottom.current)setBelow(0);}} onLoad={()=>{if(atBottom.current)end.current?.scrollIntoView({block:'nearest'});}}><div className="messenger-feed">
   {hasOlder&&<button type="button" className="messenger-history" onClick={()=>refresh({older:true})}>Загрузить предыдущие сообщения</button>}
   {visible.map((m,index)=>{
    const own=m.author===user.id,previous=visible[index-1],messageDay=day(m.created_at);
    const newDay=!previous||day(previous.created_at)!==messageDay;
    const showAuthor=!own&&(newDay||m.author==null||m.author!==previous.author);
    return <React.Fragment key={m.id}>{newDay&&<div className="messenger-day"><span>{messageDay===day(Date.now())?'Сегодня':messageDay}</span></div>}
    <div className={'messenger-row '+(own?'own':'')}>
     {!own&&(showAuthor?<Avatar className="messenger-initial" name={m.author_name||'?'} url={m.author_avatar_url}/>:<span className="messenger-initial-space" aria-hidden="true"/>)}
     <MessageReceipt user={user} target={commissioning?'commissioning_chat':'chat'} id={m.id} own={own} receipt={m.receipt}>
      <article id={'chat-message-'+m.id} className="messenger-bubble" aria-label={!own&&!showAuthor?m.author_name:undefined}>
    {showAuthor&&<b className="messenger-author">{m.author_name} <PresenceMark id={m.author}/></b>}{m.reply&&<button type="button" className="messenger-quote" onClick={()=>openMessage(m.reply.id)}><b>{m.reply.author_name}</b><span>{m.reply.body}</span></button>}
<div className="chat-attachments">{(m.attachments||[]).map(a=>a.content_type?.startsWith('video/')?<video key={a.id} src={a.url} controls playsInline preload="metadata" poster={a.preview_url||undefined}/>:a.content_type&&!a.content_type.startsWith('image/')?<a className="messenger-file" key={a.id} href={a.url} target="_blank" rel="noreferrer"><FileText/>{a.name||'Скачать файл'}</a>:<a href={a.url} key={a.id} target="_blank" rel="noreferrer"><img src={a.preview_url||a.url} alt="Фото в чате" loading="lazy"/></a>)}</div>
    {m.body&&<p>{m.body}</p>}
    {m.reference?.kind==='warehouse'?<button className="chat-reference chat-warehouse-reference" type="button" onClick={()=>onOpenReference?.(m.reference)}>
      <Package aria-hidden="true" size={20}/><span><small>Склад</small><b>{m.reference.title}</b><small>{m.reference.article} · {m.reference.available} шт. к выдаче на момент отправки</small><strong>Открыть на складе</strong></span><ChevronRight aria-hidden="true" size={17}/>
    </button>:m.reference&&<button className="chat-reference" type="button" onClick={()=>onOpenReference?.(m.reference)}>
      <ClipboardList aria-hidden="true" size={20}/><span><b>{m.reference.kind==='ticket'?'Заявка':'Запчасть'} №{m.reference.id}</b><small>{[m.reference.address,m.reference.elevator&&'лифт '+m.reference.elevator].filter(Boolean).join(' · ')}</small><small>{m.reference.title}</small></span><ChevronRight size={17}/>
    </button>}
    <footer><time title={new Date(m.created_at).toLocaleString('ru-RU',{timeZone:user.timezone})}>{new Date(m.created_at).toLocaleTimeString('ru-RU',{timeZone:user.timezone,hour:'2-digit',minute:'2-digit'})}</time>{m.pinned&&<Pin size={12}/>}
    {<button className="messenger-message-menu" type="button" aria-label="Действия с сообщением" aria-expanded={actionMessage===m.id} onClick={()=>setActionMessage(actionMessage===m.id?null:m.id)}><MoreVertical size={16}/></button>}</footer>
    <div className={'messenger-actions'+(actionMessage===m.id?' expanded':'')} onClick={()=>setActionMessage(null)}>{user.chat_design_api&&<button type="button" aria-label="Ответить" title="Ответить" onClick={()=>{operationId.current=null;setReply(m);textInput.current?.focus();}}><Reply size={16}/></button>}{m.body&&<button type="button" aria-label="Копировать сообщение" title="Копировать" onClick={()=>copy(m)}><Copy size={16}/></button>}{user.can_export_chat&&user.chat_design_api&&<button type="button" aria-label={m.pinned?'Открепить':'Закрепить'} title={m.pinned?'Открепить':'Закрепить'} onClick={()=>pin(m)}><Pin size={16}/></button>}</div>
   </article></MessageReceipt></div></React.Fragment>;})}
   {outbox?.entries.map(entry=><div key={entry.key} className="messenger-row own"><article className="messenger-bubble pending" role="status">
    <p>{entry.payload.body||(entry.payload.warehouse_item?'Позиция склада':'')}</p>{entry.files.map((file,i)=><small key={i}>{file.name} </small>)}
    <footer>{entry.status==='error'?entry.error:entry.status==='sending'?'Отправляется…':'Ожидает сети'}</footer>
    {entry.status==='error'&&<div><button type="button" onClick={()=>outbox.retry(entry.key)}>Повторить</button><button type="button" onClick={()=>outbox.remove(entry.key)}>Убрать</button></div>}
   </article></div>)}
   {!visible.length&&!outbox?.entries.length&&<p className="empty">{query?'Сообщения не найдены':'Начните рабочее обсуждение'}</p>}<div ref={end}/>
  </div></div>{below>0&&<button type="button" className="messenger-down" onClick={scrollBottom} aria-label={'Новых сообщений: '+below}><ArrowDown size={20}/><span>{below}</span></button>}</div>
  {error&&<p className="error" role="alert">{error}</p>}
  <form className="messenger-compose" onSubmit={send}>
   {!commissioning&&shared&&<div className="messenger-share-choice"><div><b>Текст из другого приложения</b><small>Добавить к текущему черновику в чате «{user.organization}»?</small></div><button type="button" onClick={()=>{if(insertText(shared))setShared(null);}}>Добавить</button><button type="button" aria-label="Не добавлять текст" onClick={()=>setShared(null)}><X size={16}/></button></div>}
   {pasteMessage&&<p className="messenger-paste-status" role="status">{pasteMessage}</p>}
   {reply&&<div className="messenger-compose-context"><Reply size={18}/><span><b>{reply.author_name}</b><small>{reply.body||'Вложение'}</small></span><button type="button" aria-label="Отменить ответ" onClick={()=>{operationId.current=null;setReply(null);}}><X size={17}/></button></div>}
   {reference&&<div className="messenger-compose-context"><FileText size={18}/><span>{reference.title}</span><button type="button" aria-label="Убрать карточку" onClick={()=>changeReference(null)}><X size={17}/></button></div>}
   {files.length>0&&<div className="pending-attachments">{files.map((f,i)=><span key={i}>{f.name}<button type="button" aria-label={'Убрать '+f.name} disabled={busy} onClick={()=>{operationId.current=null;setFiles(prev=>prev.filter((_,index)=>index!==i));}}><X size={14}/></button></span>)}</div>}
   {linkPicker&&!commissioning&&<label className="messenger-link-picker">Прикрепить карточку<select aria-label="Прикрепить заявку или запчасть" value="" disabled={busy} onChange={e=>{const [kind,id]=e.target.value.split(':');const selected=(kind==='ticket'?linkTickets:data?.parts)?.find(x=>x.id===Number(id));changeReference(selected?{kind,id:selected.id,title:kind==='ticket'?selected.title:selected.part}:null);setLinkPicker(false);}}><option value="">Выберите…</option><optgroup label="Заявки">{!linkTickets&&<option disabled>{linkTicketsError?'Заявки не загружены. Откройте список снова.':'Загрузка заявок…'}</option>}{(linkTickets||[]).map(t=><option key={t.id} value={'ticket:'+t.id}>#{t.id} · {t.title}</option>)}</optgroup><optgroup label="Запчасти">{(data?.parts||[]).map(p=><option key={p.id} value={'part:'+p.id}>#{p.id} · {p.part}</option>)}</optgroup></select></label>}
   <div className="messenger-input-row"><label className={'icon-button messenger-attach '+(busy?'disabled':'')} title="Прикрепить файлы"><Paperclip size={22}/><input ref={input} type="file" multiple aria-label="Прикрепить файлы" onChange={choose} disabled={busy||PREVIEW}/></label>
   <textarea ref={textInput} rows={1} value={body} maxLength={CHAT_TEXT_MAX} onChange={e=>{applyBody(e.target.value);setPasteMessage('');}} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send(e);}}} placeholder="Сообщение…" aria-label="Сообщение" disabled={busy}/>{!PREVIEW&&<button type="button" className="icon-button messenger-clipboard" aria-label="Вставить текст" title="Вставить текст" disabled={busy} onClick={paste}><Clipboard size={19}/></button>}{!commissioning&&<button type="button" className="icon-button" aria-label="Прикрепить карточку" title="Прикрепить карточку" onClick={()=>{if(!linkPicker){setLinkTickets(null);setLinkTicketsError(false);}setLinkPicker(!linkPicker);}}><FileText size={20}/></button>}{<label className="icon-button messenger-attach messenger-camera" title="Снять фото"><Camera size={22}/><input type="file" aria-label="Снять фото" accept="image/*" capture="environment" onChange={choose} disabled={busy||PREVIEW}/></label>}<button className="messenger-send" aria-label={busy?'Отправка…':'Отправить'} disabled={busy||!body.trim()&&!files.length&&!reference}><Send size={21}/></button></div>
  </form>
  {exporting&&<Dialog title="Выгрузить чат" onClose={()=>setExporting(false)}><form onSubmit={async e=>{e.preventDefault();const fields=new FormData(e.currentTarget);setBusy(true);try{download('chat.csv',await api(`chat/export/?from=${fields.get('from')}&to=${fields.get('to')}`,{blob:true}));setExporting(false);}catch(e){setError(e.message);}finally{setBusy(false);}}}><div className="form-grid"><Field label="С"><input type="date" name="from" required/></Field><Field label="По"><input type="date" name="to" required defaultValue={new Date().toLocaleDateString('en-CA',{timeZone:user.timezone})}/></Field></div><footer className="form-actions"><button type="button" onClick={()=>setExporting(false)}>Отмена</button><button className="primary" disabled={busy}>Скачать CSV</button></footer></form></Dialog>}
 </section>;
}
