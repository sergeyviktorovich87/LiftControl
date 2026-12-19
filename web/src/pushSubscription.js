import {useEffect} from 'react';
import {api,PREVIEW,record} from './api';
export function decodeVapidKey(value){const raw=atob((value+'='.repeat((4-value.length%4)%4)).replace(/-/g,'+').replace(/_/g,'/'));return Uint8Array.from(raw,c=>c.charCodeAt(0));}
const pref=user=>'liftcontrol-push-enabled:'+user.id;
export function preferPush(user,enabled){try{if(enabled===null)localStorage.removeItem(pref(user));else localStorage.setItem(pref(user),enabled?'1':'0');}catch{}}
export function pushPreference(user){try{return localStorage.getItem(pref(user));}catch{return null;}}
export async function assertPushAccount(user,signal){
 const current=await api('me/',{signal,organization:user.organization_id});
 if(String(current?.id)!==String(user.id))throw Error('Учётная запись изменилась. Откройте настройки заново.');
}
let deviceLock=Promise.resolve();
export function withPushDeviceLock(action){
 if(navigator.locks?.request)return navigator.locks.request('liftcontrol-push-device',action);
 const next=deviceLock.then(action,action);
 deviceLock=next.catch(()=>{});
 return next;
}
export async function syncPush(user,{signal,enable=false}={}){
 if(!user||PREVIEW||!window.isSecureContext||!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window)||Notification.permission!=='granted')return false;
 return withPushDeviceLock(async()=>{
  const shouldStop=()=>signal?.aborted||(!enable&&pushPreference(user)==='0');
  if(shouldStop())return false;
  const config=await api('push/public-key/',{signal,organization:user.organization_id});if(!config.enabled||!config.public_key||shouldStop())return false;
  const registration=await navigator.serviceWorker.getRegistration('/');if(!registration||shouldStop())return false;
  let sub=await registration.pushManager.getSubscription();const expected=decodeVapidKey(config.public_key);
  if(shouldStop())return false;
  if(sub){
   const key=sub.options?.applicationServerKey;
   const mismatched=key&&String(new Uint8Array(key))!==String(expected);
   if(mismatched||sub.expirationTime&&sub.expirationTime<=Date.now()){
    await assertPushAccount(user,signal);
    if(shouldStop())return false;
    await sub.unsubscribe();sub=null;
   }
  }
  if(!sub){
   await assertPushAccount(user,signal);
   if(shouldStop())return false;
   sub=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:expected});
  }
  if(!sub||shouldStop())return false;
  await api('push/subscription/',{method:'POST',signal,organization:user.organization_id,body:{...sub.toJSON(),expected_user:user.id}});
  // A browser without Web Locks can finish an already in-flight POST after
  // a different tab opted out. Remove only this account's server binding.
  if(!enable&&pushPreference(user)==='0'){
   await api('push/subscription/',{method:'DELETE',organization:user.organization_id,body:{endpoint:sub.endpoint,expected_user:user.id}});
   return false;
  }
  if(shouldStop())return false;
  preferPush(user,true);record('push','subscription','synced');return true;
 });
}
export function usePushSubscription(user){
 useEffect(()=>{
  if(!user)return;const abort=new AbortController();let active=false;
  const sync=async()=>{if(active||abort.signal.aborted||document.hidden)return;active=true;try{await syncPush(user,{signal:abort.signal});}catch(e){if(!abort.signal.aborted)record('push','subscription',e.status||e.name||'error');}finally{active=false;}};
  sync();const timer=setInterval(sync,60000);window.addEventListener('online',sync);window.addEventListener('focus',sync);document.addEventListener('visibilitychange',sync);navigator.serviceWorker?.addEventListener('controllerchange',sync);
  return()=>{abort.abort();clearInterval(timer);window.removeEventListener('online',sync);window.removeEventListener('focus',sync);document.removeEventListener('visibilitychange',sync);navigator.serviceWorker?.removeEventListener('controllerchange',sync);};
 },[user?.id,user?.organization_id]);
}
