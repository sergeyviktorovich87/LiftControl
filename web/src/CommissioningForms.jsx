import React,{useRef,useState} from 'react';
import {Dialog,Field} from './components';
import {MAX_MULTIPART_FILES,MAX_FILE_BYTES} from './uploadLimits';
import {prepareImages,compressImage} from './imageCompression';
const titles={'project':'Новый объект наладки','lift':'Добавить лифт','edit-project':'Редактировать объект','edit-lift':'Редактировать лифт','expense':'Записать расход','expense-request':'Запросить согласование','need':'Добавить препятствие или потребность','extra':'Предложить допработу','request':'Запросить новый лифт','archive':'Архивировать объект'};
const needs=[['OTHER','Прочее'],['WATER','Вода в приямке'],['POWER','Электричество'],['TOOL','Инструмент'],['MATERIAL','Материалы'],['ACCESS','Доступ'],['DOCUMENT','Документы'],['INSTALLATION','Монтажные работы']];
export const needNames=Object.fromEntries(needs);
export default function CommissioningForms({kind,project,user,onClose,onSubmit,busy,error,pending={},initialLift=null,authorization=null}){
 const editProject=kind==='edit-project',editLift=kind==='edit-lift';
 const lift=editLift?project?.lifts.find(item=>item.id===initialLift):null;
 const initial=useRef({
  name:editProject?project.name:'',address:editProject?project.address:'',
  label:lift?.label??'',factory_number:lift?.factory_number??'',
  notes:(editProject?project.notes:lift?.notes)??'',
 });
 const [values,setValues]=useState(pending.values||{...initial.current,amount:authorization?.amount||'',description:authorization?.description||'',personal_funds:true,spent_on:new Intl.DateTimeFormat('sv-SE',{timeZone:user.timezone}).format(new Date()),lift:authorization?String(authorization.lift||''):initialLift?String(initialLift):'',category:'OTHER',blocking:false,price:'0',reason:''}),[receipt,setReceipt]=useState(pending.receipt||null),[locked,setLocked]=useState(!!pending.operation),[photos,setPhotos]=useState([]);
 const operation=useRef(pending.operation||null),attachmentDraft=useRef(null);
 const set=(key,value)=>{attachmentDraft.current=null;setValues(prev=>({...prev,[key]:value}));};
 const input=(key,label,type='text',required=true,maxLength=200)=><Field label={label}><input type={type} value={values[key]} required={required} maxLength={maxLength} {...(type==='number'?{min:key==='amount'?'0.01':'0',step:'0.01'}:{})} onChange={e=>set(key,e.target.value)}/></Field>;
 const text=(key,label,maxLength=2000,required=true)=><Field label={label}><textarea value={values[key]} required={required} maxLength={maxLength} rows={3} onChange={e=>set(key,e.target.value)}/></Field>;
 const addPhotos=event=>{
  const selected=Array.from(event.target.files||[]);
  attachmentDraft.current=null;
  setPhotos(current=>[...current,...selected]);
  event.target.value='';
 };
 const withPhotos=async data=>{
  if(attachmentDraft.current)return attachmentDraft.current;
  const fields={...data,operation_id:crypto.randomUUID()};
  if(!photos.length){attachmentDraft.current=fields;return fields;}
  if(photos.length>MAX_MULTIPART_FILES||photos.some(file=>file.size>MAX_FILE_BYTES))throw Error('До 5 фотографий по 100 МБ.');
  const images=await prepareImages(photos),body=new FormData();
  Object.entries(fields).forEach(([key,value])=>body.append(key,value??''));
  images.forEach(file=>body.append('photos',file));
  attachmentDraft.current=body;
  return body;
 };
 const submit=async event=>{
  event.preventDefault();if(busy)return;
  await onSubmit(async (post,patch)=>{
   const cardFields=keys=>Object.fromEntries(keys.map(key=>[key,values[key].trim()]));
   const changedFields=keys=>Object.fromEntries(Object.entries(cardFields(keys)).filter(([key,value])=>value!==initial.current[key].trim()));
   const objectKeys=['name','address','notes'],liftKeys=['label','factory_number','notes'];
   if(kind==='project')return post('commissioning/',cardFields(objectKeys));
   if(kind==='lift')return post(`commissioning/${project.id}/lifts/`,cardFields(liftKeys));
   if(editProject)return patch(`commissioning/${project.id}/`,changedFields(objectKeys));
   if(editLift)return patch(`commissioning/${project.id}/lifts/${lift.id}/`,changedFields(liftKeys));
   else if(kind==='expense'){
    let saved=operation.current;
    if(!saved){saved={command:{id:crypto.randomUUID(),type:'expense',body:{amount:values.amount,description:values.description.trim(),spent_on:values.spent_on,lift:values.lift?Number(values.lift):null,personal_funds:values.personal_funds,...(authorization?{authorization:authorization.id}:{})}},image:receipt?await compressImage(receipt):null};operation.current=saved;pending.operation=saved;pending.values=values;pending.receipt=receipt;setLocked(true);}
    let body=saved.command;if(saved.image){body=new FormData();body.append('command',JSON.stringify(saved.command));body.append('receipt',saved.image);}
    try{await post(`commissioning/${project.id}/sync/`,body);}catch(e){if(e.status>=400&&e.status<500){operation.current=null;pending.operation=null;setLocked(false);}throw e;}
   }else if(kind==='need')await post(`commissioning/${project.id}/needs/`,await withPhotos({lift:values.lift?Number(values.lift):null,category:values.category,description:values.description.trim(),blocking:values.blocking}));
   else if(kind==='expense-request')await post(`commissioning/${project.id}/expense-requests/`,await withPhotos({lift:values.lift?Number(values.lift):null,amount:values.amount,description:values.description.trim()}));
   else if(kind==='extra')await post(`commissioning/${project.id}/extra-work/`,{lift:values.lift?Number(values.lift):null,description:values.description.trim(),price:values.price});
   else if(kind==='request')await post(`commissioning/${project.id}/lift-requests/`,{label:values.label.trim()});
   else if(kind==='archive')await post(`commissioning/${project.id}/archive/`,{reason:values.reason.trim()});
  });
 };
 return <Dialog confirmChanges={!locked} routeManaged={!!history.state?.commissioning} beforeClose={()=>!busy} title={titles[kind]} onClose={()=>{if(!busy)onClose();}}><form className="comm-form" onSubmit={submit}>
  <fieldset disabled={busy||locked}>
   {(kind==='project'||editProject)&&<>{input('name','Название')}{input('address','Адрес','text',true,300)}{text('notes','Дополнительная информация',2000,false)}</>}
   {(kind==='lift'||editLift)&&<>{input('label','Лифт / обозначение','text',true,150)}{input('factory_number','Заводской номер','text',false,100)}{text('notes','Дополнительная информация',2000,false)}</>}
   {kind==='expense'&&<>{input('amount','Сумма, ₽','number')}{text('description','Описание расхода')}{input('spent_on','Дата расхода','date')}<Field label="Лифт"><select disabled={!!authorization} value={values.lift} onChange={e=>set('lift',e.target.value)}><option value="">Весь объект</option>{project.lifts.filter(l=>l.can_edit).map(l=><option key={l.id} value={l.id}>{l.label}</option>)}</select></Field><label className="comm-checkbox"><input type="checkbox" checked={values.personal_funds??true} onChange={e=>set('personal_funds',e.target.checked)}/>Оплачено своими деньгами</label><Field label="Фото чека"><input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setReceipt(e.target.files?.[0]||null)}/></Field></>}
   {['need','extra','expense-request'].includes(kind)&&<Field label="Относится к"><select value={values.lift} onChange={e=>set('lift',e.target.value)}><option value="">Весь объект</option>{project.lifts.filter(l=>project.can_manage||l.can_edit).map(l=><option key={l.id} value={l.id}>{l.label}</option>)}</select></Field>}
   {kind==='need'&&<><Field label="Категория потребности"><select value={values.category} onChange={e=>set('category',e.target.value)}>{needs.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></Field>{text('description','Что требуется')}<label className="comm-checkbox"><input type="checkbox" checked={values.blocking} onChange={e=>set('blocking',e.target.checked)}/>Блокирует наладку</label></>}
   {kind==='expense-request'&&<>{input('amount','Сумма, ₽','number')}{text('description','Для чего нужен расход',1000)}</>}
   {['need','expense-request'].includes(kind)&&<div className="comm-attachment-controls">
    <Field label="Снять фото"><input type="file" accept="image/*" capture="environment" onChange={addPhotos}/></Field>
    <Field label="Выбрать фотографии"><input type="file" accept="image/*" multiple onChange={addPhotos}/></Field>
    {photos.map((file,index)=><div className="comm-record" key={index}><span>{file.name}</span><button type="button" onClick={()=>{attachmentDraft.current=null;setPhotos(photos.filter((_,i)=>i!==index));}}>Удалить</button></div>)}
   </div>}
   {kind==='extra'&&<>{text('description','Описание допработы')}{input('price','Сумма, ₽','number')}</>}
   {kind==='request'&&input('label','Запрос на новый лифт')}
   {kind==='archive'&&<><p>Объект останется в архиве с историей работ. Изменения будут закрыты.</p>{text('reason','Причина архивации',1000)}</>}
  </fieldset>
  {kind==='expense'&&<small className="muted">Расход и чек доступны вам и руководителю. {locked?'Запрос уже отправлялся. Повтор проверит результат без создания копии.':''}</small>}
  {error&&<p className="error" role="alert">{error}</p>}
  <footer className="form-actions"><button type="button" disabled={busy} onClick={onClose}>Отмена</button><button className={kind==='archive'?'danger':'primary'} disabled={busy}>{busy?'Сохранение…':kind==='expense'&&locked?'Повторить сохранение':titles[kind]==='Новый объект наладки'?'Создать объект':kind==='archive'?'Архивировать':'Сохранить'}</button></footer>
 </form></Dialog>;
}
