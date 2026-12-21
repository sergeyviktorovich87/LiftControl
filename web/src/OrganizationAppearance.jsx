import React,{useEffect,useState} from 'react';
import {api} from './api';
import {DEFAULT_APPEARANCE,SEASONS,appearanceVariables,normalizeAppearance} from './appearance';
import {WallpaperBackdrop} from './Wallpaper';

const fields=[
 ['season','Сезон',SEASONS],
 ['mode','Тема',[['light','Светлая'],['dark','Тёмная'],['auto','Как в системе']]],
 ['color','Основной цвет'],
 ['font','Шрифт',[['system','Системный'],['inter','Inter'],['roboto','Roboto'],['pt','PT Sans']]],
 ['scale','Размер текста'],
 ['density','Плотность',[['compact','Компактно'],['normal','Обычно'],['spacious','Просторно']]],
 ['wallpaper','Фон',[['none','Без фона'],['city','Набережная'],['river','Река и сопки'],['deer','Косуля у воды']]],
 ['wallpaperTransparency','Прозрачность фона'],
 ['contrast','Повышенный контраст',[[false,'Выключен'],[true,'Включён']]],
];

export default function OrganizationAppearance({user,onSaved,onNotice}){
 const [target,setTarget]=useState(String(user.organization_id)),[selected,setSelected]=useState({});
 const [values,setValues]=useState({}),[replace,setReplace]=useState(false),[preview,setPreview]=useState(null);
 const [revisions,setRevisions]=useState(null),[base,setBase]=useState({}),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [reload,setReload]=useState(0);
 useEffect(()=>{
  if(!target)return;
  const controller=new AbortController();
  setRevisions(null);setPreview(null);setError('');setSelected({});setReplace(false);
  const scope=target==='all'?'appearance-defaults/?scope=all':'appearance-defaults/';
  api(scope,{signal:controller.signal,organization:target==='all'?user.organization_id:Number(target)}).then(data=>{
   if(controller.signal.aborted)return;
   setRevisions(target==='all'?data.revisions:{[String(data.organization_id)]:data.generation});
   setBase(target==='all'?{}:data.values);setValues(data.values||{});
  }).catch(e=>{if(!controller.signal.aborted)setError(e.message);});
  return()=>controller.abort();
 },[target,reload,user.organization_id]);
 const update=(name,value)=>{setValues(previous=>({...previous,[name]:value}));setPreview(null);};
 const checked=(name,enabled)=>{setSelected(previous=>({...previous,[name]:enabled}));setPreview(null);};
 const changes=Object.fromEntries(fields.filter(([name])=>selected[name]).map(([name])=>[name,Object.hasOwn(values,name)?values[name]:DEFAULT_APPEARANCE[name]]));
 const invalid=Object.entries(changes).some(([k,v])=>v!==null&&(
  k==='scale'&&(!Number.isInteger(v)||v<90||v>140)
  ||k==='wallpaperTransparency'&&(!Number.isInteger(v)||v<75||v>100)
 ));
 const title=target==='all'?'Все текущие организации':user.organizations?.find(o=>String(o.id)===target)?.name||user.organization;
 const list=user.organizations?.length?user.organizations:[{id:user.organization_id,name:user.organization}];
 const submit=()=>{
  if(!preview||busy||!revisions||invalid||!Object.keys(changes).length)return;
  setBusy(true);setError('');
  api('appearance-defaults/',{method:'PATCH',organization:user.organization_id,body:{
   scope:target==='all'?'all':'organization',...(target==='all'?{}:{organization_id:Number(target)}),
   values:changes,replace_personal:replace,confirm_replace:replace,expected_revisions:revisions,
  }}).then(result=>{
   setPreview(null);setReload(n=>n+1);onSaved?.();
   onNotice?.(result.organizations_updated?'Общий стиль сохранён.':'Значения уже совпадают.');
  }).catch(e=>{setError(e.message);setPreview(null);if(e.status===409)setRevisions(null);}).finally(()=>setBusy(false));
 };
 const effective=normalizeAppearance({...base,...Object.fromEntries(Object.entries(changes).map(([k,v])=>[k,v??DEFAULT_APPEARANCE[k]]))});
 const vars=appearanceVariables(effective,window.matchMedia('(prefers-color-scheme: dark)').matches);
 return <section className="panel settings-panel" aria-label="Общий стиль организаций">
  <h3>Оформление по умолчанию</h3>
  <p>Личный выбор сотрудников сохраняется, пока не подтверждена его замена.</p>
  <fieldset disabled={busy}>
   <label className="field">Область применения<select value={target} onChange={event=>{setRevisions(null);setPreview(null);setTarget(event.target.value);}}>
    {list.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}<option value="all">Все текущие организации</option>
   </select></label>
   {!revisions&&!error&&<p role="status">Загружаем настройки…</p>}
   {revisions&&fields.map(([name,label,options])=>{
    const value=Object.hasOwn(values,name)?values[name]:DEFAULT_APPEARANCE[name];
    const toggle=event=>checked(name,event.target.checked);
    return <div key={name}>
     <label><input type="checkbox" checked={!!selected[name]} onChange={toggle}/> {label}</label>
     {selected[name]&&<div className="setting-row">
      {options?<select aria-label={'Значение: '+label} value={value===null?'':String(value)} onChange={e=>{
       const choice=e.target.value;update(name,choice===''?null:options.find(([id])=>String(id)===choice)?.[0]);
      }}><option value="">Не задавать общее значение</option>{options.map(([id,text])=><option key={String(id)} value={String(id)}>{text}</option>)}</select>
      :<><input aria-label={'Значение: '+label} disabled={value===null} type={name==='color'?'color':'number'} value={value??DEFAULT_APPEARANCE[name]}
       min={name==='scale'?90:75} max={name==='scale'?140:100}
       onChange={e=>update(name,name==='color'?e.target.value:e.target.valueAsNumber)}/>
       <button type="button" onClick={()=>update(name,value===null?DEFAULT_APPEARANCE[name]:null)}>{value===null?'Задать значение':'Не задавать общее значение'}</button></>}
     </div>}
    </div>;
   })}
   {revisions&&<div><label><input type="checkbox" checked={replace} onChange={e=>{setReplace(e.target.checked);setPreview(null);}}/> Заменить личный выбор только для выбранных настроек</label>
    <p>Системное уменьшение движения всегда сохраняется.</p>
    {invalid&&<p role="alert">Введите целое число в пределах указанных значений.</p>}
    <button type="button" disabled={invalid||!Object.keys(changes).length} onClick={()=>setPreview(true)}>Предпросмотр изменений</button></div>}
  </fieldset>
  {error&&<p role="alert">{error}</p>}
  {error&&!revisions&&<button type="button" onClick={()=>setReload(n=>n+1)}>Обновить настройки</button>}
  {preview&&<section aria-label="Подтверждение общих настроек">
   <h4>{replace?'Подтвердите замену личного выбора':'Проверьте настройки по умолчанию'}</h4>
   <p>{title}. Будут затронуты только выбранные настройки.</p>
   <ul>{fields.filter(([key])=>Object.hasOwn(changes,key)).map(([key,label,options])=>{
    const value=changes[key];
    return <li key={key}>{label}: {value===null?'без общего значения':options?.find(([id])=>id===value)?.[1]??value}</li>;
   })}</ul>
   <div className="appearance-preview" style={{...vars,fontFamily:vars['--ui-font-family'],background:'var(--bg)',color:'var(--text)'}}>
    <div className="appearance-preview-body"><WallpaperBackdrop value={effective}/><article className="appearance-example">
     <b>Дежурный механик</b><p>Смена активна. Главная · {SEASONS.find(([id])=>id===effective.season)?.[1]}</p>
    </article></div>
   </div>
   <button className="primary" type="button" disabled={busy} onClick={submit}>{replace?'Подтвердить замену выбранных настроек':'Сохранить по умолчанию'}</button>
   <button type="button" disabled={busy} onClick={()=>setPreview(null)}>Отмена</button>
  </section>}
 </section>;
}
