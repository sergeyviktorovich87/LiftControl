import test from 'node:test';
import assert from 'node:assert/strict';
import {DEFAULT_APPEARANCE,normalizeAppearance,readAppearance,appearanceKey,appearanceVariables,contrastRatio,PALETTES} from '../src/appearance.js';
test('untrusted stored preferences cannot inject CSS or exceed readable scale bounds',()=>{
 const value=normalizeAppearance({mode:'url(https://attacker)',color:'#fff;background:red',font:'url(https://attacker)',scale:10000,density:'tiny',contrast:'true'});
 assert.deepEqual(value,{mode:'dark',color:'#2563eb',font:'system',scale:140,density:'normal',contrast:false,wallpaper:'city',wallpaperTransparency:75,customWallpaper:'',lockOrientation:true});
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
  wallpaper:'city',wallpaperTransparency:75,customWallpaper:'',lockOrientation:true,
 });
 assert.deepEqual(normalizeAppearance({}),DEFAULT_APPEARANCE);
 const personal={mode:'light',color:'#237651',scale:130,density:'compact',wallpaper:'none',wallpaperTransparency:88};
 const storage={getItem:key=>key===appearanceKey(user)?JSON.stringify(personal):null};
 assert.deepEqual(readAppearance(user,storage),{...DEFAULT_APPEARANCE,...personal});
});
test('orientation lock defaults to enabled for old preferences and preserves an explicit opt-out',()=>{
 assert.equal(normalizeAppearance({font:'pt'}).lockOrientation,true);
 assert.equal(normalizeAppearance({lockOrientation:'false'}).lockOrientation,true);
 const user={id:1,organization_id:1};
 const storage={getItem:key=>key===appearanceKey(user)?'{"lockOrientation":false}':null};
 assert.equal(readAppearance(user,storage).lockOrientation,false);
 assert.equal(readAppearance({id:2,organization_id:1},storage).lockOrientation,true);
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
