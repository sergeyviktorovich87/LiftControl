import frostImage from './holiday-frost.mjs';

export const HOLIDAY_PEEK_MIN=40_000;
export const HOLIDAY_PEEK_MAX=90_000;
export const HOLIDAY_PEEK_TIME=3800;
export const HOLIDAY_PARTICLES=38;

// Use the organization's calendar, not UTC or the device's timezone.
// January 15 at local midnight restores the previously selected season.
export function isHolidayDate(now=new Date(),timeZone='Asia/Chita'){
 let parts;
 try{parts=new Intl.DateTimeFormat('en-US',{timeZone,month:'numeric',day:'numeric'}).formatToParts(now);}
 catch{parts=new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Chita',month:'numeric',day:'numeric'}).formatToParts(now);}
 const month=Number(parts.find(p=>p.type==='month')?.value);
 const day=Number(parts.find(p=>p.type==='day')?.value);
 return month===12&&day>=20||month===1&&day<15;
}
export function holidayDelay(random=Math.random){
 return Math.round(HOLIDAY_PEEK_MIN+Math.max(0,Math.min(1,random()))*(HOLIDAY_PEEK_MAX-HOLIDAY_PEEK_MIN));
}
export function holidayParticles(){
 return Array.from({length:HOLIDAY_PARTICLES},(_,i)=>({
  x:((i*37.73+3)%100).toFixed(2)+'%',
  size:(i%9===0?9:1.6+(i*7%5)*.57).toFixed(1)+'px',
  duration:(13+(i*11%21)*.61).toFixed(1)+'s',
  delay:-(i*7.31%23).toFixed(2)+'s',
  drift:((i%2?-1:1)*(9+i*13%30))+'px',
  opacity:(.13+(i*3%7)*.055).toFixed(2),
  flake:i%9===0,
 }));
}
const overlaps=(a,b,p=0)=>a.left<b.right+p&&a.right>b.left-p&&a.top<b.bottom+p&&a.bottom>b.top-p;
const inside=(r,b)=>r.left>=b.left&&r.right<=b.right&&r.top>=b.top&&r.bottom<=b.bottom;

// Only use genuinely free pockets near the edges of a heading/gap. Never
// cover a button, link, label, ticket card, or other protected rectangle.
export function chooseHolidayPeek({viewport,regions=[],blocked=[],previous,random=Math.random}){
 const choices=[];
 for(const region of regions){
  const area={left:Math.max(viewport.left,region.left),right:Math.min(viewport.right,region.right),
   top:Math.max(viewport.top,region.top),bottom:Math.min(viewport.bottom,region.bottom)};
  const target=viewport.right-viewport.left>=700?86:64;
  const size=Math.floor(Math.min(target,area.bottom-area.top,area.right-area.left));
  if(size<44)continue;
  const y=Math.round(area.top+(area.bottom-area.top-size)/2);
  const inset=Math.round(size*.65);
  for(const [position,side,x] of [['right','right',Math.floor(area.right-size)],['left','left',Math.ceil(area.left)],
   ['right-inset','right',Math.floor(area.right-size-inset)],['left-inset','left',Math.ceil(area.left+inset)]]){
   const rect={left:x,top:y,right:x+size,bottom:y+size};
   const id=region.id+':'+position;
   if(inside(rect,viewport)&&inside(rect,area)&&!blocked.some(b=>overlaps(rect,b,4)))
    choices.push({id,x,y,size,side});
  }
 }
 if(!choices.length)return null;
 const different=choices.filter(c=>c.id!==previous);
 const available=different.length?different:choices;
 return available[Math.min(available.length-1,Math.floor(Math.max(0,Math.min(1,random()))*available.length))];
}

const hiddenBy='.home-alarms,.shade.open,[role="alertdialog"]:not([hidden]),[role="dialog"]:not([hidden]),dialog[open],.photo-viewer,.ticket-detail-page';
const interactive='button,a,input,select,textarea,[tabindex],[role="button"],.assignment-banner,.duty-status-compact,.topbar,.daily-updated';
const rects=node=>Array.from(node?.getClientRects()||[]).filter(r=>r.width>0&&r.height>0);
const showing=()=>Array.from(document.querySelectorAll(hiddenBy)).some(n=>rects(n).length&&getComputedStyle(n).visibility!=='hidden');
function textRects(root){
 const out=[];
 if(!root)return out;
 const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
 while(walker.nextNode()){
  const node=walker.currentNode;
  if(!node.textContent.trim())continue;
  const range=document.createRange();range.selectNodeContents(node);
  out.push(...Array.from(range.getClientRects()).filter(r=>r.width>0&&r.height>0));
 }
 return out;
}
function roomForPeek(previous){
 const shell=document.querySelector('.shell');
 const heading=shell?.querySelector('.home-heading,.page-heading');
 const header=shell?.querySelector('.topbar');
 const view=window.visualViewport;
 if(!shell||!heading||!rects(heading).length||view&&(Math.abs(view.scale-1)>.01||view.offsetLeft||view.offsetTop))return null;
 const viewport={left:Math.max(4,shell.getBoundingClientRect().left+4),right:Math.min(innerWidth,view?.width??innerWidth)-4,
  top:4,bottom:Math.min(innerHeight,view?.height??innerHeight)-4};
 const h=heading.getBoundingClientRect();
 const regions=[{id:'heading',left:viewport.left,right:viewport.right,top:h.top,bottom:h.bottom}];
 if(header){
  const head=header.getBoundingClientRect();
  const gap=h.top-head.bottom;
  // A shelf is eligible only when no other element occupies it.
  if(gap>=44){
   const shellChildren=Array.from(shell.querySelectorAll('main > *, .home-workspace > *')).filter(n=>n!==heading&&!n.contains(heading)&&!heading.contains(n));
   const candidates=shellChildren.flatMap(n=>rects(n));
   const shelf={left:viewport.left,right:viewport.right,top:head.bottom+4,bottom:h.top-4};
   if(!candidates.some(r=>overlaps(r,shelf)))regions.push({id:'shelf',...shelf});
  }
 }
 const extra=Array.from(shell.querySelectorAll('.daily-list-title,.home-empty')).filter(n=>rects(n).length);
 extra.forEach((node,i)=>{
  const box=node.getBoundingClientRect();
  regions.push({id:'extra-'+i,left:box.left,right:box.right,top:box.top,bottom:box.bottom});
 });
 const blocked=[...Array.from(shell.querySelectorAll(interactive)).flatMap(rects),...textRects(heading),...extra.flatMap(textRects)];
 return chooseHolidayPeek({viewport,regions,blocked,previous});
}

// Dependency-free, scoped decoration. No network traffic, user data,
// DOM mutations outside the overlay, interaction handlers that consume input,
// or animation work in the background.
export function mountHoliday(overlay,{effects=true,log=()=>{}}={}){
 const sky=overlay.ownerDocument.createElement('div');sky.className='holiday-sky';
 for(const item of holidayParticles()){
  const flake=document.createElement('i');flake.className='holiday-particle'+(item.flake?' holiday-flake':'');
  for(const key of ['x','size','duration','delay','drift','opacity'])flake.style.setProperty('--'+key,item[key]);
  sky.append(flake);
 }
 overlay.append(sky);
 const query='(prefers-reduced-motion: reduce)';
 const motion=window.matchMedia(query);
 let next,stop,peek,watch,lastAnchor,idleUntil=0,disposed=false;
 function hidePeek(){
  clearTimeout(stop);watch?.disconnect();watch=undefined;peek?.remove();peek=undefined;
 }
 // WebKit can deliver a media-query event after the CSS rule has already changed.
 // Check both the current query and the computed CSS guard before scheduling.
 const canAnimate=()=>effects&&!document.hidden&&!window.matchMedia(query).matches&&getComputedStyle(overlay).getPropertyValue('--holiday-reduced').trim()!=='1';
 const canPeek=()=>canAnimate()&&!showing();
 const schedule=()=>{
  clearTimeout(next);
  if(!disposed&&canAnimate())next=setTimeout(attempt,holidayDelay());
 };
 function attempt(){
  if(!canAnimate()){sync();return;}
  try{
   if(canPeek()&&Date.now()>=idleUntil){
    const found=roomForPeek(lastAnchor);
    if(found){
     hidePeek();lastAnchor=found.id;
     peek=document.createElement('div');peek.className='holiday-peek holiday-peek-'+found.side;
     peek.dataset.holidayPeek=found.id;peek.style.left=found.x+'px';peek.style.top=found.y+'px';
     peek.style.width=found.size+'px';peek.style.height=found.size+'px';
     const img=document.createElement('img');img.src=frostImage;img.alt='';img.draggable=false;
     img.addEventListener('error',()=>{log('sprite-error');hidePeek();},{once:true});
     peek.append(img);overlay.append(peek);stop=setTimeout(hidePeek,HOLIDAY_PEEK_TIME);
     if(typeof MutationObserver!=='undefined'){
      watch=new MutationObserver(records=>{
       if(!canPeek()||records.some(r=>!overlay.contains(r.target)))hidePeek();
      });
      const shell=document.querySelector('.shell');
      if(shell)watch.observe(shell,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class','hidden','open','aria-busy']});
     }
    }
   }
  }catch{log('peek-error');hidePeek();}
  schedule();
 }
 function sync(){
  overlay.dataset.motion=canAnimate()?'on':'off';
  overlay.dataset.visible=document.hidden?'off':'on';
  hidePeek();schedule();
 }
 function dismiss(){
  idleUntil=Date.now()+5000;
  hidePeek();
 }
 const events=['scroll','resize','pointerdown','keydown'];
 for(const name of events)window.addEventListener(name,dismiss,{capture:true,passive:true});
 window.visualViewport?.addEventListener('resize',dismiss);
 document.addEventListener('visibilitychange',sync);
 if(motion.addEventListener)motion.addEventListener('change',sync);else motion.addListener?.(sync);
 sync();log('mounted');
 return ()=>{
  disposed=true;clearTimeout(next);hidePeek();sky.remove();
  for(const name of events)window.removeEventListener(name,dismiss,true);
  window.visualViewport?.removeEventListener('resize',dismiss);
  document.removeEventListener('visibilitychange',sync);
  if(motion.removeEventListener)motion.removeEventListener('change',sync);else motion.removeListener?.(sync);
 };
}
