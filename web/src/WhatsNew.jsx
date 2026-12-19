import React,{useEffect,useState} from 'react';
import {Dialog} from './components';
import {backNavigation} from './useBackLayer';
import {version} from '../package.json';
import notes from './releaseNotes.json';
import {claimReleaseNotes} from './whatsNew.mjs';

export default function WhatsNew({ready}){
 const [open,setOpen]=useState(false);
 const changes=notes[version];
 useEffect(()=>{
  if(!ready||!changes?.length||!(matchMedia('(display-mode: standalone)').matches||navigator.standalone===true))return;
  let active=true;
  const show=()=>{
   if(active&&!document.hidden&&claimReleaseNotes(version,window))setOpen(true);
  };
  const check=()=>{
   if(document.hidden)return;
   if(navigator.locks)navigator.locks.request('liftcontrol-whats-new',show).catch(show);
   else show();
  };
  document.addEventListener('visibilitychange',check);
  check();
  return()=>{active=false;document.removeEventListener('visibilitychange',check);};
 },[ready,changes]);
 if(!open)return null;
 const close=()=>setOpen(false);
 return <Dialog title="Что нового" onClose={close} backLabel="К работе">
   <p><strong>Версия {version}</strong></p>
   <ul>{changes.map(change=><li key={change}>{change}</li>)}</ul>
   <footer className="form-actions"><button type="button" className="primary" onClick={()=>backNavigation.back()}>Понятно</button></footer>
 </Dialog>;
}
