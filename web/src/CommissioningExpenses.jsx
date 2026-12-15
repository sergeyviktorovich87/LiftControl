import React from 'react';
import {Plus} from 'lucide-react';
import MessageReceipt from './MessageReceipt';

const currency=new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB'});
const money=value=>currency.format(Number(value)||0);
const total=rows=>rows.reduce((sum,row)=>sum+Math.round(Number(row.amount)*100),0)/100;
const status={PENDING:'К согласованию',APPROVED:'Согласован',REJECTED:'Отклонён'};

export function CommissioningPhotos({photos=[],label='Фото'}){
 return photos.length>0&&<div className="comm-photos">{photos.map((photo,index)=><a key={photo.id||index} href={photo.url} target="_blank" rel="noreferrer"><img src={photo.preview_url||photo.url} alt={label+' '+(index+1)} loading="lazy"/></a>)}</div>;
}

export default function CommissioningExpenses({project,user,lift,canWrite,locked,busy,date,onRequest,onExpense,onDecision,onReimburse}){
 const requests=(project.expense_requests||[]).filter(row=>!lift||row.lift===lift.id);
 const actual=project.expenses.filter(row=>!lift||row.lift===lift.id);
 const scope=liftId=>project.lifts.find(row=>row.id===liftId)?.label||'Весь объект';
 const pending=requests.filter(row=>row.status==='PENDING');
 const reviewed=requests.filter(row=>row.status!=='PENDING');
 const showRequest=row=><MessageReceipt as="article" className="comm-record comm-spending-row" key={row.id} user={user} target="commissioning_action" ids={row.receipt_events||[]}>
  <div><b>{row.description}</b><small>{scope(row.lift)} · {row.author} · {status[row.status]}</small><CommissioningPhotos photos={row.photos} label="Вложение запроса"/>
   {!locked&&<div className="actions">
    {project.can_manage&&row.status==='PENDING'&&<><button className="primary" disabled={busy} onClick={()=>onDecision(row.id,true)}>Согласовать</button><button disabled={busy} onClick={()=>onDecision(row.id,false)}>Отклонить</button></>}
    {row.is_author&&row.status==='APPROVED'&&!row.actual_expense&&canWrite&&(!row.lift||project.lifts.some(item=>item.id===row.lift&&item.can_edit))&&<button disabled={busy} onClick={()=>onExpense(row)}>Внести фактический расход</button>}
   </div>}
  </div><strong>{money(row.amount)}</strong>
 </MessageReceipt>;
 return <section className="comm-section comm-expenses">
  <h2>Расходы{lift?' · '+lift.label:''}</h2>
  {!project.can_manage&&<p className="comm-access-note">Ваши расходы и вложения видны вам и руководителю.</p>}
  <div className="comm-overview">
   <div><span>К согласованию</span><strong>{money(total(pending))}</strong></div>
   <div><span>Фактически потрачено</span><strong>{money(total(actual))}</strong></div>
  </div>
  {canWrite&&!project.can_manage&&<div className="actions comm-list-actions"><button onClick={onRequest}><Plus size={16}/>Запросить согласование</button><button className="primary" onClick={()=>onExpense()}>Записать расход</button></div>}
  <h3>Запросы на согласование</h3>
  {pending.length?pending.map(showRequest):<p className="comm-inline-empty">Запросов на согласование нет.</p>}
  {reviewed.length>0&&<details className="comm-fold"><summary>Рассмотренные запросы · {reviewed.length}</summary>{reviewed.map(showRequest)}</details>}
  <h3>Фактические расходы</h3>
  {actual.map(row=><MessageReceipt as="article" className="comm-record comm-spending-row" key={row.id} user={user} target="commissioning_action" ids={row.receipt_events||[]}>
    <div><b>{row.description}</b><small>{scope(row.lift)} · {row.author} · {row.spent_on||date(row.created_at)}</small>
     <small>{row.personal_funds===false?'Оплачен организацией':row.reimbursed_at?'Возмещён':'К возмещению'}</small>
     {row.authorization&&<small>По согласованному запросу</small>}
     <div className="actions">{row.has_receipt&&<a className="button" href={`/api/commissioning/${project.id}/expenses/${row.id}/receipt/?organization=${user.organization_id}`} target="_blank" rel="noreferrer">Чек</a>}
      {project.can_manage&&row.personal_funds!==false&&!row.reimbursed_at&&!locked&&<button disabled={busy} onClick={()=>onReimburse(row.id)}>Возместить</button>}</div>
    </div><strong>{money(row.amount)}</strong>
  </MessageReceipt>)}
  {!actual.length&&<p className="comm-inline-empty">Расходов пока нет.</p>}
 </section>;
}
