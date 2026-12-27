const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const {dismissWhatsNew}=require('./dismiss-whats-new.cjs');
const origin=process.env.SEASON_ORIGIN||'http://127.0.0.1:5173';
const engine=process.argv.includes('--webkit')?webkit:chromium;
(async()=>{
 const browser=await engine.launch({executablePath:engine===chromium?process.env.SEASON_CHROME||undefined:undefined,args:engine===chromium?['--no-sandbox']:[]});
 try{
  const p=await browser.newPage({viewport:{width:390,height:780},locale:'ru-RU',serviceWorkers:'block'});
  const apiErrors=[],tickets=[];
  const profile={id:81,name:'Диспетчер',role:'ADMIN',organization_id:4,organization:'Мегаполис',organizations:[],timezone:'Asia/Yakutsk',csrf:'fixture',can_create_ticket:true,home_feed_api:1,duty_shift:{technician_name:'Игорь Кантемиров',end:'2026-12-22T00:00:00Z'}};
  p.on('pageerror',error=>apiErrors.push(error.message));
  await p.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true}));
  // A dev-only network shim augments the real hook's typed result during the test.
  // The actual App, real hook and renderer still execute; no test switch ships in runtime.
  const appearanceShim=u=>u.pathname==='/src/useAppearance.js'&&!u.searchParams.has('season-test-original');
  await p.route(appearanceShim,route=>route.fulfill({
   contentType:'application/javascript',
   body:`import original from '/src/useAppearance.js?season-test-original';
    export default function useAppearance(user) {
     const [value,save]=original(user);
     return [user&&globalThis.__seasonFixture?{...value,...globalThis.__seasonFixture}:value,save];
    }`,
  }));
  let alarms=0,ticketReads=0,profileStatus=503;
  await p.route('**/api/**',route=>{
   const path=new URL(route.request().url()).pathname;
   let value=[];
   if(path==='/api/me/') {
    if(profileStatus!==200)return route.fulfill({status:profileStatus,json:{detail:'Профиль временно недоступен.'}});
    value=profile;
   }
   if(path==='/api/tickets/'){value=tickets;ticketReads++;}
   if(path==='/api/home/feed/')value={results:[],count:0,counts:{alarms}};
   if(path==='/api/home/condition/')value={};
   return route.fulfill({json:value});
  });
  await p.clock.install({time:new Date('2026-12-19T09:00:00Z')});
  await p.goto(origin+'/#home');
  const boot=p.getByRole('heading',{name:'Вход в рабочую панель'});
  const retry=p.getByRole('button',{name:'Повторить',exact:true});
  await boot.waitFor();
  await p.getByText('Профиль временно недоступен.',{exact:true}).waitFor();
  assert.equal(await p.getByRole('link',{name:'Войти',exact:true}).getAttribute('href'),'/login/');
  assert.equal(await p.locator('.boot .settings-panel, .shell, [data-home-seasonal]').count(),0);
  profileStatus=401;
  await retry.click();
  await p.getByText('Войдите в систему.',{exact:true}).waitFor();
  assert.equal(await p.locator('.boot .settings-panel, .shell, [data-home-seasonal]').count(),0);
  profileStatus=200;
  await retry.click();
  await dismissWhatsNew(p);
  const scene=p.locator('.home-shell > [data-home-seasonal]'),CTA=p.locator('.daily-create'),duty=p.locator('[data-seasonal-duty]');
  await CTA.waitFor();await duty.waitFor();
  await p.getByText('Заявок за сегодня нет',{exact:true}).waitFor();
  assert(ticketReads>0);
  assert.equal(await scene.count(),0,'Current actual appearance default must not mount effects');
  const setAppearance=value=>p.evaluate(v=>{
   globalThis.__seasonFixture=v;
   window.dispatchEvent(new StorageEvent('storage',{key:'workspace.appearance.v1:81:4'}));
  },value);
  const originalCTA=await CTA.boundingBox(),originalDuty=await duty.boundingBox();
  await setAppearance({season:'winter',seasonMotion:true});
  await scene.waitFor();
  const figure=scene.locator('[data-peek-anchor]');
  await p.clock.fastForward(35000);
  await figure.waitFor();
  const box=await figure.boundingBox(); assert(box.x>=0&&box.x+box.width<=390);
  assert.equal(await figure.evaluate(n=>getComputedStyle(n).pointerEvents),'none');
  assert.deepEqual(await CTA.boundingBox(),originalCTA);
  assert.deepEqual(await duty.boundingBox(),originalDuty);
  if(engine===chromium){
   await p.waitForFunction(()=>Number(getComputedStyle(document.querySelector('[data-peek-anchor] svg')).opacity)>.9);
   await p.screenshot({path:'/tmp/liftcontrol-season-winter-main-390.png'});
  }
  await p.getByRole('button',{name:'Открыть боковое меню'}).click();
  await scene.waitFor({state:'detached'});
  await p.getByRole('button',{name:'Закрыть боковое меню'}).click();
  await scene.waitFor();
  await CTA.click();
  await scene.waitFor({state:'detached'});
  await p.keyboard.press('Escape');
  await scene.waitFor();
  // A drawer-triggered real release dialog inhibits motion independently of App ticket modals.
  await p.getByRole('button',{name:'Открыть боковое меню'}).click();
  await p.getByRole('button',{name:'Что нового',exact:true}).click();
  await scene.waitFor({state:'detached'});
  await dismissWhatsNew(p);await scene.waitFor();
  const add=async(id,priority)=>{
   tickets.unshift({id,address:'ул. Северная, 44',priority,status:'NEW',created_by:22,title:'Заклинило двери'});
   const reply=p.waitForResponse(async r=>new URL(r.url()).pathname==='/api/tickets/'&&r.ok()&&(await r.json()).some(t=>t.id===id));
   await p.evaluate(()=>window.dispatchEvent(new Event('liftcontrol-notifications-changed')));
   const refresh=setInterval(()=>p.evaluate(()=>window.dispatchEvent(new Event('liftcontrol-notifications-changed'))).catch(()=>{}),150);
   try{await reply;}finally{clearInterval(refresh);}
  };
  await add(400,'NORMAL');
  await p.locator('.new-ticket-notice').getByText('Новая заявка №400',{exact:true}).waitFor();
  await scene.waitFor();
  // App stops the scene for an active alarm even before /home/feed/ knows about it.
  await add(401,'ENTRAPMENT');
  await scene.waitFor({state:'detached'});
  assert.equal(alarms,0);
  // A closed alarm does not permanently suppress the user setting.
  tickets.splice(0,1,{...tickets[0],status:'DONE'});
  await p.clock.fastForward(9000);await scene.waitFor();
  // Simulate the independent feed observing another alarm, with the global list still clear.
  alarms=1;
  await p.clock.fastForward(32000);
  await p.getByRole('button',{name:/Открытые застревания/}).waitFor();
  await scene.waitFor({state:'hidden'});
  assert.equal(await scene.count(),1,'Feed-only alarm uses fail-closed CSS guard');
  alarms=0;
  await p.clock.fastForward(32000);
  await p.getByRole('button',{name:/Открытые застревания/}).waitFor({state:'detached'});
  await scene.waitFor();
  await setAppearance({season:'winter',seasonMotion:false});
  await p.locator('[data-home-seasonal=winter][data-motion=off]').waitFor();
  assert.equal(await duty.evaluate(n=>getComputedStyle(n,'::after').height),'3px');
  await setAppearance({season:'off'});
  await scene.waitFor({state:'detached'});
  await setAppearance({season:'spring'});
  await scene.waitFor();
  await p.evaluate(()=>{location.hash='tickets';});
  await scene.waitFor({state:'detached'});
  // This phase uses only the genuine hook and the /me policy response shape.
  // Simulate a device preference surviving a rollout, then a confirmed selected-field replacement.
  await p.evaluate(()=>{
   delete globalThis.__seasonFixture;
   localStorage.setItem('workspace.appearance.v1:81:4',JSON.stringify({mode:'dark',density:'compact'}));
   localStorage.setItem('workspace.appearance.v1:81:4:personal',JSON.stringify({
    schema:3,values:{season:'autumn',seasonMotion:false,density:'compact'},seen:{season:0,density:0},
    mirror:{mode:'dark',density:'compact'},known:{}
   }));
  });
  const policy={values:{season:'winter',density:'spacious'},reset:{},generation:1};
  profile.appearance_defaults_api=1;
  profile.appearance_defaults=policy;
  const openHome=async()=>{
   const result=p.waitForResponse(r=>new URL(r.url()).pathname==='/api/me/'&&r.ok());
   await p.evaluate(()=>{
    location.hash='home';
    window.dispatchEvent(new StorageEvent('storage',{key:'workspace.appearance.v1:81:4'}));
    window.dispatchEvent(new Event('focus'));
   });
   // The watchdog may be in flight: give it a deterministic polling boundary.
   await p.clock.fastForward(16000);
   await result;
  };
  await openHome();
  await p.locator('[data-home-seasonal=autumn][data-motion=off]').waitFor();
  assert.equal(await p.locator('html').getAttribute('data-density'),'compact');
  // Same shape persisted by a successful PATCH with force/confirm on season alone.
  profile.appearance_defaults={...policy,reset:{season:1},generation:2};
  await openHome();
  await p.locator('[data-home-seasonal=winter][data-motion=off]').waitFor();
  assert.equal(await p.locator('html').getAttribute('data-density'),'compact');
  assert.equal(await p.locator('[data-peek-anchor]').count(),0);
  // An old server does not publish managed policy, but base personal choices are usable.
  delete profile.appearance_defaults_api;delete profile.appearance_defaults;
  await openHome();
  await CTA.waitFor();
  assert.equal(await scene.count(),0);
  assert.equal(await p.locator('html').getAttribute('data-density'),'compact');
  // On return to the new server the separate season-motion preference still applies.
  profile.appearance_defaults_api=1;
  profile.appearance_defaults={...policy,reset:{season:1},generation:2};
  await openHome();
  await p.locator('[data-home-seasonal=winter][data-motion=off]').waitFor();
  assert.equal(await p.locator('html').getAttribute('data-density'),'compact');
  // A real open PWA crosses into the festive window without a reload.
  await p.clock.setSystemTime(new Date('2026-12-27T09:00:00Z'));
  await p.clock.fastForward(31000);
  const holiday=p.locator('[data-holiday-overlay]');
  await holiday.waitFor();
  await scene.waitFor({state:'detached'});
  assert.equal(await holiday.getAttribute('aria-hidden'),'true');
  await holiday.locator('.holiday-sky').waitFor({state:'hidden'}); // personal reduced effects
  await setAppearance({holiday:true,seasonMotion:true});
  await holiday.locator('.holiday-sky').waitFor();
  assert.equal(await holiday.locator('.holiday-particle').count(),38);
  await p.evaluate(()=>{location.hash='tickets';});
  await p.waitForFunction(()=>location.hash==='#tickets'&&!document.querySelector('.home-shell'));
  await holiday.waitFor();
  await p.evaluate(()=>{location.hash='home';});
  await CTA.waitFor();
  await add(402,'EMERGENCY');
  await holiday.waitFor({state:'detached'});
  tickets.splice(0,1,{...tickets[0],status:'DONE'});
  await p.clock.fastForward(9000);
  await holiday.waitFor();
  await setAppearance({holiday:false,season:'winter',seasonMotion:true});
  await holiday.waitFor({state:'detached'});
  await scene.waitFor();
  await setAppearance({holiday:true,season:'off',seasonMotion:true});
  await holiday.waitFor();
  await p.clock.setSystemTime(new Date('2027-01-15T00:00:00Z'));
  await p.clock.fastForward(31000);
  await holiday.waitFor({state:'detached'});
  assert.deepEqual(apiErrors,[]);
  console.log('PASS actual LiftControl PWA seasonal wiring: 503/401/recovery, default, clear position, menu and dialogs, normal and critical notices, direct/feed alarm, motion off and route restriction');
  await p.close();
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
