import React,{useEffect,useState} from 'react';
import {api,PREVIEW} from './api';
import WorkerStatus from './WorkerStatus';
const labels={idle:'Проверка ещё не выполнена',checking:'Проверяем GitHub…',available:'Доступна новая версия',current:'Установлена последняя версия',installing:'Устанавливаем обновление…',installed:'Обновление установлено',deferred:'Предыдущая установка была отложена. Проверьте обновления заново.',migration_approval:'Изменение базы: требуется подтверждение через терминал',blocked:'Предыдущая установка не удалась. Проверьте журнал сервера.',failed:'Ошибка обновления. Проверьте журнал сервера.',changed:'Релиз изменился. Проверьте обновления заново.'};
export default function UpdateControls({user}){
 const [value,setValue]=useState(null),[legacy,setLegacy]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[sent,setSent]=useState(0);
 const owner=user.is_superuser&&!PREVIEW;
 const refresh=async()=>{try{const data=await api(owner?'updates/system/':'updates/');if(owner){setValue(data);setSent(id=>id&&data.host?.request_id>=id?0:id);}else setLegacy(data);setError('');}catch(e){setError(e.message);}};
 useEffect(()=>{refresh();if(!owner)return;const timer=setInterval(()=>{if(!document.hidden)refresh();},5000);return()=>clearInterval(timer);},[owner,user.id]);
 const host=value?.host;
 const running=busy||!!value?.pending||!!sent||['checking','installing'].includes(host?.state);
 const ready=host?.reachable&&!running;
 const send=async(action,target='',challenge='')=>{
  if(action==='confirm_migration'&&!window.confirm('Обновить до версии '+target+' и применить изменения базы данных? Сохраните рабочие данные. Отмена не запустит установку.'))return;
  if(action==='install'&&!window.confirm('Установить версию '+target+'? Панель ненадолго будет недоступна. Сохраните рабочие данные.'))return;
  setBusy(true);setError('');
  try{const response=await api('updates/system/',{method:'POST',body:{action,target,...(challenge?{challenge}:{})}});setSent(response.request_id);await refresh();}
  catch(e){setError(e.message);}finally{setBusy(false);}
 };
 const installed=value?.installed||legacy?.installed?.panel||'—';
 const status=!host?.reachable?'Служба VPS недоступна или ещё не настроена.'
  :sent||value?.pending?'Запрос отправлен':host.migration_challenge?'Изменение базы: подтвердите установку проверенного релиза.':labels[host.state];
 return <section className="update-layout" aria-label="Обновление системы">
  <h2>Обновление системы</h2>
  <div className="update-panel">
   <dl className="update-facts">
    <div><dt>Установлена</dt><dd>{installed}</dd></div>
    {owner&&<>
     <div><dt>Доступна</dt><dd>{host?.target||'—'}</dd></div>
     <div><dt>Автообновление ночью</dt><dd>{host?host.auto_enabled?'Включено':'Выключено':'Не определено'}</dd></div>
    </>}
   </dl>
   {owner ? <>
    <p className="update-state" role="status">{status}</p>
    <div className="update-buttons">
     <button className="primary" type="button" disabled={!ready||host?.state!=='available'} onClick={()=>send('install',host.target)}>Установить обновление</button>
     {host?.state==='migration_approval'&&host.migration_challenge&&<button className="primary" type="button" disabled={!ready} onClick={()=>send('confirm_migration',host.target,host.migration_challenge)}>Подтвердить изменение базы</button>}
     <button type="button" disabled={!ready} onClick={()=>send('check')}>Проверить обновления</button>
    </div>
   </> : <small>Обновлением всей системы управляет владелец сервера.</small>}
   {error&&<p className="error" role="alert">{error}</p>}
  </div>
  {owner&&<WorkerStatus report={error ? null : value?.worker_status} installing={host?.state==='installing'&&host?.reachable}/>}
 </section>;
}
