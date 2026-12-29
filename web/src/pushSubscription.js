import {useEffect} from 'react';
import {api,PREVIEW,record} from './api';
import {ticketLifecycleCapability} from './ticketLifecycleCapability.mjs';
export function decodeVapidKey(value){const raw=atob((value+'='.repeat((4-value.length%4)%4)).replace(/-/g,'+').replace(/_/g,'/'));return Uint8Array.from(raw,c=>c.charCodeAt(0));}
const pref=user=>'liftcontrol-push-enabled:'+user.id;
export function preferPush(user,enabled){
 try{
  const value=enabled?'1':'0';
  localStorage.setItem(pref(user),value);
  return localStorage.getItem(pref(user))===value;
 }catch{return false;}
}
export function pushPreference(user){try{return localStorage.getItem(pref(user));}catch{return undefined;}}
export async function assertPushAccount(user,signal){
 const current=await api('me/',{signal,organization:user.organization_id});
 if(String(current?.id)!==String(user.id))throw Error('Учётная запись изменилась. Откройте настройки заново.');
}
function canStorePushPreference(user){
 try{
  const key=pref(user)+':storage-check';
  localStorage.setItem(key,'1');
  const ok=localStorage.getItem(key)==='1';
  localStorage.removeItem(key);
  return ok;
 }catch{return false;}
}
const pendingKey=user=>'liftcontrol-push-disable-pending:'+user.id;
export function pushDisablePending(user){
 try{return localStorage.getItem(pendingKey(user))==='1';}catch{return false;}
}
function setDisablePending(user,pending){
 try{
  if(pending)localStorage.setItem(pendingKey(user),'1');
  else localStorage.removeItem(pendingKey(user));
  return pushDisablePending(user)===pending;
 }catch{return false;}
}
function removeBinding(user,endpoint){
 return api('push/subscription/',{method:'DELETE',organization:user.organization_id,body:{endpoint,expected_user:user.id}});
}
async function reconcileDisable(user){
 if(pushPreference(user)!=='0')return false;
 const registration=await navigator.serviceWorker.getRegistration('/');
 const sub=await registration?.pushManager.getSubscription();
 if(pushPreference(user)!=='0')return false;
 if(sub)await removeBinding(user,sub.endpoint);
 if(pushPreference(user)==='0')setDisablePending(user,false);
 return true;
}
export async function disableDevicePush(user){
 return withPushDeviceLock(async()=>{
  await assertPushAccount(user);
  if(!preferPush(user,false))throw Error('Не удалось сохранить выбор в браузере. Проверьте доступ к хранилищу и повторите.');
  if(!setDisablePending(user,true))throw Error('Выбор сохранён, но удаление подписки ещё не подтверждено. Повторите отключение.');
  return reconcileDisable(user);
 });
}
let deviceLock=Promise.resolve();
export function withPushDeviceLock(action){
 if(navigator.locks?.request)return navigator.locks.request('liftcontrol-push-device',action);
 const next=deviceLock.then(action,action);
 deviceLock=next.catch(()=>{});
 return next;
}
export async function syncPush(user,{signal,enable=false}={}){
 if(!user||PREVIEW||!window.isSecureContext||!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window))return false;
 return withPushDeviceLock(async()=>{
  const shouldStop=()=>signal?.aborted||(!enable&&[undefined,'0'].includes(pushPreference(user)));
  if(!enable&&pushPreference(user)==='0'){
   if(!signal?.aborted&&pushDisablePending(user))await reconcileDisable(user);
   return false;
  }
  if(Notification.permission!=='granted'||shouldStop()||!canStorePushPreference(user))return false;
  if(enable){
   await assertPushAccount(user,signal);
   if(signal?.aborted)return false;
   if(!preferPush(user,true))throw Error('Не удалось сохранить выбор в браузере. Проверьте доступ к хранилищу и повторите.');
   setDisablePending(user,false);
  }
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
  const ticketLifecycle=await ticketLifecycleCapability(registration);
  if(shouldStop())return false;
  // Once sent, do not abort the write when a tab unmounts: its server
  // commit may already exist. Reconcile a concurrent opt-out after it settles.
  try{
   await api('push/subscription/',{method:'POST',organization:user.organization_id,body:{...sub.toJSON(),expected_user:user.id,ticket_lifecycle:!!ticketLifecycle&&registration.active===ticketLifecycle}});
  }catch(error){
   if(pushPreference(user)==='0')setDisablePending(user,true);
   throw error;
  }
  if(pushPreference(user)==='0'){
   setDisablePending(user,true);
   await reconcileDisable(user);
   return false;
  }
  if(shouldStop())return false;
  if(!enable&&pushPreference(user)===null&&!preferPush(user,true)){
   record('push','subscription','preference_unavailable');
  }
  record('push','subscription','synced');return true;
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
