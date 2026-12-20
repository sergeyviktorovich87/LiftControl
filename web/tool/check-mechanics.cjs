const {chromium,webkit}=require('playwright');const assert=require('node:assert/strict');
const origin=process.env.MECHANICS_ORIGIN||'http://127.0.0.1:5173';
(async()=>{const browser=await (process.env.MECHANICS_WEBKIT==='1'?webkit.launch():chromium.launch({executablePath:process.env.MECHANICS_CHROME||'/usr/bin/chromium',args:['--no-sandbox']}));let current;
try{for(const role of process.env.MECHANICS_WEBKIT==='1'?['ADMIN']:['ADMIN','MECHANIC','DISPATCHER']){
 const admin=role==='ADMIN',context=await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU'}),page=await context.newPage();current=page;const errors=[],writes=[],exports=[];let failWorking=false,avatarLoads=0;page.on('pageerror',e=>errors.push(e.message));
 const techs=Array.from({length:101},(_,i)=>({id:i+1,full_name:i===0?'Алексей Алексеев':i===1?'Александр Александрович Константинопольский':'Механик '+(i+1),phone:i===0?'+79990000000':'',role:'MECHANIC',active:i!==100}));
 const buildings=[{id:1,address:'ул. Центральная, 12',name:'Дом'},{id:2,address:'ул. Парковая, 8',name:'Дом'}];
 const elevators=Array.from({length:33},(_,i)=>({id:i+1,building:i<15?1:2,address:buildings[i<15?0:1].address,building_name:'Дом',entrance:String(i%15+1),entrance_kind:i===4?'LIFT':'ENTRANCE',factory_number:'FACT-'+(i+1),inventory_number:'LC-'+String(i+1).padStart(3,'0'),active:i!==32,assigned_technician:i===30?null:i===31?2:1,stopped_at:i===0?'2026-11-25T00:00:00Z':null,stop_reason:'Диагностика',documentation_tags:'',notes:'',open_tickets:i===0?1:0}));
 const overview=archive=>techs.filter(t=>archive||t.active).map(t=>({...t,monthly_ticket_leader:t.id<=2?{month:'2026-12',count:0}:null,avatar_url:t.id===1?'/api/staff/1/avatar/?organization=1&v=1':null,status:!t.active?'ARCHIVED':t.id===1?'DUTY':t.id===3?'VACATION':'ACTIVE',on_duty:t.id===1,leave_until:t.id===3?'2026-12-14':null,in_work:t.id===1?1:0,lift_count:elevators.filter(l=>l.active&&l.assigned_technician===t.id).length,addresses:[...new Set(elevators.filter(l=>l.active&&l.assigned_technician===t.id).map(l=>l.address))]}));
 await page.route('**/api/**',async route=>{const req=route.request(),url=new URL(req.url()),path=url.pathname.replace('/api/','');let value=[];const body=req.method()==='GET'?null:req.postDataJSON();if(body)writes.push({path,body});
  if(path==='me/')value={id:1,name:'Сергей',role,organization:'Мегаполис',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'mechanics-fixture',can_manage:role!=='MECHANIC',can_manage_access:admin,can_commissioning:false,commissioning_only:false,mechanics_api:1,staff_directory_api:1,notification_counts_api:1};
  else if(path==='technicians/')value=techs;else if(path==='elevators/')value=elevators;else if(path==='buildings/')value=buildings;else if(path==='notifications/counts/')value={unread:0,sections:{}};
  else if(path==='staff/')value=[
   ...overview(url.searchParams.get('include_archived')==='1'),
   ...[['Ирина Иванова','Диспетчер'],['Сергей Сергеев','Администратор']].map(([full_name,role],i)=>({id:null,member_id:200+i,full_name,roles:[role],active:true,status:'ACTIVE',can_view_lifts:false})),
  ];
  else if(path==='staff/1/avatar/'){
   avatarLoads++;
   await route.fulfill(avatarLoads===1?{status:503,body:'retry'}:{status:200,contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36"><rect width="36" height="36" fill="#888"/></svg>'});return;
  }
  else if(/^mechanics\/\d+\/lifts\/$/.test(path)){
   if(failWorking&&url.searchParams.get('status')==='working'){await route.fulfill({status:503,json:{detail:'Тестовый сбой фильтра'}});return}
   const id=Number(path.split('/')[1]),all=elevators.filter(l=>l.assigned_technician===id&&(url.searchParams.get('include_archived')==='1'||l.active)),q=(url.searchParams.get('q')||'').toLowerCase(),status=url.searchParams.get('status');const filtered=all.filter(l=>(!q||[l.address,l.inventory_number,l.factory_number,l.entrance].join(' ').toLowerCase().includes(q))&&(status==='all'||status==='stopped'&&l.stopped_at||status==='working'&&l.active&&!l.stopped_at));const pages=Math.max(1,Math.ceil(filtered.length/25)),p=Math.min(pages,Number(url.searchParams.get('page')||1));value={employee:techs[id-1],total:all.length,buildings:new Set(all.map(l=>l.building)).size,matched:filtered.length,page:p,pages,items:filtered.slice((p-1)*25,p*25).map(l=>({...l,building_lift_count:filtered.filter(v=>v.building===l.building).length}))};
  }else if(path==='mechanics/1/lifts/export/'){exports.push(url.searchParams.get('q'));await route.fulfill({status:200,contentType:'application/pdf',body:'%PDF-test'});return;}
  else if(path==='mechanics/1/assignments/'){
   assert(admin);for(const c of body.changes){const lift=elevators.find(l=>l.id===c.elevator);assert.equal(lift.assigned_technician,c.previous);lift.assigned_technician=c.technician;}value={updated:body.changes.length};
  }
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
 });
 const layout=async label=>{const r=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,outside:[...document.querySelectorAll('.mechanics-page input,.mechanics-page select,.mechanics-page button,.mechanics-page .button')].filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.getAttribute('aria-label')||e.textContent)}));assert(!r.overflow&&!r.outside.length,label+': '+JSON.stringify(r));};
 await page.goto(origin+'/#technicians');await page.getByRole('heading',{name:'Сотрудники',exact:true}).waitFor();const root=page.locator('.mechanics-page');await root.locator('.mech-row').first().waitFor();assert.equal(await root.locator('.mech-row').count(),20);
 const medals=root.getByRole('button',{name:/Лидер месяца/});assert.equal(await medals.count(),2,'Tied leaders use the server-provided badges');
 const medal=medals.first();await page.setViewportSize({width:320,height:900});await medal.click();
 await root.locator('.staff-medal-caption').filter({hasText:'Заявок по закреплённым сейчас лифтам: 0'}).waitFor();
 await medal.press('Escape');assert.equal(await medal.getAttribute('aria-expanded'),'false');
 await page.waitForFunction(()=>document.querySelector('.staff-avatar-frame img')?.naturalWidth>0);
 assert.equal(avatarLoads,2,'A temporary photo error must recover at the same revision');

 for(const width of [2560,1440,1024,860,768,540,412,360,320]){await page.setViewportSize({width,height:1000});await layout(role+' directory '+width);}
 await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:'/tmp/lift-mechanics-'+role.toLowerCase()+'-desktop.png',fullPage:true});await page.setViewportSize({width:412,height:915});await page.screenshot({path:'/tmp/lift-mechanics-'+role.toLowerCase()+'-mobile.png',fullPage:true});
 await root.getByLabel('Поиск сотрудника',{exact:true}).fill('Центральная');assert.equal(await root.locator('.mech-row').count(),1);await root.getByLabel('Поиск сотрудника',{exact:true}).fill('');await root.getByRole('button',{name:'Далее',exact:true}).click();await root.getByRole('button',{name:'Назад',exact:true}).click();
 for(const roleName of ['Диспетчер','Администратор']){
  await root.getByLabel('Поиск сотрудника',{exact:true}).fill(roleName);
  await root.getByText(roleName,{exact:true}).waitFor();
  assert.equal(await root.locator('.mech-row').count(),1);
  assert.equal(await root.locator('.mech-lifts-button').count(),0);
 }
 await root.getByLabel('Поиск сотрудника',{exact:true}).fill('');
 await root.getByLabel('Статус сотрудника',{exact:true}).selectOption('VACATION');assert.equal(await root.locator('.mech-row').count(),1);await root.getByLabel('Статус сотрудника',{exact:true}).selectOption('all');
 await root.getByLabel('Показывать архив',{exact:true}).check();await root.getByLabel('Статус сотрудника',{exact:true}).selectOption('ARCHIVED');await root.getByText('Механик 101',{exact:true}).waitFor();await root.getByLabel('Статус сотрудника',{exact:true}).selectOption('all');await root.getByLabel('Показывать архив',{exact:true}).uncheck();
 await root.getByRole('link',{name:'Лифты сотрудника Алексей Алексеев · 30',exact:true}).click();await page.getByRole('heading',{name:'Лифты сотрудника',exact:true}).waitFor();await root.locator('.mech-lift-row').first().waitFor();assert.equal(await root.locator('.mech-lift-row').count(),25);
 for(const width of [2560,1440,1024,768,540,412,360,320]){await page.setViewportSize({width,height:1000});await layout(role+' lifts '+width);}
 await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:'/tmp/lift-mechanics-'+role.toLowerCase()+'-lifts-desktop.png',fullPage:true});await page.setViewportSize({width:412,height:915});await page.screenshot({path:'/tmp/lift-mechanics-'+role.toLowerCase()+'-lifts-mobile.png',fullPage:true});
 
 const pdfButton=root.getByRole('button',{name:'Список в PDF',exact:true});
 failWorking=true;await root.getByLabel('Состояние лифтов сотрудника',{exact:true}).selectOption('working');
 await root.locator('.error').filter({hasText:'Тестовый сбой фильтра'}).waitFor();assert.equal(await root.locator('.mech-lift-row').count(),0,'A failed current filter must not show rows from the prior filter');
 assert.equal(await pdfButton.isDisabled(),true,'Do not export a query whose results are not displayed');
 failWorking=false;await root.getByRole('button',{name:'Повторить',exact:true}).click();
 await root.locator('.mech-lift-row').first().waitFor();assert.equal(await pdfButton.isEnabled(),true);
 await root.getByLabel('Состояние лифтов сотрудника',{exact:true}).selectOption('stopped');await root.locator('.mech-lift-row').first().waitFor();assert.equal(await root.locator('.mech-lift-row').count(),1);await root.locator('.mech-lift-row').first().click();const card=page.getByRole('dialog',{name:'Карточка лифта',exact:true});await card.waitFor();await page.goBack();await card.waitFor({state:'hidden'});assert(page.url().includes('#technicians/1/lifts'));
 await root.getByLabel('Состояние лифтов сотрудника',{exact:true}).selectOption('all');await root.locator('.mech-lift-row').nth(24).waitFor();await root.getByRole('button',{name:'Далее',exact:true}).click();await root.locator('.mech-lift-row').nth(4).waitFor();assert.equal(await root.locator('.mech-lift-row').count(),5);await root.getByRole('button',{name:'Назад',exact:true}).click();
 const downloadPromise=page.waitForEvent('download');await root.getByRole('button',{name:'Список в PDF',exact:true}).click();assert((await downloadPromise).suggestedFilename().endsWith('.pdf'));
 const input=root.getByLabel('Поиск в лифтах сотрудника',{exact:true}), previousExports=exports.length;
 await page.clock.install();
 await page.clock.pauseAt(new Date(Date.now()+1000));
 await input.fill('LC-001');
 assert.equal(await pdfButton.isDisabled(),true,'PDF is disabled during the actual search debounce');
 assert.equal(await root.locator('.mech-lift-row').count(),0,'Old rows must not represent a new typed query');
 await pdfButton.evaluate(button=>button.click());
 assert.equal(exports.length,previousExports);
 await page.clock.runFor(250);
 await root.getByRole('button',{name:/Открыть лифт LC-001/}).waitFor();
 assert.equal(await root.locator('.mech-lift-row').count(),1);
 const filteredDownload=page.waitForEvent('download');await pdfButton.click();await filteredDownload;
 assert.deepEqual(exports.slice(previousExports),['LC-001']);
 await input.fill('');await page.clock.runFor(250);await page.clock.resume();
 await root.locator('.mech-lift-row').nth(24).waitFor();
 if(admin){
  await root.getByRole('button',{name:'Изменить закрепление',exact:true}).click();let dialog=page.getByRole('dialog',{name:'Изменить закрепление',exact:true});await dialog.waitFor();for(const width of [1440,768,412,320]){await page.setViewportSize({width,height:1000});await layout('Assignment '+width);}
  await dialog.locator('.mech-assignment-list input').first().check();await dialog.getByRole('button',{name:'Проверить изменения',exact:true}).click();assert.equal(writes.filter(w=>w.path.endsWith('/assignments/')).length,0,'No mutation before review');for(const width of [1440,412,320]){await page.setViewportSize({width,height:1000});await layout('Review '+width);}
  await dialog.getByRole('button',{name:'Сохранить закрепление',exact:true}).click();await dialog.waitFor({state:'hidden'});await root.getByText('Закрепление обновлено · лифтов: 1',{exact:true}).waitFor();assert.equal(elevators.find(l=>l.id===31).assigned_technician,1);
  await root.getByRole('button',{name:'Изменить закрепление',exact:true}).click();dialog=page.getByRole('dialog',{name:'Изменить закрепление',exact:true});await dialog.getByRole('button',{name:'Передать лифты',exact:true}).click();await dialog.getByLabel('Кому передать лифты',{exact:true}).selectOption('2');await dialog.getByLabel('Найти лифты для закрепления',{exact:true}).fill('LC-001');await dialog.locator('.mech-assignment-list input').first().check();await dialog.getByRole('button',{name:'Проверить изменения',exact:true}).click();await dialog.getByRole('button',{name:'Сохранить закрепление',exact:true}).click();await dialog.waitFor({state:'hidden'});assert.equal(elevators.find(l=>l.id===1).assigned_technician,2);
 }else assert.equal(await root.getByRole('button',{name:'Изменить закрепление',exact:true}).count(),0);
 assert.deepEqual(errors,[],role+' runtime errors');console.log('PASS mechanics '+role+': 100 employees, directory search, filters, lift list, PDF, assignments and PWA Back at 320–2560');await context.close();
 }await browser.close();}catch(e){if(current&&!current.isClosed())await current.screenshot({path:'/tmp/lift-mechanics-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
