import {useEffect,useRef,useState} from 'react';
import {record} from './api';

export default function useScreenOrientation(enabled){
 const [status,setStatus]=useState('pending');
 const enterFullscreen=useRef(null);
 useEffect(()=>{
  const root=document.documentElement;
  const fullscreen=window.matchMedia('(display-mode: fullscreen)');
  const standalone=window.matchMedia('(display-mode: standalone)');
  const orientation=window.screen.orientation;
  const android=/Android/i.test(navigator.userAgent);
  const canEnterFullscreen=typeof root.requestFullscreen==='function'&&document.fullscreenEnabled!==false;
  const isFullscreen=()=>fullscreen.matches||document.fullscreenElement===root;
  let live=true,lastStatus,entering=false,trying=false,confirmed=false,firstTap=true,request=0;
  let timer;
  const report=(next,reason=next)=>{
   if(!live||lastStatus===next)return;
   lastStatus=next;
   setStatus(next);
   record('appearance','orientation',reason);
  };
  const landscape=()=>orientation.type?.startsWith('landscape');
  const verify=()=>{
   if(enabled&&isFullscreen()&&confirmed)report(landscape()?'ignored':'locked');
  };
  const apply=async()=>{
   if(document.visibilityState!=='visible'||trying)return;
   if(!enabled&&!isFullscreen()){report('off');return;}
   if(typeof orientation?.lock!=='function'){report('unavailable','unsupported');return;}
   if(!isFullscreen()){
    report(canEnterFullscreen?'needs-fullscreen':'unavailable');
    return;
   }
   trying=true;
   confirmed=false;
   const current=++request;
   timer=window.setTimeout(()=>{
    trying=false;
    report(enabled&&landscape()?'ignored':'unavailable','lock-timeout');
   },1800);
   try{
    await orientation.lock(enabled?'portrait-primary':'any');
    if(current!==request)return;
    confirmed=true;
    if(enabled)verify();
    else report('off');
   }catch(error){
    if(current===request){
     if(!isFullscreen())report(canEnterFullscreen?'needs-fullscreen':'unavailable',error?.name);
     else report('unavailable',error?.name);
    }
   }finally{
    if(current===request){window.clearTimeout(timer);trying=false;}
   }
  };
  const activate=async()=>{
   if(!enabled||!canEnterFullscreen||entering||isFullscreen()||typeof orientation?.lock!=='function')return;
   entering=true;
   try{
    await root.requestFullscreen({navigationUI:'hide'});
    if(live)await apply();
   }catch(error){
    report('fullscreen-denied',error?.name);
   }finally{entering=false;}
  };
  const onFirstTap=event=>{
   if(!event.isTrusted||!firstTap||!android||!standalone.matches)return;
   firstTap=false;
   void activate();
  };
  const onFullscreenChange=()=>{
   if(document.fullscreenElement&&document.fullscreenElement!==root)return;
   void apply();
  };
  enterFullscreen.current=activate;
  void apply();
  fullscreen.addEventListener?.('change',apply);
  document.addEventListener('fullscreenchange',onFullscreenChange);
  document.addEventListener('visibilitychange',apply);
  document.addEventListener('click',onFirstTap,true);
  orientation?.addEventListener?.('change',verify);
  window.addEventListener('pageshow',apply);
  return()=>{
   live=false;
   enterFullscreen.current=null;
   window.clearTimeout(timer);
   fullscreen.removeEventListener?.('change',apply);
   document.removeEventListener('fullscreenchange',onFullscreenChange);
   document.removeEventListener('visibilitychange',apply);
   document.removeEventListener('click',onFirstTap,true);
   orientation?.removeEventListener?.('change',verify);
   window.removeEventListener('pageshow',apply);
  };
 },[enabled]);
 return {status,activate:()=>enterFullscreen.current?.()};
}
