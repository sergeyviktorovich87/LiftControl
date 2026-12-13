import {useEffect,useLayoutEffect,useState} from 'react';
import {appearanceKey,readAppearance,normalizeAppearance,appearanceVariables} from './appearance';
import {record} from './api';
export default function useAppearance(user){
 const key=appearanceKey(user),[state,setState]=useState({key:null,value:readAppearance(null)});
 const read=()=>{try{return readAppearance(user,window.localStorage);}catch{return readAppearance(null);}};
 const value=state.key===key?state.value:read();
 useEffect(()=>setState(previous=>previous.key===key?previous:{key,value}),[key]);
 useLayoutEffect(()=>{
  const preference=window.matchMedia('(prefers-color-scheme: dark)');
  const apply=()=>{
   const variables=appearanceVariables(value,preference.matches);
   const html=document.documentElement;
   html.dataset.theme=variables.colorScheme;
   html.dataset.density=value.density;
   html.dataset.contrast=String(value.contrast);
   for(const [name,v] of Object.entries(variables))if(name.startsWith('--'))html.style.setProperty(name,v);
   html.style.colorScheme=variables.colorScheme;
   document.querySelector('meta[name="theme-color"]')?.setAttribute('content',variables['--ui-bg-base']);
  };
  apply();preference.addEventListener('change',apply);return()=>preference.removeEventListener('change',apply);
 },[key,value.mode,value.color,value.font,value.scale,value.density,value.contrast]);
 useEffect(()=>{
  const fullscreen=window.matchMedia('(display-mode: fullscreen)');
  const standalone=window.matchMedia('(display-mode: standalone)');
  const orientation=window.screen.orientation;
  const mode=value.lockOrientation?'portrait-primary':'any';
  let live=true,lastResult;
  const log=result=>{
   if(live&&result!==lastResult){lastResult=result;record('appearance','orientation',result);}
  };
  const apply=async()=>{
   if(document.visibilityState!=='visible'||!(fullscreen.matches||standalone.matches||navigator.standalone===true))return;
   if(typeof orientation?.lock!=='function'){log('unsupported');return;}
   try{await orientation.lock(mode);log(mode);}catch(error){log(error?.name||'error');}
  };
  void apply();
  for(const query of [fullscreen,standalone])query.addEventListener?.('change',apply);
  window.addEventListener('pageshow',apply);
  document.addEventListener('visibilitychange',apply);
  return()=>{
   live=false;
   for(const query of [fullscreen,standalone])query.removeEventListener?.('change',apply);
   window.removeEventListener('pageshow',apply);
   document.removeEventListener('visibilitychange',apply);
  };
 },[value.lockOrientation]);
 useEffect(()=>{const change=event=>{if(event.key===key||event.key===null)setState({key,value:read()});};window.addEventListener('storage',change);return()=>window.removeEventListener('storage',change);},[key]);
 const save=input=>{
  const next=normalizeAppearance(input);let persisted=false;
  if(key)try{localStorage.setItem(key,JSON.stringify(next));persisted=true;}catch{}
  setState({key,value:next});record('appearance','save',persisted?'ok':'session-only');return persisted;
 };
 return [value,save];
}
