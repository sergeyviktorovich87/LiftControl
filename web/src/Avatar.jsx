import React,{useEffect,useRef,useState} from 'react';
import {roles} from './demo';
import './avatar.css';

export function profileRole(user){
 if(user.is_superuser)return 'Суперадминистратор';
 if(user.role==='MECHANIC'&&user.on_duty)return 'Дежурный механик';
 return roles[user.role]||(user.role==='ADJUSTER'?'Приглашённый наладчик':user.role);
}

export default function Avatar({name,url,className='',retryTransient=false}){
 const [failed,setFailed]=useState(null),retried=useRef(null);
 const initials=(name||'').trim().split(/\s+/).slice(0,2).map(part=>part[0]).join('').toLocaleUpperCase('ru');
 const safeUrl=typeof url==='string'&&/^\/api\/(?:me\/avatar|staff\/\d+\/avatar|commissioning\/avatars\/\d+)\/\?/.test(url)?url:null;
 // Only the staff directory opts into one bounded retry at the same revision.
 useEffect(()=>{
  if(!retryTransient||!safeUrl||failed!==safeUrl||retried.current===safeUrl)return;
  const timer=setTimeout(()=>{retried.current=safeUrl;setFailed(value=>value===safeUrl?null:value);},1000);
  return ()=>clearTimeout(timer);
 },[retryTransient,safeUrl,failed]);
 return <span className={'account-avatar '+className} aria-hidden="true">
  {safeUrl&&failed!==safeUrl?<img src={safeUrl} alt="" onError={()=>setFailed(safeUrl)}/>:initials}
 </span>;
}
