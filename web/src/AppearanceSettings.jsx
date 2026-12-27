import React,{useEffect,useState} from 'react';
import {Check,Sun,Moon,Monitor,RotateCcw} from 'lucide-react';
import WallpaperSettings, {WallpaperBackdrop} from './Wallpaper';
import {DEFAULT_APPEARANCE,PALETTES,SEASONS,resolveAppearance,appearanceVariables} from './appearance';
import OrganizationAppearance from './OrganizationAppearance';
export default function AppearanceSettings({user,value,onSave,onNotice,onDefaultsChanged}){
 const [draft,setDraft]=useState(value),[systemDark,setSystemDark]=useState(()=>window.matchMedia('(prefers-color-scheme: dark)').matches);
 const [wallpaperBusy,setWallpaperBusy]=useState(false),[seasonAction,setSeasonAction]=useState(''),[resetAll,setResetAll]=useState(false);
 const inherited=resolveAppearance(user,null);
 useEffect(()=>{setDraft(value);setSeasonAction('');setResetAll(false);},[
  value.mode,value.color,value.font,value.scale,value.density,value.contrast,
  value.wallpaper,value.wallpaperTransparency,value.customWallpaper,value.season,value.seasonMotion,value.seasonInherited,value.holiday,
 ]);
 useEffect(()=>{const media=window.matchMedia('(prefers-color-scheme: dark)'),change=()=>setSystemDark(media.matches);media.addEventListener('change',change);return()=>media.removeEventListener('change',change);},[]);
 const set=(name,v)=>setDraft(old=>({...old,[name]:v}));
 const variables=appearanceVariables(draft,systemDark);
 const apply=event=>{event.preventDefault();if(wallpaperBusy)return;const explicit=resetAll?Object.keys(DEFAULT_APPEARANCE).filter(key=>!Object.is(draft[key],inherited[key])):[];if(seasonAction==='personal'&&!explicit.includes('season'))explicit.push('season');const persisted=onSave(draft,{explicit,reset:resetAll?Object.keys(DEFAULT_APPEARANCE):seasonAction==='inherit'?['season']:[]});setSeasonAction('');setResetAll(false);onNotice(persisted?'Оформление сохранено.':'Оформление применено к текущему сеансу. Браузер не разрешил сохранение.');};
 return <section className="appearance-settings" aria-label="Личные настройки оформления">
  <p className="appearance-identity">Название приложения: <strong>{user.organization}</strong><small>Меняется при выборе организации. Оформление настраивается лично для вас на этом устройстве.</small></p>
  <div className="appearance-grid"><form className="appearance-controls" onSubmit={apply}>
   <fieldset><legend>Тема</legend><div className="appearance-modes">{[['light','Светлая',Sun],['dark','Тёмная',Moon],['auto','Как в системе',Monitor]].map(([id,label,Icon])=><button type="button" key={id} aria-pressed={draft.mode===id} onClick={()=>set('mode',id)}><Icon size={20}/>{label}{draft.mode===id&&<Check size={14}/>}</button>)}</div></fieldset>
   <fieldset><legend>Основной цвет</legend><div className="appearance-colors">{PALETTES.map(([color,label])=><button key={color} type="button" aria-label={'Цвет: '+label} aria-pressed={draft.color===color} style={{background:color}} onClick={()=>set('color',color)}>{draft.color===color&&<Check size={18}/>}</button>)}<label className="appearance-custom">Свой цвет<input type="color" aria-label="Свой цвет" value={draft.color} onChange={e=>set('color',e.target.value)}/></label></div><small>Контраст текста на кнопках подбирается автоматически.</small></fieldset>
   <label className="field">Шрифт<select aria-label="Шрифт интерфейса" value={draft.font} onChange={e=>set('font',e.target.value)}><option value="system">Системный</option><option value="inter">Inter</option><option value="roboto">Roboto</option><option value="pt">PT Sans</option></select></label>
   <label className="appearance-size">Размер текста <output>{draft.scale}%</output><input aria-label="Размер текста" type="range" min="90" max="140" step="5" value={draft.scale} onChange={e=>set('scale',Number(e.target.value))}/><span><small>90%</small><small>100%</small><small>125%</small><small>140%</small></span></label>
   <fieldset><legend>Плотность интерфейса</legend><div className="appearance-density">{[['compact','Компактно'],['normal','Обычно'],['spacious','Просторно']].map(([id,label])=><button key={id} type="button" aria-pressed={draft.density===id} onClick={()=>set('density',id)}>{label}</button>)}</div></fieldset>
   <label className="appearance-contrast"><span>Повышенный контраст</span><input role="switch" type="checkbox" checked={draft.contrast} onChange={e=>set('contrast',e.target.checked)}/></label>
   {user.appearance_defaults_api===1&&<fieldset><legend>Сезон</legend>
     <label className="field">Сезонное оформление<select aria-label="Сезонное оформление" value={seasonAction==='inherit'||!seasonAction&&value.seasonInherited?'organization':draft.season} onChange={e=>{
      const id=e.target.value;setSeasonAction(id==='organization'?'inherit':'personal');set('season',id==='organization'?inherited.season:id);
     }}><option value="organization">По настройкам организации</option>{SEASONS.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
     <label className="appearance-contrast"><span>Движение и праздничные детали</span><input role="switch" type="checkbox" checked={draft.seasonMotion} onChange={e=>set('seasonMotion',e.target.checked)}/></label>
     <small>При системном уменьшении движения эффекты остаются статичными.</small>
   </fieldset>}
   <fieldset><legend>Новый год</legend>
     <label className="appearance-contrast"><span>Новогоднее оформление</span><input role="switch" type="checkbox" checked={draft.holiday!==false} onChange={e=>set('holiday',e.target.checked)}/></label>
     <small>Автоматически с 20 декабря по 14 января. Снег и Дед Мороз не мешают рабочим уведомлениям. Настройка личная.</small>
   </fieldset>
   <WallpaperSettings draft={draft} setDraft={setDraft} busy={wallpaperBusy} onBusy={setWallpaperBusy}/>
   <div className="appearance-actions"><button className="primary" type="submit" disabled={wallpaperBusy}>Применить</button><button type="button" disabled={wallpaperBusy} onClick={()=>{setDraft(inherited);setResetAll(true);setSeasonAction('inherit');}}><RotateCcw size={16}/>Сбросить</button></div>
  </form>
  <div className="appearance-preview-wrap"><h3>Предпросмотр</h3><div className="appearance-preview" data-appearance-preview style={{...variables,fontFamily:variables['--ui-font-family'],color:'var(--text)',background:'var(--bg)'}}>
   <header><span className="appearance-mark">{user.organization?.trim().slice(0,1)||'О'}</span><b>{user.organization}</b></header>
   <div className="appearance-preview-body"><WallpaperBackdrop value={draft}/><div className="appearance-preview-heading"><h3>Заявки</h3><button type="button" tabIndex={-1} className="primary">+ Новая</button></div>
   <article className="appearance-example urgent"><div><b>50 лет Октября, 265</b><span className="appearance-alarm">Застревание</span></div><p>Подъезд 2 · лифт № 1</p><p>Люди в кабине</p><small>Исполнитель: С. Николаи</small><span className="appearance-progress">В работе</span></article>
   <article className="appearance-example"><b>Игнатьевское шоссе, 14</b><p>Подъезд 1 · лифт № 2</p><p>Не закрываются двери</p><small>Исполнитель: В. Шатравка</small></article>
   </div></div><small>Пример на демонстрационных данных. Изменения применяются после сохранения.</small></div>
  </div>
  {user.is_superuser&&user.appearance_defaults_api===1&&<OrganizationAppearance key={user.organization_id} user={user} onSaved={onDefaultsChanged} onNotice={onNotice}/>}
 </section>;
}
