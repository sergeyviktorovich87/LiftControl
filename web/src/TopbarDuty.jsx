import React,{useEffect,useMemo,useState} from 'react';
import {Medal,UserRound} from 'lucide-react';
import {medalLabel} from './StaffAvatar';
import Avatar from './Avatar';
import './topbar.css';

export default function TopbarDuty({user,onOpen}){
 const shift=user.duty_shift;
 const expires=useMemo(()=>{
  const end=Date.parse(shift?.end), server=Date.parse(user.server_time);
  return Number.isFinite(end)?(Number.isFinite(server)?Date.now()+end-server:end):Infinity;
 },[user.organization_id,shift?.id,shift?.end,user.server_time]);
 const [clock,setClock]=useState(Date.now);
 const expired=Math.max(clock,Date.now())>=expires;
 useEffect(()=>{
  const remaining=expires-Date.now();
  if(remaining>0&&remaining<=2147483647){
   const timer=setTimeout(()=>setClock(Date.now()),remaining+10);
   return ()=>clearTimeout(timer);
  }
 },[expires]);
 const medal=expired?'':medalLabel(shift?.monthly_ticket_leader);
 const accepted=!expired&&Boolean(shift?.acknowledged_at);
 const automatic=!expired&&!accepted&&Boolean(shift?.auto_accepted_at);
 const name=shift?.technician_name?.trim();
 const avatarUrl=user.avatar_api===1&&user.technician===shift?.technician?user.avatar_url:shift?.avatar_url;
 const zone=user.timezone||'Asia/Chita';
 const time=value=>new Date(value).toLocaleTimeString('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit'});
 const full=value=>new Date(value).toLocaleString('ru-RU',{timeZone:zone,day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
 const label=name?(expired?'Прошлая смена: ':'Дежурный: ')+name:'Дежурный не назначен';
 const detail=expired?'Срок смены истёк, актуальный статус не подтверждён':null;
 const title=shift?`${label}. ${detail||(accepted?'Выход на связь подтверждён '+full(shift.acknowledged_at):automatic?'Смена принята автоматически '+full(shift.auto_accepted_at)+'. Выход на связь не подтверждён':'Смена не принята')}. До ${full(shift.end)}`:label;
 return <button type="button" className="topbar-duty" data-seasonal-duty="" onClick={onOpen} aria-label={label} aria-describedby={shift?'current-duty-ack':undefined} title={medal?title+' · Лидер месяца. '+medal:title}>
  {name?<span className="topbar-duty-picture"><Avatar name={name} url={avatarUrl} className="topbar-duty-avatar"/>
   {medal&&<span className="topbar-duty-medal" aria-hidden="true"><Medal size={11}/></span>}</span>:<span className="topbar-duty-avatar" aria-hidden="true"><UserRound size={17}/></span>}
  <span className="topbar-duty-text"><small>{expired?'Прошлая смена':user.on_duty?'Вы дежурите':'Дежурный механик'}</small><b>{name||'Не назначен'}</b></span>
  {shift&&<span id="current-duty-ack" className={'duty-acceptance '+(expired?'unverified':accepted?'accepted':'pending')}>
   <span className="duty-indicator" aria-hidden="true"/>
   {detail?'Статус не подтверждён':accepted?<time dateTime={shift.acknowledged_at}>Принята в {time(shift.acknowledged_at)}</time>:automatic?<span>Автоматически в {time(shift.auto_accepted_at)}<br/>Связь не подтверждена</span>:'Смена не принята'}
   {medal&&<span className="topbar-duty-visually-hidden">Лидер месяца. {medal}</span>}
  </span>}
 </button>;
}
