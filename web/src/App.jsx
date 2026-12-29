import {ticketInOrganization,ticketLiftIds} from './ticketLifts';
import {lockBodyScroll} from './scrollLock';
import webPackage from '../package.json';
import LiftCard from './LiftCard';
import useBackLayer,{backNavigation} from './useBackLayer';
import MediaViewer from './MediaViewer';
import TicketsList from './TicketsList';
import Objects from './Objects';
import {useNotificationSignal} from './notificationSignal';
import {usePushSubscription} from './pushSubscription';
import {reconcileTraySession} from './pwa';
import Mechanics from './Mechanics';
import Vacations from './Vacations';
import Warehouse from './Warehouse';
import PartsList from './PartsList';
import HomeTickets from './HomeTickets';
import NewTicketNotice,{NEW_TICKET_NOTICE_LIFETIME} from './NewTicketNotice';
import TopbarDuty from './TopbarDuty';
import HomeSeasonalDecoration from './HomeSeasonalDecoration';
import HolidayDecoration,{useHolidayActive} from './HolidayDecoration';
import PwaSwipeHint,{usePwaSwipeMenu} from './PwaSwipeHint';
import StaffDirectory from './StaffDirectory';
import {useNotificationSounds} from './notificationSounds';
import SettingsPage from './SettingsPage';
import Sidebar from './Sidebar';
import useAppearance from './useAppearance';
import {WallpaperBackdrop} from './Wallpaper';
import Documentation from './Documentation';
import {useLiveRefresh} from './liveRefresh';
import {createDirectoryRouteRefresh,createRefreshBarrier,refreshSections,shareSnapshot} from './refreshSnapshots.mjs';
import MediaLibrary from './MediaLibrary';
import Commissioning from './Commissioning';
import Notifications from './Notifications';
import LiftDocuments from './LiftDocuments';
import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeft,ArrowUp,LayoutDashboard,CalendarDays,Building2,Users,ClipboardList,Wrench,BookOpen,Package,MessageSquare,BarChart3,Bell,Settings,Menu,Search,Plus,RefreshCw,Download,Send,LogOut,ShieldCheck,Copy} from 'lucide-react';
import {api,PREVIEW,diagnosticEvents,record,download,csv} from './api';
import {previewRole} from './demo';
import {Badge,Dialog,Editor,Field} from './components';
import Duty from './Duty';
import TicketWorkflow from './TicketWorkflow';
import DutyStatus from './DutyStatus';
import ArchiveDialog from './ArchiveDialog';
import Tasks from './Tasks';
import HomeNavigationButton from './HomeNavigationButton';
import ChatWorkspace from './PrivateChat';
import useChatOutbox from './useChatOutbox';
import WhatsNew from './WhatsNew';
import {PresenceProvider} from './Presence';
import {canAccessDocumentation,canAccessWarehouse,canOpenWorkspace} from './workspaceAccess.mjs';
import {shouldRetryTicketOpen} from './liveRecovery.mjs';
const navGroups=[
 [
  ['home','Главная',LayoutDashboard],
  ['tickets','Заявки',ClipboardList],
  ['chat','Чат',MessageSquare],
  ['duty','Графики дежурств',CalendarDays],
  ['tasks','Личные задания',ClipboardList]
 ],
 [
  ['objects','Объекты',Building2],
  ['technicians','Сотрудники',Users],
  ['vacations','Отпуска',CalendarDays],
  ['commissioning','Пусконаладка',Wrench],
  ['documents','Документация',BookOpen],
  ['lift-documents','Документы',BookOpen],
  ['parts','Запчасти',Package],
  ['media','Медиаматериалы',BookOpen],
  ['reports','Отчёты и аналитика',BarChart3]
 ]
];
const nav=[...navGroups.flat(),['notifications','Уведомления',Bell],['commissioning-chat','Чат наладчиков',MessageSquare],['settings','Настройки',Settings]];
const commissioningPages=['commissioning','commissioning-chat'];
function UnreadBadge({count}){
 return count>0?<span className="unread-count" aria-label={count+' непрочитанных'}>{count>99?'99+':count}</span>:null;
}
const mineReminderRoute=()=>location.hash==='#tickets/open-mine';
const pageFromHash=()=>mineReminderRoute()?'tickets':location.hash.startsWith('#chat/private')?'chat':location.hash.startsWith('#commissioning-chat/private')?'commissioning-chat':location.hash.startsWith('#technicians/')?'technicians':location.hash.startsWith('#vacations/')?'vacations':location.hash.startsWith('#duty/')?'duty':location.hash.startsWith('#commissioning/')?'commissioning':location.hash.startsWith('#settings/')?'settings':location.hash==='#maintenance'?'objects':location.hash.slice(1);
const initialData={buildings:[],elevators:[],technicians:[],tickets:[],maintenance:[],documents:[],parts:[],tasks:[]};
const inventoryLabel=lift=>lift.inventory_number_missing?'Нет':lift.inventory_number;
function permittedModals(rows,denied){
 return rows.filter(({type})=>!denied.includes(
   ({lift:'elevators','object-tickets':'tickets','delete-building':'buildings','delete-elevator':'elevators'})[type]
   ||type.replace(/^archive-/,'')
 ));
}
const profileScope=profile=>profile?[profile.id,profile.organization_id,profile.role,!!profile.commissioning_only,!!profile.can_commissioning,!!profile.can_manage_lift_documents,profile.can_access_warehouse,profile.can_access_documentation].join(':'):null;
async function loadSections(names,signal){
 const results=await Promise.allSettled(names.map(async name=>[name,await api(name+'/',{signal})]));
 return {values:Object.fromEntries(results.filter(r=>r.status==='fulfilled').map(r=>r.value)),
  denied:names.filter((name,i)=>results[i].status==='rejected'&&[401,403].includes(results[i].reason?.status)),
  failed:names.filter((name,i)=>results[i].status==='rejected')};
}
const sectionTitles={buildings:'Объекты',elevators:'Лифты',technicians:'Сотрудники',tickets:'Заявки',maintenance:'ТО',documents:'Документация',parts:'Запчасти',tasks:'Задания'};
const fmt=d=>d?new Date(d.length===10?d+'T12:00:00Z':d).toLocaleDateString('ru-RU'):'—';
function Heading({kicker,title,description,children}){return <div className="page-heading"><div><span className="eyebrow">{kicker}</span><h1>{title}</h1><p>{description}</p></div><div className="actions">{children}</div></div>;}
function MenuBackLayer({onClose}){useBackLayer(onClose);return null;}
export default function App(){
 const [reminderView,setReminderView]=useState(mineReminderRoute);
 const [user,setUser]=useState(null),[data,setData]=useState(initialData),[page,setPage]=useState(nav.some(n=>n[0]===pageFromHash())?pageFromHash():'home'),[menu,setMenu]=useState(false),[search,setSearch]=useState(''),[error,setError]=useState(''),[loading,setLoading]=useState(true),[modals,setModals]=useState([]),[notice,setNotice]=useState('');
 const [appearance,saveAppearance]=useAppearance(user);
 const holidayActive=useHolidayActive(Boolean(user)&&appearance.holiday!==false,user?.timezone);
 const swipeMenu=usePwaSwipeMenu();
 const modal=modals.at(-1);
 const setModal=useCallback(value=>setModals(old=>{const next=typeof value==='function'?value(old.at(-1)):value;return next?[{...next,viewKey:crypto.randomUUID()}]:[];}),[]);
 const closeModal=key=>{
  setModals(old=>{const index=old.findIndex(row=>row.viewKey===key);return index<0?old:old.slice(0,index);});
 };
 usePushSubscription(user);
 useNotificationSignal(user);
 const [taskCreateRequested,setTaskCreateRequested]=useState(false);
 const outbox=useChatOutbox(user);
 const commissioningOutbox=useChatOutbox(user,true);
 const chatDrafts=useRef(new Map());
 const [chatQuote,setChatQuote]=useState(null);
 const [warehouseTarget,setWarehouseTarget]=useState(null);
 const clearWarehouseTarget=useCallback(()=>setWarehouseTarget(null),[]);
 const [notificationTarget,setNotificationTarget]=useState(null);
 const [releaseHistoryOpen,setReleaseHistoryOpen]=useState(false);
 const [countState,setCountState]=useState(null),[countRevision,setCountRevision]=useState(0);
 const countsChanged=useCallback(()=>setCountRevision(n=>n+1),[]);
 useNotificationSounds(user);
 const countScope=profileScope(user);
 const counts=countState?.scope===countScope?countState.value:{};
 const sectionCount=id=>counts.sections?.[id==='objects'?'elevators':id];
 const inCommissioning=user?.commissioning_only||commissioningPages.includes(page);
 const fullPageChat=page==='chat'&&!user?.commissioning_only||page==='commissioning-chat'&&user?.can_commissioning;
 useEffect(()=>{
   if(PREVIEW||!user?.notification_counts_api)return;
   const abort=new AbortController();
   let request=0;
   const loadCounts=async()=>{
     if(document.hidden)return;
     const serial=++request;
     try{
       const value=await api('notifications/counts/',{signal:abort.signal});
       if(!abort.signal.aborted&&serial===request)setCountState(old=>shareSnapshot(old,{scope:countScope,value}));
     }catch(error){if(!abort.signal.aborted)record('error','notifications/counts',error.status||'network');}
   };
   loadCounts();
   const timer=setInterval(loadCounts,15000);
   document.addEventListener('visibilitychange',loadCounts);
   window.addEventListener('liftcontrol-notifications-changed',loadCounts);
   return()=>{abort.abort();clearInterval(timer);document.removeEventListener('visibilitychange',loadCounts);window.removeEventListener('liftcontrol-notifications-changed',loadCounts);};
 },[countScope,countRevision,user?.notification_counts_api]);
 const [staleSections,setStaleSections]=useState([]);const staleNotice=()=>staleSections.some(key=>pollNames.includes(key))&&<p className="notice" role="status">Не удалось обновить: {staleSections.filter(key=>pollNames.includes(key)).map(key=>sectionTitles[key]).join(', ')}.</p>;const [showArchived,setShowArchived]=useState(false);const menuButton=useRef(),sidebar=useRef(),ticketIds=useRef(null),loadedScope=useRef(null),loadSerial=useRef(0),barrier=useMemo(createRefreshBarrier,[]),directoryRefresh=useMemo(createDirectoryRouteRefresh,[]);
 const applyProfile=useCallback(profile=>{
  // Only an authenticated profile response or an explicit 401/403 reaches here.
  void reconcileTraySession(profile);
  const scope=profileScope(profile),same=scope===loadedScope.current;
  loadedScope.current=scope;
  if(!same||!profile){
   ticketIds.current=null;directoryRefresh.clear();
   setData(initialData);setModals([]);setNotice('');setStaleSections([]);setMenu(false);
  }
  setUser(current=>same?shareSnapshot(current,profile):profile);
  if(profile&&!canOpenWorkspace(profile,pageFromHash())){
   history.replaceState(null,'','#home');setReminderView(false);setPage('home');setModal(null);
  }
  if(profile?.commissioning_only)setPage(current=>profile.can_commissioning?(['commissioning-chat','vacations','settings'].includes(current)?current:'commissioning'):'settings');
  return same;
 },[directoryRefresh]);
 const load=useCallback(async(background=false,knownProfile=null)=>{
  const serial=++loadSerial.current,write=barrier.beginWrite();
  const current=()=>serial===loadSerial.current&&barrier.canWrite(write);
  const abort=new AbortController();
  // Don't leave the profile watchdog blocked by a stuck section request.
  const deadline=setTimeout(()=>abort.abort(),12000);
  if(!background)setLoading(true);
  try{
   const profile=knownProfile||await api('me/',{signal:abort.signal});
   if(!current())return;
   const same=applyProfile(profile);
   const names=profile.commissioning_only?[]:Object.keys(initialData).filter(name=>canOpenWorkspace(profile,name)&&(name!=='tickets'||pageFromHash()!=='chat'));
   const result=await loadSections(names,abort.signal);
   if(!current())return;
   if(result.values.tickets&&(!same||!ticketIds.current))ticketIds.current=new Set(result.values.tickets.map(t=>t.id));
   if(result.denied.length){setModals(old=>permittedModals(old,result.denied));if(result.denied.includes('tickets'))setNotice('');}
   const denied=Object.fromEntries(result.denied.map(name=>[name,[]]));
   if(result.denied.includes('tickets'))ticketIds.current=null;
   setData(old=>shareSnapshot(old,{...old,...result.values,...denied}));
   setStaleSections(old=>shareSnapshot(old,result.failed));
   if(!background)window.dispatchEvent(new Event('liftcontrol-data-refreshed'));
   setError('');
  }catch(e){if(current()){
   if([401,403].includes(e.status))applyProfile(null);
   setError(e.message);
  }}
  finally{clearTimeout(deadline);barrier.endWrite(write);if(serial===loadSerial.current)setLoading(false);}
 },[applyProfile,barrier]);
 useEffect(()=>{load();const onError=()=>record('error','browser','runtime');const onReject=()=>record('error','browser','promise');window.addEventListener('error',onError);window.addEventListener('unhandledrejection',onReject);return()=>{window.removeEventListener('error',onError);window.removeEventListener('unhandledrejection',onReject);};},[load]);
 useEffect(()=>{
  document.title=user?.organization||'Рабочая панель';
  const manifest=document.querySelector('link[rel="manifest"]');if(manifest){manifest.crossOrigin='use-credentials';manifest.href='/manifest.webmanifest'+(user?.organization_id?'?organization='+user.organization_id:'');}
  const touchIcon=document.querySelector('link[rel="apple-touch-icon"]');
  if(touchIcon)touchIcon.href=user?.pwa_icon_url||'/pwa-icon-192.png';
  let apple=document.querySelector('meta[name="apple-mobile-web-app-title"]');if(!apple){apple=document.createElement('meta');apple.name='apple-mobile-web-app-title';document.head.append(apple);}apple.content=user?.organization||'Рабочая панель';
 },[user?.organization,user?.organization_id,user?.pwa_icon_url]);
 useEffect(()=>{const handler=()=>{if(backNavigation.hasLayers()){if(backNavigation.isRestoring()||backNavigation.currentUrl()===location.href)return;backNavigation.clear();}const next=pageFromHash();if(user&&!canOpenWorkspace(user,next)){history.replaceState(null,'','#home');setReminderView(false);setPage('home');setSearch('');setMenu(false);setModal(null);return;}if(nav.some(n=>n[0]===next)&&(!commissioningPages.includes(next)||user?.can_commissioning)&&(next!=='lift-documents'||user?.can_manage_lift_documents)&&(!user?.commissioning_only||[...commissioningPages,'notifications','settings','vacations'].includes(next))){setReminderView(mineReminderRoute());setPage(next);setSearch('');setMenu(false);setModal(null);}};window.addEventListener('hashchange',handler);return()=>window.removeEventListener('hashchange',handler);},[user?.id,user?.role,user?.commissioning_only,user?.can_commissioning,user?.can_manage_lift_documents,user?.can_access_warehouse,user?.can_access_documentation]);
 useEffect(()=>{if(!menu)return;record('navigation','sidebar','opened');const prev=document.activeElement;sidebar.current?.querySelector('.active')?.focus();const unlock=lockBodyScroll();return()=>{unlock();prev?.focus();};},[menu]);
 useEffect(()=>{
  if(!user?.id||modal)return;
  let start=null;
  const end=()=>{start=null;};
  const begin=e=>{
   end();
   if(innerWidth>860||e.touches.length!==1||e.target.closest('[aria-modal=true]'))return;
   const {clientX:x,clientY:y}=e.touches[0];
   if(menu?e.target.closest('.sidebar'):x<=28)start={x,y};
  };
  const move=e=>{
   if(!start||e.touches.length!==1)return;
   const {clientX,clientY}=e.touches[0];
   const horizontal=(clientX-start.x)*(menu?-1:1);
   const vertical=Math.abs(clientY-start.y);
   if(vertical>20&&vertical>horizontal||horizontal< -20){end();return;}
   if(horizontal>20&&horizontal>vertical*1.6){
    if(e.cancelable)e.preventDefault();
    if(horizontal>65){setMenu(!menu);end();}
   }
  };
  document.addEventListener('touchstart',begin,{passive:true});
  document.addEventListener('touchmove',move,{passive:false});
  document.addEventListener('touchend',end);
  document.addEventListener('touchcancel',end);
  return()=>{
   document.removeEventListener('touchstart',begin);
   document.removeEventListener('touchmove',move);
   document.removeEventListener('touchend',end);
   document.removeEventListener('touchcancel',end);
  };
 },[menu,modal,user?.id]);
 const pollNames=refreshSections(page,modals,user?.commissioning_only).filter(name=>canOpenWorkspace(user,name));
 const pollScope=countScope+':'+pollNames.join(',');
 useLiveRefresh(async (signal,cause)=>{
   const read=barrier.beginRead(),scope=loadedScope.current;
   if(read===null||!scope)return;
   const names=directoryRefresh.select(pollNames,scope,read,cause==='scope-entry');
   if(!names.length)return;
   const result=await loadSections(names,signal);
   if(signal.aborted||!barrier.canRead(read)||scope!==loadedScope.current)return;
   setStaleSections(old=>shareSnapshot(old,result.failed));
   if(result.denied.length){setModals(old=>permittedModals(old,result.denied));if(result.denied.includes('tickets'))setNotice('');}
   if(result.denied.includes('tickets'))ticketIds.current=null;
   const next={...result.values,...Object.fromEntries(result.denied.map(name=>[name,[]]))};
   const before=ticketIds.current;
   if(result.values.tickets){
     const newest=next.tickets.find(t=>t.status==='NEW'&&t.created_by!==user.id&&before&&!before.has(t.id));
     if(newest)setNotice(['NORMAL','LOW'].includes(newest.priority)
       ?{kind:'new-ticket',id:newest.id,address:newest.address}
       :'Новая заявка #'+newest.id+' · '+newest.address);
     ticketIds.current=new Set(next.tickets.map(t=>t.id));
   }
   setData(current=>shareSnapshot(current,{...current,...next}));
   directoryRefresh.complete(result,scope,read);
 },pollScope,!!user&&!loading&&!PREVIEW&&pollNames.length>0,undefined,true);
 useEffect(()=>{
   if(!user||PREVIEW)return;
   const abort=new AbortController();
   let pending=false;
   const updateDuty=async()=>{
     if(pending||document.hidden)return;
     const read=barrier.beginRead();
     if(read===null)return;
     pending=true;
     const current=()=>!abort.signal.aborted&&barrier.canRead(read);
     try{
       const profile=await api('me/',{signal:abort.signal});
       if(!current())return;
       if(profileScope(profile)!==loadedScope.current)await load(true,profile);
       else applyProfile(profile);
     }catch(error){
       if(current()&&[401,403].includes(error.status)){
         barrier.invalidate();applyProfile(null);setError(error.message);
       }
     }
     finally{pending=false;}
   };
   const period=setInterval(updateDuty,15000);
   const boundaries=[user.duty_shift?.end,user.next_duty_shift?.start].filter(Boolean).map(x=>+new Date(x)).filter(x=>x>Date.now());
   const delay=boundaries.length?Math.min(...boundaries)-Date.now()+100:Infinity;
   const boundary=delay<=2147483647?setTimeout(updateDuty,delay):null;
   window.addEventListener('focus',updateDuty);
   document.addEventListener('visibilitychange',updateDuty);
   return()=>{
     abort.abort();
     clearInterval(period);
     clearTimeout(boundary);
     window.removeEventListener('focus',updateDuty);
     document.removeEventListener('visibilitychange',updateDuty);
   };
 },[countScope,applyProfile,barrier,load,user?.duty_shift?.end,user?.next_duty_shift?.start]);
 const openedTicket=useRef(null),initialPushPage=useRef(page),latestTickets=useRef(data.tickets);
 latestTickets.current=data.tickets;
 useEffect(()=>{
   const query=new URLSearchParams(location.search),id=query.get('ticket'),callIntent=query.get('pushCall')==='1';
   if(!/^[1-9][0-9]*$/.test(id||'')||loading||!user||String(user.organization_id)!==query.get('organization')||page!==initialPushPage.current||modal||menu)return;
   const key=countScope+':'+id;
   if(openedTicket.current===key)return;
   const hash=location.hash;
   const abort=new AbortController();
   const stillHere=()=>!abort.signal.aborted&&loadedScope.current===countScope&&location.hash===hash&&new URLSearchParams(location.search).get('ticket')===id;
   const consume=()=>{
    const url=new URL(location.href);
    url.searchParams.delete('ticket');url.searchParams.delete('pushCall');
    history.replaceState(history.state,'',url);
    openedTicket.current=key;
   };
   const show=ticket=>{if(stillHere()){consume();setPage('tickets');setModal({type:'tickets',item:ticket,callIntent});}};
   const cached=latestTickets.current.find(t=>String(t.id)===id);
   if(cached&&!callIntent){show(cached);return;}
   let busy=false,attempts=0,timer;
   const tryOpen=async()=>{
    if(!stillHere()||busy||openedTicket.current===key)return;
    clearTimeout(timer);
    busy=true;
    try{show(await api('tickets/'+id+'/',{organization:user.organization_id,signal:abort.signal}));}
    catch(e){
     if(!stillHere())return;
     if(!shouldRetryTicketOpen(e)){consume();setNotice(e.message||'Заявка сейчас недоступна.');}
     else if(++attempts<4)timer=setTimeout(tryOpen,1000*2**(attempts-1));
     else setNotice('Не удалось открыть заявку из уведомления. Проверьте связь и обновите страницу.');
    }finally{busy=false;}
   };
   const online=()=>{attempts=0;tryOpen();};
   window.addEventListener('online',online);
   tryOpen();
   return()=>{abort.abort();clearTimeout(timer);window.removeEventListener('online',online);};
 },[loading,countScope,user?.organization_id,page,modal,menu]);
 useEffect(()=>{
   const url=new URL(location.href),result=url.searchParams.get('pushResult');
   if(!result)return;
   const labels={'duty-accepted':'Выход на связь подтверждён',accepted:url.searchParams.has('task')?'Задание принято':'Заявка принята',acknowledged:'Получение вызова подтверждено',review:'Не удалось подтвердить действие. Проверьте статус в карточке.'};
   if(Object.hasOwn(labels,result)){setNotice(labels[result]);record('push_action','notification',result);}
   url.searchParams.delete('pushResult');history.replaceState(history.state,'',url);
 },[]);
 useEffect(()=>{if(!notice)return;const timer=setTimeout(()=>setNotice(''),notice.kind==='new-ticket'?NEW_TICKET_NOTICE_LIFETIME:6500);return()=>clearTimeout(timer);},[notice]);
 const go=(p,target=p)=>{if(!canOpenWorkspace(user,p)){p='home';target='home';}backNavigation.clear();if(p==='home')window.dispatchEvent(new Event('liftcontrol-home-requested'));const leavingPrivate=/^#(?:chat|commissioning-chat)\/private(?:\/|$)/.test(location.hash);if(location.hash!=='#'+target&&(target!==p||pageFromHash()!==p||leavingPrivate)){
    history.pushState({lcPage:true},'','#'+target);
    if(target!==p||leavingPrivate)window.dispatchEvent(new HashChangeEvent('hashchange'));
  }
  setReminderView(target==='tickets/open-mine');setPage(p);setMenu(false);setSearch('');setModal(null);window.scrollTo({top:0});};
 const landing=user?.commissioning_only?'commissioning':'home';
 const goHome=()=>{
  if(backNavigation.hasLayers()){backNavigation.back();return;}
  const url=new URL(location.href);
  if(url.searchParams.has('ticket')){url.searchParams.delete('ticket');url.searchParams.delete('pushCall');history.replaceState(history.state,'',url);}
  go(landing);
 };
 const pageBack=()=>{
  if(backNavigation.back())return;
  if(history.state?.lcPage||history.state?.commissioning||history.state?.mechanicsAssign)history.back();
  else if(location.hash.includes('/')){history.replaceState(null,'','#'+page);window.dispatchEvent(new HashChangeEvent('hashchange'));}
  else {const fallback=user?.commissioning_only?'commissioning':'home';history.replaceState(null,'','#'+fallback);setPage(fallback);setSearch('');setMenu(false);}
 };
 const changeChatQuote=reference=>setChatQuote(reference?{scope:countScope,reference}:null);
 const discuss=(kind,row)=>{
  const reference=kind==='warehouse'
   ? {kind,code:row.code,title:row.name}
   : {kind,id:row.id,title:kind==='ticket'?row.title:row.part};
  changeChatQuote(reference);go('chat');
 };
 const referenceRequest=useRef(null);
 useEffect(()=>()=>{referenceRequest.current?.abort();},[countScope,page]);
 const openReference=async ref=>{
  if(['warehouse','part'].includes(ref?.kind)&&!canAccessWarehouse(user)){setNotice('Этот раздел недоступен.');return;}
  if(ref?.kind==='warehouse'&&user.warehouse_api){
   setWarehouseTarget({scope:countScope,code:ref.code});go('parts');return;
  }
  const kind=ref?.kind;
  if(kind==='ticket'){
   const id=Number(ref.id);
   if(!Number.isSafeInteger(id)||id<1)return;
   referenceRequest.current?.abort();
   const abort=new AbortController(), hash=location.hash, scope=loadedScope.current;
   referenceRequest.current=abort;
   const current=()=>!abort.signal.aborted&&location.hash===hash&&loadedScope.current===scope;
   try{
    const row=await api('tickets/'+id+'/',{organization:user.organization_id,signal:abort.signal});
    if(current()&&row?.id===id)open('tickets',row);
   }catch(e){if(current())setNotice('Карточка сейчас недоступна. Проверьте связь или доступ к заявке.');}
   finally{if(referenceRequest.current===abort)referenceRequest.current=null;}
   return;
  }
  const row=data.parts.find(v=>v.id===ref?.id);
  if(!row){setNotice('Карточка сейчас недоступна.');return;}
  open('parts',row);
 };
 const logoutNow=async()=>{try{
   let sub=null;
   try{
     if('serviceWorker' in navigator){
       const registration=await navigator.serviceWorker.getRegistration('/');
       sub=await registration?.pushManager.getSubscription();
     }
   }catch{}
   await api('logout/',{method:'POST',body:{push_endpoint:sub?.endpoint||''}});
   await reconcileTraySession(null);
   if(sub)await sub.unsubscribe().catch(()=>{});
   location.href='/login/';
 }catch(e){setError(e.message);}};
 const open=(type,item={})=>canOpenWorkspace(user,type)&&setModals(old=>[...old,{type,item,viewKey:crypto.randomUUID()}]);
 const refreshAssignments=async()=>{const write=barrier.beginWrite();const scope=loadedScope.current;try{const [technicians,elevators]=await Promise.all([api('technicians/'),api('elevators/')]);if(barrier.canWrite(write)&&loadedScope.current===scope)setData(current=>shareSnapshot(current,{...current,technicians,elevators}));}finally{barrier.endWrite(write);}};const q=search.toLocaleLowerCase('ru').trim();const matches=(...texts)=>!q||texts.some(t=>String(t||'').toLocaleLowerCase('ru').includes(q));

 const employee=id=>data.technicians.find(t=>t.id===Number(id))?.full_name||'Не назначен';const elevator=id=>data.elevators.find(e=>e.id===Number(id));
 const heading=page==='parts'&&user?.warehouse_api?'Склад':nav.find(n=>n[0]===page)?.[1]||'Главная';
 if(!user&&loading)return <div className="boot"><ArrowUp/><h1>Рабочая панель</h1><p>Загрузка рабочего пространства…</p></div>;
 if(!user)return <div className="boot"><h1>Вход в рабочую панель</h1><p className="error">{error||'Нет доступа к организации.'}</p><a className="button primary" href="/login/">Войти</a><button onClick={()=>load()}>Повторить</button></div>;
 const seasonalHome=!holidayActive&&page==='home'&&!user.commissioning_only&&Boolean(appearance.season)&&appearance.season!=='off';
 const holdSeasonal=menu||Boolean(modal)||releaseHistoryOpen||data.tickets.some(ticket=>
   (ticket.priority==='ENTRAPMENT'||ticket.priority==='EMERGENCY')&&ticket.status!=='DONE'&&ticket.status!=='CANCELED');
 return <><WallpaperBackdrop value={appearance} workspace/><PwaSwipeHint enabled={swipeMenu&&!menu&&!modal}/>{menu&&<MenuBackLayer onClose={()=>setMenu(false)}/>}<MediaViewer key={countScope}/><div className={'shade '+(menu?'open':'')} onClick={()=>setMenu(false)}/><Sidebar sidebarRef={sidebar} user={user} appearance={appearance} open={menu} settingsActive={page==='settings'}
  onClose={()=>setMenu(false)} onNavigate={go} onReleaseHistory={PREVIEW?null:()=>{setMenu(false);setReleaseHistoryOpen(true);}}>
  {navGroups.map(group=><div className="drawer-nav-group" key={group[0][0]}>
   {group.filter(([id])=>(
     canOpenWorkspace(user,id)&&
     (id!=='lift-documents'||user.can_manage_lift_documents)&&
     (id!=='vacations'||user.vacation_api)&&
     (id==='commissioning'?user.can_commissioning:(id==='vacations'||!user.commissioning_only))
   )).map(([id,label,Icon])=>{
    const active=page===id||(id==='commissioning'&&page==='commissioning-chat');
    return <button type="button" className={active?'active':''} aria-current={active?'page':undefined}
      key={id} onClick={()=>go(id)}><Icon size={19} aria-hidden="true"/><span>{id==='parts'&&user.warehouse_api?'Склад':label}</span><UnreadBadge count={sectionCount(id)}/></button>;
   })}
  </div>)}
 </Sidebar>
 <div className={fullPageChat?'shell chat-shell':page==='home'?'shell home-shell':'shell'} inert={menu&&innerWidth<=860?true:undefined}>
 {!fullPageChat&&<header className={'topbar'+(swipeMenu?' topbar-swipe':'')}>
  {page!==landing&&<HomeNavigationButton onHome={goHome}/>}
  {page!=='home'&&<button type="button" className="page-back-button" onClick={pageBack} aria-label="Назад к предыдущему разделу"><ArrowLeft size={21}/><span>Назад</span></button>}
  {(!swipeMenu||page==='home')&&<button ref={menuButton} className="icon-button hamburger" aria-label="Открыть боковое меню" aria-expanded={menu} onClick={()=>setMenu(true)}><Menu size={23}/></button>}
  <span className="topbar-organization" title={user.organization}>{user.organization}</span>
  {page==='home'&&!user.commissioning_only?<TopbarDuty user={user} onOpen={()=>go('duty')}/>:<span className="topbar-spacer"/>}
  {!PREVIEW&&<button className="icon-button quick-chat unread-shortcut" aria-label="Центр уведомлений" title="Центр уведомлений" onClick={()=>go('notifications')}><Bell size={23}/><UnreadBadge count={counts.unread}/></button>}
  {(!inCommissioning||user.can_commissioning&&user.notification_counts_api===1)&&<button className="icon-button quick-chat unread-shortcut" aria-label={inCommissioning?'Открыть чат наладчиков':'Открыть чат'} title={inCommissioning?'Чат наладчиков':'Чат'} onClick={()=>go(inCommissioning?'commissioning-chat':'chat')}><MessageSquare size={23}/><UnreadBadge count={inCommissioning?counts.commissioning_chat:sectionCount('chat')}/></button>}
 </header>}
 {seasonalHome&&<HomeSeasonalDecoration season={appearance.season} effects={appearance.seasonMotion!==false} suspended={holdSeasonal} scopeKey={countScope}/>}
 <PresenceProvider user={PREVIEW?null:user} page={page} account={countScope}><main key={countScope}>{page!=='home'&&!fullPageChat&&staleNotice()}
 {error&&<div className="error" role="alert">{error} <button onClick={load}>Повторить</button> <a href="/login/">Войти</a></div>}
 {!PREVIEW&&page==='home'&&<DutyStatus key={"duty-status:"+user.organization_id} user={user} data={data} onChanged={load} compact allowSwapRequest={false}/>}
 {page==='home'&&<HomeTickets key={countScope+':'+user.role} user={{...user,can_create_ticket:PREVIEW||user.can_create_ticket}} data={data} onOpen={t=>open('tickets',t)} onCreate={()=>open('tickets')} onRefresh={load} refreshing={loading} onAll={()=>go('tickets')} onLift={id=>{const lift=elevator(id);if(lift)open('lift',lift);}}/>}
 {/* The home feed and urgent cards must not move when an unrelated section retries. */}
 {page==='home'&&staleNotice()}
 {page==='objects'&&<Objects key={user.organization_id} {...{data,user,search,setSearch}} onEdit={open} onLift={lift=>open('lift',lift)} onTickets={scope=>open('object-tickets',scope)}/>}
 {page==='vacations'&&user.vacation_api&&<Vacations key={user.organization_id} user={user}/>}
 {page==='duty'&&<Duty key={user.organization_id} data={data} user={user} onChanged={load}/>}
 {page==='tickets'&&<TicketsList key={countScope+':'+user.role+':'+reminderView} initialOpenMine={reminderView&&user.role==='MECHANIC'} {...{data,user,search,setSearch}} canCreate={PREVIEW||user.can_create_ticket} onCreate={()=>open('tickets')} onOpen={item=>open('tickets',item)}/>}
 {page==='parts'&&canAccessWarehouse(user)&&(user.warehouse_api
   ? <Warehouse key={countScope} user={user} data={data} onRequestsChanged={load}
      initialCode={warehouseTarget?.scope===countScope?warehouseTarget.code:null} onInitialOpen={clearWarehouseTarget}
      onShareToChat={item=>discuss('warehouse',item)} requests={<PartsList user={user} data={data} embedded onCreate={()=>open('parts')} onOpen={part=>open('parts',part)} onRefresh={load} refreshing={loading}/>}/>
   : <PartsList key={countScope} user={user} data={data} onCreate={()=>open('parts')} onOpen={part=>open('parts',part)} onRefresh={load} refreshing={loading}/>)}
 {page==='chat'&&!user.commissioning_only&&<ChatWorkspace key={countScope} user={user} onBack={pageBack} openPrivate={id=>go('chat',id===false?'chat':'chat/private'+(id?'/'+id:''))} onHome={goHome} onOpenMenu={swipeMenu?undefined:()=>setMenu(true)} menuButton={menuButton} drafts={chatDrafts.current} outbox={outbox} onRead={countsChanged} data={data} initialMessage={notificationTarget?.type==='chat'?notificationTarget.id:null} onMessageOpened={()=>setNotificationTarget(null)} initialReference={chatQuote?.scope===countScope?chatQuote.reference:null} onReferenceChange={changeChatQuote} onOpenReference={openReference}/>}
 {page==='tasks'&&<Tasks data={data} user={user} initialTask={notificationTarget?.type==='task'?notificationTarget.id:null} onTaskOpened={()=>setNotificationTarget(null)} onChanged={load} createRequested={taskCreateRequested} onCreateHandled={()=>setTaskCreateRequested(false)}/>}
 {page==='technicians'&&user.mechanics_api===1&&<Mechanics key={user.organization_id} user={user} data={data} onAdd={()=>{go('settings');location.hash='settings/team/add';}} onEdit={t=>open('technicians',t)} onArchive={t=>open('archive-technicians',t)} onOpenLift={lift=>open('lift',lift)} onChanged={refreshAssignments}/>}
 {page==='technicians'&&user.mechanics_api!==1&&<><Heading kicker="КОМАНДА" title="Сотрудники" description="Команда организации и роли"><label><input type="checkbox" checked={showArchived} onChange={e=>setShowArchived(e.target.checked)}/>Показывать архив</label>{user.can_manage_access&&<button onClick={()=>{go('settings');location.hash='settings/team/add';}}><Plus size={17}/>Добавить сотрудника</button>}</Heading><StaffDirectory technicians={data.technicians.filter(t=>(showArchived||t.active)&&matches(t.full_name))} elevators={data.elevators} canManage={user.can_manage_access} onEdit={t=>open('technicians',t)} onArchive={t=>open('archive-technicians',t)}/></>}
 {page==='commissioning'&&user.can_commissioning&&<Commissioning key={user.organization_id} user={user} onOpenChat={user.notification_counts_api===1?()=>go('commissioning-chat'):null} chatCount={counts.commissioning_chat} initialProject={notificationTarget?.type==='commissioning'?notificationTarget.id:null} onProjectOpened={()=>setNotificationTarget(null)}/>}
 {page==='commissioning-chat'&&user.can_commissioning&&<ChatWorkspace key={'commissioning-'+countScope} user={user} commissioning openPrivate={id=>go('commissioning-chat',id===false?'commissioning-chat':'commissioning-chat/private'+(id?'/'+id:''))} onHome={goHome} onOpenMenu={swipeMenu?undefined:()=>setMenu(true)} menuButton={menuButton} drafts={chatDrafts.current} outbox={commissioningOutbox} onRead={countsChanged} onBack={pageBack} initialMessage={notificationTarget?.type==='commissioning_chat'?notificationTarget.id:null} onMessageOpened={()=>setNotificationTarget(null)}/>}
  {page==='notifications'&&<Notifications key={user.organization_id} user={user} onRead={countsChanged} onOpen={async(type,id)=>{
   if(type==='open_ticket_reminder'){
     go('tickets','tickets/open-mine');
   }else if(type==='ticket'||type==='ticket_delivery'){
     go('tickets');setModal({type:'tickets',item:data.tickets.find(t=>t.id===id)||{id}});
   }else if(type==='inspection'){
     try{const lift=elevator(id)||await api('elevators/'+id+'/');
       go('objects');setModal({type:'lift',item:lift,initialTab:'inspections'});}
     catch(error){setError(error.message);}
   }else if(type==='part'&&canAccessWarehouse(user)){
     try{const part=await api('parts/'+id+'/');go('parts');setModal({type:'parts',item:part});}
     catch(error){setError(error.message);}
   }else if(type==='vacation'){
     go('vacations');location.hash='vacations/request/'+id;
   }else if(type==='duty'||type==='duty_shift_reminder'){
     go('duty');
   }else if(type==='push_test'){
     go('notifications');
   }else if(type==='private_chat'||type==='commissioning_private_chat'){
     const chatPage=type==='private_chat'?'chat':'commissioning-chat';
     go(chatPage,chatPage+'/private/'+id);
   }else if(type==='commissioning_chat'){
     go('commissioning-chat');setNotificationTarget({type,id});
   }else if(['commissioning','chat','task'].includes(type)){
     go(type==='task'?'tasks':type);setNotificationTarget({type,id});
   }
 }}/>}
 {page==='lift-documents'&&canOpenWorkspace(user,'lift-documents')&&user.can_manage_lift_documents&&<LiftDocuments key={user.organization_id} user={user} lifts={data.elevators} data={data}/>}
 {page==='documents'&&canOpenWorkspace(user,'documents')&&<Documentation key={user.organization_id} user={user} data={data}/>}
 {page==='media'&&<MediaLibrary key={user.organization_id} user={user} onTicket={id=>open('tickets',data.tickets.find(t=>t.id===id)||{id})}/>}
 {page==='reports'&&<><Heading kicker="АНАЛИТИКА" title="Отчёты" description="Показатели по загруженным данным организации"><button onClick={()=>csv('requests.csv',[['Заявка','Адрес','Лифт','Статус','Выполненные работы'],...data.tickets.map(t=>[t.id,t.address,(t.elevator_label||t.elevator_factory_number||'Лифт не уточнён'),t.status,t.repair])])}><Download size={17}/>Выгрузить заявки</button></Heading><div className="metrics">{[['Лифтов на обслуживании',data.elevators.filter(e=>e.active).length],['Механиков',data.technicians.filter(t=>t.active).length],['Всего заявок',data.tickets.length],['Выполнено',data.tickets.filter(t=>t.status==='DONE').length],['Работ ТО выполнено',data.maintenance.filter(t=>t.completed_at).length],...(canAccessWarehouse(user)?[['Запчастей ожидается',data.parts.filter(t=>['NEW','APPROVED','ORDERED'].includes(t.status)).length]]:[])].map(([n,v])=><div key={n}><small>{n}</small><strong>{v}</strong></div>)}</div>{canAccessDocumentation(user)&&<p className="notice">Журнал отдельного лифта доступен в его карточке. Для печати выберите нужный период.</p>}</>}
 {page==='settings'&&<SettingsPage key={user.organization_id} user={user} data={data} onChanged={load} onAvatarChange={avatar_url=>setUser(current=>current?.id===user.id?{...current,avatar_url}:current)} appearance={appearance} onAppearance={saveAppearance} onNotice={setNotice} onLogout={logoutNow} onPreviewRole={value=>setUser(previewRole(value))}/>}
 <footer className="page-footer">{PREVIEW?'Макет интерфейса · демоданные · изменения до перезагрузки':user.organization} <span>Web {webPackage.version}</span></footer></main></PresenceProvider></div>
 <HolidayDecoration active={holidayActive} effects={appearance.seasonMotion!==false} suspended={holdSeasonal} scopeKey={countScope} page={page}/>
 <WhatsNew manual={releaseHistoryOpen&&!menu&&!modal} onManualClose={()=>setReleaseHistoryOpen(false)} ready={!PREVIEW&&!loading&&!menu&&!modal&&(page==='home'||page==='commissioning')&&(!new URLSearchParams(location.search).has('ticket')||openedTicket.current)}/>
 {modals.map((modal,index)=><div key={modal.viewKey} hidden={index!==modals.length-1}>{['delete-building','delete-elevator'].includes(modal?.type)
   ? <DeleteObject type={modal.type} item={modal.item} onClose={()=>closeModal(modal.viewKey)} onSaved={()=>load(true)}/>
   : modal?.type==='object-tickets'
   ? <ObjectTickets scope={modal.item} data={data} user={user} onClose={()=>closeModal(modal.viewKey)} onOpen={item=>open('tickets',item)}/>
   : modal&&modal.type==='lift'
   ? <LiftCard backLabel={index?'Предыдущая карточка':heading} key={modal.item.id+':'+(modal.initialTab||'overview')} initialTab={modal.initialTab} lift={data.elevators.find(row=>row.id===modal.item.id)||modal.item} data={data} user={user} onClose={()=>closeModal(modal.viewKey)} onEdit={open}
         onInspectionDateChanged={(id,date)=>{barrier.invalidate();setData(current=>({...current,elevators:current.elevators.map(row=>row.id===id?{...row,next_inspection_on:date}:row)}));}}/>
   : modal&&modal.type==='tickets'&&!PREVIEW
     ? <TicketWorkflow key={'ticket-'+(modal.item?.id||'new')} item={modal.item} data={data} user={user} callIntent={modal.callIntent}
         onClose={()=>closeModal(modal.viewKey)} onSaved={load} onDiscuss={()=>discuss('ticket',modal.item)} onOpenLift={id=>{const lift=elevator(id);if(lift)open('lift',lift);else api('elevators/'+id+'/').then(row=>open('lift',row)).catch(e=>setError(e.message));}}/>
     : modal?.type.startsWith('archive-')?<ArchiveDialog type={modal.type.slice(8)} item={modal.item} data={data} onClose={()=>closeModal(modal.viewKey)} onSaved={load}/>
     : modal&&<Editor key={modal.type+'-'+(modal.item?.id||'new')} type={modal.type} item={modal.item}
         data={data} user={user} onClose={()=>closeModal(modal.viewKey)} onSaved={()=>load(['buildings','elevators'].includes(modal.type))} onDiscuss={row=>discuss('part',row)}/>}</div>)}
 <div className="new-ticket-notices" role="status" aria-atomic="true">{notice?.kind==='new-ticket'&&<NewTicketNotice key={notice.id} notice={notice} onDismiss={()=>setNotice('')}/>}</div>
 {typeof notice==='string'&&notice&&<button className="toast" onClick={()=>setNotice('')}>{notice}</button>}
 </>;
}
function DeleteObject({type,item,onClose,onSaved}){
 const [busy,setBusy]=useState(false),[reason,setReason]=useState(''),[confirm,setConfirm]=useState(false),[error,setError]=useState('');
 const building=type==='delete-building',title=building?'Удалить дом':'Удалить лифт';
 const remove=async e=>{e.preventDefault();if(busy)return;setBusy(true);setError('');try{await api((building?'buildings/':'elevators/')+item.id+'/',{method:'DELETE',body:{reason:reason.trim(),confirm}});await onSaved();onClose();}catch(e){setError(e.message);setBusy(false);}};
 return <Dialog title={title} beforeClose={()=>!busy} onClose={()=>{if(!busy)onClose();}}><form className="object-delete-form" onSubmit={remove}><b>{item.address}{!building&&' · '+(item.factory_number||item.inventory_number||item.id)}</b><p>{building?'Дом и все его лифты, включая архивные, исчезнут из раздела «Объекты».':'Лифт исчезнет из раздела «Объекты», в том числе из архива.'} Заявки, документы, фотографии и история сохранятся. Открытые заявки останутся открытыми.</p><Field label="Причина удаления"><textarea required minLength={5} maxLength={1000} value={reason} disabled={busy} onChange={e=>setReason(e.target.value)}/></Field><label><input type="checkbox" checked={confirm} disabled={busy} onChange={e=>setConfirm(e.target.checked)}/>{building?'Подтверждаю удаление дома и всех его лифтов':'Подтверждаю удаление лифта'}</label>{error&&<p className="error" role="alert">{error}</p>}<footer className="form-actions"><button type="button" disabled={busy} onClick={onClose}>Отмена</button><button className="danger" disabled={busy||!confirm||reason.trim().length<5}>{busy?'Удаление…':title}</button></footer></form></Dialog>;
}
function ObjectTickets({scope,data,user,onClose,onOpen}){
 const rows=data.tickets.filter(ticket=>{
  if(['DONE','CANCELED'].includes(ticket.status)||!ticketInOrganization(ticket,user))return false;
  const lifts=ticketLiftIds(ticket);
  if(scope.elevator)return lifts.includes(scope.elevator);
  if(scope.unidentified&&lifts.length)return false;
  return ticket.building===scope.building||data.elevators.some(lift=>lifts.includes(lift.id)&&lift.building===scope.building);
 });
 return <Dialog title="Заявки объекта" onClose={onClose}><div className="object-ticket-list">{user.can_create_ticket&&<button className="primary" onClick={()=>onOpen({building:scope.building||data.elevators.find(l=>l.id===scope.elevator)?.building,elevator:scope.elevator})}><Plus size={17}/>Новая заявка</button>}{rows.map(t=><button key={t.id} onClick={()=>onOpen(t)}><span><b>#{t.id} · {t.title}</b><small>{t.address}</small></span><Badge value={t.priority==='ENTRAPMENT'?'ENTRAPMENT':t.status}/></button>)}{!rows.length&&<p>Открытых заявок нет.</p>}</div></Dialog>;
}
function Chat({user}){
 const [messages,setMessages]=useState([]),[text,setText]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[exporting,setExporting]=useState(false);const today=new Date().toLocaleDateString('en-CA',{timeZone:user.timezone});const end=useRef();
 const refresh=useCallback(async()=>{try{setMessages(await api('chat/'));setError('');}catch(e){setError(e.message);}},[]);
 useEffect(()=>{refresh();const id=setInterval(()=>{if(!document.hidden)refresh();},5000);return()=>clearInterval(id);},[refresh]);
 useEffect(()=>{end.current?.scrollIntoView({block:'nearest'});},[messages.length]);
 const send=async e=>{e.preventDefault();if(!text.trim()||busy)return;setBusy(true);try{await api('chat/',{method:'POST',body:{body:text.trim()}});setText('');await refresh();}catch(e){setError(e.message);}finally{setBusy(false);}};
 return <><Heading kicker="ОБЩЕНИЕ" title="Чат" description="Общий рабочий чат организации">{user.can_export_chat&&<button onClick={()=>setExporting(true)}><Download size={17}/>Выгрузить чат</button>}</Heading><section className="panel chat-panel"><header className="panel-heading"><div><b>{user.organization}</b><small>Последние 200 сообщений · обновление каждые 5 секунд</small></div><Badge value="DONE">Общий чат</Badge></header><div className="messages">{messages.map(m=><article className={'message '+(m.author===user.id?'own':'')} key={m.id}><header><b>{m.author_name}</b><time>{new Date(m.created_at).toLocaleString('ru-RU',{timeZone:user.timezone,dateStyle:'short',timeStyle:'short'})}</time></header><p>{m.body}</p></article>)}{!messages.length&&<p className="empty">Начните рабочее обсуждение</p>}<div ref={end}/></div>{error&&<p className="error" role="alert">{error}</p>}<form className="composer" onSubmit={send}><textarea value={text} maxLength={4000} onChange={e=>setText(e.target.value)} placeholder="Написать команде…" aria-label="Сообщение команде" required/><button className="primary" disabled={busy||!text.trim()}><Send size={19}/><span>Отправить</span></button></form></section><p className="muted small">Выгрузка переписки доступна только администратору.</p>{exporting&&<Dialog title="Выгрузить чат" onClose={()=>setExporting(false)}><form onSubmit={async e=>{e.preventDefault();const fd=new FormData(e.currentTarget);setBusy(true);try{download('chat.csv',await api(`chat/export/?from=${fd.get('from')}&to=${fd.get('to')}`,{blob:true}));setExporting(false);}catch(err){setError(err.message);}finally{setBusy(false);}}}><div className="form-grid"><Field label="С"><input type="date" name="from" defaultValue={today.slice(0,7)+'-01'} required/></Field><Field label="По"><input type="date" name="to" defaultValue={today} required/></Field></div><p className="muted">CSV за выбранные даты, до 366 дней за выгрузку.</p><footer className="form-actions"><button type="button" onClick={()=>setExporting(false)}>Отмена</button><button className="primary" disabled={busy}>Скачать CSV</button></footer></form></Dialog>}</>;
}

