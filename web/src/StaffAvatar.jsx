import React,{useState} from 'react';
import {Medal} from 'lucide-react';
import Avatar from './Avatar';

export function medalLabel(medal){
 const month=medal?.month,count=medal?.count;
 return /^[1-9]\d{3}-(?:0[1-9]|1[0-2])$/.test(month??'')&&Number.isSafeInteger(count)&&count>=0
   ? new Intl.DateTimeFormat('ru-RU',{year:'numeric',month:'long',timeZone:'UTC'}).format(new Date(month+'-01T00:00:00Z'))+' · Заявок по закреплённым сейчас лифтам: '+count
   : '';
}

export default function StaffAvatar({name,url,medal}){
 const [open,setOpen]=useState(false);
 const label=medalLabel(medal);
 return <span className="staff-avatar-frame">
  <Avatar name={name} url={url} retryTransient/>
  {label&&<><button type="button" className="staff-medal" aria-label={'Лидер месяца. '+label} aria-expanded={open}
    onClick={()=>setOpen(value=>!value)} onBlur={()=>setOpen(false)} onKeyDown={e=>{if(e.key==='Escape'&&open){e.stopPropagation();setOpen(false);}}}>
    <Medal size={11} aria-hidden="true"/>
  </button>{open&&<span className="staff-medal-caption" aria-hidden="true">{label}</span>}</>}
 </span>;
}
