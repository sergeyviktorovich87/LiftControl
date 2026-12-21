import React,{useEffect,useLayoutEffect,useRef,useState} from 'react';
import {UserRound,Bell,Palette,Building2,Users,Smartphone,Activity,ChevronRight,ArrowLeft,Download,Copy,LogOut,ShieldCheck,House,CalendarDays,Database} from 'lucide-react';
import {PREVIEW,diagnosticEvents,download,record} from './api';
import {roles} from './demo';
import {version} from '../package.json';
import OrganizationControls from './OrganizationControls';
import NotificationPreferences from './NotificationPreferences';
import PushControls from './PushControls';
import SoundControls from './SoundControls';
import PwaControls from './PwaControls';
import UpdateControls from './UpdateControls';
import './settings.css';
import HomePreferences from './HomePreferences';
import AppearanceSettings from './AppearanceSettings';
import RoutingCalendar from './RoutingCalendar';
import ProfileAvatar from './ProfileAvatar';
import DataTools from './DataTools';

const sections=[
 {id:'profile',title:'Профиль',description:'Ваша учётная запись и выход',icon:UserRound},
 {id:'notifications',title:'Уведомления',description:'Включение, звуки и тихие часы',icon:Bell},
 {id:'appearance',title:'Оформление',description:'Цвета, шрифт, размер текста и плотность',icon:Palette},
 {id:'home',title:'Главная страница',description:'Обновление ленты и частые заявки',icon:House,homeAdmin:true},
 {id:'work-schedule',title:'Рабочий график организации',description:'Рабочая неделя, исключения и назначение заявок',icon:CalendarDays,routing:true},
 {id:'organizations',title:'Организации',description:'Выбор компании и приглашения',icon:Building2},
 {id:'team',title:'Сотрудники и доступ',description:'Добавление сотрудников и права',icon:Users,manager:true},
 {id:'data',title:'Данные и резервные копии',description:'Excel и полный архив',icon:Database,data:true},
 {id:'application',title:'Приложение и обновления',description:'PWA и обновление из GitHub',icon:Smartphone},
 {id:'diagnostics',title:'Диагностика',description:'Журнал для решения проблем',icon:Activity},
];
function route(){return location.hash.startsWith('#settings/')?location.hash.slice('#settings/'.length).split('/')[0]:'';}
export default function SettingsPage({user,data,onChanged,onAvatarChange,appearance,onAppearance,onNotice,onLogout,onPreviewRole}){
 const canConfigureRouting=!!(user.can_manage&&user.ticket_routing);
 const canUseData=!PREVIEW&&!!(user.can_manage_lift_documents||user.is_superuser);
 const visible=sections.filter(section=>(!section.manager||user.can_manage_access)&&(!section.homeAdmin||user.can_configure_home===true)&&(!section.routing||canConfigureRouting)&&(!section.data||canUseData));
 const resolve=id=>visible.some(section=>section.id===id)?id:'profile';
 const [active,setActive]=useState(()=>resolve(route())),[detail,setDetail]=useState(()=>!!route());
 const [visited,setVisited]=useState(()=>new Set([resolve(route())]));
 const visit=id=>setVisited(old=>old.has(id)?old:new Set([...old,id]));
 const heading=useRef(),navigation=useRef(),initial=useRef(true);
 useLayoutEffect(()=>{
  const nav=navigation.current;
  const topbar=nav?.closest('.shell')?.querySelector('.topbar');
  if(!nav||!topbar)return;
  const measure=()=>nav.style.setProperty('--settings-topbar-height',Math.ceil(topbar.getBoundingClientRect().height)+'px');
  measure();
  const observer=new ResizeObserver(measure);
  observer.observe(topbar);
  return()=>observer.disconnect();
 },[]);
 useEffect(()=>{
  const change=()=>{const id=resolve(route());visit(id);setActive(id);setDetail(!!route());};
  change();
  window.addEventListener('hashchange',change);window.addEventListener('popstate',change);
  return()=>{window.removeEventListener('hashchange',change);window.removeEventListener('popstate',change);};
 },[user.can_manage_access,user.can_configure_home,canConfigureRouting,canUseData]);
 useEffect(()=>{
  if(initial.current){initial.current=false;return;}
  if(detail)heading.current?.focus({preventScroll:true});
  else navigation.current?.querySelector('[aria-current=page]')?.focus({preventScroll:true});
  window.scrollTo({top:0});
 },[active,detail]);
 const choose=id=>{visit(resolve(id));setActive(resolve(id));setDetail(true);location.hash='settings/'+id;record('settings','section',id);};
 const current=visible.find(section=>section.id===active)||visible[0];
 const copyLogs=async()=>{
  try{await navigator.clipboard.writeText(JSON.stringify({version,events:diagnosticEvents},null,2));onNotice('Логи скопированы');}
  catch{onNotice('Не удалось скопировать. Используйте «Скачать».');}
 };
 const panel=(id,children)=>(visited.has(id)||id===active)&&<section key={id} hidden={id!==active} className="settings-section" aria-label={sections.find(section=>section.id===id).title}>{children}</section>;
 return <div className={'settings-page '+(detail?'settings-detail':'')}>
  <header className="settings-heading"><div><span className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</span><h1>Настройки</h1><p>Личные параметры, работа команды и приложение</p></div><span className="settings-version">Версия {version}</span></header>
  <div className="settings-layout">
   <nav ref={navigation} className="settings-navigation" aria-label="Разделы настроек">
    {visible.map(({id,title,description,icon:Icon})=><button key={id} aria-current={active===id?'page':undefined} onClick={()=>choose(id)}>
     <span className="settings-menu-icon"><Icon size={20}/></span><span className="settings-menu-text"><b>{title}</b><small>{description}</small></span><ChevronRight size={17}/>
    </button>)}
   </nav>
   <div className="settings-content">
    <button className="settings-back" onClick={()=>{location.hash='settings';}}><ArrowLeft size={17}/>Все настройки</button>
    <div className="settings-section-heading"><h2 ref={heading} tabIndex={-1}>{current.title}</h2><p>{current.description}</p></div>
    <div className="settings-section-body">
     {panel('profile',<>
      {user.avatar_api===1&&<ProfileAvatar user={user} onChange={onAvatarChange}/>}
      <div className="setting-row"><div>{user.avatar_api!==1&&<div className="settings-profile"><span className="avatar">{user.name.slice(0,1)}</span><div><h2>{user.name}</h2><p>{roles[user.role]||user.role}</p></div></div>}<dl className="settings-facts"><div><dt>Организация</dt><dd>{user.organization}</dd></div><div><dt>Часовой пояс</dt><dd>{user.timezone||'По организации'}</dd></div></dl><p>Права и рабочие данные зависят от выбранной организации.</p><button className="settings-inline-link" onClick={()=>choose('organizations')}>Перейти к организациям<ChevronRight size={15}/></button></div></div>
      {PREVIEW&&<div className="setting-row"><div><h2>Проверка ролей в макете</h2><p>В рабочей версии права назначаются администратором.</p><label className="field">Роль в макете<select value={user.role} onChange={e=>onPreviewRole(e.target.value)}>{Object.entries(roles).map(([id,title])=><option key={id} value={id}>{title}</option>)}</select></label></div></div>}
      <div className="setting-row"><div className="settings-account-exit"><div><h2>{PREVIEW?'Предпросмотр':'Вход в систему'}</h2><p>{PREVIEW?'Вы работаете с демонстрационными данными.':'Выход завершит текущий сеанс на этом устройстве.'}</p></div>{!PREVIEW&&<button className="danger" onClick={onLogout}><LogOut size={17}/>Выйти</button>}</div></div>
     </>)}
     {panel('notifications',<><SoundControls user={user}/><NotificationPreferences key={user.organization_id} user={user}/><PushControls key={user.id+':'+user.organization_id} user={user}/></>)}
     {user.can_configure_home===true&&panel('home',<HomePreferences key={user.organization_id} user={user}/>)}
     {panel('appearance',<AppearanceSettings user={user} value={appearance} onSave={onAppearance} onNotice={onNotice} onDefaultsChanged={()=>onChanged(true)}/>)}
     {canConfigureRouting&&panel('work-schedule',<RoutingCalendar user={user} onSaved={()=>onChanged(true)}/>)}
     {panel('organizations',<OrganizationControls section="organizations" user={user} data={data} onChanged={onChanged}/>)}
     {user.can_manage_access&&panel('team',<><OrganizationControls section="team" user={user} data={data} onChanged={onChanged}/>{!PREVIEW&&user.is_superuser&&<div className="setting-row"><div><h2>Расширенное управление доступом</h2><p>Служебное управление учётными записями владельцем сервера.</p><a className="button" href="/admin/auth/user/"><ShieldCheck size={17}/>Управление доступом</a></div></div>}</>)}
     {canUseData&&panel('data',<DataTools user={user} active={active==='data'} onChanged={onChanged}/>)}
     {panel('application',<><PwaControls user={user}/><UpdateControls user={user}/></>)}
     {panel('diagnostics',<div className="setting-row"><div><h2>Диагностические логи</h2><p>При проблеме скачайте журнал и передайте его для разбора. В журнале — до 200 событий текущего сеанса, без паролей, фотографий и текста сообщений.</p><div className="settings-diagnostic-info"><Activity size={20}/><span>{user.organization} · {version}<small>{PREVIEW?'Демонстрационный режим':'Веб-панель и PWA'}</small></span></div><div className="actions"><button onClick={()=>download('diagnostics.json',JSON.stringify({version,preview:PREVIEW,events:diagnosticEvents},null,2))}><Download size={17}/>Скачать</button><button onClick={copyLogs}><Copy size={17}/>Копировать</button></div></div></div>)}
    </div>
   </div>
  </div>
 </div>;
}
