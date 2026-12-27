const assert=require('node:assert/strict');
const {chromium,webkit}=require('playwright');
const engine=process.argv.includes('--webkit')?webkit:chromium;
const origin=process.env.HOLIDAY_ORIGIN||'http://127.0.0.1:5173';
(async()=>{
 const browser=await engine.launch({executablePath:engine===chromium?process.env.HOLIDAY_CHROME||undefined:undefined,args:engine===chromium?['--no-sandbox']:[]});
 try{
  for(const width of [320,390,768,1440]){
   const page=await browser.newPage({viewport:{width,height:800}});
   const errors=[],remote=[];
   page.on('pageerror',e=>errors.push(e.message));
   page.on('request',r=>{if(!r.url().startsWith(origin)&&!r.url().startsWith('data:'))remote.push(r.url());});
   await page.clock.install({time:new Date('2026-12-27T09:00:00Z')});
   await page.goto(origin+'/tool/holiday-fixture.html');
   await page.waitForFunction(()=>typeof window.fixture==='function');
   const overlay=page.locator('[data-holiday-overlay]'),duty=page.locator('[data-seasonal-duty]'),cta=page.getByRole('button',{name:'Новая заявка'});
   assert.equal(await overlay.evaluate(e=>getComputedStyle(e).pointerEvents),'none');
   assert.equal(await overlay.locator('.holiday-particle').count(),38);
   const cap=await duty.evaluate(async e=>{
    const style=getComputedStyle(e,'::after');
    const url=style.backgroundImage.match(/^url\(["']?(data:image\/webp;base64,[A-Za-z0-9+/=]+)["']?\)$/)?.[1];
    if(!url)throw Error('Missing local snow sprite');
    const img=new Image();img.src=url;await img.decode();
    return {imageWidth:img.naturalWidth,imageHeight:img.naturalHeight,height:parseFloat(style.height),top:parseFloat(style.top),repeat:style.backgroundRepeat,pointer:style.pointerEvents};
   });
   assert.equal(cap.imageWidth,1440);assert.equal(cap.imageHeight,101);
   assert(cap.height>=16&&cap.height<=22&&cap.top<0&&cap.height+cap.top<=6.1,'Snow is above the upper border and never covers card text');
   assert.equal(cap.repeat,'no-repeat');assert.equal(cap.pointer,'none');
   const dutyBox=await duty.boundingBox(),ctaBox=await cta.boundingBox();
   await page.clock.fastForward(90_001);
   const peek=overlay.locator('[data-holiday-peek]');
   await peek.waitFor();
   assert.equal(await peek.evaluate(e=>getComputedStyle(e).pointerEvents),'none');
   await page.waitForFunction(()=>{const img=document.querySelector('[data-holiday-peek] img');return img?.complete&&img.naturalWidth>0;});
   const rect=await peek.boundingBox();
   assert(rect.x>=0&&rect.x+rect.width<=width&&rect.y>=0&&rect.y+rect.height<=800);
   if(process.env.HOLIDAY_SCREENSHOTS){
    await page.clock.runFor(950);
    await page.screenshot({path:process.env.HOLIDAY_SCREENSHOTS+'/holiday-'+width+'.png'});
   }
   await page.clock.runFor(4000);
   await peek.waitFor({state:'detached'});
   await cta.click();assert.equal(await page.locator('output').innerText(),'Нажато: 1');
   assert.deepEqual(await duty.boundingBox(),dutyBox);assert.deepEqual(await cta.boundingBox(),ctaBox);
   await page.evaluate(()=>window.fixture({alarm:true}));await overlay.waitFor({state:'hidden'});
   await page.evaluate(()=>window.fixture({dialog:true}));await overlay.waitFor({state:'hidden'});
   await page.evaluate(()=>window.fixture({page:'objects'}));
   await overlay.waitFor();assert.equal(await overlay.locator('.holiday-particle').count(),38);
   await page.emulateMedia({reducedMotion:'reduce'});await overlay.locator('.holiday-sky').waitFor({state:'hidden'});
   await page.clock.fastForward(90_001);assert.equal(await peek.count(),0);
   await page.emulateMedia({reducedMotion:'no-preference'});
   await page.evaluate(()=>window.fixture({effects:false}));await overlay.locator('.holiday-sky').waitFor({state:'hidden'});
   await page.evaluate(()=>window.fixture({active:false}));await overlay.waitFor({state:'detached'});
   assert.deepEqual(errors,[]);assert.deepEqual(remote,[]);
   assert(!(await page.evaluate(()=>window.logs)).some(s=>s.includes('error')));
   await page.close();
   console.log('PASS holiday browser '+width+'px');
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
