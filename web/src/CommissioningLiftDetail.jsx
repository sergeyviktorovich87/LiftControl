import MessageReceipt from './MessageReceipt';
import React from 'react';
import {Camera, ChevronRight, Clock3, Receipt, TriangleAlert} from 'lucide-react';
import CommissioningIssues from './CommissioningIssues';

function Report({item,date,user}){
 return <MessageReceipt user={user} target="commissioning_progress" id={item.id} own={false}>
  <small>{date(item.created_at)} · {item.author}</small>
  <p>{item.description}</p>
  {item.photos?.length>0&&<div className="comm-photos">{item.photos.map((photo,i)=><a key={photo.id||i} href={photo.url} target="_blank" rel="noreferrer"><img src={photo.preview_url||photo.url} alt={'Фото работы '+(i+1)} loading="lazy"/></a>)}</div>}
 </MessageReceipt>;
}

export default function CommissioningLiftDetail({user,project,lift,actions,canManage,locked,busy,date,onReport,onAction,onResolve,onReportResolution,onDecision,onNameplates,onExpenses}){
 const history=[...(lift.history||[])].sort((a,b)=>+new Date(b.created_at)-+new Date(a.created_at));
 const last=history[0];
 const needs=project.needs.filter(n=>n.lift===lift.id);
 const extras=project.extras.filter(w=>w.lift===lift.id);
 const general=project.needs.filter(n=>!n.lift);
 const generalExtras=project.extras.filter(w=>!w.lift);
 const generalBlocked=general.some(n=>n.blocking&&!n.resolved);
 const progress=Math.max(0,Math.min(100,Number(lift.progress)||0));
 const shared={user,canManage,locked,busy,onResolve,onReportResolution,onDecision};
 return <div className="comm-lift-card">
  <header className="comm-screen-heading"><div><h1>{lift.label}</h1><p>{[lift.factory_number?'Зав. № '+lift.factory_number:'',lift.assignees.map(a=>a.name).join(', ')||'Наладчик не назначен'].filter(Boolean).join(' · ')}</p></div>{actions}</header>
  {lift.notes&&<details className="comm-card-notes"><summary>Информация о лифте</summary><p>{lift.notes}</p></details>}
  {!canManage&&!lift.can_edit&&<p className="comm-access-note">Только просмотр. Изменения вносит назначенный наладчик.</p>}
  <section className="comm-readiness">
   <div><h2>Пусконаладка</h2><b>{progress}<small>%</small></b></div>
   <div className="comm-meter" role="progressbar" aria-label={'Пусконаладка '+lift.label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}><span style={{width:progress+'%'}}/></div>
   {last?<article className="comm-latest"><Report item={last} date={date} user={user}/></article>:<p className="comm-inline-empty">Отчётов пока нет.</p>}
   {lift.can_edit&&!locked&&<button className="primary" onClick={onReport}>Обновить прогресс</button>}
  </section>
  <section className="comm-section comm-lift-obstacles" aria-label="Замечания и препятствия лифта">
   <CommissioningIssues {...shared} needs={needs} extras={extras} canAdd={!locked&&(canManage||lift.can_edit)} onAction={onAction}/>
   {(general.length>0||generalExtras.length>0)&&<details className="comm-fold comm-general-issues" open={generalBlocked||undefined}>
    <summary>Общие вопросы объекта{generalBlocked&&<TriangleAlert size={15}/>}</summary>
    <CommissioningIssues {...shared} needs={general} extras={generalExtras} canAdd={false} compact/>
   </details>}
  </section>
  <div className="comm-projects comm-links">
   <button onClick={onExpenses}><Receipt size={18}/>Расходы по лифту<ChevronRight size={17}/></button>
   {lift.can_view_nameplates&&<button onClick={onNameplates}><Camera size={18}/>Шильдики<ChevronRight size={17}/></button>}
   <details className="comm-history-fold"><summary><Clock3 size={18}/>История лифта<ChevronRight size={17}/></summary>{history.length?history.map(item=><article className="comm-history-row" key={item.id}><b className="comm-change">{item.before}% → {item.after}%</b><Report item={item} date={date} user={user}/></article>):<p className="comm-inline-empty">Отчётов пока нет.</p>}</details>
  </div>
 </div>;
}
