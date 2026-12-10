export function bindTrayCleanup(page,tab,workers,record){
 async function clearTrayOnEntry(){
  if(page.visibilityState!=='visible')return;
  try{
   const registration=await workers.getRegistration('/');
   if(!registration?.getNotifications)return;
   const shown=await registration.getNotifications();
   if(page.visibilityState!=='visible')return;
   for(const notification of shown)notification.close();
   if(shown.length)record('pwa','tray_cleared',shown.length);
  }catch{record('pwa','tray_clear','unavailable');}
 }
 tab.addEventListener('pageshow',clearTrayOnEntry);
 tab.addEventListener('focus',clearTrayOnEntry);
 page.addEventListener('visibilitychange',clearTrayOnEntry);
 clearTrayOnEntry();
}
