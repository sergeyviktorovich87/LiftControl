import React,{useEffect,useState} from 'react';
import {api} from './api';

const states={queued:'В очереди',running:'Создаётся',ready:'Готова',failed:'Ошибка',expired:'Срок хранения истёк'};
function Companies({items,selected,onChange}){
 return <div>{items.map(org=><label key={org.id} style={{display:'block'}}>
  <input type="checkbox" checked={selected.includes(org.id)} onChange={e=>onChange(e.target.checked?[...selected,org.id]:selected.filter(id=>id!==org.id))}/> {org.name}
 </label>)}</div>;
}
export default function OrganizationBackups(){
 const [data,setData]=useState(),[schedule,setSchedule]=useState(),[selected,select]=useState([]);
 const [message,notify]=useState(''),[busy,setBusy]=useState(false);
 const refresh=async()=>{const next=await api('platform/backups/');setData(next);setSchedule(old=>old??next.schedule);};
 useEffect(()=>{
  let active=true;
  const poll=async()=>{try{const next=await api('platform/backups/');if(active){setData(next);setSchedule(old=>old??next.schedule);}}catch(e){if(active)notify(e.message);}};
  poll();const timer=setInterval(poll,10000);return()=>{active=false;clearInterval(timer);};
 },[]);
 const action=async(fn,success)=>{setBusy(true);try{await fn();await refresh();notify(success);}catch(e){notify(e.message);}finally{setBusy(false);}};
 const edit=(key,value)=>setSchedule(old=>({...old,[key]:value}));
 if(!data||!schedule)return <p role="status">{message||'Загрузка…'}</p>;
 return <>
 <div className="setting-row"><div><h2>Копия по запросу</h2>
 <Companies items={data.organizations} selected={selected} onChange={select}/>
 <button disabled={busy||!selected.length} onClick={()=>action(()=>api('platform/backups/',{method:'POST',body:{organizations:selected}}),'Задания добавлены в очередь.')}>Создать копию</button></div></div>
 <div className="setting-row"><form onSubmit={e=>{e.preventDefault();action(()=>api('platform/backup-schedule/',{method:'PUT',body:schedule}),'Расписание сохранено.');}}>
 <h2>Автоматическое копирование</h2><label><input type="checkbox" checked={schedule.enabled} onChange={e=>edit('enabled',e.target.checked)}/> Включить ежедневное копирование</label>
 <label className="field">Время<input required type="time" value={schedule.local_time.slice(0,5)} onChange={e=>edit('local_time',e.target.value)}/></label>
 <label className="field">Часовой пояс<input required value={schedule.timezone} onChange={e=>edit('timezone',e.target.value)}/></label>
 <label className="field">Срок хранения, дней<input required type="number" min="1" max="3650" value={schedule.retention_days} onChange={e=>edit('retention_days',e.target.value)}/></label>
 <label><input type="checkbox" checked={schedule.all_organizations} onChange={e=>edit('all_organizations',e.target.checked)}/> Все организации, включая новые</label>
 {!schedule.all_organizations&&<Companies items={data.organizations} selected={schedule.organizations} onChange={v=>edit('organizations',v)}/>}
 <div><button disabled={busy}>Сохранить расписание</button></div></form></div>
 <p role="status">{message}</p><h2>История копий</h2>
 {!data.jobs.length&&<p>Копий пока нет.</p>}
 {data.jobs.map(job=><div className="setting-row" key={job.id}><div><b>{data.organizations.find(org=>org.id===job.organization_id)?.name}</b>
 <p>{new Date(job.created_at).toLocaleString('ru')} · {states[job.status]}</p>
 {job.mirror_status==='failed'&&<p role="alert">Не удалось отправить копию во внешнее хранилище.</p>}
 {job.mirror_status==='verified'&&<p>Внешняя копия проверена</p>}
 {job.status==='ready'&&<div><a className="button" href={'/api/platform/backups/'+job.id+'/'}>Скачать ZIP</a>
 <label><input type="checkbox" disabled={busy} checked={job.protected} onChange={e=>action(()=>api('platform/backups/'+job.id+'/',{method:'PATCH',body:{protected:e.target.checked}}),'Настройки хранения сохранены.')}/> Хранить постоянно</label></div>}</div></div>)}</>;
}
