// JSON snapshots from the API: reuse unchanged nodes so background reads
// don't invalidate consumers or replace the active selection unnecessarily.
export function shareSnapshot(previous,next){
 if(Object.is(previous,next))return previous;
 if(!previous||!next||typeof previous!=='object'||typeof next!=='object'||Array.isArray(previous)!==Array.isArray(next))return next;
 const keys=Object.keys(next);
 let changed=keys.length!==Object.keys(previous).length;
 const out=Array.isArray(next)?[]:{};
 for(const key of keys){
  const value=shareSnapshot(Object.hasOwn(previous,key)?previous[key]:undefined,next[key]);
  Object.defineProperty(out,key,{value,enumerable:true,writable:true,configurable:true});
  if(!Object.hasOwn(previous,key)||!Object.is(previous[key],value))changed=true;
 }
 return changed?out:previous;
}
const sections={
 home:['tickets'],tickets:['tickets','buildings','elevators','technicians'],
 objects:['buildings','elevators','technicians','tickets','maintenance'],
 technicians:['technicians','elevators','buildings'],duty:['technicians','buildings','elevators'],
 parts:['parts','buildings','elevators','technicians'],tasks:['tasks','technicians'],
 documents:['documents','buildings','elevators'], 'lift-documents':['documents','buildings','elevators'],
 settings:['technicians'], reports:['tickets','elevators','technicians','maintenance','parts'],
 chat:['parts'],
};
export function refreshSections(page,modals,commissioningOnly){
 if(commissioningOnly)return [];
 const active=modals.at(-1);
 // The actual card owns detail/history polling; don't download the full
 // ticket list underneath it. Its close/signals restore the page scope.
 if(active?.type==='tickets'&&active.item?.id)return [];
 const extra=modals.flatMap(m=>m.type==='lift'?sections.objects:m.type==='tickets'?sections.tickets:[]);
 return [...new Set([...(sections[page]||[]),...extra])];
}

/** A sync barrier for snapshots shared by background reads and interactive refreshes. */
export function createRefreshBarrier(){
 let generation=0,readEpoch=0;
 const pending=new Set();
 return {
  beginWrite(){const id=++generation;readEpoch++;pending.add(id);return id;},
  endWrite(id){if(pending.delete(id))readEpoch++;},
  canWrite(id){return pending.has(id)&&generation===id;},
  beginRead(){return pending.size?null:readEpoch;},
  canRead(epoch){return epoch!==null&&pending.size===0&&epoch===readEpoch;},
  invalidate(){generation++;readEpoch++;},
 };
}

// Route-only reuse applies to directory snapshots already in App state, not response bytes.
// All normal polls, signals and explicit writes still go to the server.
const routeDirectories=new Set(['buildings','elevators','technicians']);
export function createDirectoryRouteRefresh(now=()=>performance.now()){
 const recent=new Map();
 let identity=null,epoch=null;
 const reset=()=>recent.clear();
 const bind=(scope,read)=>{
  if(scope!==identity||read!==epoch){reset();identity=scope;epoch=read;}
 };
 return{
  select(names,scope,read,routeEntry){
   bind(scope,read);
   if(!routeEntry){reset();return names;}
   const time=now();
   return names.filter(name=>!routeDirectories.has(name)||!recent.has(name)||time-recent.get(name)>=2500);
  },
  complete(result,scope,read){
   bind(scope,read);
   if(result.denied.length){reset();return;}
   const time=now();
   for(const name of result.failed)recent.delete(name);
   for(const name of Object.keys(result.values))if(routeDirectories.has(name))recent.set(name,time);
  },
  clear:reset,
 };
}
