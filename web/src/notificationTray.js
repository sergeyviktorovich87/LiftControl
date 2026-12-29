const ticketTag=tag=>typeof tag==='string'?/^org-([1-9][0-9]*)-ticket-[1-9][0-9]*$/.exec(tag):null;
export function bindTrayCleanup(page,tab,workers,record){
 async function clearTrayOnEntry(){
  if(page.visibilityState!=='visible')return;
  try{
   const registration=await workers.getRegistration('/');
   if(!registration?.getNotifications)return;
   const shown=await registration.getNotifications();
   if(page.visibilityState!=='visible')return;
   // Ticket state follows its scoped push lifecycle, not page visibility.
   // Some browsers may dismiss a clicked item themselves; do not dismiss any
   // other ticket here, including an old ticket without recipient metadata.
   const clearable=shown.filter(notification=>!ticketTag(notification.tag));
   for(const notification of clearable)notification.close();
   if(clearable.length)record('pwa','tray_cleared',clearable.length);
  }catch{record('pwa','tray_clear','unavailable');}
 }
 tab.addEventListener('pageshow',clearTrayOnEntry);
 tab.addEventListener('focus',clearTrayOnEntry);
 page.addEventListener('visibilitychange',clearTrayOnEntry);
 clearTrayOnEntry();
}


// Called only for a server-confirmed profile or explicit authentication denial /
// successful logout. Unknown/offline state never calls this function. Preserve
// other organizations the same recipient can still access, not another account.
export function createTraySessionCleanup(workers,record,{timeout=400}={}){
 let generation=0;
 // A stuck OS query must not prevent a server-confirmed logout/navigation.
 const bounded=async (promise,deadline)=>{let timer;try{return await Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('tray query timeout')),Math.max(0,deadline-Date.now()));})]);}finally{clearTimeout(timer);}};
 return async function reconcile(profile){
  if(profile!==null&&!Number.isSafeInteger(profile?.id))return;
  const version=++generation,deadline=Date.now()+timeout;
  const allowed=new Set();
  if(profile){
   for(const organization of profile.organizations||[])if(organization.role!=="ADJUSTER"&&Number.isSafeInteger(organization.id))allowed.add(String(organization.id));
   if(!profile.commissioning_only&&profile.role!=="ADJUSTER"&&Number.isSafeInteger(profile.organization_id))allowed.add(String(profile.organization_id));
   else if(profile.organization_id)allowed.delete(String(profile.organization_id));
  }
  try{
   const registration=await bounded(workers.getRegistration('/'),deadline);
   if(!registration?.getNotifications||version!==generation)return;
   const shown=await bounded(registration.getNotifications(),deadline);
   if(version!==generation)return;
   const clearable=shown.filter(notification=>{
    if(profile===null)return true;
    const tag=ticketTag(notification.tag);
    // Legacy notifications without recipient attribution cannot be proven to
    // belong to this session. Close on confirmed profile, not mere visibility.
    return tag&&(!allowed.has(tag[1])||notification.data?.recipient_id!==profile.id);
   });
   for(const notification of clearable)notification.close();
   if(clearable.length)record('pwa','tray_session_cleared',clearable.length);
  }catch{record('pwa','tray_session_clear','unavailable');}
 };
}
