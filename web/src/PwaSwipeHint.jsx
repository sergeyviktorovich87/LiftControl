import React,{useEffect,useState} from 'react';
import {ArrowRight} from 'lucide-react';
import {record} from './api';

const installedQueries=['(display-mode: standalone)','(display-mode: fullscreen)'];
const touchQuery='(max-width: 860px) and (any-pointer: coarse)';
const seenKey='liftcontrol:pwa-swipe-hint-seen';
let seenInSession=false;

export function usePwaSwipeMenu(){
 const [enabled,setEnabled]=useState(false);
 useEffect(()=>{
  const touch=window.matchMedia(touchQuery);
  const modes=installedQueries.map(query=>window.matchMedia(query));
  const refresh=()=>setEnabled(touch.matches&&(navigator.standalone===true||modes.some(mode=>mode.matches)));
  for(const query of [touch,...modes])query.addEventListener?.('change',refresh);
  refresh();
  return()=>{for(const query of [touch,...modes])query.removeEventListener?.('change',refresh);};
 },[]);
 return enabled;
}

export default function PwaSwipeHint({enabled}){
 const [visible,setVisible]=useState(false);
 useEffect(()=>{
  if(!enabled)return;
  let hide;
  let show;
  const reveal=()=>{
   if(seenInSession)return;
   // Do not consume the one-time hint behind the release-notes dialog.
   if(document.querySelector('[aria-modal="true"][aria-label="Что нового"]')){
    show=window.setTimeout(reveal,300);
    return;
   }
   try{
    if(localStorage.getItem(seenKey))return;
    localStorage.setItem(seenKey,'1');
   }catch{/* Still show once in this app session if storage is unavailable. */}
   seenInSession=true;
   setVisible(true);
   record('pwa','swipe-menu-hint','shown');
   hide=window.setTimeout(()=>setVisible(false),2600);
  };
  show=window.setTimeout(reveal,300);
  return()=>{window.clearTimeout(show);window.clearTimeout(hide);setVisible(false);};
 },[enabled]);
 return enabled&&visible?<div className="pwa-swipe-hint" role="status"><ArrowRight size={17} aria-hidden="true"/>Смахните вправо от левого края, чтобы открыть меню</div>:null;
}
