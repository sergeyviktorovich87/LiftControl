import React,{useEffect,useState} from 'react';
import {Check,Sun,Moon,Monitor,RotateCcw} from 'lucide-react';
import WallpaperSettings, {WallpaperBackdrop} from './Wallpaper';
import {DEFAULT_APPEARANCE,PALETTES,appearanceVariables} from './appearance';
const orientationMessages={
 pending:'Проверяем блокировку поворота.',
 'needs-fullscreen':'Для блокировки откройте приложение на весь экран.',
 'fullscreen-denied':'Браузер не открыл полноэкранный режим.',
 ignored:'Устройство продолжает поворачивать экран. Отключите автоповорот в системной шторке.',
 unavailable:'Блокировка на этом экране недоступна. Отключите автоповорот в системной шторке.',
 locked:'Вертикальное положение зафиксировано.',
};
export default function AppearanceSettings({user,value,onSave,screenOrientation,onNotice}){
 const [draft,setDraft]=useState(value),[systemDark,setSystemDark]=useState(()=>window.matchMedia('(prefers-color-scheme: dark)').matches);
 const [wallpaperBusy,setWallpaperBusy]=useState(false);
 useEffect(()=>setDraft(value),[
  value.mode,value.color,value.font,value.scale,value.density,value.contrast,
  value.wallpaper,value.wallpaperTransparency,value.customWallpaper,value.lockOrientation,
 ]);
 useEffect(()=>{const media=window.matchMedia('(prefers-color-scheme: dark)'),change=()=>setSystemDark(media.matches);media.addEventListener('change',change);return()=>media.removeEventListener('change',change);},[]);
 const set=(name,v)=>setDraft(old=>({...old,[name]:v}));
 const variables=appearanceVariables(draft,systemDark);
 const apply=event=>{event.preventDefault();if(wallpaperBusy)return;const persisted=onSave(draft);onNotice(persisted?'Оформление сохранено.':'Оформление применено к текущему сеансу. Браузер не разрешил сохранение.');};
 return <section className="appearance-settings" aria-label="Личные настройки оформления">
  <p className="appearance-identity">Название приложения: <strong>{user.organization}</strong><small>Меняется при выборе организации. Оформление настраивается лично для вас на этом устройстве.</small></p>
  <div className="appearance-grid"><form className="appearance-controls" onSubmit={apply}>
   <fieldset><legend>Тема</legend><div className="appearance-modes">{[['light','Светлая',Sun],['dark','Тёмная',Moon],['auto','Как в системе',Monitor]].map(([id,label,Icon])=><button type="button" key={id} aria-pressed={draft.mode===id} onClick={()=>set('mode',id)}><Icon size={20}/>{label}{draft.mode===id&&<Check size={14}/>}</button>)}</div></fieldset>
   <fieldset><legend>Основной цвет</legend><div className="appearance-colors">{PALETTES.map(([color,label])=><button key={color} type="button" aria-label={'Цвет: '+label} aria-pressed={draft.color===color} style={{background:color}} onClick={()=>set('color',color)}>{draft.color===color&&<Check size={18}/>}</button>)}<label className="appearance-custom">Свой цвет<input type="color" aria-label="Свой цвет" value={draft.color} onChange={e=>set('color',e.target.value)}/></label></div><small>Контраст текста на кнопках подбирается автоматически.</small></fieldset>
   <label className="field">Шрифт<select aria-label="Шрифт интерфейса" value={draft.font} onChange={e=>set('font',e.target.value)}><option value="system">Системный</option><option value="inter">Inter</option><option value="roboto">Roboto</option><option value="pt">PT Sans</option></select></label>
   <label className="appearance-size">Размер текста <output>{draft.scale}%</output><input aria-label="Размер текста" type="range" min="90" max="140" step="5" value={draft.scale} onChange={e=>set('scale',Number(e.target.value))}/><span><small>90%</small><small>100%</small><small>125%</small><small>140%</small></span></label>
   <fieldset><legend>Плотность интерфейса</legend><div className="appearance-density">{[['compact','Компактно'],['normal','Обычно'],['spacious','Просторно']].map(([id,label])=><button key={id} type="button" aria-pressed={draft.density===id} onClick={()=>set('density',id)}>{label}</button>)}</div></fieldset>
   <label className="appearance-contrast"><span>Повышенный контраст</span><input role="switch" type="checkbox" checked={draft.contrast} onChange={e=>set('contrast',e.target.checked)}/></label>
   <div>
    <label className="appearance-contrast"><span>Запретить поворот экрана</span><input type="checkbox" checked={draft.lockOrientation} onChange={e=>set('lockOrientation',e.target.checked)} aria-describedby="appearance-orientation-help"/></label>
    <small id="appearance-orientation-help" aria-live="polite">
     {draft.lockOrientation!==value.lockOrientation?'Нажмите «Применить», чтобы сохранить изменение.':
      orientationMessages[screenOrientation.status]||'Поворот управляется настройками устройства.'}
    </small>
    {draft.lockOrientation&&value.lockOrientation&&['needs-fullscreen','fullscreen-denied'].includes(screenOrientation.status)&&
     <div><button type="button" onClick={screenOrientation.activate}>Открыть на весь экран</button></div>}
   </div>
   <WallpaperSettings draft={draft} setDraft={setDraft} busy={wallpaperBusy} onBusy={setWallpaperBusy}/>
   <div className="appearance-actions"><button className="primary" type="submit" disabled={wallpaperBusy}>Применить</button><button type="button" disabled={wallpaperBusy} onClick={()=>setDraft({...DEFAULT_APPEARANCE})}><RotateCcw size={16}/>Сбросить</button></div>
  </form>
  <div className="appearance-preview-wrap"><h3>Предпросмотр</h3><div className="appearance-preview" data-appearance-preview style={{...variables,fontFamily:variables['--ui-font-family'],color:'var(--text)',background:'var(--bg)'}}>
   <header><span className="appearance-mark">{user.organization?.trim().slice(0,1)||'О'}</span><b>{user.organization}</b></header>
   <div className="appearance-preview-body"><WallpaperBackdrop value={draft}/><div className="appearance-preview-heading"><h3>Заявки</h3><button type="button" tabIndex={-1} className="primary">+ Новая</button></div>
   <article className="appearance-example urgent"><div><b>50 лет Октября, 265</b><span className="appearance-alarm">Застревание</span></div><p>Подъезд 2 · лифт № 1</p><p>Люди в кабине</p><small>Исполнитель: С. Николаи</small><span className="appearance-progress">В работе</span></article>
   <article className="appearance-example"><b>Игнатьевское шоссе, 14</b><p>Подъезд 1 · лифт № 2</p><p>Не закрываются двери</p><small>Исполнитель: В. Шатравка</small></article>
   </div></div><small>Пример на демонстрационных данных. Изменения применяются после сохранения.</small></div>
  </div>
 </section>;
}
