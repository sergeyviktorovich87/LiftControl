import React,{useEffect,useState} from 'react';
import {Dialog} from './components';
import {backNavigation} from './useBackLayer';
import {version} from '../package.json';
import notes from './releaseNotes.json';
import {claimReleaseSummary,releaseHistory} from './whatsNew.mjs';

const history=releaseHistory(notes,version);
export default function WhatsNew({ready,manual,onManualClose}){
 const [summary,setSummary]=useState(null);
 useEffect(()=>{
  if(!ready||manual||!(matchMedia('(display-mode: standalone)').matches||navigator.standalone===true))return;
  let active=true,frame;
  const show=()=>{
   if(!active||document.hidden||[...document.querySelectorAll('[aria-modal="true"]')].some(node=>node.getClientRects().length))return;
   const releases=claimReleaseSummary(version,window,notes);
   if(releases.length)setSummary(releases);
  };
  const check=()=>{
   if(document.hidden)return;
   cancelAnimationFrame(frame);
   frame=requestAnimationFrame(()=>{
    if(navigator.locks)navigator.locks.request('liftcontrol-whats-new',show).catch(show);
    else show();
   });
  };
  document.addEventListener('visibilitychange',check);
  check();
  return()=>{active=false;cancelAnimationFrame(frame);document.removeEventListener('visibilitychange',check);};
 },[ready,manual]);
 if(!manual&&!summary)return null;
 const close=()=>{setSummary(null);if(manual)onManualClose();};
 return <Dialog title="Что нового" onClose={close} backLabel="К работе">
   <p><strong>Версия {version}</strong></p>
   {!manual&&<ul>{summary.map(([release,changes])=><li key={release}>{changes[0]}</li>)}</ul>}
   <details open={manual||undefined}>
     <summary>История версий</summary>
     {history.map(([release,changes])=><details key={release}><summary>Версия {release}</summary><ul>{changes.map(change=><li key={change}>{change}</li>)}</ul></details>)}
   </details>
   <footer className="form-actions"><button type="button" className="primary" onClick={()=>backNavigation.back()}>Понятно</button></footer>
 </Dialog>;
}
