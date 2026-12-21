import React,{useEffect,useState} from 'react';
import {chooseSeasonalPeek,HOME_SEASONS,PEEK_COOLDOWN,PEEK_TIME} from './home-seasonal.mjs';
import './home-seasonal.css';

const hiddenBy='.home-alarms,[role="alertdialog"]:not([hidden]),[role="dialog"]:not([hidden]),dialog[open],.shade.open';
const controls='button,a,input,select,textarea,[tabindex],[role="button"],.topbar-organization,.home-heading h1,.home-heading p,.home-heading .eyebrow,.daily-updated,.assignment-banner,.duty-status-compact';
const sky=Array.from({length:14},(_,i)=>({
 side:i<7?'left':'right', lane:i%3, duration:12+(i*7%11),
 delay:-(i*11%21),size:2+(i*5%6), opacity:0.22+(i*3%7)/12,
}));
let lastPeek=-Infinity,lastAnchor;

function roomForPeek(){
 const shell=document.querySelector('.home-shell');
 const heading=shell?.querySelector('.home-heading');
 const header=shell?.querySelector('.topbar');
 const duty=header?.querySelector('[data-seasonal-duty]');
 if(!heading||!duty||!header)return null;
 const view=window.visualViewport;
 if(view&&(view.scale!==1||view.offsetLeft!==0||view.offsetTop!==0))return null;
 const viewport={left:8,right:Math.min(innerWidth,view?.width??innerWidth)-8,top:8,bottom:Math.min(innerHeight,view?.height??innerHeight)-8};
 const protectedNodes=new Set([...header.querySelectorAll(controls),...heading.querySelectorAll(controls),
   ...shell.querySelectorAll('.assignment-banner,.duty-status-compact')]);
 const blocked=Array.from(protectedNodes).flatMap(node=>Array.from(node.getClientRects()));
 return chooseSeasonalPeek({viewport,heading:heading.getBoundingClientRect(),duty:duty.getBoundingClientRect(),
   header:header.getBoundingClientRect(),blocked,previous:lastAnchor});
}
function FrostFather(){
 return <svg viewBox="0 0 40 44" focusable="false">
  <path fill="#913c58" d="M3 43q2-12 17-12t17 12Z"/>
  <path fill="#eac4aa" d="M9 17q0-9 11-9t11 9v8q-2 9-11 9t-11-9Z"/>
  <path fill="#e8f1fb" d="M8 24q6 4 12 0 6 4 12 0 2 10-12 17Q6 35 8 24Z"/>
  <path fill="#9d3e53" d="M7 16Q7 4 20 3q12 0 14 13Z"/>
  <path fill="#eaf4fb" d="M5 15h30v5H5Z"/><circle fill="#edf6fb" cx="34" cy="7" r="4"/>
  <path stroke="#453341" strokeWidth="1.6" strokeLinecap="round" d="M14 23h1m10 0h1"/>
  <circle fill="#d78c81" cx="20" cy="26" r="2"/><path fill="none" stroke="#a56b75" strokeLinecap="round" d="M17 31q3 2 6 0"/>
 </svg>;
}

export default function HomeSeasonalDecoration({season='off',effects=true,suspended=false,scopeKey}){
 const enabled=season!=='off'&&HOME_SEASONS.includes(season);
 const [peek,setPeek]=useState(null),[visible,setVisible]=useState(()=>typeof document==='undefined'||!document.hidden);
 useEffect(()=>{
  if(!enabled)return;
  const onVisibility=()=>setVisible(!document.hidden);
  onVisibility();document.addEventListener('visibilitychange',onVisibility);
  return ()=>document.removeEventListener('visibilitychange',onVisibility);
 },[enabled]);
 useEffect(()=>{
  setPeek(null);
  if(season!=='winter'||!effects||suspended)return;
  const motion=window.matchMedia('(prefers-reduced-motion: reduce)');
  let start,stop,watch,attempts=0,idleUntil=0,finished=false,peeking=false;
  const halt=()=>{clearTimeout(start);clearTimeout(stop);watch?.disconnect();watch=undefined;if(peeking){peeking=false;setPeek(null);}};
  const allowed=()=>!document.hidden&&!motion.matches&&!document.querySelector(hiddenBy);
  const schedule=delay=>{
   if(finished||attempts>=2||!allowed())return;
   clearTimeout(start);start=setTimeout(attempt,delay);
  };
  const dismiss=()=>{idleUntil=Date.now()+15000;if(peeking)halt();};
  function attempt(){
   if(!allowed()||finished||attempts>=2)return;
   const now=Date.now();
   if(now-lastPeek<PEEK_COOLDOWN)return;
   attempts++;
   if(now<idleUntil||document.fonts?.status==='loading'){schedule(55000);return;}
   const found=roomForPeek();
   if(!found){schedule(55000);return;}
   finished=true;peeking=true;lastPeek=now;lastAnchor=found.id;
   setPeek({...found,scopeKey});
   stop=setTimeout(halt,PEEK_TIME);
   // Observe only while visible, for view geometry/interaction changes; no frame polling.
   const shell=document.querySelector('.home-shell');
   if(shell&&typeof MutationObserver!=='undefined'){
    watch=new MutationObserver(records=>{
     if(!allowed()||records.some(r=>!r.target.closest?.('[data-home-seasonal]')))halt();
    });
    watch.observe(shell,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class','hidden','open','aria-busy']});
   }
  }
  const restart=()=>{halt();if(!finished)schedule(35000);};
  for(const name of ['scroll','resize','pointerdown','keydown'])window.addEventListener(name,dismiss,{capture:true,passive:true});
  window.visualViewport?.addEventListener('resize',dismiss);
  document.addEventListener('visibilitychange',restart);
  motion.addEventListener?.('change',restart);
  schedule(35000);
  return ()=>{
   clearTimeout(start);clearTimeout(stop);watch?.disconnect();
   for(const name of ['scroll','resize','pointerdown','keydown'])window.removeEventListener(name,dismiss,true);
   window.visualViewport?.removeEventListener('resize',dismiss);
   document.removeEventListener('visibilitychange',restart);
   motion.removeEventListener?.('change',restart);
  };
 },[season,effects,suspended,scopeKey]);
 if(!enabled||suspended)return null;
 return <div data-home-seasonal={season} data-motion={effects&&visible?'on':'off'} aria-hidden="true" className="home-seasonal">
  {effects&&visible&&season!=='summer'&&<div className="home-seasonal-sky">
   {sky.map((s,i)=><i key={i} className={'season-particle '+s.side} style={{'--lane':s.lane,'--size':s.size+'px','--speed':s.duration+'s','--delay':s.delay+'s','--opacity':s.opacity,'--drift':(i%2?-1:1)*(2+i%4)+'px'}}/>)}
  </div>}
  {effects&&visible&&peek&&peek.scopeKey===scopeKey&&<div className="home-seasonal-peek" data-peek-anchor={peek.id} style={{left:peek.x,top:peek.y}}><FrostFather/></div>}
 </div>;
}
