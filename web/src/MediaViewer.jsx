import {lockBodyScroll} from './scrollLock';
import React,{useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {ArrowLeft,ChevronLeft,ChevronRight,Download,ExternalLink,ImageOff} from 'lucide-react';
import {record} from './api';
import useBackLayer from './useBackLayer';
import './media-viewer.css';
function safeFileUrl(value){try{const url=new URL(value,location.href);return url.origin===location.origin&&url.pathname.startsWith('/api/')?url.href:null;}catch{return null;}}
export function documentDownloadUrl(url){
 const safe=safeFileUrl(url);if(!safe)return undefined;
 const target=new URL(safe);
 target.searchParams.delete('preview');
 target.searchParams.set('download','1');
 return target.href;
}
export function openDocument(url,name='Документ PDF',isPdf=true){
 const safe=safeFileUrl(url);if(!safe)return false;
 if(!isPdf){
  const link=document.createElement('a');
  link.href=documentDownloadUrl(safe);
  link.download='';
  link.click();
  return true;
 }
 const target=new URL(safe);
 target.searchParams.set('preview','1');
 window.dispatchEvent(new CustomEvent('liftcontrol-open-file',{detail:{url:target.href,name,kind:'pdf',focus:document.activeElement}}));return true;
}
function Stage({asset}){
 const [state,setState]=useState('loading'),[attempt,setAttempt]=useState(0);
 return <div className="photo-stage">{state==='loading'&&<p role="status">Загрузка фото…</p>}{state==='error'?<div className="photo-error" role="alert"><ImageOff size={32}/><p>Не удалось открыть фото</p><small>Проверьте подключение и доступ к файлу.</small><button type="button" onClick={()=>{setAttempt(value=>value+1);setState('loading');}}>Повторить</button></div>:<img key={attempt} src={asset.url} alt={asset.name} onLoad={()=>setState('ready')} onError={()=>{setState('error');record('media','viewer','load-error');}}/>}</div>;
}
function VideoStage({asset}){
 const [state,setState]=useState('loading'),[attempt,setAttempt]=useState(0);
 const video=useRef(null),retryButton=useRef(null),nextFocus=useRef(null);
 const attachVideo=useCallback(node=>{
  const previous=video.current;
  video.current=node;
  if(previous&&previous!==node)queueMicrotask(()=>{
   // React StrictMode can detach and reattach this same DOM node synchronously.
   if(video.current!==previous){previous.pause();previous.removeAttribute('src');previous.load();}
  });
 },[]);
 useEffect(()=>{
  if(state!=='loading')return;
  const timer=setTimeout(()=>setState(value=>value==='loading'?'delayed':value),12000);
  return()=>clearTimeout(timer);
 },[state,attempt]);
 useLayoutEffect(()=>{
  if(nextFocus.current==='retry'&&retryButton.current){nextFocus.current=null;retryButton.current.focus({preventScroll:true});}
  else if(nextFocus.current==='video'&&video.current){nextFocus.current=null;video.current.focus({preventScroll:true});}
 },[state,attempt]);
 const retry=()=>{
  nextFocus.current='video';setState('loading');setAttempt(value=>value+1);
 };
 const ready=event=>{
  if(video.current!==event.currentTarget)return;
  if(retryButton.current===document.activeElement)nextFocus.current='video';
  setState('ready');
 };
 const slow=event=>{if(video.current===event.currentTarget&&event.currentTarget.readyState<3)setState('delayed');};
 const failed=event=>{
  const node=event.currentTarget;
  if(video.current!==node)return;
  if(node===document.activeElement||node.contains(document.activeElement)||retryButton.current===document.activeElement)nextFocus.current='retry';
  setState('error');record('media','video-viewer','load-error');
 };
 return <div className="photo-stage video-stage">
  {state==='loading'&&<p className="video-stage-notice" role="status">Загрузка видео…</p>}
  {state==='delayed'&&<div className="video-stage-notice"><p role="status">Загрузка задерживается. Повторить или скачать.</p><button ref={retryButton} type="button" onClick={retry}>Повторить</button></div>}
  {state==='error'?<div className="photo-error" role="alert"><ImageOff size={32}/><p>Не удалось открыть видео</p><small>Проверьте подключение, доступ к файлу или скачайте оригинал для просмотра в другом плеере.</small><button ref={retryButton} type="button" onClick={retry}>Повторить</button></div>:<video ref={attachVideo} key={attempt} className="file-viewer-video" tabIndex={0} aria-label={asset.name||'Видео'} src={asset.url} controls playsInline preload="metadata" onLoadedData={ready} onCanPlay={ready} onPlaying={ready} onStalled={slow} onWaiting={slow} onError={failed}/>}
 </div>;
}
function findTicketVideoAnchor(view){
 return view.ticketRoot?.isConnected?[...view.ticketRoot.querySelectorAll('.ticket-gallery a[data-file-kind="video"]')].find(anchor=>safeFileUrl(anchor.href)===view.items[0].url):undefined;
}
function Viewer({view,onClose}){
 const [index,setIndex]=useState(view.index||0),dialog=useRef();
 const navigation=useBackLayer(onClose);
 useEffect(()=>{
  const root=document.getElementById('root'),wasInert=root?.inert,unlock=lockBodyScroll();
  if(root)root.inert=true;dialog.current?.querySelector('button')?.focus({preventScroll:true});
  return()=>{unlock();if(root)root.inert=wasInert;const focus=view.focus?.isConnected?view.focus:findTicketVideoAnchor(view);focus?.focus({preventScroll:true});};
 },[]);
 useEffect(()=>{
  // Only a ticket-backed video is tied to the source ticket's lifetime.
  // Refreshes can replace individual attachment nodes; do not close for that.
  if(!view.ticketRoot)return;
  const verify=()=>{if(!findTicketVideoAnchor(view))onClose();};
  const observer=new MutationObserver(verify);
  observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['href','data-file-kind']});
  verify();
  return()=>observer.disconnect();
 },[view.ticketRoot]);
 const asset=view.items[index],move=delta=>setIndex(old=>(old+delta+view.items.length)%view.items.length);
 const keydown=event=>{
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();navigation.back();}
  if(view.kind==='image'&&(event.key==='ArrowLeft'||event.key==='ArrowRight')){event.preventDefault();move(event.key==='ArrowLeft'?-1:1);}
  if(event.key==='Tab'){
   const controls=[...dialog.current.querySelectorAll('button,a,iframe,video')].filter(element=>!element.disabled&&element.getClientRects().length),first=controls[0],last=controls.at(-1);
   if(view.kind==='video'&&!dialog.current.contains(document.activeElement)){event.preventDefault();(event.shiftKey?last:first)?.focus();}else if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
   event.stopPropagation();
  }
 };
 return createPortal(<section className="photo-viewer" ref={dialog} role="dialog" aria-modal="true" aria-label={view.kind==='pdf'?'Просмотр PDF':view.kind==='video'?'Просмотр видео':'Просмотр фото'} onKeyDown={keydown}>
  <header><button type="button" className="photo-back" onClick={navigation.back}><ArrowLeft size={23}/>Назад</button><div><b>{view.kind==='pdf'?'Документ PDF':view.kind==='video'?'Видео':'Фото и видео'}</b><small>{index+1} из {view.items.length}</small></div><a href={view.kind==='pdf'||view.kind==='video'?documentDownloadUrl(asset.url):asset.url} download aria-label="Скачать файл"><Download size={22}/></a></header>
  {view.kind==='pdf'&&<p className="file-viewer-fallback">Если PDF не отображается, <a href={asset.url} target="_blank" rel="noopener noreferrer">открыть отдельно <ExternalLink size={14}/></a></p>}
  <div className="photo-content">{view.kind==='pdf'?<iframe className="file-viewer-frame" src={asset.url} title={asset.name}/>:view.kind==='video'?<VideoStage key={asset.url} asset={asset}/>:<Stage key={asset.url} asset={asset}/>}{view.items.length>1&&<><button type="button" className="photo-prev" aria-label="Предыдущее фото" onClick={()=>move(-1)}><ChevronLeft size={28}/></button><button type="button" className="photo-next" aria-label="Следующее фото" onClick={()=>move(1)}><ChevronRight size={28}/></button></>}</div>
  <footer><p>{asset.name}</p>{view.items.length>1&&<div className="photo-thumbnails">{view.items.map((item,i)=><button type="button" key={item.url+':'+i} aria-label={'Фото '+(i+1)} aria-pressed={i===index} onClick={()=>setIndex(i)}><img src={item.preview} alt=""/></button>)}</div>}</footer>
 </section>,document.body);
}
export default function MediaViewer(){
 const [view,setView]=useState(null),current=useRef(null);
 current.current=view;
 useEffect(()=>{
  const open=value=>{if(!current.current)setView({...value,token:crypto.randomUUID()});};
  const file=event=>{const detail=event.detail;if(safeFileUrl(detail?.url))open({kind:detail.kind==='video'?'video':'pdf',items:[detail],focus:detail.focus});};
  const click=event=>{
   if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||current.current)return;
   const anchor=event.target.closest?.('a');if(!anchor||anchor.hasAttribute('download')||anchor.closest('.photo-viewer'))return;
   const url=safeFileUrl(anchor.href);if(!url)return;
   if(anchor.dataset.fileKind==='pdf'){
    event.preventDefault();event.stopPropagation();open({kind:'pdf',items:[{url,name:anchor.textContent.trim()||'Документ PDF'}],focus:anchor});return;
   }
   if(anchor.dataset.fileKind==='video'){
    event.preventDefault();event.stopPropagation();open({kind:'video',items:[{url,name:anchor.title||anchor.textContent.trim()||'Видео'}],focus:anchor,ticketRoot:anchor.closest('.ticket-detail-page')});return;
   }
   if(!anchor.querySelector('img')||anchor.querySelector('.ticket-play'))return;
   const gallery=anchor.closest('.ticket-gallery,.chat-attachments,.comm-photos,.media-grid,.nameplate-grid,.messenger-photo-library,.nameplate-photos')||anchor.parentElement;
   const anchors=[...gallery.querySelectorAll('a')].filter(a=>a.querySelector('img')&&!a.querySelector('.ticket-play')&&safeFileUrl(a.href));
   const items=anchors.map(a=>({url:a.href,preview:a.querySelector('img').src,name:a.querySelector('img').alt||a.title||'Фото'}));
   if(!items.length)return;
   event.preventDefault();event.stopPropagation();open({kind:'image',items,index:Math.max(0,anchors.indexOf(anchor)),focus:anchor});
  };
  document.addEventListener('click',click,true);window.addEventListener('liftcontrol-open-file',file);
  return()=>{document.removeEventListener('click',click,true);window.removeEventListener('liftcontrol-open-file',file);};
 },[]);
 return view?<Viewer key={view.token} view={view} onClose={()=>setView(old=>old?.token===view.token?null:old)}/>:null;
}
