const seen = new Set();

export function claimReleaseNotes(version, browser) {
 const key='liftcontrol-whats-new:'+version;
 if(seen.has(key))return false;
 for(const store of ['localStorage','sessionStorage']){
  try{if(browser[store].getItem(key)==='1')return false;}catch{}
 }
 for(const store of ['localStorage','sessionStorage']){
  try{browser[store].setItem(key,'1');break;}catch{}
 }
 seen.add(key);
 return true;
}
