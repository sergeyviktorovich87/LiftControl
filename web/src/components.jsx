import {lockBodyScroll} from './scrollLock';
import {entranceLabel} from './LiftDocuments';
import {MAX_FILE_BYTES} from './uploadLimits.js';
import React,{useEffect,useId,useRef,useState} from 'react';
import {X,ArrowLeft,Plus,Trash2,ImagePlus,ChevronDown} from 'lucide-react';
import useBackLayer,{backNavigation} from './useBackLayer';
import {api,PREVIEW} from './api';
export const statusNames={NEW:'Новая',ASSIGNED:'Назначена',IN_PROGRESS:'В работе',REPAIR:'В ремонте',STOPPED:'Лифт остановлен',LONG_REPAIR:'Длительный ремонт',DONE:'Выполнена',CANCELED:'Отменена',APPROVED:'Согласована',ORDERED:'Заказана',RECEIVED:'Получена',ISSUED:'Выдана'};
export function ticketDisplayStatus(ticket) {
 return ticket.in_repair&&ticket.priority!=='ENTRAPMENT'&&['NEW','IN_PROGRESS'].includes(ticket.status)
  ?'REPAIR':ticket.status;
}
export function Badge({value,children}){return <span className={'badge '+(value||'')}>{children||statusNames[value]||value}</span>;}
export function Field({label,children,...props}){
 const labelId=useId(),control=children||<input {...props}/>;
 const labelled=React.isValidElement(control)&&['input','select','textarea'].includes(control.type)&&!control.props['aria-label']&&!control.props['aria-labelledby']
  ?React.cloneElement(control,{'aria-labelledby':labelId}):control;
 return <label className="field"><span id={labelId}>{label}</span>{labelled}</label>;
}
const controlValue = element => element.type==='file' ? [...(element.files||[])].map(file=>file.name+':'+file.size).join('|') : ['checkbox','radio'].includes(element.type) ? element.checked : element.value;
export function Dialog({title,children,onClose,wide=false,footer,backLabel='Назад',backIconOnly=false,hidden=false,className='',routeManaged=false,beforeClose,confirmChanges=true,hasUnsavedChanges}){
 const ref=useRef(),baseline=useRef(new Map()),touched=useRef(new Set()),latest=useRef({beforeClose});latest.current={beforeClose};
 const remember=element=>{if(element.matches?.('input,select,textarea')&&element.closest('[role="dialog"]')===ref.current&&!baseline.current.has(element))baseline.current.set(element,controlValue(element));};
 const canLeave=()=>{
   if(latest.current.beforeClose?.()===false)return false;
   const dirty=Boolean(hasUnsavedChanges?.())||confirmChanges&&[...baseline.current].some(([element,value])=>touched.current.has(element)&&element.isConnected&&element.closest('[role="dialog"]')===ref.current&&element.closest('form')&&controlValue(element)!==value);
   return !dirty||window.confirm('Есть несохранённые изменения. Выйти без сохранения?');
 };
 const navigation=useBackLayer(routeManaged?()=>{}:onClose,canLeave,{reuseCurrent:routeManaged});
 useEffect(()=>{const prev=document.activeElement;const unlock=lockBodyScroll();ref.current?.querySelectorAll('input,select,textarea').forEach(remember);ref.current?.querySelector('button')?.focus({preventScroll:true});return()=>{unlock();if(prev?.isConnected)prev.focus({preventScroll:true});};},[]);
 return <div hidden={hidden} className={'overlay '+className} onMouseDown={e=>{if(e.target===e.currentTarget&&navigation.isTop())navigation.back();}}><section ref={ref} className={'dialog '+(wide?'wide':'')} role="dialog" aria-modal="true" aria-label={title} onFocusCapture={e=>remember(e.target)} onChangeCapture={e=>touched.current.add(e.target)} onInputCapture={e=>touched.current.add(e.target)} onKeyDown={e=>{if(!navigation.isTop()&&[...document.querySelectorAll('[role=dialog]')].filter(element=>element.getClientRects().length).at(-1)!==ref.current)return;if(e.key==='Escape'){e.preventDefault();e.stopPropagation();navigation.back();}if(e.key==='Tab'){const els=[...ref.current.querySelectorAll('button,input,select,textarea,a')].filter(x=>!x.disabled&&x.getClientRects().length);const first=els[0],last=els.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}}}><header><button type="button" className="dialog-back" onClick={navigation.back} aria-label={backIconOnly?backLabel:'Назад: '+backLabel} title={backIconOnly?backLabel:undefined}><ArrowLeft size={21}/>{!backIconOnly&&<span>{backLabel}</span>}</button><h2>{title}</h2><button type="button" className="icon-button" onClick={navigation.back} aria-label="Закрыть"><X size={22}/></button></header><div className="dialog-content">{children}</div>{footer}</section></div>;
}
const addressSearch=text=>text.toLocaleLowerCase('ru').replace(/[^а-яёa-z0-9]/gi,'');
export function AddressPicker({buildings,value,onChange,disabled=false,label='Дом',preserveSelection=false}) {
 const listId=useId(), input=useRef(null), results=useRef(null);
 const [draft,setDraft]=useState(null),[open,setOpen]=useState(false),[active,setActive]=useState(-1);
 const counts=new Map();
 for(const row of buildings)counts.set(row.address,(counts.get(row.address)||0)+1);
 const display=row=>counts.get(row.address)>1?row.address+' · '+row.name+' #'+row.id:row.address;
 const selected=buildings.find(row=>row.id===Number(value));
 const query=draft??(selected?display(selected):'');
 const terms=(draft??'').split(/\s+/).map(addressSearch).filter(Boolean);
 const suggestions=buildings.filter(row=>{
   const address=addressSearch(display(row));
   return terms.every(term=>address.includes(term));
 });
 const expanded=open&&!disabled;
 const activeRow=expanded?suggestions[active]:null;
 const optionId=row=>listId+'-'+row.id;
 useEffect(()=>{
   input.current.setCustomValidity(query&&(!selected||query!==display(selected))?'Выберите адрес из предложенных.':'');
 },[query,selected]);
 useEffect(()=>{
   if(!expanded)return;
   const viewport=window.visualViewport;
   const reveal=()=>{
     const first=results.current?.firstElementChild;
     const field=input.current;
     if(!first||document.activeElement!==field)return;
     const dialog=field.closest('.dialog-content');
     if(!dialog)return;
     const fieldTop=field.getBoundingClientRect().top;
     const container=dialog.getBoundingClientRect();
     const bottom=Math.min(container.bottom,viewport?viewport.offsetTop+viewport.height:window.innerHeight);
     if(first.getBoundingClientRect().bottom>bottom&&fieldTop>container.top)
       dialog.scrollTop+=Math.min(first.getBoundingClientRect().bottom-bottom,fieldTop-container.top);
   };
   const frame=requestAnimationFrame(reveal);
   viewport?.addEventListener('resize',reveal);
   return()=>{cancelAnimationFrame(frame);viewport?.removeEventListener('resize',reveal);};
 },[expanded]);
 const close=()=>{setOpen(false);setActive(-1);};
 const choose=row=>{
   setDraft(null);
   if(row.id!==Number(value))onChange(row.id);
   close();
   input.current.blur();
 };
 const onKeyDown=event=>{
   if(event.key==='Escape'&&expanded){
     event.preventDefault();event.stopPropagation();close();
   }else if(event.key==='ArrowDown'||event.key==='ArrowUp'){
     event.preventDefault();
     setOpen(true);
     if(!suggestions.length)return;
     const next=event.key==='ArrowDown'?Math.min(active+1,suggestions.length-1):active<0?suggestions.length-1:Math.max(0,active-1);
     setActive(next);
     requestAnimationFrame(()=>document.getElementById(optionId(suggestions[next]))?.scrollIntoView({block:'nearest'}));
   }else if(event.key==='Enter'&&expanded&&activeRow){
     event.preventDefault();
     choose(activeRow);
   }
 };
 return <div className="address-picker">
   <div className="address-picker-field">
     <Field label={label}>
       <input ref={input} role="combobox" aria-expanded={expanded} aria-controls={expanded?listId:undefined}
         aria-autocomplete="list" aria-activedescendant={activeRow?optionId(activeRow):undefined}
         required autoComplete="off" spellCheck={false} disabled={disabled} value={query}
         placeholder="Начните вводить адрес" onFocus={()=>setOpen(true)} onBlur={close} onKeyDown={onKeyDown}
         onChange={event=>{
           const text=event.currentTarget.value;
           const exact=buildings.find(row=>display(row)===text);
           setDraft(exact?null:text);
           setOpen(!exact);
           setActive(-1);
           if((exact||!preserveSelection)&&(exact?.id??'')!==(selected?.id??''))onChange(exact?.id??'');
         }}/>
     </Field>
     <button type="button" className="address-picker-toggle" aria-label="Показать адреса" aria-expanded={expanded}
       disabled={disabled} tabIndex={-1} onMouseDown={event=>event.preventDefault()} onClick={()=>{
         if(expanded)close();else{input.current.focus();setOpen(true);}
       }}><ChevronDown size={19}/></button>
   </div>
   {expanded&&<div className="address-picker-results">
     <ul ref={results} id={listId} role="listbox" aria-label="Подходящие адреса" onMouseDown={event=>event.preventDefault()}>
       {suggestions.map(row=><li key={row.id} id={optionId(row)} role="option"
         aria-selected={row.id===selected?.id} data-active={row===activeRow} onClick={()=>choose(row)}>{display(row)}</li>)}
     </ul>
     {!suggestions.length&&<p role="status">Адреса не найдены</p>}
   </div>}
 </div>;
}

export function LocationFields({data,value,onChange,disabled=false}){
 const initial=data.elevators.find(e=>e.id===Number(value))?.building||'';
 const [building,setBuilding]=useState(initial),[query,setQuery]=useState('');
 const matches=b=>b.id===Number(building)||b.address.toLocaleLowerCase('ru').includes(query.trim().toLocaleLowerCase('ru'));
 return <><Field label="Поиск адреса"><input type="search" value={query} disabled={disabled} placeholder="Улица или номер дома" onChange={e=>setQuery(e.target.value)}/></Field><Field label="Адрес"><select required value={building} disabled={disabled} onChange={e=>{setBuilding(e.target.value);onChange('');}}><option value="">Выберите дом из списка</option>{data.buildings.filter(matches).map(b=><option key={b.id} value={b.id}>{b.address}</option>)}</select></Field><Field label="Лифт"><select required disabled={!building||disabled} value={value||''} onChange={e=>onChange(Number(e.target.value))}><option value="">Выберите лифт</option>{data.elevators.filter(e=>e.active&&e.building===Number(building)).map(e=><option key={e.id} value={e.id}>{entranceLabel(e)} · {e.factory_number||('Учётный '+(e.inventory_number||e.id))} · {e.model||'модель не указана'}{e.capacity_kg?' · '+e.capacity_kg+' кг':''}</option>)}</select></Field></>;
}
export function Editor({type,item={},data,user,onClose,onSaved,onDiscuss}) {
 const titles={tickets:item.id?'Заявка #'+item.id:'Новая заявка',parts:item.id?'Заявка на запчасть #'+item.id:'Запросить запчасть',maintenance:item.id?'Работа по ТО':'Запланировать работу по ТО',documents:item.id?'Редактировать документ':'Добавить документ',buildings:item.id?'Изменить дом':'Добавить дом',elevators:item.id?'Изменить лифт':'Добавить лифт',technicians:item.id?'Изменить сотрудника':'Добавить сотрудника'};
 const [form,setForm]=useState({...{status:'NEW',priority:'NORMAL',quantity:1,kind:'TO1',planned_date:new Date().toLocaleDateString('en-CA',{timeZone:user.timezone}),manufacturer:'',model:'',title:'',part:'',repair:'',notes:'',description:'',assigned_to:user.technician||'',technician:user.technician||'',elevator:'',active:true},...item});
 const partManager=user.can_manage_part_requests??user.can_manage;
 const readonly=!!item.id&&(type==='parts'
  ? !partManager&&(item.requested_by!==user.id||item.status!=='NEW')
  : !user.can_manage&&((type==='tickets'&&item.assigned_to!==user.technician)||(type==='maintenance'&&item.technician!==user.technician)));
 const [photos,setPhotos]=useState(item.photos||[]),[files,setFiles]=useState([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [linkPartToLift,setLinkPartToLift]=useState(!!item.elevator);
 const savedPartId=useRef(item.id||null);
 const set=(name,value)=>setForm(f=>({...f,[name]:value}));
 const input=(name,label,extra={})=><Field label={label} value={form[name]??''} onChange={e=>set(name,e.target.value)} {...extra}/>;
 const textarea=(name,label,required=false)=><Field label={label}><textarea value={form[name]||''} required={required} disabled={readonly||(name==='description'&&!!item.id&&!user.can_manage)} maxLength={name==='repair'?4000:2000} onChange={e=>set(name,e.target.value)}/></Field>;
 const people=(name,label)=><Field label={label}><select value={form[name]||''} onChange={e=>set(name,e.target.value?Number(e.target.value):null)} disabled={!user.can_manage}><option value="">Не назначен</option>{data.technicians.filter(t=>t.active).map(p=><option value={p.id} key={p.id}>{p.full_name}</option>)}</select></Field>;
 const keys={technicians:['full_name','phone','role','active'],tickets:['elevator','title','description','priority','status','assigned_to','repair'],parts:['elevator','part','quantity','notes','status'],maintenance:['elevator','technician','kind','planned_date','notes','completed_at'],buildings:['name','address','street','house','management_company','contact_name','contact_phone'],elevators:['building','factory_number','manufacturer','model','entrance','entrance_kind','floors','capacity_kg','active','assigned_technician','inventory_number','inventory_number_missing','building_floors','documentation_tags','notes'],documents:['title','manufacturer','model','documentation_tags']};
 const save=async e=>{e.preventDefault();setBusy(true);setError('');let persisted=false;try{let body=Object.fromEntries(keys[type].filter(k=>form[k]!==undefined).map(k=>[k,form[k]]));for(const k of ['quantity','floors','building_floors','capacity_kg','building'])if(body[k]!==undefined)body[k]=body[k]===''?null:Number(body[k]);if(type==='parts'){body.elevator=linkPartToLift?form.elevator:null;if(!partManager)delete body.status;}if(type==='buildings'&&!body.address)body.address=[form.street,form.house].filter(Boolean).join(', ');if(type==='tickets'&&item.id&&!user.can_manage)body={status:form.status,repair:form.repair};if(type==='maintenance'){body.technician=body.technician||null;if(item.id&&!user.can_manage)body={notes:form.notes,completed_at:form.completed_at};}if(type==='documents'){const fd=new FormData();for(const [k,v]of Object.entries(body))fd.append(k,v??'');if(files[0])fd.append('file',files[0]);if(item.updated_at)fd.append('expected_updated_at',item.updated_at);body=fd;}const currentId=type==='parts'?savedPartId.current:item.id;const saved=await api(type+'/'+(currentId?currentId+'/':''),{method:currentId?'PATCH':'POST',body});if(type==='parts')savedPartId.current=saved.id;persisted=true;if(type==='tickets')for(const file of files){const fd=new FormData();fd.append('file',file);await api('tickets/'+saved.id+'/photos/',{method:'POST',body:fd});}if(type==='parts')for(const file of files){const fd=new FormData();fd.append('file',file);await api('parts/'+saved.id+'/photos/',{method:'POST',body:fd});setFiles(current=>current.filter(x=>x!==file));}await onSaved();onClose();}catch(err){setError((persisted?'Запись сохранена, но не все фотографии загружены. Закройте окно и проверьте вложения. ':'')+err.message);}finally{setBusy(false);}};
 return <Dialog title={titles[type]} beforeClose={()=>!busy} onClose={onClose} wide><form onSubmit={save}><fieldset disabled={readonly} className="form-grid editor-fields">
 {type==='parts'&&<label className="span-all"><input type="checkbox" checked={linkPartToLift} disabled={!!item.id&&['ORDERED','RECEIVED','ISSUED'].includes(item.status)} onChange={e=>{setLinkPartToLift(e.target.checked);set('elevator','');}}/> Привязать к лифту <small>Необязательно — можно заказать запчасть для склада или общих работ.</small></label>}
 {(['tickets','maintenance'].includes(type)||type==='parts'&&linkPartToLift)&&<LocationFields data={data} value={form.elevator} onChange={v=>set('elevator',v)} disabled={type==='tickets'&&!!item.id&&!user.can_manage}/>}
 {type==='tickets'&&<>{input('title','Неисправность',{required:true,maxLength:200,disabled:!!item.id&&!user.can_manage})}{people('assigned_to','Исполнитель')}<Field label="Статус"><select value={form.status} onChange={e=>set('status',e.target.value)}>{['NEW','ASSIGNED','IN_PROGRESS','DONE','CANCELED'].map(s=><option value={s} key={s}>{statusNames[s]}</option>)}</select></Field><Field label="Приоритет"><select value={form.priority} disabled={!!item.id&&!user.can_manage} onChange={e=>set('priority',e.target.value)}>{[['NORMAL','Обычный'],['HIGH','Высокий'],['EMERGENCY','Аварийный'],['ENTRAPMENT','Застревание'],['LOW','Низкий']].map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></Field><div className="span-all">{textarea('description','Описание обращения')}</div><div className="span-all">{textarea('repair','Выполненные работы / результат ремонта',form.status==='DONE')}<small>При завершении укажите выполненные работы и исполнителя.</small></div><div className="span-all"><strong>Фотографии ремонта</strong><div className="photos">{photos.map(p=><figure key={p.id}><a href={p.url} target="_blank" rel="noreferrer"><img src={p.url} alt="Фотография ремонта"/></a><button type="button" aria-label="Удалить фото" className="icon-button" disabled={busy} onClick={async()=>{try{await api(`tickets/${item.id}/photos/${p.id}/`,{method:'DELETE'});setPhotos(x=>x.filter(q=>q.id!==p.id));}catch(e){setError(e.message);}}}><Trash2 size={16}/></button></figure>)}</div><label className="upload"><ImagePlus size={21}/><span>Прикрепить фото · {files.length} выбрано</span><input type="file" accept="image/jpeg,image/png,image/webp" multiple aria-label="Фотографии ремонта" onChange={e=>{const next=[...e.target.files];if(next.length+photos.length>8||next.some(f=>f.size>MAX_FILE_BYTES)){setError('До 8 фото по 100 МБ.');e.target.value='';setFiles([]);}else{setFiles(next);setError('');}}}/></label><small>{PREVIEW?'В макете фотографии хранятся до перезагрузки.':'Фотографии сохраняются на сервере с доступом сотрудникам организации.'} JPEG, PNG, WebP.</small></div></>}
 {type==='parts'&&<>{input('part','Нужная запчасть',{required:true,maxLength:250,disabled:!!item.id&&['ORDERED','RECEIVED','ISSUED'].includes(item.status)})}{input('quantity','Количество',{type:'number',min:1,max:32767,required:true,disabled:!!item.id&&['ORDERED','RECEIVED','ISSUED'].includes(item.status)})}{partManager?<Field label="Статус"><select value={form.status} onChange={e=>set('status',e.target.value)}>{['NEW','APPROVED','ORDERED','RECEIVED','ISSUED','CANCELED'].map(s=><option key={s} value={s}>{statusNames[s]}</option>)}</select></Field>:item.id&&<div className="field"><span>Статус</span><Badge value={item.status}/></div>}<div className="span-all">{textarea('notes','Артикул, размеры и примечание')}</div><div className="span-all"><strong>Фотографии запчасти</strong><div className="photos">{photos.map(p=><figure key={p.id}><a href={p.url} target="_blank" rel="noreferrer"><img src={p.url} alt={p.name||'Маркировка запчасти'}/></a>{(form.status==='NEW'||form.status==='APPROVED')&&<button type="button" aria-label="Удалить фото" className="icon-button" disabled={busy||!item.can_edit} onClick={async()=>{try{await api('parts/'+item.id+'/photos/'+p.id+'/',{method:'DELETE'});setPhotos(a=>a.filter(x=>x.id!==p.id));await onSaved();}catch(e){setError(e.message);}}}><Trash2 size={16}/></button>}</figure>)}</div>{(!item.id||item.can_edit)&&!['ORDERED','RECEIVED','ISSUED'].includes(form.status)&&<label className="upload"><ImagePlus size={21}/><span>Добавить фото · {files.length} выбрано</span><input type="file" accept="image/jpeg,image/png,image/webp" multiple aria-label="Фотографии запчасти" onChange={e=>{const next=[...e.target.files];e.target.value='';if(next.length+photos.length>8||next.some(f=>f.size>MAX_FILE_BYTES)){setError('Не более 8 фотографий по 100 МБ.');setFiles([]);}else{setFiles(next);setError('');}}}/></label>}<small>Снимайте маркировку крупно. Изменение согласованного заказа требует повторного согласования; заказанные позиции нельзя переписывать.</small>{item.id&&onDiscuss&&<p><button type="button" onClick={()=>onDiscuss(item)}>Обсудить в чате</button></p>}</div></>}
 {type==='maintenance'&&<>{people('technician','Исполнитель')}<Field label="Вид работы"><select value={form.kind} onChange={e=>set('kind',e.target.value)}>{[['TO1','ТО-1'],['TO2','ТО-2'],['REPAIR','Ремонт'],['INSPECTION','Осмотр']].map(([v,n])=><option value={v} key={v}>{n}</option>)}</select></Field>{input('planned_date','Плановая дата',{type:'date',required:true})}<Field label="Выполнение"><select value={form.completed_at?'done':'planned'} onChange={e=>set('completed_at',e.target.value==='done'?new Date().toISOString():null)}><option value="planned">Запланировано</option><option value="done">Выполнено</option></select></Field><div className="span-all">{textarea('notes','Выполненные работы и замечания',!!form.completed_at)}</div></>}
 {type==='documents'&&<>{input('title','Название документа',{required:true,maxLength:200})}{input('manufacturer','Производитель',{required:!form.documentation_tags?.trim(),maxLength:150})}{input('model','Модель (пусто — все модели производителя)',{maxLength:150})}{input('documentation_tags','Теги подбора через запятую',{maxLength:640})}<Field label="Файл документа"><input type="file" required={!item.id} onChange={e=>setFiles([...e.target.files])}/></Field><p className="span-all muted">Лифт должен содержать все теги документа. Без тегов действует подбор по производителю и модели.</p></>}
 {type==='buildings'&&<>{input('name','Название',{required:true,maxLength:200})}{input('street','Улица',{maxLength:200})}{input('house','Номер дома',{maxLength:50})}<Field label="Адрес"><input required value={form.address||[form.street,form.house].filter(Boolean).join(', ')} onChange={e=>set('address',e.target.value)} onBlur={e=>set('address',e.target.value)}/></Field>{input('management_company','Управляющая организация',{maxLength:200})}{input('contact_name','Контактное лицо',{maxLength:150})}{input('contact_phone','Телефон',{maxLength:50})}</>}
 {type==='technicians'&&<>{input('full_name','ФИО',{required:true,maxLength:200})}{input('phone','Телефон',{maxLength:50})}<Field label="Профессия"><select value={form.role||'MECHANIC'} onChange={e=>set('role',e.target.value)}>{[['MECHANIC','Механик'],['ADJUSTER','Наладчик'],['DISPATCHER','Диспетчер'],['ENGINEER','Инженер']].map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></Field><Field label="Статус сотрудника"><select value={String(form.active)} onChange={e=>set('active',e.target.value==='true')}><option value="true">Работает</option><option value="false">Неактивен</option></select></Field><p className="notice span-all">Доступ к системе и роль в организации выдаются отдельно приглашением в настройках.</p></>}
 {type==='elevators'&&<><AddressPicker buildings={data.buildings} value={form.building} onChange={value=>set('building',value)}/>{input('factory_number','Заводской номер (если известен)')}{input('inventory_number','Учётный номер',{maxLength:100,disabled:!!form.inventory_number_missing})}<label><input type="checkbox" checked={!!form.inventory_number_missing} onChange={e=>set('inventory_number_missing',e.target.checked)}/> Учётного номера нет</label>{input('manufacturer','Производитель')}{input('model','Модель')}<Field label="Обозначение лифта"><select value={form.entrance_kind||'ENTRANCE'} onChange={e=>set('entrance_kind',e.target.value)}><option value="ENTRANCE">Подъезд</option><option value="LIFT">Номер лифта</option></select></Field>{input('entrance',form.entrance_kind==='LIFT'?'Номер лифта':'Подъезд',{maxLength:50})}{input('floors','Остановок (если известно)',{type:'number',min:1,max:32767})}{input('building_floors','Этажность здания',{type:'number',min:1,max:32767})}{input('documentation_tags','Теги документации через запятую',{maxLength:640})}{input('capacity_kg','Грузоподъёмность, кг',{type:'number',min:1})}{people('assigned_technician','Ответственный механик')}<div className="span-all">{textarea('notes','Примечания')}</div></>}
 </fieldset>{readonly&&<p className="notice">{type==='parts'?'Запрос доступен для просмотра. Статус меняет администратор.':'Доступен просмотр. Изменять эту запись может её исполнитель или руководитель.'}</p>}{error&&<p role="alert" className="error">{error}</p>}<footer className="form-actions"><button type="button" onClick={()=>backNavigation.back()}>Отмена</button><button className="primary" disabled={busy||readonly}>{busy?'Сохранение…':'Сохранить'}</button></footer></form></Dialog>;
}

