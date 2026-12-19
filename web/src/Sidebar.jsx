import React, {useState} from 'react';
import {ChevronDown, ChevronRight, ClipboardList, Settings, X} from 'lucide-react';
import Avatar, {profileRole} from './Avatar';
import {record} from './api';
import {switchOrganization} from './OrganizationControls';
import {WallpaperBackdrop} from './Wallpaper';

export default function Sidebar({sidebarRef, user, appearance, open, onClose, onNavigate, settingsActive, onReleaseHistory, children}) {
 const [switching,setSwitching]=useState(false);
 const [error,setError]=useState('');
 const initial=user.organization.trim().slice(0,1).toLocaleUpperCase('ru');

 async function changeOrganization(event) {
  setSwitching(true);
  setError('');
  record('navigation','organization-switch','requested');
  try {
   await switchOrganization(event.target.value);
  } catch {
   setSwitching(false);
   setError('Не удалось сменить организацию. Попробуйте ещё раз.');
  }
 }

 return <aside ref={sidebarRef} className={'sidebar'+(open?' open':'')} aria-label="Боковое меню"
   onKeyDown={event=>{if(event.key==='Escape')onClose();}}>
  <WallpaperBackdrop value={appearance}/>
  <div className="drawer-heading">
   {user.organizations?.length>1 ? <div className="drawer-organization">
    <span className="drawer-monogram" aria-hidden="true">{initial}</span>
    <select aria-label="Организация" title={user.organization} value={user.organization_id} disabled={switching} onChange={changeOrganization}>
     {user.organizations.map(organization=><option value={organization.id} key={organization.id}>{organization.name}</option>)}
    </select>
    <ChevronDown size={16} aria-hidden="true"/>
   </div> : <a className="drawer-organization" href="#home" title={user.organization}
     onClick={event=>{event.preventDefault();onNavigate('home');}}>
    <span className="drawer-monogram" aria-hidden="true">{initial}</span>
    <span className="drawer-organization-name">{user.organization}</span>
   </a>}
   <button type="button" className="drawer-close" aria-label="Закрыть боковое меню" onClick={onClose}><X size={21}/></button>
  </div>
  {error&&<p className="drawer-error" role="alert">{error}</p>}
  <button type="button" className="side-profile" onClick={()=>onNavigate('settings','settings/profile')}>
   <Avatar name={user.name} url={user.avatar_url}/>
   <span className="drawer-profile-copy"><b>{user.name}</b><small>{profileRole(user)}</small></span>
   <ChevronRight size={17} aria-hidden="true"/>
  </button>
  <nav aria-label="Разделы">{children}</nav>
  <div className="side-bottom">
   {onReleaseHistory&&<button type="button" onClick={onReleaseHistory}><ClipboardList size={19}/>Что нового</button>}
   <button type="button" className={settingsActive?'active':''} aria-current={settingsActive?'page':undefined} onClick={()=>onNavigate('settings')}><Settings size={19}/>Настройки</button>
  </div>
 </aside>;
}
