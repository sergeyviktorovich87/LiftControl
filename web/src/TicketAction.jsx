import React from 'react';
import {Camera,Paperclip,X} from 'lucide-react';
import {Dialog,Field} from './components';
import TicketCorrectionFields,{correctionBody,correctionLocationLocked} from './TicketCorrectionFields';
const titles={markRepair:'Передать в ремонт',correct:'Исправить заявку',repair:'Перевести в ремонт',type:'Изменить тип заявки',result:'Результат ремонта',attachments:'Добавить фото и видео',stop:'Лифт остановлен',delay:'Длительный ремонт',assign:'Назначить исполнителя',cancel:'Отменить заявку',identify:'Уточнить лифт'};
export default function TicketAction({action,onClose,busy,error,values,set,files,onFiles,onRemove,onSave,ticket,data,eligible,repairCanAssign,pinned,location,correctionConflict,compareCorrection}){
 const form=values.correction;
 const locationValid=action!=='correct'||correctionLocationLocked(ticket)||form.noAddress||Boolean(form.building&&(form.unknown||form.elevator));
 const correctionValid=action==='correct'&&!correctionConflict&&locationValid&&!!form.title.trim()&&values.correctionReason.trim().length>=5
  &&!(form.priority==='ENTRAPMENT'&&form.secondElevator)
  &&(values.correctionInitial.priority!=='ENTRAPMENT'||form.priority==='ENTRAPMENT'||values.peopleReleased)
  &&Object.keys(correctionBody(values)).some(key=>key!=='people_released');
 const isRepair=['markRepair','repair'].includes(action);
 const canSelectRepairAssignee=isRepair&&repairCanAssign&&eligible.length>0;
 const valid=action==='markRepair'?(values.markRepairReason||'').trim().length>=5:action==='correct'?correctionValid:action==='repair'?values.peopleReleased&&values.remaining.trim().length<=900:action==='type'?values.priority!==ticket.priority&&values.typeReason.trim().length>=5&&(ticket.priority!=='ENTRAPMENT'||values.peopleReleased):action==='result'?values.repair.trim().length>=3&&(ticket.priority!=='ENTRAPMENT'||values.peopleReleased):action==='attachments'?files.length>0:action==='stop'?values.stopReason.trim().length>=5:action==='delay'?values.delayReason.trim().length>=5:action==='assign'?!!values.assigned&&values.assignReason.trim().length>=5:action==='cancel'?values.reason.trim().length>=5&&(ticket.priority!=='ENTRAPMENT'||ticket.status==='DONE'||values.falseAlarm):!!values.elevator;
 const labels={markRepair:'Передать в ремонт',correct:'Сохранить исправления',repair:'Перевести в ремонт',type:'Сохранить тип заявки',result:'Сохранить результат и завершить',attachments:'Загрузить вложения',stop:'Сохранить остановку',delay:'Сохранить длительный ремонт',assign:'Назначить',cancel:'Отменить с причиной',identify:'Сохранить лифт'};
 return <div className="ticket-detail-action"><Dialog title={titles[action]} beforeClose={()=>!busy} onClose={onClose}><form className="ticket-action-form" onSubmit={e=>{e.preventDefault();if(valid&&!busy)onSave();}}>
  <p className="muted">{isRepair?<><strong>{ticket.address||'Без адреса'}</strong>{location&&<><br/>{location}</>}</>:<>Заявка №{ticket.id} · {ticket.address}</>}</p>
  <fieldset disabled={busy}>
   {isRepair&&(
    canSelectRepairAssignee
      ? <Field label="Исполнитель"><select value={values.repairAssignee} onChange={e=>set('repairAssignee',e.target.value)}>
          <option value="">{ticket.assigned_to?(ticket.technician_name?'Оставить: '+ticket.technician_name:'Оставить текущего исполнителя'):'Без назначения'}</option>
          {eligible.map(person=><option key={person.id} value={person.id}>{person.full_name}{person.id===pinned?.id?' · закреплённый механик':''}</option>)}
        </select></Field>
      : <p className="ticket-action-assignee">Исполнитель <b>{ticket.technician_name||'не назначен'}</b></p>
   )}
   {action==='markRepair'&&<Field label="Причина ремонта"><textarea required minLength={5} maxLength={1000} rows={3} value={values.markRepairReason||''} onChange={e=>set('markRepairReason',e.target.value)} placeholder="Например: требуется замена привода дверей"/></Field>}

   {action==='correct'&&<TicketCorrectionFields {...{values,set,ticket,data,eligible}}/>}

   {(action==='repair'||action==='result'&&ticket.priority==='ENTRAPMENT')&&<label className="ticket-release-check"><input type="checkbox" checked={values.peopleReleased} onChange={e=>set('peopleReleased',e.target.checked)}/>Люди освобождены из кабины</label>}
   {action==='repair'&&<Field label="Что осталось исправить · необязательно"><textarea rows={3} maxLength={900} value={values.remaining} onChange={e=>set('remaining',e.target.value)} placeholder="Можно уточнить позже"/></Field>}
   {action==='type'&&<><Field label="Тип заявки"><select value={values.priority} onChange={e=>set('priority',e.target.value)}><option value="NORMAL">Ремонт (обычная заявка)</option>{!ticket.second_elevator&&<option value="ENTRAPMENT">Застревание</option>}<option value="EMERGENCY">Аварийная</option><option value="HIGH">Высокий приоритет</option><option value="LOW">Низкий приоритет</option></select></Field>{ticket.priority==='ENTRAPMENT'&&values.priority!=='ENTRAPMENT'&&<label><input type="checkbox" checked={values.peopleReleased} onChange={e=>set('peopleReleased',e.target.checked)}/>Люди освобождены из кабины</label>}<Field label="Причина изменения типа"><textarea required minLength={5} maxLength={1000} rows={3} value={values.typeReason} onChange={e=>set('typeReason',e.target.value)} placeholder="Например: люди освобождены, требуется ремонт дверей"/></Field><p>Исполнитель и ход работ сохранятся. Изменение будет записано в историю.</p></>}

   {action==='result'&&<p className="ticket-action-summary">Укажите, что вы сделали. Заявка будет завершена, автор результата и время сохранятся в истории.</p>}
   {action==='result'&&<Field label="Выполненные работы"><textarea required minLength={3} maxLength={4000} rows={4} value={values.repair} onChange={e=>set('repair',e.target.value)} placeholder="Что сделано и как восстановлена работа"/></Field>}
   {['result','attachments'].includes(action)&&<><h3>{action==='result'?'Фото ремонта · необязательно':'Вложения заявки'}</h3><div className="actions"><label className="button attachment-picker"><Camera size={17}/>Снять фото<input aria-label="Снять фото ремонта" type="file" capture="environment" accept="image/jpeg,image/png,image/webp" onChange={e=>{onFiles([...e.target.files]);e.target.value='';}}/></label><label className="button attachment-picker"><Paperclip size={17}/>Выбрать файлы<input aria-label="Фотографии ремонта (необязательно)" type="file" multiple accept={action==='result'?'image/jpeg,image/png,image/webp':'image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm'} onChange={e=>{onFiles([...e.target.files]);e.target.value='';}}/></label></div><small>До 8 вложений за раз, по 100 МБ. Результат сохранится после загрузки файлов.</small><ul className="ticket-file-list">{files.map((file,i)=><li key={i}><span>{file.name}</span><button type="button" aria-label={'Убрать '+file.name} onClick={()=>onRemove(file)}><X size={15}/></button></li>)}</ul></>}
   {action==='stop'&&<><p>Заявка останется открытой. Остановка отразится в карточке этого лифта.</p><Field label="Причина остановки"><textarea required minLength={5} maxLength={1000} rows={4} value={values.stopReason} onChange={e=>set('stopReason',e.target.value)} placeholder="Что мешает восстановить работу и что требуется"/></Field></>}
   {action==='delay'&&<><Field label="Причина длительного ремонта"><textarea required minLength={5} maxLength={1000} value={values.delayReason} onChange={e=>set('delayReason',e.target.value)}/></Field><Field label="Ожидаемая дата (необязательно)"><input type="date" value={values.expectedDate} onChange={e=>set('expectedDate',e.target.value)}/></Field></>}
   {action==='assign'&&<><Field label="Механик"><select required value={values.assigned} onChange={e=>set('assigned',e.target.value)}><option value="">Выберите механика</option>{eligible.map(t=><option key={t.id} value={t.id}>{t.full_name}</option>)}</select></Field><Field label="Причина переназначения"><textarea required minLength={5} maxLength={1000} value={values.assignReason} onChange={e=>set('assignReason',e.target.value)}/></Field></>}
   {action==='cancel'&&<><p>Заявка, фотографии и история сохранятся.</p>{ticket.priority==='ENTRAPMENT'&&ticket.status!=='DONE'&&<><p>Если люди освобождены, завершите заявку или переведите её в ремонт.</p><label className="ticket-release-check"><input type="checkbox" checked={!!values.falseAlarm} onChange={e=>set('falseAlarm',e.target.checked)}/>Подтверждаю, что вызов ложный</label></>}<Field label="Обязательная причина"><textarea required minLength={5} maxLength={1000} value={values.reason} onChange={e=>set('reason',e.target.value)}/></Field></>}
   {action==='identify'&&<><p>Номер заявки, фотографии и история сохранятся.</p><Field label="Лифт в доме заявки"><select required value={values.elevator} onChange={e=>set('elevator',e.target.value)}><option value="">Выберите лифт</option>{data.elevators.filter(l=>l.active&&l.building===ticket.building).map(l=><option key={l.id} value={l.id}>{l.display_number||l.factory_number||l.inventory_number} · {l.entrance||'—'}</option>)}</select></Field></>}
  </fieldset>
  {error&&<p className="error" role="alert">{error}</p>}
  {action==='correct'&&correctionConflict&&<div className="notice" role="status">
   {correctionConflict.length>0&&<p>Совпали правки: {correctionConflict.join(', ')}. Черновик не изменён. Сверьте эти поля с актуальной карточкой; повторная отправка старой версии заблокирована.</p>}
   <button type="button" disabled={busy} onClick={compareCorrection}>Сверить изменения</button>
  </div>}
  <footer className="form-actions"><button type="button" disabled={busy} onClick={onClose}>Назад к заявке</button><button className={action==='cancel'||action==='stop'?'danger':'primary'} disabled={busy||!valid}>{busy?'Сохранение…':labels[action]}</button></footer>
 </form></Dialog></div>;
}
