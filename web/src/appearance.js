export const DEFAULT_APPEARANCE=Object.freeze({
 mode:'dark',color:'#2563eb',font:'system',scale:100,density:'normal',contrast:false,
 wallpaper:'city',wallpaperTransparency:75,customWallpaper:'',season:'off',seasonMotion:true,
});
export const FONT_FAMILIES={system:'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif',inter:'Inter, Arial, sans-serif',roboto:'Roboto, Arial, sans-serif',pt:'"PT Sans", Arial, sans-serif'};
export const SEASONS=[['off','Без сезона'],['winter','Зима'],['spring','Весна'],['summer','Лето'],['autumn','Осень']];
export const PALETTES=[['#237651','Зелёный'],[DEFAULT_APPEARANCE.color,'Синий'],['#0f766e','Бирюзовый'],['#7c3aed','Фиолетовый'],['#475569','Графитовый'],['#b45309','Янтарный']];
export const WALLPAPER_TRANSPARENCY_MIN = 75;
export const MAX_WALLPAPER_DATA_LENGTH = 550_000;

export function normalizeAppearance(input){
 const v=input&&typeof input==='object'&&!Array.isArray(input)?input:{};
 const customWallpaper = typeof v.customWallpaper === 'string'
   && v.customWallpaper.length <= MAX_WALLPAPER_DATA_LENGTH
   && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(v.customWallpaper)
     ? v.customWallpaper : '';
 const wallpaper = ['none','river','city','deer'].includes(v.wallpaper) || v.wallpaper === 'custom' && customWallpaper
   ? v.wallpaper : DEFAULT_APPEARANCE.wallpaper;
 const wallpaperTransparency = Number.isFinite(v.wallpaperTransparency)
   ? Math.min(100, Math.max(WALLPAPER_TRANSPARENCY_MIN, Math.round(v.wallpaperTransparency)))
   : DEFAULT_APPEARANCE.wallpaperTransparency;
 return {
  mode:['light','dark','auto'].includes(v.mode)?v.mode:DEFAULT_APPEARANCE.mode,
  color:typeof v.color==='string'&&/^#[\da-f]{6}$/i.test(v.color)?v.color.toLowerCase():DEFAULT_APPEARANCE.color,
  font:Object.hasOwn(FONT_FAMILIES,v.font)?v.font:DEFAULT_APPEARANCE.font,
  scale:Number.isFinite(v.scale)?Math.max(90,Math.min(140,Math.round(v.scale))):DEFAULT_APPEARANCE.scale,
  density:['compact','normal','spacious'].includes(v.density)?v.density:DEFAULT_APPEARANCE.density,
  contrast:v.contrast===true,wallpaper,wallpaperTransparency,customWallpaper,
  season:SEASONS.some(([id])=>id===v.season)?v.season:'off',seasonMotion:v.seasonMotion!==false,
 };
}
export function appearanceKey(user){return user?.id&&user?.organization_id?`workspace.appearance.v1:${user.id}:${user.organization_id}`:null;}
const appearanceFields=Object.keys(DEFAULT_APPEARANCE);
function plain(input){return input&&typeof input==='object'&&!Array.isArray(input)?input:{};}
function acceptedValues(input, personal=false){
 const v=plain(input),valid=normalizeAppearance(v);
 const allowed=appearanceFields.filter(key=>personal||!['customWallpaper','seasonMotion'].includes(key));
 return Object.fromEntries(allowed.filter(key=>Object.hasOwn(v,key)&&(
   Object.is(valid[key],v[key])||key==='color'&&typeof v[key]==='string'&&valid[key]===v[key].toLowerCase()
 ) && (personal||key!=='wallpaper'||v[key]!=='custom')).map(key=>[key,valid[key]]));
}
function resetVersion(info,key){
 const n=plain(info?.reset)[key];
 return Number.isSafeInteger(n)&&n>=0?n:0;
}
export function readAppearanceRecord(user,storage){
 if(!appearanceKey(user))return {values:{},seen:{}};
 try{
  const saved=storage.getItem(appearanceKey(user));
  if(saved){
   const v=plain(JSON.parse(saved));
   return v.schema===2?{values:acceptedValues(v.values,true),seen:plain(v.seen)}
    :{values:acceptedValues(v,true),seen:{}};
  }
  const old=storage.getItem('liftcontrol-theme');
  const legacy={blue:'#28589d',green:'#2b6c33',purple:'#6e4199',graphite:'#475569'};
  if(!Object.hasOwn(legacy,old)&&!['light','dark','auto'].includes(old))return {values:{},seen:{}};
  return {values:{mode:old==='graphite'||old==='dark'?'dark':old==='auto'?'auto':'light',
    ...(Object.hasOwn(legacy,old)?{color:legacy[old]}:{})},seen:{}};
 }catch{return {values:{},seen:{}};}
}
export function resolveAppearance(user,record){
 if(!appearanceKey(user))return {...DEFAULT_APPEARANCE};
 const info=user.appearance_defaults;
 const values=acceptedValues(info?.values);
 for(const [key,value] of Object.entries(plain(record?.values))){
  const seen=plain(record?.seen)[key];
  if((Number.isSafeInteger(seen)&&seen>=0?seen:0)===resetVersion(info,key))values[key]=value;
 }
 return normalizeAppearance(values);
}
export function hasPersonalAppearance(user,record,key){
 const seen=plain(record?.seen)[key];
 return Object.hasOwn(plain(record?.values),key)
  && (Number.isSafeInteger(seen)&&seen>=0?seen:0)===resetVersion(user?.appearance_defaults,key);
}
export function serializeAppearanceRecord(user,record){
 // The previous PWA reads the flattened fields from the same storage key.
 return JSON.stringify({...resolveAppearance(user,record),schema:2,...record});
}
export function readAppearance(user,storage){
 return resolveAppearance(user,readAppearanceRecord(user,storage));
}
export function editAppearanceRecord(user,record,input,{reset=[],explicit=[]}={}){
 const next=normalizeAppearance(input),old=resolveAppearance(user,record);
 const values={...plain(record?.values)},seen={...plain(record?.seen)};
 for(const key of appearanceFields){
  if(reset.includes(key)){delete values[key];delete seen[key];}
  if(explicit.includes(key)||!reset.includes(key)&&!Object.is(next[key],old[key])){
   values[key]=next[key];
   seen[key]=resetVersion(user?.appearance_defaults,key);
  }
 }
 return {values,seen};
}
const rgb=hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16));
const hex=channels=>'#'+channels.map(n=>Math.round(n).toString(16).padStart(2,'0')).join('');
const mix=(a,b,ratio)=>hex(rgb(a).map((n,i)=>n*(1-ratio)+rgb(b)[i]*ratio));
const luminance=color=>rgb(color).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
export const contrastRatio=(a,b)=>(Math.max(luminance(a),luminance(b))+.05)/(Math.min(luminance(a),luminance(b))+.05);
function legible(color,background,towards){for(let i=0;i<=100;i++){const candidate=mix(color,towards,i/100);if(contrastRatio(candidate,background)>=4.5)return candidate;}return towards;}
export function appearanceVariables(input,systemDark=false){
 const v=normalizeAppearance(input),dark=v.mode==='dark'||v.mode==='auto'&&systemDark;
 const background=dark?'#111820':'#f2f5f3',surface=dark?'#1a242e':'#ffffff',soft=dark?'#202d39':'#f7f9f8',text=dark?'#f1f5f9':'#24362f';
 return {'--ui-font-family':FONT_FAMILIES[v.font],'--ui-font-scale':String(v.scale/100),'--ui-density':String({compact:.85,normal:1,spacious:1.15}[v.density]),'--ui-accent':legible(v.color,'#ffffff','#000000'),'--ui-accent-text':'#ffffff','--ui-bg-base':background,'--bg':background,'--ui-surface-base':surface,'--ui-soft-base':soft,'--surface':surface,'--soft':soft,'--text':text,'--muted':dark?(v.contrast?'#e0e8f0':'#b4c3ce'):(v.contrast?'#34463d':'#54665c'),'--line':dark?(v.contrast?'#8ba2b4':'#3d4e5e'):(v.contrast?'#74877b':'#d7e1da'),'--green':legible(v.color,surface,dark?'#ffffff':'#000000'),'--pale':mix(surface,v.color,dark?.18:.09),'--side':mix('#0c1924',v.color,.22),'colorScheme':dark?'dark':'light'};
}
