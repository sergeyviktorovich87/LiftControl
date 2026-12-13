import React,{useEffect,useRef,useState} from 'react';
import {Archive,Download,FileSpreadsheet,Upload} from 'lucide-react';
import {api,download} from './api';
import './data-tools.css';

const backupLabels={
 idle:'Готово к созданию копии',
 queued:'Запрос отправлен',
 running:'Создаётся резервная копия…',
 completed:'Резервная копия создана',
 failed:'Не удалось создать копию. Подробности в журнале VPS.',
};
const dateLabel=value=>value?value.split('-').reverse().join('.'):'—';

function InspectionExchange({user,onChanged}) {
 const fileInput=useRef();
 const [busy,setBusy]=useState(false),[preview,setPreview]=useState(null);
 const [message,setMessage]=useState(''),[error,setError]=useState(''),[limit,setLimit]=useState(25);
 const base='data/inspections/';
 const run=async action=>{
  setBusy(true);setError('');setMessage('');
  try{await action();}catch(failure){setError(failure.message);}
  finally{setBusy(false);}
 };
 const exportFile=()=>run(async()=>{
  const workbook=await api(base+'export/',{blob:true,organization:user.organization_id});
  download('Освидетельствования.xlsx',workbook);
 });
 const inspect=event=>{
  const file=event.target.files?.[0];
  event.target.value='';
  if(!file)return;
  run(async()=>{
   setPreview(null);setLimit(25);
   const form=new FormData();
   form.append('file',file);
   const result=await api(base+'preview/',{method:'POST',body:form,organization:user.organization_id});
   setPreview({...result,filename:file.name});
  });
 };
 const apply=()=>run(async()=>{
  const result=await api(base+'apply/',{method:'POST',body:{token:preview.token},organization:user.organization_id});
  setPreview(null);setMessage('Обновлено карточек: '+result.updated);
  await onChanged(true);
 });
 return <section className="settings-data-card" aria-label="Освидетельствование">
  <header><FileSpreadsheet size={22} aria-hidden="true"/><div><h2>Освидетельствование</h2><p>{user.organization}</p></div></header>
  <input hidden ref={fileInput} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={inspect}/>
  {preview ? <>
   <div className="settings-import-heading">
    <strong>Проверка импорта</strong><small>{preview.filename}</small>
   </div>
   {preview.errors.length>0?<p className="settings-data-alert" role="alert">Ошибок: {preview.errors.length}. Исправьте строки и загрузите файл снова.</p>:null}
   <ul className="settings-data-list">{preview.errors.slice(0,limit).map(({row,message})=><li key={row}>Строка {row}. {message}</li>)}</ul>
   {preview.errors.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+25)}>Ещё ошибки</button>}
   {preview.errors.length===0&&<>
    <p role="status">Изменений: {preview.changes.length} · Без изменений: {preview.unchanged}</p>
    <ul className="settings-data-list">{preview.changes.slice(0,limit).map(row=><li key={row.row}>
     <strong>{row.address}</strong>{row.lift&&<small>{row.lift}</small>}
     <span>{dateLabel(row.before)} → {dateLabel(row.after)}</span>
    </li>)}</ul>
    {preview.changes.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+25)}>Ещё изменения</button>}
   </>}
   <div className="settings-data-actions">
    <button type="button" disabled={busy} onClick={()=>fileInput.current.click()}><Upload size={17}/>Загрузить другой файл</button>
    {preview.token&&<button type="button" className="primary" disabled={busy} onClick={apply}>Применить изменения</button>}
    <button type="button" disabled={busy} onClick={()=>{setPreview(null);setError('');}}>К обмену данными</button>
   </div>
  </>:<>
   <p>Заполните дату следующего освидетельствования в файле .xlsx и загрузите его обратно. Пустая ячейка сохраняет текущую дату.</p>
   <div className="settings-data-actions">
    <button type="button" disabled={busy} onClick={exportFile}><Download size={17}/>Выгрузить Excel</button>
    <button type="button" className="primary" disabled={busy} onClick={()=>fileInput.current.click()}><Upload size={17}/>Загрузить Excel</button>
   </div>
  </>}
  {busy&&<p role="status">Обработка…</p>}
  {error&&<p className="settings-data-alert" role="alert">{error}</p>}
  {message&&<p role="status">{message}</p>}
 </section>;
}

function FullBackup({user,active}) {
 const [status,setStatus]=useState(null),[sending,setSending]=useState(false),[error,setError]=useState('');
 const path='data/backups/';
 const organization=user.organization_id;
 useEffect(()=>{
  if(!active)return;
  const abort=new AbortController();
  const refresh=async()=>{
   try {
    const value=await api(path,{organization,signal:abort.signal});
    if(!abort.signal.aborted)setStatus(value);
   }catch(failure){if(!abort.signal.aborted)setError(failure.message);}
  };
  refresh();
  const timer=setInterval(refresh,5000);
  return()=>{abort.abort();clearInterval(timer);};
 },[active,organization]);
 const request=async()=>{
  setSending(true);setError('');
  try {
   await api(path,{method:'POST',organization});
   setStatus(current=>({...current,state:'queued'}));
  }catch(failure){setError(failure.message);}
  finally{setSending(false);}
 };
 const archive=status?.archive;
 const pending=status?.state==='queued'||status?.state==='running';
 const date=archive?new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeStyle:'short',timeZone:user.timezone||'Asia/Chita'}).format(archive.updated*1000):'';
 return <section className="settings-data-card" aria-label="Полная резервная копия">
  <header><Archive size={22} aria-hidden="true"/><div><h2>Полная резервная копия</h2><p>Все организации · База и файлы</p></div></header>
  {archive&&<div className="settings-backup-last"><strong>Последняя проверенная копия</strong><time dateTime={new Date(archive.updated*1000).toISOString()}>{date}</time><small>{(archive.bytes/1024**2).toLocaleString('ru-RU',{maximumFractionDigits:1})} МБ · Хранится на VPS</small></div>}
  {status&&!archive&&<p>Проверенной копии пока нет.</p>}
  <p role="status">{status?.available?backupLabels[status.state]:status?'Служба резервного копирования VPS недоступна.':'Проверяем состояние службы…'}</p>
  <div className="settings-data-actions">
   <button type="button" className="primary" disabled={!status?.available||sending||pending} onClick={request}>Создать резервную копию</button>
   {archive&&<a className="button" href={'/api/'+path+encodeURIComponent(archive.name)+'/?organization='+organization}><Download size={17}/>Скачать архив</a>}
  </div>
  {error&&<p className="settings-data-alert" role="alert">{error}</p>}
 </section>;
}

export default function DataTools({user,active,onChanged}) {
 return <div className="settings-data-tools">
  {(user.can_manage_lift_documents||user.is_superuser)&&<InspectionExchange user={user} onChanged={onChanged}/>}
  {user.is_superuser&&<FullBackup user={user} active={active}/>}
 </div>;
}
