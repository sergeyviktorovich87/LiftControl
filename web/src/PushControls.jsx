import React,{useEffect,useState} from 'react';
import {api,record} from './api';
import {syncPush,pushPreference,pushDisablePending,disableDevicePush,withPushDeviceLock,assertPushAccount} from './pushSubscription';
export default function PushControls({user}){
 const [config,setConfig]=useState(null),[enabled,setEnabled]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const eligible=true;
 const [probe,setProbe]=useState(null),[health,setHealth]=useState(null),[disablePending,setDisablePending]=useState(()=>pushDisablePending(user));
 const available=window.isSecureContext&&'serviceWorker'in navigator&&'PushManager'in window&&'Notification'in window;
 const denied=available&&Notification.permission==='denied';
 useEffect(()=>{
   if(!eligible)return;
   const abort=new AbortController();
   setDisablePending(pushDisablePending(user));
   api('push/public-key/',{signal:abort.signal,organization:user.organization_id}).then(async next=>{
     if(abort.signal.aborted)return;
     setConfig(next);
     const active=available&&next.enabled&&await syncPush(user,{signal:abort.signal});
     if(!abort.signal.aborted){setEnabled(Boolean(active));setDisablePending(pushDisablePending(user));}
   }).catch(e=>{if(!abort.signal.aborted){setEnabled(false);setMessage(e.message||'Не удалось проверить push.');}});
   const observe=event=>{if(event.key==='liftcontrol-push-enabled:'+user.id)setEnabled(event.newValue==='1');if(event.key==='liftcontrol-push-disable-pending:'+user.id)setDisablePending(pushDisablePending(user));};
   window.addEventListener('storage',observe);
   return()=>{abort.abort();window.removeEventListener('storage',observe);};
 },[user.id,user.organization_id,eligible]);

 const readyWorker=async()=>{
   const permission=await Notification.requestPermission();
   record('notification','permission',permission);
   if(permission!=='granted')throw new Error('Разрешите уведомления для этого сайта в настройках браузера и телефона.');
   await navigator.serviceWorker.register('/sw.js',{scope:'/',updateViaCache:'none'});
   return navigator.serviceWorker.ready;
 };
 const run=async fn=>{if(busy)return;setBusy(true);setMessage('');try{await fn();}catch(e){record('notification','setup',e.name||'error');setMessage(e.message||'Не удалось подключить уведомления.');}finally{setBusy(false);}};
 const enable=()=>run(async()=>{
   await assertPushAccount(user);
   if(pushPreference(user)===undefined)throw Error('Не удалось сохранить выбор в браузере. Проверьте доступ к хранилищу и повторите.');
   await readyWorker();
   if(!await syncPush(user,{enable:true}))throw Error('Не удалось зарегистрировать это устройство. Повторите попытку.');
   setEnabled(true);setDisablePending(false);
   setMessage('Системные уведомления подключены. Они приходят по всем вашим организациям, к которым у вас есть доступ.');
 });
 const disable=()=>run(async()=>{
   try{
    if(!await disableDevicePush(user))return;
    setEnabled(false);setDisablePending(false);
    setMessage('Уведомления отключены на этом устройстве.');
   }catch(error){
    if(pushPreference(user)==='0'){
     setEnabled(false);setDisablePending(true);
     setMessage('Выбор сохранён. Сервер ещё не подтвердил отключение, повторите отключение.');
    }else throw error;
   }
 });
 const test=()=>run(async()=>{
   await assertPushAccount(user);
   const ready=await readyWorker();
   await ready.showNotification(user.organization+' — проверка',{
     body:'Проверка системного уведомления и настроек звука телефона.',
     tag:'liftcontrol-test',silent:false,renotify:true,vibrate:[250,100,250],data:{url:'/#tickets'},
   });
   setMessage('Отправлено системное уведомление. Если звука нет, проверьте звук уведомлений браузера в Android и режим «Не беспокоить». Эта кнопка проверяет телефон. Для проверки всего пути используйте «Проверить доставку с сервера».');
 });
 useEffect(()=>{api('push/status/').then(setHealth).catch(()=>{});},[user.id,user.organization_id]);
 useEffect(()=>{if(!probe)return;const abort=new AbortController();let attempts=0;const timer=setInterval(async()=>{if(++attempts>15){clearInterval(timer);setMessage('За 45 секунд подтверждение показа не получено. Проверьте состояние очереди и разрешения телефона.');return;}try{const result=await api('push/test/'+probe+'/',{signal:abort.signal});if(result.states?.includes('DISPLAYED')){clearInterval(timer);setMessage('Браузер подтвердил показ уведомления, отправленного сервером.');setProbe(null);setHealth(await api('push/status/'));}else if(result.states?.some(s=>['FAILED','DISABLED'].includes(s))){clearInterval(timer);setMessage('Серверная проверка: '+result.states.join(', ')+'. Требуется проверка очереди и настроек.');}}catch{}},3000);return()=>{abort.abort();clearInterval(timer);};},[probe]);
 const serverTest=()=>run(async()=>withPushDeviceLock(async()=>{
   const needsEnable=()=>Error('Включите уведомления на этом устройстве, затем повторите проверку доставки.');
   if([undefined,'0'].includes(pushPreference(user))||Notification.permission!=='granted')throw needsEnable();
   await assertPushAccount(user);
   const registration=await navigator.serviceWorker.getRegistration('/');
   const subscription=await registration?.pushManager.getSubscription();
   if(!subscription||[undefined,'0'].includes(pushPreference(user)))throw needsEnable();
   const result=await api('push/test/',{method:'POST',organization:user.organization_id,body:{endpoint:subscription.endpoint,expected_user:user.id}});
   setProbe(result.id);setMessage('Проверка поставлена в серверную очередь. Ожидаю подтверждение показа на устройстве.');
 }));
 if(!available&&!disablePending)return null;
 return <details className="device-push-controls setting-row">
 <summary>Доставка на этот телефон{available&&Notification.permission!=='granted'&&<small> · {denied?'Заблокирована':'Нужно разрешение'}</small>}</summary>
 <div>
 <p>{!eligible?'Фоновые push по заявкам доступны сотрудникам эксплуатации. Наладчикам доступны центр уведомлений и звуки открытого приложения.':!available?'Браузер не поддерживает push по этому адресу. Откройте поддерживаемый безопасный адрес.':denied?'Разрешение заблокировано. Разрешите уведомления для сайта в настройках браузера.':!config?.enabled?'Доставка с сервера пока не подключена. Сообщения внутри приложения продолжают работать.':enabled?'Подключено на этом устройстве.':'Для этого телефона уведомления ещё не включены.'}</p>
 {health&&<p className="muted">За сутки на ваших устройствах: без подтверждения показа {health.last_24h?.SENT||0}, показ подтверждён {health.last_24h?.DISPLAYED||0}, ошибок {health.last_24h?.FAILED||0}. Принятие провайдером ещё не подтверждает показ.</p>}
 <small>Звук и разрешения уведомлений настраиваются на телефоне. Для доставки нужно подключение к интернету.</small>
 {message&&<p role="status">{message}</p>}<div className="actions"><button type="button" disabled={busy||!eligible||!available||(!enabled&&!disablePending&&!config?.enabled)} onClick={enabled||disablePending?disable:enable}>{busy?'Обработка…':disablePending?'Повторить отключение':enabled?'Отключить уведомления':'Включить уведомления'}</button><button type="button" disabled={busy||!available||denied||!config?.enabled} onClick={serverTest}>Проверить доставку с сервера</button><button type="button" disabled={busy||!eligible||!available||denied} onClick={test}>Проверить системное уведомление</button></div></div></details>;
}
