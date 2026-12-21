import {useEffect,useLayoutEffect,useMemo,useState} from 'react';
import {appearanceKey,readAppearanceRecord,resolveAppearance,editAppearanceRecord,hasPersonalAppearance,hasOrganizationAppearance,appearanceMetadataKey,writeAppearanceRecord,appearanceVariables} from './appearance';
import {record} from './api';
export default function useAppearance(user){
 const key=appearanceKey(user),scope=key&&key+(hasOrganizationAppearance(user)?':managed':':legacy');
 const [state,setState]=useState({scope:null,record:readAppearanceRecord(null)});
 const read=()=>{try{return readAppearanceRecord(user,window.localStorage);}catch{return readAppearanceRecord(user);}};
 const saved=state.scope===scope?state.record:read();
 // Normalizing a private wallpaper can scan up to 550 KB; regular app renders
 // must not repeat it when the record and organization policy are unchanged.
 const value=useMemo(()=>({...resolveAppearance(user,saved),seasonInherited:!hasPersonalAppearance(user,saved,'season')}),[saved,scope,user?.appearance_defaults]);
 useEffect(()=>setState(previous=>previous.scope===scope?previous:{scope,record:saved}),[scope]);
 useEffect(()=>{
  if(!key||user?.appearance_defaults_api!==1)return;
  // Refresh only the compatibility projection. Personal choices are read back,
  // not replaced; old shells see the latest acknowledged reset after rollback.
  try{writeAppearanceRecord(user,localStorage,readAppearanceRecord(user,localStorage));}catch{}
 },[key,user?.appearance_defaults_api,user?.appearance_defaults?.generation]);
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
 useEffect(()=>{const change=event=>{if(event.key===key||event.key===appearanceMetadataKey(user)||event.key===null)setState({scope,record:read()});};window.addEventListener('storage',change);return()=>window.removeEventListener('storage',change);},[scope]);
 const save=(input,options)=>{
  const next=editAppearanceRecord(user,saved,input,options);let persisted=false;
  if(key)try{writeAppearanceRecord(user,localStorage,next);persisted=true;}catch{}
  setState({scope,record:next});record('appearance','save',persisted?'ok':'session-only');return persisted;
 };
 return [value,save];
}
