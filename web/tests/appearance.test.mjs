import test from 'node:test';
import assert from 'node:assert/strict';
import {DEFAULT_APPEARANCE,normalizeAppearance,readAppearance,readAppearanceRecord,resolveAppearance,editAppearanceRecord,hasPersonalAppearance,writeAppearanceRecord,appearanceMetadataKey,appearanceKey,appearanceVariables,contrastRatio,PALETTES} from '../src/appearance.js';
test('untrusted stored preferences cannot inject CSS or exceed readable scale bounds',()=>{
 const value=normalizeAppearance({mode:'url(https://attacker)',color:'#fff;background:red',font:'url(https://attacker)',scale:10000,density:'tiny',contrast:'true'});
 assert.deepEqual(value,{mode:'dark',color:'#2563eb',font:'system',scale:140,density:'normal',contrast:false,wallpaper:'city',wallpaperTransparency:75,customWallpaper:'',season:'off',seasonMotion:true,holiday:true});
 assert.equal(normalizeAppearance({scale:NaN}).scale,100);assert.equal(normalizeAppearance({scale:1}).scale,90);
});
test('preferences are separate for accounts and organizations and tolerate blocked storage',()=>{
 const user={id:1,organization_id:2},values=new Map([[appearanceKey(user),JSON.stringify({font:'pt',scale:125})]]),storage={getItem:key=>values.get(key)||null};
 assert.equal(readAppearance(user,storage).font,'pt');assert.equal(readAppearance({id:2,organization_id:2},storage).scale,100);assert.equal(readAppearance({id:1,organization_id:3},storage).font,'system');
 assert.equal(readAppearance(user,{getItem(){throw Error('blocked');}}).scale,100);
 values.set(appearanceKey(user),'malformed');assert.equal(readAppearance(user,storage).scale,100);
});
test('default appearance fills missing fields without replacing personal choices',()=>{
 const user={id:1,organization_id:1};
 assert.deepEqual(readAppearance(user,{getItem:()=>null}),{
  mode:'dark',color:'#2563eb',font:'system',scale:100,density:'normal',contrast:false,
  wallpaper:'city',wallpaperTransparency:75,customWallpaper:'',season:'off',seasonMotion:true,holiday:true,
 });
 assert.deepEqual(normalizeAppearance({}),DEFAULT_APPEARANCE);
 const personal={mode:'light',color:'#237651',scale:130,density:'compact',wallpaper:'none',wallpaperTransparency:88};
 const storage={getItem:key=>key===appearanceKey(user)?JSON.stringify(personal):null};
 assert.deepEqual(readAppearance(user,storage),{...DEFAULT_APPEARANCE,...personal});
});
test('legacy themes migrate without losing the prior color or dark choice',()=>{
 const storage={getItem:key=>key==='liftcontrol-theme'?'graphite':null};
 assert.equal(readAppearance({id:1,organization_id:1},storage).mode,'dark');
 assert.equal(readAppearance({id:1,organization_id:1},storage).color,'#475569');
 assert.deepEqual(readAppearance({id:1,organization_id:1},{getItem:key=>key==='liftcontrol-theme'?'invalid':null}),DEFAULT_APPEARANCE);
});
test('custom colors retain readable buttons and links in light and dark modes',()=>{
 for(const color of [...PALETTES.map(x=>x[0]),'#ffffff','#000000','#ffff00','#00ffff'])for(const mode of ['light','dark']){
  const vars=appearanceVariables({color,mode,scale:140,contrast:true});
  assert(contrastRatio(vars['--ui-accent'],'#ffffff')>=4.5);
  assert(contrastRatio(vars['--green'],vars['--surface'])>=4.5);
 }
 assert.equal(appearanceVariables({mode:'auto'},true).colorScheme,'dark');
});

test('wallpapers accept preset names, constrained transparency and local JPEG data only',()=>{
 const photo='data:image/jpeg;base64,/9j/2Q==';
 const preset=normalizeAppearance({wallpaper:'river',wallpaperTransparency:0});
 assert.equal(preset.wallpaper,'river');assert.equal(preset.wallpaperTransparency,75);
 const custom=normalizeAppearance({wallpaper:'custom',customWallpaper:photo,wallpaperTransparency:200});
 assert.equal(custom.wallpaper,'custom');assert.equal(custom.customWallpaper,photo);assert.equal(custom.wallpaperTransparency,100);
 for(const src of ['https://example.com/image.jpg','data:image/svg+xml;base64,YQ==','data:image/jpeg;base64,'+'A'.repeat(550000)]){
  const value=normalizeAppearance({wallpaper:'custom',customWallpaper:src});
  assert.equal(value.wallpaper,'city');assert.equal(value.customWallpaper,'');
 }
});

test('organization values only fill missing preferences for the current account and organization',()=>{
 const user={id:1,organization_id:2,appearance_defaults:{values:{season:'winter',mode:'light',density:'compact',wallpaper:'river'},reset:{}}};
 const saved={[appearanceKey(user)]:JSON.stringify({color:'#237651',density:'spacious',wallpaper:'custom',customWallpaper:'data:image/jpeg;base64,/9j/2Q=='})};
 const storage={getItem:k=>saved[k]||null};
 const old=readAppearance(user,storage);
 assert.equal(old.season,'winter');assert.equal(old.mode,'light');assert.equal(old.density,'spacious');
 assert.equal(old.wallpaper,'custom');assert.equal(old.customWallpaper,'data:image/jpeg;base64,/9j/2Q==');
 assert.equal(readAppearance({...user,organization_id:3},storage).wallpaper,'river');
 assert.equal(readAppearance({...user,id:4},storage).color,DEFAULT_APPEARANCE.color);
 const invalid={...user,appearance_defaults:{values:{season:'bad',mode:'bad',wallpaper:'custom',customWallpaper:'data:image/jpeg;base64,/9j/2Q=='}}};
 assert.deepEqual(readAppearance(invalid,{getItem:()=>null}),DEFAULT_APPEARANCE);
});
test('confirmed per-field replacement overrides only prior choices; later choices win again',()=>{
 const info={values:{season:'winter',density:'normal'},reset:{season:1}};
 const user={id:1,organization_id:2,appearance_defaults:info};
 const storage={getItem:k=>k===appearanceKey(user)?JSON.stringify({season:'off',seasonMotion:false,density:'spacious'}):null};
 const old=readAppearanceRecord(user,storage);
 const replaced=resolveAppearance(user,old);
 assert.equal(replaced.season,'winter');assert.equal(replaced.density,'spacious');assert.equal(replaced.seasonMotion,false);
 const edited=editAppearanceRecord(user,old,{...replaced,season:'off'},{explicit:['season']});
 assert.equal(edited.seen.season,1);assert.equal(resolveAppearance(user,edited).season,'off');
 const cleared=editAppearanceRecord(user,edited,{...replaced},{reset:['season']});
 assert.equal(resolveAppearance(user,cleared).season,'winter');
 const switched={...user,appearance_defaults:{values:{...info.values,density:'compact'},reset:{season:1,density:1}}};
 assert.equal(resolveAppearance(switched,edited).density,'compact');
});
test('saving only changed values keeps untouched defaults inheritable',()=>{
 const user={id:1,organization_id:2,appearance_defaults:{values:{season:'winter'}}};
 const record={values:{},seen:{}},old=resolveAppearance(user,record);
 const saved=editAppearanceRecord(user,record,{...old,color:'#445577'});
 assert.deepEqual(saved.values,{color:'#445577'});
 const newDefault={...user,appearance_defaults:{values:{season:'spring'}}};
 assert.equal(resolveAppearance(newDefault,saved).season,'spring');
 const explicit=editAppearanceRecord(newDefault,saved,{...resolveAppearance(newDefault,saved)},{explicit:['season']});
 assert.equal(explicit.values.season,'spring');
});

function memoryStorage(){
 const values=new Map();
 return {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
}
function oldShell(user,storage,changes){
 const prior=JSON.parse(storage.getItem(appearanceKey(user)));
 const {season,seasonMotion,holiday,...flat}=normalizeAppearance({...prior,...changes});
 storage.setItem(appearanceKey(user),JSON.stringify(flat));
 return prior;
}
test('old PWA can read and write flat settings without pinning untouched defaults',()=>{
 const user={id:1,organization_id:2,appearance_defaults:{values:{mode:'light',season:'winter'}}};
 const record={values:{color:'#445577',season:'off',seasonMotion:false},seen:{season:0,color:0}};
 const storage=memoryStorage();writeAppearanceRecord(user,storage,record);
 const read=oldShell(user,storage,{density:'compact'});
 assert.equal(read.mode,'light');assert.equal(read.color,'#445577');
 assert.equal(Object.hasOwn(read,'season'),false);
 const later={...user,appearance_defaults:{values:{mode:'dark',season:'autumn'},reset:{season:1}}};
 const stored=readAppearanceRecord(later,storage);
 assert.equal(resolveAppearance(later,stored).mode,'dark');assert.equal(resolveAppearance(later,stored).season,'autumn');
 assert.equal(resolveAppearance(later,stored).density,'compact');assert.equal(resolveAppearance(later,stored).seasonMotion,false);
 assert.equal(hasPersonalAppearance(later,stored,'season'),false);
 assert.equal(hasPersonalAppearance(later,stored,'color'),true);
});
test('old-shell edits after an observed reset can become new personal choices',()=>{
 const user={id:1,organization_id:2,appearance_defaults:{values:{mode:'dark',color:'#abcdef'},reset:{mode:1}}};
 const storage=memoryStorage();
 writeAppearanceRecord(user,storage,{values:{mode:'auto',density:'compact'},seen:{mode:1}});
 assert.equal(oldShell(user,storage,{mode:'light'}).mode,'auto');
 assert.equal(oldShell(user,storage,{}).color,'#abcdef');
 const stored=readAppearanceRecord(user,storage);
 assert.equal(stored.seen.mode,1);
 assert.equal(resolveAppearance(user,stored).mode,'light');
 assert.equal(resolveAppearance(user,stored).density,'compact');
 const newer={...user,appearance_defaults:{values:{mode:'dark',color:'#112233'},reset:{mode:1}}};
 assert.equal(resolveAppearance(newer,stored).color,'#112233');
});
test('an unobserved reset remains authoritative over old-shell edits, other fields survive',()=>{
 const old={id:1,organization_id:2,appearance_defaults:{values:{mode:'auto'}}},storage=memoryStorage();
 writeAppearanceRecord(old,storage,{values:{seasonMotion:false},seen:{}});
 oldShell(old,storage,{mode:'light',density:'compact'});
 const now={...old,appearance_defaults:{values:{mode:'dark'},reset:{mode:1}}};
 const read=readAppearance(now,storage);
 assert.equal(read.mode,'dark');assert.equal(read.density,'compact');assert.equal(read.seasonMotion,false);
});
test('shared metadata never duplicates a local wallpaper photo',()=>{
 const user={id:3,organization_id:9,appearance_defaults_api:1},storage=memoryStorage(),photo='data:image/jpeg;base64,/9j/2Q==';
 writeAppearanceRecord(user,storage,{values:{wallpaper:'custom',customWallpaper:photo},seen:{}});
 assert(!storage.getItem(appearanceMetadataKey(user)).includes(photo));
 assert.equal(readAppearance(user,storage).customWallpaper,photo);
 oldShell(user,storage,{customWallpaper:'',wallpaper:'none'});
 assert.equal(readAppearance(user,storage).wallpaper,'none');
 assert.equal(readAppearance(user,storage).customWallpaper,'');
});

test('a live new PWA uses the flat projection with a rolled-back server, then reconciles on re-upgrade',()=>{
 const oldServer={id:1,organization_id:2},storage=memoryStorage();
 const current={...oldServer,appearance_defaults_api:1,appearance_defaults:{values:{mode:'dark',color:'#abcdef'},reset:{mode:1}}};
 writeAppearanceRecord(current,storage,{values:{mode:'light',season:'off',seasonMotion:false},seen:{mode:1}});
 const before=storage.getItem(appearanceMetadataKey(current));
 assert.equal(readAppearance(oldServer,storage).mode,'light');
 const previous=readAppearanceRecord(oldServer,storage);
 const edited=editAppearanceRecord(oldServer,previous,{...resolveAppearance(oldServer,previous),mode:'auto'});
 writeAppearanceRecord(oldServer,storage,edited);
 assert.equal(storage.getItem(appearanceMetadataKey(current)),before,'Rolled-back server cannot overwrite reset metadata');
 const upgraded={...current,appearance_defaults:{values:{mode:'dark',color:'#445577'},reset:{mode:1}}};
 const restored=readAppearance(upgraded,storage);
 assert.equal(restored.mode,'auto');assert.equal(restored.color,'#445577');
 assert.equal(restored.seasonMotion,false);assert.equal(restored.season,'off');
});
