// Keep one in-flight request per resource. A confirmed invalidation is
// stronger than focus/poll: it requires one read begun after the event.
export function createHomeRead(timeoutMs=12000){
 let active=null;
 const cancel=()=>{const old=active;active=null;if(old){clearTimeout(old.timer);old.controller.abort();}};
 const run=(key,read,{invalidate=false}={})=>{
  if(active?.key===key){
   if(invalidate)active.trailing=read;
   return active.promise;
  }
  cancel();
  const entry={key,controller:new AbortController(),trailing:null,promise:null};
  active=entry;
  entry.timer=setTimeout(()=>entry.controller.abort(),timeoutMs);
  const current=({allowTrailing=false,allowTimeout=false}={})=>active===entry&&
   (allowTimeout||!entry.controller.signal.aborted)&&(allowTrailing||!entry.trailing);
  entry.promise=Promise.resolve().then(()=>{
   if(active===entry)return read(entry.controller.signal,current);
  }).finally(()=>{
   clearTimeout(entry.timer);
   if(active!==entry)return;
   active=null;
   if(entry.trailing)return run(key,entry.trailing);
  });
  return entry.promise;
 };
 return {run,cancel};
}
