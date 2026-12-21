const {dismissWhatsNew}=require('./dismiss-whats-new.cjs');
const {version}=require('../package.json');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const origin=process.env.SETTINGS_TEST_ORIGIN||'http://127.0.0.1:5173';
const sectionTitles={profile:'Профиль',notifications:'Уведомления',appearance:'Оформление','work-schedule':'Рабочий график организации',organizations:'Организации',team:'Сотрудники и доступ',application:'Приложение и обновления',diagnostics:'Диагностика'};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.SETTINGS_CHROME_EXECUTABLE||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
 for(const role of ['ADMIN','MECHANIC','ADJUSTER']){
  const context=await browser.newContext({viewport:{width:1440,height:1000},hasTouch:role==='MECHANIC',locale:'ru-RU',permissions:['clipboard-read','clipboard-write']});
  if(role==='MECHANIC')await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true}));
  await context.addInitScript(()=>{
   let subscription=null;const worker={pushManager:{getSubscription:async()=>subscription,subscribe:async()=>subscription={endpoint:'https://fcm.googleapis.com/fcm/send/test',toJSON:()=>({endpoint:'https://fcm.googleapis.com/fcm/send/test',keys:{p256dh:'abcdefghijklm',auth:'abcdefghijklm'}}),unsubscribe:async()=>{subscription=null;return true;}}},showNotification:async()=>{}};
   Object.defineProperty(window,'Notification',{value:{permission:sessionStorage.getItem('fixture-push-permission')||'default',requestPermission:async()=>{window.__pushPermissionPrompts=(window.__pushPermissionPrompts||0)+1;window.Notification.permission='granted';return 'granted';}},configurable:true});
   if(sessionStorage.getItem('fixture-push-unsupported')==='1')delete window.PushManager;
   else Object.defineProperty(window,'PushManager',{value:function(){},configurable:true});
   Object.defineProperty(navigator,'serviceWorker',{value:{getRegistration:async()=>worker,register:async()=>worker,ready:Promise.resolve(worker),addEventListener:()=>{},removeEventListener:()=>{}},configurable:true});
  });
  const page=await context.newPage(),errors=[],posted=[];
  const longName='Александр Александрович Константинопольский — механик и наладчик';
  const organization='Мегаполис — обслуживание лифтов и инженерного оборудования';
  const admin=role==='ADMIN';
  const organizations=[{id:1,name:organization,role},{id:2,name:'Эверест — монтаж и обслуживание',role:admin?'ADMIN':'MECHANIC'}];
  const profile={id:1,name:'Сергей Александрович',role,organization,organization_id:1,organizations,timezone:'Asia/Chita',csrf:'settings-fixture',can_manage:admin,can_manage_access:admin,is_superuser:admin,can_commissioning:false,commissioning_only:role==='ADJUSTER'};
  if(role!=='ADJUSTER')profile.ticket_routing={reason:'lift',available:false};
  profile.avatar_api=1;profile.appearance_defaults_api=1;
  profile.appearance_defaults={values:{},reset:{},generation:0};
  let avatarRevision=0;
  const avatarBytes=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jA1sAAAAASUVORK5CYII=','base64');
  let routing={enabled:false,start:'09:00',end:'18:00',weekends:[5,6],days_off:[],working_dates:[]};
  let preferences={only_mine:false,quiet_enabled:true,quiet_start:'22:00',quiet_end:'08:00',muted_weekdays:[5,6]};
  let host={state:'current',reachable:true,target:'0.13.22',request_id:0,auto_enabled:true};
  const members=[{id:1,user:1,name:'Сергей Александрович',role:'ADMIN',active:true},{id:2,user:2,name:longName,role:'MECHANIC',active:true,technician:2,can_commissioning:true,password_setup_pending:true}];
  for(let id=3;id<=100;id++)members.push({id,user:id,name:'Сотрудник '+String(id).padStart(3,'0'),role:'MECHANIC',active:id%4!==0});
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname.replace('/api/','');
   let value=[];
   if(path!=='me/avatar/'&&request.method()!=='GET')posted.push({path,body:request.postDataJSON()});
   if(path==='me/')value=profile;
   else if(path==='appearance-defaults/'){
    if(request.method()==='GET')value=new URL(request.url()).searchParams.get('scope')==='all'?{revisions:{1:0,2:0}}:{organization_id:1,...profile.appearance_defaults};
    else{const body=request.postDataJSON();profile.appearance_defaults={values:body.values,reset:body.replace_personal?{season:1}:{},generation:1};value={organizations_updated:2};}
   }
   else if(path==='me/avatar/'){
    if(request.method()==='GET'){await route.fulfill({status:200,contentType:'image/png',body:avatarBytes});return;}
    if(request.method()==='POST'){
     assert.match(request.headers()['content-type'],/^multipart\/form-data/);
     profile.avatar_url='/api/me/avatar/?organization=1&v='+ ++avatarRevision;
    }else if(request.method()==='DELETE')profile.avatar_url=null;
    value={avatar_url:profile.avatar_url};
   }
   else if(path==='duty/routing/'){
    if(request.method()==='PUT'){
     const {previous,policy}=request.postDataJSON();
     assert.deepEqual(previous,routing);
     routing=policy;
    }
    value=routing;
   }
   else if(path==='organizations/')value={csrf:'settings-fixture',organizations};
   else if(path==='organizations/1/'&&request.method()==='PATCH'){
    const {name,timezone}=request.postDataJSON();
    profile.organization=organizations[0].name=name;
    profile.timezone=timezone;
    value={id:1,name,timezone};
   }
   else if(path==='organizations/members/')value=members;
   else if(path==='organizations/invites/')value=[{id:9,role:'MECHANIC',expires_at:'2099-01-01T00:00:00Z',used_at:null,revoked_at:null}];
   else if(path==='organizations/members/create/')value={username:'new-worker',setup_url:origin+'/employee-password/?token='+('very-long-test-token-'.repeat(12)),expires_at:'2099-01-01'};
   else if(path==='notification-preferences/'){
    if(request.method()==='PATCH')preferences={...preferences,...request.postDataJSON()};
    value=preferences;
   }else if(path==='updates/system/'){
    if(request.method()==='POST'){host={...host,state:'available',target:'0.13.23',request_id:1};value={request_id:1};}
    else value={installed:'0.13.22',host,pending:null,worker_status:{
     updated:Math.floor(Date.now()/1000),stale:false,workers:{
      'push-worker':{state:'running'},'native-push-worker':{state:'stopped',exit_code:137,oom:true},
      'inspection-reminder-worker':{state:'image_mismatch'},
     },
    }};
   }else if(path==='updates/')value={installed:{panel:'0.13.22'}};
   else if(path==='push/public-key/')value={enabled:true,public_key:btoa('a'.repeat(65))};
   else if(path==='push/subscription/')value={ok:true};
   else if(path==='technicians/')value=members.map(m=>({id:m.id,full_name:m.name,active:m.active,role:'MECHANIC'}));
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto(origin+'/#settings');
  await page.getByRole('heading',{name:'Настройки',exact:true}).waitFor();
  const root=page.locator('.settings-page'),nav=page.getByRole('navigation',{name:'Разделы настроек'});
  const open=async id=>{
   if(!await nav.isVisible())await root.getByRole('button',{name:'Все настройки',exact:true}).click();
   const item=nav.getByRole('button').filter({has:page.getByText(sectionTitles[id],{exact:true})});
   const geometry=()=>item.evaluate(el=>{
    const bar=document.querySelector('.topbar').getBoundingClientRect(),r=el.getBoundingClientRect(),n=getComputedStyle(el.closest('nav'));
    return {header:bar.height,barBottom:bar.bottom,top:r.top,viewport:[innerWidth,innerHeight],sticky:n.position==='sticky'?parseFloat(n.top):null};
   });
   const before=await geometry();
   if(before.sticky!==null)assert(before.sticky>=before.header,'Settings rail starts below sticky header: '+JSON.stringify(before));
   if(before.top<before.barBottom)await item.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
   try{await item.click();}catch(e){console.error('Settings row click geometry',role,id,await geometry());throw e;}
   await root.locator(`.settings-section[aria-label="${sectionTitles[id]}"]`).waitFor();
  };
  const layout=async label=>{
   const result=await page.evaluate(()=>{
    const overflow=document.documentElement.scrollWidth>innerWidth+1;
    const outside=[...document.querySelectorAll('.settings-page input,.settings-page select,.settings-page button,.settings-page textarea')].filter(el=>el.getClientRects().length).filter(el=>{const r=el.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(el=>el.getAttribute('aria-label')||el.textContent||el.tagName);
    const overlap=[];
    for(const form of document.querySelectorAll('.settings-page .access-form,.settings-page .member-access,.settings-page .range')){
     const items=[...form.querySelectorAll('input,select,button')].filter(el=>el.getClientRects().length).map(el=>el.getBoundingClientRect());
     for(let a=0;a<items.length;a++)for(let b=a+1;b<items.length;b++){const x=items[a],y=items[b];if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>2&&Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>2)overlap.push([a,b]);}
    }
    return {overflow,outside,overlap};
   });
   assert(!result.overflow&&result.outside.length===0&&result.overlap.length===0,label+': '+JSON.stringify(result));
  };
  const ids=Object.keys(sectionTitles).filter(id=>admin||!['team','work-schedule'].includes(id));
  for(const [width,height] of [[2560,1440],[1440,1000],[1024,768],[768,1024],[412,915],[360,780],[320,640]]){
   await page.setViewportSize({width,height});
   for(const id of ids){await open(id);await layout(role+' '+width+' '+id);}
  }
  await open('profile');
  const avatarCard=root.locator('.profile-photo-card');
  const photoInput=avatarCard.locator('input[type=file]');
  for(const [index,name] of ['profile.png','replacement.png'].entries()){
   await photoInput.setInputFiles({name,mimeType:'image/png',buffer:avatarBytes});
   await avatarCard.getByRole('status').getByText('Фото профиля сохранено.',{exact:true}).waitFor();
   await avatarCard.locator('img[src$="v='+(index+1)+'"]').waitFor();
  }
  await page.reload();
  await avatarCard.getByRole('button',{name:'Заменить фото',exact:true}).waitFor();
  await avatarCard.getByRole('button',{name:'Удалить фото',exact:true}).click();
  await avatarCard.getByRole('button',{name:'Добавить фото',exact:true}).waitFor();
  assert.equal(await avatarCard.locator('img').count(),0);
  if(admin){
   await open('work-schedule');
   await page.getByLabel('Начало рабочего дня').fill('08:30');
   await page.getByRole('button',{name:'Сб',exact:true}).click();
   await page.getByLabel('Вне рабочего времени — все заявки дежурному').check();
   await page.getByLabel('Дополнительные выходные и праздники').fill('2026-12-31');
   await page.getByRole('button',{name:'Добавить дату',exact:true}).first().click();
   await page.getByRole('button',{name:'Сохранить график',exact:true}).click();
   await page.getByRole('status').filter({hasText:'Рабочий график сохранён'}).waitFor();
   assert.deepEqual(routing,{enabled:true,start:'08:30',end:'18:00',weekends:[6],days_off:['2026-12-31'],working_dates:[]});
   await page.reload();
   assert.equal(await page.getByLabel('Начало рабочего дня').inputValue(),'08:30');
  }else{
   assert.equal(await nav.getByRole('button').filter({hasText:sectionTitles['work-schedule']}).count(),0);
  }
  await open('organizations');
  const editOrganization=root.getByRole('button',{name:'Редактировать организацию',exact:true});
  assert.equal(await editOrganization.count(),admin?1:0);
  if(admin){
   await editOrganization.click();
   const editor=page.getByRole('dialog',{name:'Редактировать организацию'});
   await editor.getByLabel('Название организации',{exact:true}).fill('Эверест Север');
   await editor.getByLabel('Часовой пояс',{exact:true}).selectOption('Asia/Yakutsk');
   await editor.getByRole('button',{name:'Сохранить',exact:true}).click();
   await editor.waitFor({state:'hidden'});
   await page.waitForFunction(()=>document.title==='Эверест Север');
   assert(posted.some(r=>r.path==='organizations/1/'&&r.body.timezone==='Asia/Yakutsk'));
   await page.setViewportSize({width:1440,height:1000});
   await open('team');
   assert.equal(await page.locator('.staff-row:visible').count(),20,'100 employees render only 20 compact rows');
   assert.equal(await page.locator('.member-access:visible').count(),0,'No expanded employee editors by default');
   await page.getByRole('navigation',{name:'Страницы сотрудников'}).getByRole('button',{name:'Далее',exact:true}).click();
   await page.getByLabel('Поиск сотрудника',{exact:true}).fill('Сотрудник 100');
   assert.equal(await page.locator('.staff-row:visible').count(),1);
   await page.getByLabel('Поиск сотрудника',{exact:true}).fill(longName);
   await page.getByRole('button',{name:'Изменить доступ: '+longName,exact:true}).click();
   await page.getByRole('dialog',{name:'Доступ сотрудника'}).waitFor();
   await page.setViewportSize({width:320,height:740});await layout('Employee access dialog 320');
   await page.getByRole('button',{name:'Закрыть',exact:true}).click();
   await page.setViewportSize({width:1440,height:1000});
   await page.goto(origin+'/#settings/notifications');
   const device=page.locator('details.device-push-controls');
   const deviceSummary=device.locator('summary');
   await deviceSummary.getByText('Нужно разрешение',{exact:false}).waitFor();
   assert.equal(await page.getByRole('heading',{name:'Включение уведомлений',exact:true}).count(),0);
   assert.equal(await device.getAttribute('open'),null);
   assert.equal(await page.evaluate(()=>window.__pushPermissionPrompts||0),0);
   await page.evaluate(()=>sessionStorage.setItem('fixture-push-unsupported','1'));
   await page.reload();
   await deviceSummary.getByText('Недоступно',{exact:false}).waitFor();
   assert.equal(await device.getAttribute('open'),null);
   await deviceSummary.click();
   await device.getByText('Браузер не поддерживает push по этому адресу.',{exact:false}).waitFor();
   assert.equal(await device.locator('button:enabled').count(),0);
   assert.equal(await page.evaluate(()=>window.__pushPermissionPrompts||0),0);
   await page.evaluate(()=>{
    sessionStorage.removeItem('fixture-push-unsupported');
    sessionStorage.setItem('fixture-push-permission','denied');
   });
   await page.reload();
   await deviceSummary.getByText('Заблокирована',{exact:false}).waitFor();
   await deviceSummary.click();
   await device.getByText('Разрешение заблокировано.',{exact:false}).waitFor();
   assert.equal(await page.evaluate(()=>window.__pushPermissionPrompts||0),0);
   await page.evaluate(()=>sessionStorage.removeItem('fixture-push-permission'));
   await page.reload();
   await deviceSummary.getByText('Нужно разрешение',{exact:false}).waitFor();
   await open('team');
   await page.getByLabel('Поиск сотрудника',{exact:true}).fill('');
   await page.locator('#employee-create summary').click();
   await page.getByLabel('ФИО сотрудника',{exact:true}).fill('Черновик имени сотрудника');
   await open('notifications');
   await deviceSummary.click();
   await page.getByRole('button',{name:'Включить уведомления',exact:true}).click();
   await page.getByRole('button',{name:'Отключить уведомления',exact:true}).waitFor();
   assert(posted.some(r=>r.path==='push/subscription/'),'Administrator can register Web Push without mechanic role');
   await page.getByRole('button',{name:'Отключить уведомления',exact:true}).click();
   await page.getByRole('button',{name:'Включить уведомления',exact:true}).waitFor();
   await page.getByLabel('Звук уведомлений в приложении',{exact:true}).check();
   await page.getByLabel('Обычные уведомления',{exact:true}).selectOption('double');
   await page.getByRole('button',{name:'Прослушать: Обычные уведомления',exact:true}).click();
   await page.getByText('Сигнал воспроизведён.',{exact:true}).waitFor();
   await page.getByLabel('Начало тихих часов',{exact:true}).fill('21:30');
   await open('team');
   assert.equal(await page.getByLabel('ФИО сотрудника',{exact:true}).inputValue(),'Черновик имени сотрудника','Switching sections must preserve staff draft');
   await open('notifications');
   assert.equal(await page.getByLabel('Начало тихих часов',{exact:true}).inputValue(),'21:30','Switching sections must preserve notification draft');
   await page.getByRole('button',{name:'Сохранить настройки push',exact:true}).click();
   await page.getByText('Настройки сохранены.',{exact:true}).waitFor();
   assert(posted.some(r=>r.path==='notification-preferences/'&&r.body.quiet_start==='21:30'));
   await open('appearance');await page.getByRole('button',{name:'Тёмная',exact:true}).click();await page.getByRole('button',{name:'Применить',exact:true}).click();
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   await open('team');await layout('Dark team');
   await page.screenshot({path:'/tmp/liftcontrol-settings-desktop.png',fullPage:true});
   await page.getByLabel('Логин',{exact:true}).fill('new-worker');
   await page.getByRole('button',{name:'Создать сотрудника и ссылку',exact:true}).click();
   await page.getByRole('button',{name:'Копировать ссылку',exact:true}).waitFor();
   await page.setViewportSize({width:320,height:740});await layout('Long setup URL 320');
   await open('notifications');await layout('Dark mobile notifications');
   await page.screenshot({path:'/tmp/liftcontrol-settings-mobile.png',fullPage:true});
   await open('application');
   const workers=page.getByRole('region',{name:'Службы уведомлений',exact:true});
   await workers.getByText('Работает',{exact:true}).waitFor();
   await workers.getByText('Нехватка памяти',{exact:true}).waitFor();
   await workers.getByText('Версия службы отличается от API',{exact:true}).waitFor();
   assert.equal(await workers.getByRole('listitem').count(),3);
   await page.getByRole('button',{name:'Проверить обновления',exact:true}).click();
   assert(posted.some(r=>r.path==='updates/system/'&&r.body.action==='check'));
   await page.goBack();
   await nav.waitFor();
   await open('notifications');
   await page.reload();await root.locator('.settings-section[aria-label="Уведомления"]').waitFor();
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   assert.equal(await page.getByLabel('Обычные уведомления',{exact:true}).inputValue(),'double','Sound preferences survive reload');
  }else{
   assert.equal(await root.locator('#employee-create').count(),0,'Staff editor must not mount for non-managers');
   await open('application');
   if(role==='MECHANIC')await page.getByText('Панель открыта как установленное приложение.',{exact:true}).waitFor();
   assert.equal(await page.getByRole('button',{name:'Проверить обновления',exact:true}).count(),0,'Only server owner can update');
  }
  if(admin){
   let backupState='idle', applied=0;
   await page.route('**/api/data/**',async route=>{
    const request=route.request(), suffix=new URL(request.url()).pathname.replace('/api/data/','');
    const archive={name:'liftcontrol-20261213-033000.tar.gz',updated:1797132600,bytes:1024};
    if(suffix==='backups/'&&request.method()==='POST'){
     backupState='completed';
     return route.fulfill({status:202,json:{request_id:1}});
    }
    if(suffix==='backups/')return route.fulfill({json:{available:true,state:backupState,archive}});
    if(suffix==='inspections/export/')return route.fulfill({body:'test export'});
    if(suffix==='inspections/preview/'){
     assert(request.postData()?.includes('dates.xlsx'));
     return route.fulfill({json:{changes:[{row:2,address:'Ленина, 5',lift:'001',before:null,after:'2027-03-15'}],
      errors:[],unchanged:1,token:'approved-plan'}});
    }
    if(suffix==='inspections/apply/'){
     assert.equal(request.postDataJSON().token,'approved-plan');applied++;
     return route.fulfill({json:{updated:1}});
    }
    return route.fulfill({status:404});
   });
   await page.setViewportSize({width:320,height:680});
   await page.goto(origin+'/#settings/data');
   const exchange=page.getByRole('region',{name:'Освидетельствование',exact:true});
   const backup=page.getByRole('region',{name:'Полная резервная копия',exact:true});
   await exchange.getByRole('button',{name:'Загрузить Excel',exact:true}).waitFor();
   const [file]=await Promise.all([page.waitForEvent('download'),exchange.getByRole('button',{name:'Выгрузить Excel'}).click()]);
   assert.equal(file.suggestedFilename(),'Освидетельствования.xlsx');
   await exchange.locator('input[type=file]').setInputFiles({name:'dates.xlsx',mimeType:'application/octet-stream',buffer:Buffer.from('fixture')});
   await exchange.getByText('Проверка импорта',{exact:true}).waitFor();
   assert.equal(applied,0);
   await exchange.getByRole('button',{name:'Применить изменения'}).click();
   await exchange.getByText('Обновлено карточек: 1',{exact:true}).waitFor();
   assert.equal(applied,1);
   await backup.getByRole('button',{name:'Создать резервную копию'}).click();
   await backup.getByText('Резервная копия создана',{exact:true}).waitFor();
   assert((await backup.getByRole('link',{name:'Скачать архив'}).getAttribute('href')).includes('liftcontrol-20261213-033000.tar.gz'));
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Data tools fit 320px');
   await page.goto(origin+'/#technicians');await page.getByRole('heading',{name:'Сотрудники',exact:true}).waitFor();
   assert.equal(await page.locator('.staff-row').count(),20);
   await page.getByLabel('Поиск сотрудника',{exact:true}).fill('Сотрудник 099');
   assert.equal(await page.locator('.staff-row').count(),1);
   await page.setViewportSize({width:320,height:740});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Compact staff directory 320');
  }
  if(role==='MECHANIC'){
   await page.setViewportSize({width:390,height:844});
   // Reset only in the new launch document before the app can claim either
   // one-time flag. Keep subsequent reloads as real persistence checks.
   await page.addInitScript(current=>{
    const url=new URL(location.href);
    if(url.searchParams.get('test-first-swipe-launch')!=='1')return;
    url.searchParams.delete('test-first-swipe-launch');
    history.replaceState(history.state,'',url);
    const key='liftcontrol:pwa-swipe-hint-seen';
    const launch=window.__firstSwipeLaunch={previouslySeen:!!localStorage.getItem(key),shown:false,behindNotes:false};
    localStorage.removeItem(key);
    localStorage.removeItem('liftcontrol-whats-new:'+current);
    // Observe the actual short-lived element from before the app starts;
    // a busy runner may not resume the test within its visible interval.
    const watch=new MutationObserver(()=>{
     const hint=document.querySelector('.pwa-swipe-hint');
     if(!hint?.getClientRects().length)return;
     launch.shown=true;
     launch.behindNotes=!!document.querySelector('[aria-modal="true"][aria-label="Что нового"]');
     watch.disconnect();
    });
    watch.observe(document,{subtree:true,childList:true});
   },version);
   await page.goto(origin+'/?test-first-swipe-launch=1#home');
   await dismissWhatsNew(page);
   const hint=page.locator('.pwa-swipe-hint');
   await page.waitForFunction(()=>window.__firstSwipeLaunch?.shown);
   const firstLaunch=await page.evaluate(()=>({...window.__firstSwipeLaunch,seen:localStorage.getItem('liftcontrol:pwa-swipe-hint-seen')}));
   assert.equal(firstLaunch.behindNotes,false,'The real hint is not hidden under release notes');
   assert.equal(firstLaunch.seen,'1','First launch persists the hint marker');
   console.log('PASS first swipe hint: visible after notes, marker persisted; previous marker was '+(firstLaunch.previouslySeen?'set':'absent'));
   await page.getByRole('button',{name:'Открыть боковое меню'}).waitFor();
   await page.getByRole('button',{name:'Открыть боковое меню'}).click();
   const drawer=page.locator('.sidebar.open');
   await drawer.waitFor();
   const menuRows=drawer.locator('nav button');
   assert.deepEqual((await menuRows.allTextContents()).slice(0,4),['Главная','Заявки','Чат','Графики дежурств']);
   assert.equal(await menuRows.first().getAttribute('aria-current'),'page');
   assert.equal(await drawer.getByRole('combobox',{name:'Организация'}).inputValue(),'1');
   assert.equal(await drawer.getByRole('combobox',{name:'Организация'}).locator('option').count(),2);
   await page.setViewportSize({width:320,height:560});
   const menuSettings=drawer.getByRole('button',{name:'Настройки',exact:true});
   const before=await menuSettings.boundingBox();
   assert(before.y+before.height<=560,'Settings must be visible on a short screen');
   assert(await drawer.locator('nav').evaluate(element=>{
    element.scrollTop=element.scrollHeight;
    return element.scrollTop>0;
   }),'Long navigation list can scroll');
   assert.equal((await menuSettings.boundingBox()).y,before.y,'Scrolling the menu keeps Settings in place');
   await page.setViewportSize({width:390,height:844});
   await page.keyboard.press('Escape');
   await page.locator('.sidebar.open').waitFor({state:'detached'});
   const name=await page.locator('.topbar-organization').boundingBox();
   assert(Math.abs(name.x+name.width/2-195)<1,'Organization is centered despite the two shortcuts');
   await hint.waitFor({state:'detached'});
   await page.reload();
   await page.locator('.topbar-swipe').waitFor();
   assert.equal(await page.evaluate(()=>window.__firstSwipeLaunch),undefined,'Subsequent reload does not reset launch markers');
   assert.equal(await page.evaluate(()=>localStorage.getItem('liftcontrol:pwa-swipe-hint-seen')),'1','The hint marker survives a subsequent reload');
   const session=await context.newCDPSession(page);
   const touch=(type,x,y)=>session.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x,y}]});
   await touch('touchStart',18,260);
   await touch('touchMove',20,316);
   await touch('touchEnd');
   assert.equal(await page.locator('.sidebar.open').count(),0,'Vertical scrolling does not open the menu');
   await touch('touchStart',18,260);
   await touch('touchMove',48,261);
   await touch('touchMove',127,262);
   await touch('touchEnd');
   await page.locator('.sidebar.open').waitFor();
   await page.getByRole('button',{name:'Настройки',exact:true}).click();
   await page.getByRole('heading',{name:'Настройки',exact:true}).waitFor();
   assert.equal(await page.getByRole('button',{name:'Открыть боковое меню'}).count(),0,'Menu button is limited to the PWA home');
   assert.equal(await hint.count(),0,'The hint does not return on subsequent launches');
   await page.goto(origin+'/#home');
   await page.getByRole('button',{name:'Открыть боковое меню'}).click();
   await page.route('**/api/organizations/switch/',async route=>{
    assert.equal(route.request().postDataJSON().organization,2);
    await route.fulfill({status:200,json:{organization_id:2}});
   });
   await Promise.all([
    page.waitForURL('**/?organization=2#home'),
    page.locator('.sidebar').getByRole('combobox',{name:'Организация'}).selectOption('2'),
   ]);
  }
  // Prior scenarios can finish on the home page after switching organizations.
  await page.goto(origin+'/#settings/appearance',{waitUntil:'domcontentloaded'});
  await root.locator('.settings-section[aria-label="Оформление"]').waitFor();
  const defaults=page.getByRole('region',{name:'Общий стиль организаций'});
  assert.equal(await defaults.count(),admin?1:0,'Organization controls only show to a platform superadmin');
  if(admin){
   await page.setViewportSize({width:320,height:740});
   await defaults.getByLabel('Область применения').selectOption('all');
   await defaults.getByRole('checkbox',{name:'Сезон',exact:true}).check();
   await defaults.getByLabel('Значение: Сезон').selectOption('winter');
   await defaults.getByRole('checkbox',{name:'Заменить личный выбор',exact:false}).check();
   await defaults.getByRole('button',{name:'Предпросмотр изменений'}).click();
   await defaults.getByRole('heading',{name:'Подтвердите замену личного выбора'}).waitFor();
   await layout('Organization defaults at 320');
   await page.screenshot({path:'/tmp/organization-appearance-superadmin-320.png',fullPage:true});
   assert(!posted.some(r=>r.path==='appearance-defaults/'),'Preview cannot write');
   await defaults.getByRole('button',{name:'Подтвердить замену выбранных настроек'}).click();
   await page.getByText('Общий стиль сохранён.',{exact:true}).waitFor();
   assert.deepEqual(posted.find(r=>r.path==='appearance-defaults/').body,{
    scope:'all',values:{season:'winter'},replace_personal:true,confirm_replace:true,expected_revisions:{1:0,2:0},
   });
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark','Changing only season preserves existing personal theme');
  }
  assert.deepEqual(errors,[],role+' browser errors');
  console.log('PASS settings: '+role+'; viewport sizes 320–2560; no overflow or overlapping controls');
  await context.close();
 }
 await browser.close();
 }catch(e){await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
