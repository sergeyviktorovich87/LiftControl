const prefix='liftcontrol-whats-new:';
const latestKey='liftcontrol-whats-new.latest';
const seen=new Set();

export function compareVersions(a,b){
 const A=a.split('.').map(Number),B=b.split('.').map(Number);
 return A[0]-B[0]||A[1]-B[1]||A[2]-B[2];
}
const valid=v=>typeof v==='string'&&/^\d{1,8}\.\d{1,8}\.\d{1,8}$/.test(v);

export function releaseHistory(notes,current){
 return Object.entries(notes).filter(([v,changes])=>valid(v)&&compareVersions(v,current)<=0&&changes.length)
  .sort(([a],[b])=>compareVersions(b,a));
}
function baseline(browser){
 const versions=[];
 for(const name of ['localStorage','sessionStorage']){
  try{
   const storage=browser[name];
   versions.push(storage.getItem(latestKey));
   for(let i=0;i<storage.length;i++){
    const key=storage.key(i);
    if(key?.startsWith(prefix)&&storage.getItem(key)==='1')versions.push(key.slice(prefix.length));
   }
  }catch{}
 }
 return versions.filter(valid).sort((a,b)=>compareVersions(b,a))[0]??null;
}
export function claimReleaseSummary(current,browser,notes){
 const previous=baseline(browser);
 if(seen.has(current)||previous&&compareVersions(previous,current)>=0)return [];
 const summary=releaseHistory(notes,current).filter(([v])=>previous?compareVersions(v,previous)>0:v===current);
 if(!summary.length)return [];
 for(const name of ['localStorage','sessionStorage']){
  try{browser[name].setItem(latestKey,current);browser[name].setItem(prefix+current,'1');break;}catch{}
 }
 seen.add(current);
 return summary;
}
