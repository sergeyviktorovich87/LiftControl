const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PUSH_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;
 try{
  const context=await browser.newContext({viewport:{width:412,height:915}});
  await context.addInitScript(()=>{
   const key=new Uint8Array(65);key[0]=4;const publicKey=btoa(String.fromCharCode(...key)).replace(/=/g,'').replace(/\+/g,'-').replace(/\//g,'_');
   window.__pushFixture={publicKey,renewed:0,unsubscribed:0,permissionRequests:0,permission:'granted',current:null};
   const make=applicationServerKey=>({endpoint:'https://fcm.googleapis.com/fcm/send/browser-fixture',expirationTime:null,options:{applicationServerKey},toJSON(){return {endpoint:this.endpoint,keys:{p256dh:'abcdefghijklmnop',auth:'abcdefghijklmnop'}};},async unsubscribe(){window.__pushFixture.unsubscribed++;window.__pushFixture.current=null;localStorage.setItem('fixture-shared-push-subscription','0');return true;}});
   window.__pushFixture.current=make(key.buffer);
   const presence='fixture-shared-push-subscription';
   if(localStorage.getItem(presence)===null)localStorage.setItem(presence,'1');
   const registration={active:{},addEventListener(){},removeEventListener(){},async update(){},async showNotification(){},pushManager:{async getSubscription(){return localStorage.getItem(presence)==='1'?(window.__pushFixture.current||make(key.buffer)):null;},async subscribe(options){window.__pushFixture.renewed++;localStorage.setItem(presence,'1');return window.__pushFixture.current=make(options.applicationServerKey.buffer||options.applicationServerKey);}}};
   Object.defineProperty(navigator,'serviceWorker',{configurable:true,value:{controller:null,ready:Promise.resolve(registration),async register(){return registration;},async getRegistration(){return registration;},addEventListener(){},removeEventListener(){}}});
   Object.defineProperty(window,'PushManager',{value:class PushManager{},configurable:true});
   Object.defineProperty(Notification,'permission',{get:()=>window.__pushFixture.permission,configurable:true});Notification.requestPermission=async()=>{window.__pushFixture.permissionRequests++;return window.__pushFixture.permission;};
  });
  page=await context.newPage();let revision=1,signals=0,revisionRequests=0;const subscriptions=[],probes=[],errors=[];let currentUser=1,boundUser=null,ambiguousDelete=false,postHeld=null;page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/api/**',async route=>{
   const req=route.request(),path=new URL(req.url()).pathname.replace('/api/','');let value=[];
   if(path==='me/')value={id:currentUser,name:'Сергей',role:'ADMIN',organization:'Эверест',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'test',can_manage:true,can_manage_access:true,can_create_ticket:true,notification_live_api:1,notification_counts_api:1,notification_preferences_api:1};
   else if(path==='notifications/revision/'){revisionRequests++;value={revision:String(revision)};}
   else if(path==='notifications/counts/')value={unread:0,sections:{}};
   else if(path==='push/public-key/')value={enabled:true,public_key:await page.evaluate(()=>window.__pushFixture.publicKey)};
   else if(path==='push/subscription/'){
     const data=req.postDataJSON();
     if(data.expected_user!==currentUser)return route.fulfill({status:403,json:{detail:'Учётная запись изменилась.'}});
     if(req.method()==='POST'){subscriptions.push(data);boundUser=currentUser;if(postHeld){const hold=postHeld;postHeld=null;await hold();}}
     if(req.method()==='DELETE'&&boundUser===currentUser)boundUser=null;
     if(req.method()==='DELETE'&&ambiguousDelete){ambiguousDelete=false;return route.abort();}
     value={ok:true};
   }
   else if(path==='push/status/')value={devices:1,last_24h:{DISPLAYED:2}};
   else if(path==='push/test/'){assert.equal(req.postDataJSON().expected_user,currentUser);assert.equal(boundUser,currentUser);probes.push(req.postDataJSON());value={id:7};}
   else if(path==='push/test/7/')value={states:['DISPLAYED']};
   else if(path==='notifications/preferences/')value={ordinary:true,urgent:true,entrapment:true,updates:true,tasks:true,only_mine:false,quiet_enabled:false,quiet_start:'22:00',quiet_end:'08:00',muted_weekdays:[]};
   await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto((process.env.PUSH_ORIGIN||'http://127.0.0.1:5173')+'/#home');await page.getByRole('heading',{name:'Главная',exact:true}).waitFor();
  await page.waitForFunction(()=>window.localStorage.getItem('liftcontrol-push-enabled:1')==='1');assert(subscriptions.length>0,'Existing subscription must resync on app open without visiting settings');
  await page.waitForResponse(response=>response.url().includes('/api/notifications/revision/'));
  await page.evaluate(()=>{window.__liveSignals=0;window.addEventListener('liftcontrol-notifications-changed',()=>window.__liveSignals++);});
  revision=2;const started=Date.now();await page.waitForFunction(()=>window.__liveSignals>0,{},{timeout:6000});assert(Date.now()-started<6000,'New events must wake the open PWA promptly');assert(revisionRequests>=2);
  await page.evaluate(async()=>{const mod=await import('/src/pushSubscription.js');window.__pushFixture.current.options.applicationServerKey=new Uint8Array([1,2]).buffer;await mod.syncPush({id:1,organization_id:1});});assert.equal(await page.evaluate(()=>window.__pushFixture.renewed),1,'VAPID rotation renews an incompatible browser subscription');
  await page.evaluate(()=>location.hash='settings/notifications');await page.locator('.device-push-controls summary').click();
  const controls=page.locator('.device-push-controls');await controls.getByRole('button',{name:'Проверить доставку с сервера',exact:true}).click();await controls.getByText('Браузер подтвердил показ уведомления, отправленного сервером.',{exact:true}).waitFor();assert.equal(probes.length,1);assert(probes[0].endpoint.includes('browser-fixture'));
  await controls.getByRole('button',{name:'Отключить уведомления',exact:true}).click();await controls.getByText('Уведомления отключены на этом устройстве.',{exact:true}).waitFor();const before=subscriptions.length;
  const disabled=await page.evaluate(async()=>{window.dispatchEvent(new Event('online'));const mod=await import('/src/pushSubscription.js');return mod.syncPush({id:1,organization_id:1});});assert.equal(disabled,false);assert.equal(subscriptions.length,before,'Reconnect must respect a deliberate opt-out');
  await controls.getByRole('button',{name:'Проверить доставку с сервера',exact:true}).click();
  await controls.getByText('Включите уведомления на этом устройстве, затем повторите проверку доставки.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>localStorage.getItem('liftcontrol-push-enabled:1')),'0');
  assert.equal(probes.length,1,'Testing must not send a probe when disabled');
  assert.equal(subscriptions.length,before,'Testing must not register the disabled subscription');
  assert.equal(await page.evaluate(()=>window.__pushFixture.permissionRequests),0,'Server probe never requests a permission');

  assert.equal(boundUser,null,'Disabled user has no server binding on the shared browser endpoint');
  assert.equal(await page.evaluate(()=>localStorage.getItem('fixture-shared-push-subscription')),'1','Disable must not destroy the shared browser endpoint');
  const tab=await context.newPage();
  await tab.goto((process.env.PUSH_ORIGIN||'http://127.0.0.1:5173')+'/#settings/notifications');
  await tab.locator('.device-push-controls summary').click();
  await tab.getByRole('button',{name:'Включить уведомления',exact:true}).waitFor();
  assert.equal(subscriptions.length,before,'Another tab must honor the shared profile opt-out');
  await tab.close();

  currentUser=2;
  await page.evaluate(()=>localStorage.setItem('fixture-shared-push-subscription','0'));
  await page.reload();
  await controls.locator('summary').click();
  await page.waitForFunction(()=>window.__pushFixture.renewed===1);
  await controls.getByText('Подключено на этом устройстве.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.__pushFixture.permissionRequests),0,'Recovery with permission already granted never prompts');
  assert.equal(await page.evaluate(()=>localStorage.getItem('liftcontrol-push-enabled:1')),'0','Switching accounts must preserve the first preference');
  assert.equal(subscriptions.at(-1).expected_user,2,'Recovered browser endpoint must be bound to the current account');

  await controls.getByRole('button',{name:'Отключить уведомления',exact:true}).click();
  await controls.getByText('Уведомления отключены на этом устройстве.',{exact:true}).waitFor();
  await controls.getByRole('button',{name:'Включить уведомления',exact:true}).click();
  await controls.getByText('Системные уведомления подключены.',{exact:false}).waitFor();
  assert.equal(await page.evaluate(()=>localStorage.getItem('liftcontrol-push-enabled:2')),'1','Only an explicit enable overrides opt-out');
  assert.equal(await page.evaluate(()=>window.__pushFixture.permissionRequests),1);
  // Keep the tab for user 2 alive while another tab logs in as user 3.
  boundUser=null; // Logout revokes the old account's server binding.
  currentUser=3;
  const next=await context.newPage();
  await next.goto((process.env.PUSH_ORIGIN||'http://127.0.0.1:5173')+'/#settings/notifications');
  await next.locator('.device-push-controls summary').click();
  await next.getByText('Подключено на этом устройстве.',{exact:true}).waitFor();
  assert.equal(boundUser,3);
  const oldProbes=probes.length;
  await controls.getByRole('button',{name:'Проверить доставку с сервера',exact:true}).click();
  await controls.getByText('Учётная запись изменилась. Откройте настройки заново.',{exact:true}).waitFor();
  assert.equal(probes.length,oldProbes);
  await controls.getByRole('button',{name:'Отключить уведомления',exact:true}).click();
  await controls.getByText('Учётная запись изменилась. Откройте настройки заново.',{exact:true}).waitFor();
  assert.equal(boundUser,3,'A stale account must not remove the new account binding');
  assert.equal(await next.evaluate(()=>localStorage.getItem('fixture-shared-push-subscription')),'1');
  ambiguousDelete=true;
  const live=next.locator('.device-push-controls');
  await live.getByRole('button',{name:'Отключить уведомления',exact:true}).click();
  await live.getByText('Выбор сохранён. Сервер ещё не подтвердил отключение, повторите отключение.',{exact:true}).waitFor();
  assert.equal(await next.evaluate(()=>localStorage.getItem('liftcontrol-push-enabled:3')),'0');
  await live.getByRole('button',{name:'Повторить отключение',exact:true}).click();
  await live.getByText('Уведомления отключены на этом устройстве.',{exact:true}).waitFor();
  assert.equal(boundUser,null);
  await next.reload();
  await live.locator('summary').click();
  await live.getByRole('button',{name:'Включить уведомления',exact:true}).waitFor();
  assert.equal(boundUser,null,'Reload must not rebind after ambiguous opt-out and explicit retry');

  const prior=subscriptions.length;
  const blocked=await next.evaluate(async()=>{
   const saved=Storage.prototype.setItem;
   Storage.prototype.setItem=function(){throw new DOMException('Blocked','SecurityError');};
   try{
    const mod=await import('/src/pushSubscription.js');
    return await mod.syncPush({id:3,organization_id:1},{enable:true});
   }finally{Storage.prototype.setItem=saved;}
  });
  assert.equal(blocked,false,'Unavailable storage must fail closed even on explicit activation');
  assert.equal(subscriptions.length,prior);
  // No Web Locks: an already sent registration completes after account 3 opts out.
  let seenPost,finishPost;
  const postStarted=new Promise(resolve=>{seenPost=resolve;});
  postHeld=()=>{seenPost();return new Promise(resolve=>{finishPost=resolve;});};
  const inFlight=next.evaluate(async()=>{
   const mod=await import('/src/pushSubscription.js');
   Object.defineProperty(navigator,'locks',{value:undefined,configurable:true});
   localStorage.removeItem('liftcontrol-push-enabled:3');
   window.__pushAbort=new AbortController();
   return mod.syncPush({id:3,organization_id:1},{signal:window.__pushAbort.signal});
  });
  await postStarted;
  await page.evaluate(()=>localStorage.setItem('liftcontrol-push-enabled:3','0'));
  await next.evaluate(()=>window.__pushAbort.abort());
  finishPost();
  assert.equal(await inFlight,false);
  assert.equal(boundUser,null,'A committed registration is detached after the concurrent opt-out, even if the initiating tab cancels');
  assert.equal(await next.evaluate(()=>localStorage.getItem('liftcontrol-push-enabled:3')),'0');
  assert.deepEqual(errors,[]);console.log('PASS WebPush: automatic account-bound re-registration, VAPID rotation, scoped server probe and persistent opt-out, prompt live signal');await browser.close();
 }catch(e){if(page&&!page.isClosed())await page.screenshot({path:'/tmp/lift-push-reliability-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
