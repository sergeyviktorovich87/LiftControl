import React from 'react';
import {UserRound} from 'lucide-react';
import Avatar from './Avatar';
import './topbar.css';

export default function TopbarDuty({user,onOpen}){
 const shift=user.duty_shift;
 const accepted=Boolean(shift?.acknowledged_at);
 const name=shift?.technician_name?.trim();
 const avatarUrl=user.avatar_api===1&&user.technician===shift?.technician?user.avatar_url:shift?.avatar_url;
 const zone=user.timezone||'Asia/Chita';
 const time=value=>new Date(value).toLocaleTimeString('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit'});
 const full=value=>new Date(value).toLocaleString('ru-RU',{timeZone:zone,day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
 const label=name?'Дежурный: '+name:'Дежурный не назначен';
 const title=shift?`${label}. ${accepted?'Смена принята '+full(shift.acknowledged_at):'Смена не принята'}. До ${full(shift.end)}`:label;
 return <button type="button" className="topbar-duty" onClick={onOpen} aria-label={label} aria-describedby={shift?'current-duty-ack':undefined} title={title}>
  {name?<Avatar name={name} url={avatarUrl} className="topbar-duty-avatar"/>:<span className="topbar-duty-avatar" aria-hidden="true"><UserRound size={17}/></span>}
  <span className="topbar-duty-text"><small>{user.on_duty?'Вы дежурите':'Дежурный механик'}</small><b>{name||'Не назначен'}</b></span>
  {shift&&<span id="current-duty-ack" className={'duty-acceptance '+(accepted?'accepted':'pending')}>
   <span className="duty-indicator" aria-hidden="true"/>
   {accepted?<time dateTime={shift.acknowledged_at}>Принята в {time(shift.acknowledged_at)}</time>:'Смена не принята'}
  </span>}
 </button>;
}
