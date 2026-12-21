const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const origin=process.env.SEASON_ORIGIN||'http://127.0.0.1:5173';
const engine=process.argv.includes('--webkit')?webkit:chromium;
(async()=>{
 const browser=await engine.launch({executablePath:engine===chromium?process.env.SEASON_CHROME||undefined:undefined,args:engine===chromium?['--no-sandbox']:[]});
 try{
  for(const width of [320,390]){
   const page=await browser.newPage({viewport:{width,height:740},serviceWorkers:'block'});
   const errors=[], api=[];page.on('pageerror',err=>errors.push(err.message));
   page.on('request',req=>{if(new URL(req.url()).pathname.startsWith('/api/'))api.push(req.url());});
   await page.clock.install({time:new Date('2026-12-21T09:00:00Z')});
   await page.goto(origin+'/tool/home-seasonal-fixture.html');
   await page.waitForFunction(()=>typeof window.setSeasonFixture==='function');
   const scene=page.locator('[data-home-seasonal]'),peek=page.locator('[data-peek-anchor]');
   const duty=page.locator('[data-seasonal-duty]'), CTA=page.getByRole('button',{name:'Новая заявка'});
   await scene.waitFor();
   assert.equal(await scene.evaluate(n=>getComputedStyle(n).pointerEvents),'none');
   assert.equal(await scene.getAttribute('aria-hidden'),'true');
   const oldDuty=await duty.boundingBox(),oldCTA=await CTA.boundingBox();
   if(engine===chromium)await page.screenshot({path:'/tmp/liftcontrol-season-winter-particle-scale-'+width+'.png'});
   const particles=await scene.locator('.season-particle').evaluateAll(nodes=>nodes.map(node=>{const style=getComputedStyle(node);return {expected:parseFloat(style.getPropertyValue('--size'))/2,width:parseFloat(style.width),height:parseFloat(style.height),pointer:style.pointerEvents};}));
   assert.equal(particles.length,14,'Keep the existing particle budget');
   assert.deepEqual(particles.map(p=>[p.width,p.height,p.pointer]),particles.map(p=>[p.expected,p.expected,'none']),'Winter particles halve in both dimensions without intercepting touch');
   assert.equal(await duty.evaluate(n=>getComputedStyle(n,'::after').height),'3px');
   assert.equal(await page.locator('.home-heading').evaluate(n=>getComputedStyle(n,'::after').pointerEvents),'none');
   assert.equal(await page.locator('.daily-sidebar').evaluate(n=>getComputedStyle(n,'::after').animationName),'home-seasonal-gap');
   await page.clock.fastForward(35000);
   await peek.waitFor();
   const first=await peek.getAttribute('data-peek-anchor');
   if(engine===chromium){
    await page.waitForFunction(()=>Number(getComputedStyle(document.querySelector('[data-peek-anchor] svg')).opacity)>.9);
    await page.screenshot({path:'/tmp/liftcontrol-season-winter-'+width+'.png'});
   }
   const r=await peek.boundingBox();
   assert(r.x>=0&&r.x+r.width<=width);
   assert.deepEqual(await duty.boundingBox(),oldDuty);
   assert.deepEqual(await CTA.boundingBox(),oldCTA);
   assert.equal(await peek.evaluate(n=>getComputedStyle(n).pointerEvents),'none');
   // Same viewport; the next eligible appearance must use a distinct unobstructed pocket.
   await page.clock.fastForward(16*60*1000);
   await page.evaluate(()=>window.setSeasonFixture({scopeKey:'second'}));
   await page.locator('[data-fixture-scope=second]').waitFor();
   await peek.waitFor({state:'detached'});
   await page.clock.fastForward(35000);
   await peek.waitFor();
   assert.notEqual(await peek.getAttribute('data-peek-anchor'),first);
   await page.evaluate(()=>window.setSeasonFixture({alarm:true}));
   await page.getByRole('button',{name:'Открытые застревания'}).waitFor();
   await scene.waitFor({state:'hidden'});
   await peek.waitFor({state:'hidden'});
   await CTA.click();
   assert.equal(await page.locator('output').innerText(),'Нажато: 1');
   await page.evaluate(()=>window.setSeasonFixture({alarm:false,dialog:true}));
   await page.getByRole('dialog',{name:'Рабочее окно'}).waitFor();
   await scene.waitFor({state:'hidden'});
   await page.evaluate(()=>window.setSeasonFixture({dialog:false,suspended:true}));
   await scene.waitFor({state:'detached'});
   await page.emulateMedia({reducedMotion:'reduce'});
   await page.evaluate(()=>window.setSeasonFixture({suspended:false,scopeKey:'third'}));
   await scene.waitFor();
   await page.locator('.home-seasonal-sky').waitFor({state:'hidden'});
   assert.equal(await duty.evaluate(n=>getComputedStyle(n,'::after').height),'3px');
   await page.clock.fastForward(16*60*1000);
   assert.equal(await peek.count(),0);
   await page.evaluate(()=>window.setSeasonFixture({season:'off'}));
   await scene.waitFor({state:'detached'});
   assert.equal(await duty.evaluate(n=>getComputedStyle(n,'::after').content),'none');
   assert.deepEqual(api,[]);
   assert.deepEqual(errors,[]);
   await page.close();
   console.log('PASS home season browser '+width+'px');
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
