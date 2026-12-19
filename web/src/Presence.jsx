import React,{createContext,useContext,useEffect,useState} from 'react';
import {api} from './api';

const EMPTY={rows:{}};
export const PresenceContext=createContext(EMPTY);
export function usePresence(user,page,account){
 const [snapshot,setSnapshot]=useState(null),[failure,setFailure]=useState(null),[tick,clock]=useState(0);
 const scope=page==='chat'?'operations':page==='commissioning-chat'?'commissioning':
  page==='technicians'&&['ADMIN','DISPATCHER'].includes(user?.role)?'staff':'self';
 const key=user?.presence_api===1?account+':'+scope:null;
 const company=user?.organization_id;
 useEffect(()=>{
  if(!key)return;
  let active=true,request=null;
  const refresh=async()=>{
   if(!active||document.visibilityState!=='visible'||navigator.onLine===false||request)return;
   const abort=new AbortController();request=abort;
   const timeout=setTimeout(()=>abort.abort(),8000);
   try{
    const reply=await api('presence/',{organization:company,method:'POST',body:{scope},signal:abort.signal});
    if(active&&!abort.signal.aborted&&document.visibilityState==='visible'){
     setFailure(null);
     setSnapshot({key,server:Date.parse(reply.server_time),received:performance.now(),
                  onlineFor:reply.online_for,rows:Object.fromEntries(reply.rows.map(row=>[row.id,row]))});
    }
   }catch(e){if(active&&!abort.signal.aborted){
    if([401,403].includes(e.status)){setSnapshot(null);setFailure(null);}
    else setFailure(key);
   }}
   finally{clearTimeout(timeout);if(request===abort)request=null;}
  };
  const visibility=()=>{
   if(document.visibilityState==='visible'){clock(n=>n+1);refresh();}
   else {request?.abort();request=null;}
  };
  refresh();
  const timer=setInterval(refresh,40000), ageing=setInterval(()=>clock(n=>n+1),10000);
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('online',refresh);
  return()=>{
   active=false;request?.abort();clearInterval(timer);clearInterval(ageing);
   document.removeEventListener('visibilitychange',visibility);
   window.removeEventListener('online',refresh);
  };
 },[key,company,scope]);
 if(!key)return EMPTY;
 if(snapshot?.key!==key)return scope==='staff'&&failure===key?{...EMPTY,staffUnavailable:true}:EMPTY;
 return {...snapshot,tick,zone:user.timezone,staffReady:scope==='staff'};
}

export function PresenceMark({id,showMissing=false}){
 const scope=useContext(PresenceContext),entry=scope.rows[id];
 if(!entry){
  if(!id||!showMissing)return null;
  if(scope.staffReady)return <small className="presence-mark muted">Нет данных</small>;
  if(scope.staffUnavailable)return <small className="presence-mark muted">Статус недоступен</small>;
  return null;
 }
 const when=Date.parse(entry.last_seen);
 const age=Math.max(0,scope.server+Math.max(0,performance.now()-scope.received)-when);
 const online=age<scope.onlineFor*1000;
 const minutes=Math.floor(age/60000);
 const elapsed=minutes>=1440?Math.floor(minutes/1440)+' дн':minutes>=60?Math.floor(minutes/60)+' ч':minutes+' мин';
 const time=new Date(when).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:scope.zone||'Asia/Chita'});
 return <small className="presence-mark muted" title={'Последняя активность: '+time}>{online?'● В сети':'Был '+elapsed+' назад'}</small>;
}
