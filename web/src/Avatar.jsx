import React,{useState} from 'react';
import {roles} from './demo';
import './avatar.css';

export function profileRole(user){
 if(user.is_superuser)return 'Суперадминистратор';
 if(user.role==='MECHANIC'&&user.on_duty)return 'Дежурный механик';
 return roles[user.role]||(user.role==='ADJUSTER'?'Приглашённый наладчик':user.role);
}

export default function Avatar({name,url,className=''}){
 const [failed,setFailed]=useState(null);
 const initials=(name||'').trim().split(/\s+/).slice(0,2).map(part=>part[0]).join('').toLocaleUpperCase('ru');
 const safeUrl=typeof url==='string'&&/^\/api\/(?:me\/avatar|staff\/\d+\/avatar|commissioning\/avatars\/\d+)\/\?/.test(url)?url:null;
 return <span className={'account-avatar '+className} aria-hidden="true">
  {safeUrl&&failed!==safeUrl?<img src={safeUrl} alt="" onError={()=>setFailed(safeUrl)}/>:initials}
 </span>;
}
