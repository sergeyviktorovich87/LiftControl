import React,{useEffect,useRef,useState} from 'react';
import {isHolidayDate,mountHoliday} from './holiday.mjs';
import {record} from './api';
import './holiday.css';

export function useHolidayActive(enabled,timeZone){
 const [active,setActive]=useState(()=>isHolidayDate(new Date(),timeZone));
 useEffect(()=>{
  if(!enabled)return;
  const check=()=>setActive(isHolidayDate(new Date(),timeZone));
  check();
  // Check the organization's day boundary even when the PWA stays open.
  const interval=setInterval(check,30_000);
  document.addEventListener('visibilitychange',check);
  window.addEventListener('focus',check);
  return()=>{clearInterval(interval);document.removeEventListener('visibilitychange',check);window.removeEventListener('focus',check);};
 },[enabled,timeZone]);
 return enabled&&active;
}
export default function HolidayDecoration({active,effects=true,suspended=false,scopeKey,page}){
 const overlay=useRef(null);
 useEffect(()=>{
  if(!active||suspended||!overlay.current)return;
  try{return mountHoliday(overlay.current,{effects,log:code=>record('appearance','holiday',code)});}
  catch{record('appearance','holiday','mount-error');}
 },[active,suspended,effects,scopeKey,page]);
 return active&&!suspended?<div ref={overlay} className="holiday-overlay" aria-hidden="true" data-holiday-overlay="" data-motion="off"/>:null;
}
