const {dismissWhatsNew}=require('./dismiss-whats-new.cjs');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const origin=process.env.HOME_TEST_ORIGIN||'http://127.0.0.1:5173';
async function checkNewTicketNotice(browser){
 const context=await browser.newContext({viewport:{width:320,height:740},locale:'ru-RU',serviceWorkers:'block'});
 try{
  await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true}));
  const page=await context.newPage();
  const apiErrors=[];page.on('pageerror',error=>apiErrors.push(error.message));
  const address='ул. Северная, 44';
  const notice=page.locator('.new-ticket-notice');
  const generalToast=page.locator('.toast');
  const tickets=[];
  let ticketReads=0;
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname;
   let value=[];
   if(path==='/api/me/')value={id:10,name:'Диспетчер',role:'ADMIN',organization_id:1,organization:'Мегаполис',organizations:[],timezone:'Asia/Yakutsk',csrf:'test',can_create_ticket:true,home_feed_api:1};
   if(path==='/api/tickets/'){value=tickets;ticketReads++;}
   if(path==='/api/home/feed/')value={results:[],count:0,counts:{}};
   if(path==='/api/home/condition/')value={};
   await route.fulfill({json:value});
  });
  await page.goto(origin+'/#home');
  await dismissWhatsNew(page);
  const cta=page.locator('.daily-create');
  await cta.waitFor();
  await page.getByText('Заявок за сегодня нет',{exact:true}).waitFor();
  assert(ticketReads>0);
  const heading=page.locator('.home-heading');
  const originalHeading=await heading.boundingBox(),originalCTA=await cta.boundingBox();
  async function add(id,priority='NORMAL',createdBy=20){
   tickets.unshift({id,address,priority,status:'NEW',created_by:createdBy,title:'Заклинило двери'});
   const reply=page.waitForResponse(async r=>new URL(r.url()).pathname==='/api/tickets/'&&r.ok()&&(await r.json()).some(ticket=>ticket.id===id));
   const signal=()=>page.evaluate(()=>window.dispatchEvent(new Event('liftcontrol-notifications-changed'))).catch(()=>{});
   await signal();
   const retry=setInterval(signal,150);
   try{await reply;}finally{clearInterval(retry);}
  }
  await add(328);
  await notice.getByText('Новая заявка №328',{exact:true}).waitFor();
  await notice.getByText(address,{exact:true}).waitFor();
  assert.equal(await notice.evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(21, 41, 64)');
  assert.equal(await generalToast.count(),0);
  assert.match(await notice.evaluate(el=>getComputedStyle(el).animationName),/new-ticket-enter, new-ticket-exit/);
  assert.deepEqual(await heading.boundingBox(),originalHeading,'Do not shift the underlying layout');
  assert.deepEqual(await cta.boundingBox(),originalCTA,'Do not move the create action');
  const bounds=await notice.boundingBox();
  assert(bounds.x>=0&&bounds.x+bounds.width<=320&&bounds.y+bounds.height<originalCTA.y,'Toast must fit above the create action');
  await cta.click({trial:true});
  await page.waitForFunction(()=>getComputedStyle(document.querySelector('.new-ticket-notice')).opacity==='1');
  await page.screenshot({path:'/tmp/liftcontrol-home-new-ticket-320.png'});
  await notice.getByRole('button',{name:'Скрыть уведомление о заявке'}).click();
  await notice.waitFor({state:'detached'});

  await page.emulateMedia({reducedMotion:'reduce'});
  await add(329,'LOW');
  await notice.getByText('Новая заявка №329',{exact:true}).waitFor();
  assert.equal(await notice.evaluate(el=>getComputedStyle(el).animationName),'none');
  await notice.waitFor({state:'detached',timeout:6500});

  for(const [id,priority] of [[330,'ENTRAPMENT'],[331,'EMERGENCY'],[332,'HIGH']]){
   await add(id,priority);
   await generalToast.getByText('Новая заявка #'+id+' · '+address,{exact:true}).waitFor();
   assert.equal(await notice.count(),0,priority+' does not take the ordinary card path');
   await generalToast.click();
  }
  await add(333,'NORMAL',10);
  await page.waitForFunction(()=>document.querySelector('.daily-main'));
  assert.equal(await notice.count(),0,'Do not notify the person who created the ticket');
  assert.deepEqual(apiErrors,[]);
  console.log('PASS new-ticket notice: NORMAL and LOW card, mobile clearance, dismissal, reduced motion, timeout and unchanged emergency fallbacks');
 }finally{await context.close();}
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.HOME_CHROME_EXECUTABLE||'/usr/bin/chromium',args:['--no-sandbox']});
 let activePage;
 try{
 for(const role of ['ADMIN','MECHANIC','DIRECTOR','OFF_DUTY']){
  const mechanic=role==='MECHANIC',off=role==='OFF_DUTY',manager=!mechanic&&!off;
  const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU'});
  if(mechanic)await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true}));
  const page=await context.newPage();activePage=page;
  const errors=[],posts=[];
  page.on('pageerror',e=>errors.push(e.message));
  const profile={id:manager?10:mechanic?1:3,name:'Сергей Александрович',role:off?'MECHANIC':role,organization:'Мегаполис',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'home-test',can_manage:manager,can_manage_access:manager,can_create_ticket:manager||mechanic,on_duty:mechanic,technician:manager?null:mechanic?1:3,duty_shift:{id:7,technician:1,technician_name:'Александр Александрович Константинопольский',start:'2026-11-25T00:00:00Z',end:'2099-11-26T00:00:00Z',acknowledged_at:null}};
  const technicians=[{id:1,full_name:profile.duty_shift.technician_name,active:true,role:'MECHANIC'},{id:2,full_name:'Игорь Кантемиров',active:true,role:'MECHANIC'},{id:3,full_name:'Механик без дежурства',active:true,role:'MECHANIC'}];
  const elevators=[{id:1,building:1,entrance:'2',entrance_kind:'ENTRANCE',assigned_technician:1,active:true},{id:2,building:1,entrance:'20',entrance_kind:'LIFT',assigned_technician:2,active:true}];
  let meUnavailable=false;
  let tickets=[{id:248,address:'Ленина, 12',elevator:1,title:'Люди в кабине',priority:'ENTRAPMENT',status:'NEW',assigned_to:1,created_at:'2026-11-25T00:00:00Z',elevator_label:'Лифт №1'},
   {id:247,address:'50 лет Октября, 265',elevator:2,title:'Не закрываются двери',priority:'NORMAL',status:'NEW',assigned_to:2,created_at:'2026-11-25T00:02:00Z'},
   {id:246,address:'Игнатьевское шоссе, 14',elevator:1,title:'Не работает вызов с первого этажа',priority:'NORMAL',status:'IN_PROGRESS',assigned_to:1,created_at:'2026-11-24T23:00:00Z'},
   {id:245,address:'Зейская, 18',elevator:2,title:'Длительный ремонт двигателя',priority:'NORMAL',status:'LONG_REPAIR',assigned_to:2,created_at:'2026-11-24T22:00:00Z'},
   {id:244,address:'Амурская, 9',elevator:1,title:'Завершённая заявка',priority:'ENTRAPMENT',status:'DONE',assigned_to:1},
   {id:243,address:'Амурская, 9',elevator:1,title:'Отменённая заявка',priority:'NORMAL',status:'CANCELED',assigned_to:1}];
  for(let id=1;id<=50;id++)tickets.push({id,address:'Адрес '+id,elevator:1,title:'Обычная заявка '+id,priority:'NORMAL',status:'NEW',assigned_to:null,created_at:'2026-11-24T20:00:00Z'});
  await page.route('**/api/**',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname.replace('/api/','');let value=[];
   if(request.method()!=='GET')posts.push(path);
   if(path==='me/'&&meUnavailable)return route.fulfill({status:503,contentType:'application/json',body:'{}'});
   if(path==='me/')value=profile;
   else if(path==='tickets/')value=tickets;
   else if(path==='elevators/')value=elevators;
   else if(path==='technicians/')value=technicians;
   else if(path==='buildings/')value=[{id:1,name:'Дом',address:'Ленина, 12'}];
   else if(path==='duty/7/acknowledge/') {profile.duty_shift.acknowledged_at='2026-11-25T00:05:00Z';value=profile.duty_shift;}
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto(origin+'/#home');await page.getByRole('heading',{name:'Главная',exact:true}).waitFor();
  if(mechanic)await dismissWhatsNew(page);
  const home=page.locator('.home-workspace'),filters=home.getByRole('group',{name:'Фильтры заявок'});
  const layout=async(label)=>{
   const value=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,outside:[...document.querySelectorAll('.home-workspace button,.home-workspace input,.topbar button')].filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.getAttribute('aria-label')||e.textContent)}));
   assert(!value.overflow&&!value.outside.length,label+': '+JSON.stringify(value));
  };
  assert.equal(await home.locator('.metrics').count(),0,'Business statistics must leave home');
  assert.equal(await home.getByRole('button',{name:'Новая заявка',exact:true}).count(),manager||mechanic?1:0,'Keep server creation permission');
  assert.equal(await filters.getByRole('button',{name:'Мои',exact:true}).count(),manager?0:1,'No personal filter for administrator/director');
  if(off){assert.equal(await home.locator('.home-ticket').count(),0,'Off-duty mechanic starts in own empty queue');assert.equal(await filters.getByRole('button',{name:'Мои',exact:true}).getAttribute('aria-pressed'),'true');await filters.getByRole('button',{name:'Все',exact:true}).click();}
  assert.equal(await home.locator('.home-ticket').count(),5,'Keep the primary queue compact');
  assert((await home.locator('.home-ticket').first().textContent()).includes('Люди в кабине'),'Entrapment must lead the queue');
  assert.equal(await home.getByText('Завершённая заявка',{exact:true}).count(),0);
  assert.equal(await home.getByText('Отменённая заявка',{exact:true}).count(),0);
  await page.locator('.topbar-duty .duty-acceptance.pending').getByText('Смена не принята',{exact:true}).waitFor();
  if(manager){
   profile.duty_shift.avatar_url='/api/staff/1/avatar/?organization=1&v=test';
   await page.route('**/api/staff/1/avatar/**',route=>route.fulfill({
    contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><path fill="blue" d="M0 0h1v1H0z"/></svg>',
   }));
   await page.reload();
   await page.waitForFunction(()=>document.querySelector('.topbar-duty-avatar img')?.naturalWidth===1);
  }else{
   assert.equal(await page.locator('.topbar-duty-avatar img').count(),0);
   assert((await page.locator('.topbar-duty-avatar').textContent()).trim());
  }
  for(const [width,height] of [[2560,1440],[1440,1000],[1024,768],[768,1024],[540,900],[412,915],[360,780],[320,740]]){
   await page.setViewportSize({width,height});await layout(role+' '+width);
  }
  await page.screenshot({path:'/tmp/liftcontrol-home-'+role.toLowerCase()+'-mobile.png',fullPage:true});
  await page.setViewportSize({width:1440,height:1000});
  await page.screenshot({path:'/tmp/liftcontrol-home-'+role.toLowerCase()+'-queue.png',fullPage:true});
  await page.setViewportSize({width:1440,height:1000});
  await home.getByRole('navigation',{name:'Страницы заявок'}).getByRole('button',{name:'Далее',exact:true}).click();
  assert(!(await home.locator('.home-ticket').first().textContent()).includes('Люди в кабине'));
  assert.equal(await home.getByRole('searchbox').count(),0);
  await filters.getByRole('button',{name:'В работе',exact:true}).click();
  assert.equal(await home.locator('.home-ticket').count(),2);
  await filters.getByRole('button',{name:'Новые',exact:true}).click();
  assert.equal(await home.getByText('Не работает вызов с первого этажа',{exact:true}).count(),0);
  if(!manager){
   await filters.getByRole('button',{name:'Мои',exact:true}).click();
   if(mechanic){assert((await home.locator('.home-ticket').first().textContent()).includes('Люди в кабине'));assert.equal(await home.getByText('Не закрываются двери',{exact:true}).count(),0);}
   else {await home.getByRole('heading',{name:'У вас нет открытых заявок'}).waitFor();}
  }
  await filters.getByRole('button',{name:'Все',exact:true}).click();
  if(mechanic){
   await page.getByRole('button',{name:'Принял смену',exact:true}).waitFor();
   profile.duty_shift.auto_accepted_at='2026-11-25T00:00:00Z';
   await page.reload();
   await page.locator('.topbar-duty .duty-acceptance.pending').getByText(/Автоматически в 09:00/).waitFor();
   assert.match(await page.locator('.topbar-duty .duty-acceptance.pending').textContent(),/Связь не подтверждена/);
   assert.equal(await page.locator('.topbar-duty .duty-acceptance.accepted').count(),0);
   for(const [width,height] of [[1440,1000],[768,1024],[412,915],[320,740]]){
    await page.setViewportSize({width,height});await layout('automatic duty '+width);
    await page.screenshot({path:'/tmp/liftcontrol-home-auto-duty-'+width+'.png'});
   }
   await page.setViewportSize({width:1440,height:1000});
   await page.getByRole('button',{name:'Подтвердить выход на связь',exact:true}).click();
   await page.locator('.topbar-duty .duty-acceptance.accepted').getByText('Принята в 09:05',{exact:true}).waitFor();
   assert(posts.includes('duty/7/acknowledge/'));
   assert.equal(await page.getByRole('button',{name:'Принял смену',exact:true}).count(),0);
   await page.reload();await page.locator('.topbar-duty .duty-acceptance.accepted').waitFor();
  }else assert.equal(await page.getByRole('button',{name:'Принял смену',exact:true}).count(),0);
  if(manager||mechanic){
   await home.getByRole('button',{name:'Новая заявка',exact:true}).click();
   await page.getByRole('dialog').waitFor();
   await page.getByRole('button',{name:'Закрыть',exact:true}).click();
  }
  tickets=tickets.map(t=>t.id===248?{...t,status:'DONE'}:t);
  await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
  await home.getByText('Люди в кабине',{exact:true}).waitFor({state:'hidden'});
  tickets=[];await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
  await home.getByRole('heading',{name:'Активных заявок нет',exact:true}).waitFor();
  if(manager)assert.equal(await filters.getByRole('button',{name:'Мои',exact:true}).count(),0);
  if(manager){
   profile.server_time=new Date().toISOString();
   profile.duty_shift={...profile.duty_shift,monthly_ticket_leader:{month:'2026-12',count:0}};
   await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
   await page.locator('.topbar-duty-medal').waitFor();
   assert.match(await page.locator('.topbar-duty').getAttribute('title'),/Лидер месяца/);
   profile.duty_shift={...profile.duty_shift,id:8,technician:2,technician_name:'Игорь Кантемиров',monthly_ticket_leader:null};
   await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
   await page.locator('.topbar-duty').getByText('Игорь Кантемиров',{exact:true}).waitFor();
   assert.equal(await page.locator('.topbar-duty-medal').count(),0);
   profile.server_time=new Date().toISOString();
   profile.duty_shift={...profile.duty_shift,end:new Date(Date.parse(profile.server_time)+3000).toISOString(),
     acknowledged_at:profile.server_time,monthly_ticket_leader:{month:'2026-12',count:0}};
   await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
   await page.locator('.topbar-duty-medal').waitFor();
   meUnavailable=true;
   await page.locator('.topbar-duty').getByText('Статус не подтверждён',{exact:true}).waitFor();
   assert.equal(await page.locator('.topbar-duty-medal, .topbar-duty .duty-acceptance.accepted').count(),0);
   await page.getByRole('button',{name:'Прошлая смена: Игорь Кантемиров',exact:true}).waitFor();
   assert.match(await page.locator('.topbar-duty').getAttribute('title'),/актуальный статус не подтверждён/);
   meUnavailable=false;
   profile.server_time=new Date().toISOString();
   profile.duty_shift={...profile.duty_shift,id:9,technician:1,technician_name:'Александр Александрович Константинопольский',
     end:'2099-11-26T00:00:00Z',acknowledged_at:profile.server_time};
   await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
   await page.getByRole('button',{name:'Дежурный: Александр Александрович Константинопольский',exact:true}).waitFor();
   await page.locator('.topbar-duty .duty-acceptance.accepted').waitFor();
   await page.locator('.topbar-duty-medal').waitFor();
  }
  profile.duty_shift=null;await home.getByRole('button',{name:'Обновить заявки',exact:true}).click();
  await page.locator('.topbar-duty').getByText('Не назначен',{exact:true}).waitFor();
  assert.equal(await page.locator('.topbar-duty .duty-acceptance').count(),0);
  await page.screenshot({path:'/tmp/liftcontrol-home-'+role.toLowerCase()+'-desktop.png',fullPage:true});
  await home.getByRole('button',{name:'Все заявки и история',exact:true}).click();
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  assert.equal(await page.locator('.topbar-duty, .duty-status-compact').count(),0,'Duty blocks belong on Home');
  await page.getByRole('button',{name:'Назад к предыдущему разделу',exact:true}).click();
  await page.locator('.topbar-duty').waitFor();
  assert.deepEqual(errors,[],role+' runtime errors');
  console.log('PASS home: '+role+'; urgency, filters, 320–2560px, pagination, creation, shift acceptance, refresh and empty states');
  await context.close();
 }
 await checkNewTicketNotice(browser);
 await browser.close();
 }catch(error){if(activePage&&!activePage.isClosed())await activePage.screenshot({path:'/tmp/liftcontrol-home-failed.png',fullPage:true});await browser.close();throw error;}
})().catch(error=>{console.error(error);process.exit(1);});
