const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=','base64');
const origin=process.env.TICKET_ORIGIN||'http://127.0.0.1:5173';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.TICKET_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;
 try{
 for(const role of ['ASSIGNEE','ADMIN','READER','DUTY']){
  const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU',isMobile:true,hasTouch:true});await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true}));page=await context.newPage();const errors=[],writes=[],uploads=[];page.on('pageerror',e=>errors.push(e.message));
  const admin=role==='ADMIN',worker=role==='ASSIGNEE',duty=role==='DUTY';let lostUpload=false;
  const profile={id:1,name:'Владимир',role:admin?'ADMIN':'MECHANIC',organization:'Эверест',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'fixture',can_create_ticket:admin||duty,can_manage:admin,can_manage_access:admin,on_duty:duty,technician:admin?null:1,notification_counts_api:1};
  let ticket={id:248,building:1,elevator:duty?null:10,address:'50 лет Октября, 265/2',elevator_factory_number:duty?'':'AM-2041',elevator_label:duty?'Лифт не уточнён':'AM-2041',title:'Не закрываются двери кабины',description:'Двери открываются повторно после команды закрытия. Лифт не уезжает с первого этажа.',status:admin||duty?'NEW':'IN_PROGRESS',priority:duty?'ENTRAPMENT':'NORMAL',created_by:9,created_by_name:'Диспетчер',created_at:'2026-11-27T00:12:00Z',accepted_at:worker?'2026-11-27T00:18:00Z':null,assigned_to:1,technician_name:'Владимир Шатравка',photos:[],repair:'',delivery:{state:'read',read_at:'2026-11-27T00:18:00Z'},entrapment_acknowledged:false};
  ticket.updated_at='2026-11-27T00:30:00Z';
  const flags=()=>({...ticket,can_correct:admin,can_change_type:(admin||worker||duty)&&['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status),can_accept:duty&&ticket.status==='NEW',can_acknowledge_entrapment:duty&&ticket.status==='NEW',can_complete:admin&&['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status)||(worker||duty)&&['IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status),can_stop:(worker||duty)&&!!ticket.elevator&&ticket.status==='IN_PROGRESS',can_resume:(worker||duty)&&['STOPPED','LONG_REPAIR'].includes(ticket.status),can_assign:(admin||duty)&&ticket.status==='NEW',can_cancel:admin||duty&&ticket.status!=='DONE',can_identify_lift:(admin||duty)&&!ticket.elevator&&['NEW','IN_PROGRESS'].includes(ticket.status)});
  const log={events:[{id:1,action:'created',actor:'Диспетчер',created_at:'2026-11-27T00:12:00Z'},{id:2,action:'accepted',actor:'Владимир Шатравка',created_at:'2026-11-27T00:18:00Z'},{id:3,action:'commented',actor:'Владимир Шатравка',created_at:'2026-11-27T00:27:00Z'}],comments:[{id:8,author:'Владимир Шатравка',author_id:2,body:'На месте. Проверяю привод дверей.',kind:'COMMENT',created_at:'2026-11-27T00:27:00Z'}]};
  let media=[{id:'one',name:'Двери кабины',content_type:'image/png',url:'/fixture.png',preview_url:'/fixture.png'},{id:'two',name:'Привод дверей',content_type:'image/png',url:'/fixture.png',preview_url:'/fixture.png'}];
  await page.route('**/fixture.png',r=>r.fulfill({contentType:'image/png',body:png}));
  await context.route('**/api/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname.replace('/api/',''),post=req.method()==='POST';let value=[];const body=post&&req.headers()['content-type']?.includes('application/json')?req.postDataJSON():post?req.postData():null;if(post)writes.push({path,body});
   if(path==='me/')value=profile;
   else if(path==='notifications/counts/')value={unread:0,sections:{}};
   else if(path==='buildings/')value=[{id:1,address:ticket.address,name:'Дом'}];
   else if(path==='elevators/')value=[{id:10,building:1,active:true,factory_number:'AM-2041',entrance:'2'},{id:20,building:2,active:true,factory_number:'OTHER'}];
   else if(path==='technicians/')value=[{id:1,full_name:'Владимир Шатравка',active:true,can_receive_tasks:true},{id:2,full_name:'Иван Кантемиров',active:true,can_receive_tasks:true}];
   else if(path==='tickets/')value=[flags()];
   else if(path==='tickets/248/')value={...flags(),assignee_avatar_url:'/api/staff/1/avatar/?organization=1&v=fixture'};
   else if(path==='staff/1/avatar/'){await route.fulfill({contentType:'image/png',body:png});return;}
   else if(path==='tickets/248/history/')value=log;
   else if(path==='media/')value={results:media,count:media.length,next:null};
   else if(path==='tickets/248/comment/'){log.comments.push({id:9,author:'Владимир',author_id:1,body:body.body,created_at:'2026-11-27T00:29:00Z'});value={ok:true};}
   else if(path==='media/uploads/'){
    const id=body.match(/name="upload_id"\r\n\r\n([^\r]+)/)?.[1];assert(id);uploads.push(id);if(!lostUpload){lostUpload=true;media.push({id:'result',name:'Результат ремонта',content_type:'image/png',url:'/fixture.png'});await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Ответ загрузки потерян'})});return;}value={asset:media.at(-1),replayed:true};
   }else if(path==='tickets/248/complete/'){ticket.status='DONE';ticket.repair=body.work_description;ticket.completed_at=new Date().toISOString();value=flags();}
   else if(path==='tickets/248/change-type/'){assert(body.people_released===true);assert.equal(body.priority,'NORMAL');ticket.priority=body.priority;log.events.push({id:10,action:'type_changed',before:'ENTRAPMENT',after:'NORMAL',reason:body.reason,actor:'Владимир',created_at:new Date().toISOString()});value=flags();}
   else if(path==='tickets/248/stop/'){ticket.status='STOPPED';ticket.stopped_at=new Date().toISOString();ticket.stop_reason=body.reason;value=flags();}
   else if(path==='tickets/248/resume/'){ticket.status='IN_PROGRESS';value=flags();}
   else if(path==='tickets/248/long-repair/'){ticket.status='LONG_REPAIR';ticket.long_repair_reason=body.reason;ticket.expected_repair_date=body.expected_date;value=flags();}
   else if(path==='tickets/248/correct/'){
    if(body.expected_updated_at!==ticket.updated_at){await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Заявка уже изменилась. Обновите карточку и повторите исправление.'})});return;}
    const {reason,expected_updated_at,...patch}=body;Object.assign(ticket,patch);ticket.updated_at=new Date(Date.parse(ticket.updated_at)+60000).toISOString();value=flags();
   }
   else if(path==='tickets/248/assign/'){ticket.assigned_to=body.assigned_to;ticket.technician_name='Иван Кантемиров';value=flags();}
   else if(path==='tickets/248/cancel/'){ticket.status='CANCELED';ticket.cancellation_reason=body.reason;value=flags();}
   else if(path==='tickets/248/acknowledge-entrapment/'){ticket.entrapment_acknowledged=true;value=flags();}
   else if(path==='tickets/248/accept/'){ticket.status='IN_PROGRESS';ticket.accepted_at=new Date().toISOString();value=flags();}
   else if(path==='tickets/248/identify-lift/'){assert.equal(body.elevator,10);ticket.elevator=10;ticket.elevator_label=ticket.elevator_factory_number='AM-2041';value=flags();}
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto(origin+'/#tickets');
  const topbar=page.locator('.shell > .topbar');
  await topbar.waitFor();
  assert.equal(await page.locator('meta[name="theme-color"]').getAttribute('content'),'#111820');
  const openTicket=()=>page.locator('.tickets-history-list .home-ticket').click();
  await openTicket();const dialog=page.getByRole('dialog',{name:'Заявка #248',exact:true});await dialog.getByRole('heading',{name:ticket.title,exact:true}).waitFor();
  await dialog.locator('.ticket-assignee img').waitFor();
  assert(await topbar.isVisible(),'The desktop header remains above the ticket workspace');
  assert.equal(await page.locator('.shell > main').isVisible(),false);
  await page.setViewportSize({width:390,height:915});
  await dialog.locator('.ticket-mobile-assignee img').waitFor();
  assert.equal(await topbar.isVisible(),false,'The previous mobile header is hidden behind the ticket');
  const wallpaper=page.locator('.workspace-wallpaper');
  assert(await wallpaper.isVisible(),'The selected wallpaper remains visible behind the ticket');
  const content=dialog.locator('.dialog-content'),footer=dialog.locator('.ticket-detail-mobile-bar');
  assert(await footer.isVisible());
  assert((await content.boundingBox()).y+(await content.boundingBox()).height<=(await footer.boundingBox()).y,'The action bar does not cover the scrolling content');
  if(worker){
   await dialog.getByRole('button',{name:'Открыть карточку лифта'}).click();
   const lift=page.locator('.lift-card-overlay:visible');
   await lift.waitFor();
   assert.equal(await dialog.isVisible(),false);
   assert.equal(await topbar.isVisible(),false);
   await lift.getByRole('button',{name:'Закрыть',exact:true}).click();
   await dialog.waitFor();
   await dialog.getByRole('button',{name:'Закрыть',exact:true}).click();
   await topbar.waitFor();
   await page.evaluate(()=>{
    const key='workspace.appearance.v1:1:1',newValue=JSON.stringify({mode:'light',wallpaper:'none'});
    localStorage.setItem(key,newValue);
    window.dispatchEvent(new StorageEvent('storage',{key,newValue}));
   });
   await page.waitForFunction(()=>document.querySelector('meta[name="theme-color"]').content==='#f2f5f3');
   await openTicket();
   await dialog.waitFor();
   assert.equal(await wallpaper.count(),0);
   await page.evaluate(()=>{
    const key='workspace.appearance.v1:1:1';
    localStorage.removeItem(key);
    window.dispatchEvent(new StorageEvent('storage',{key}));
   });
   await wallpaper.waitFor();
   assert.equal(await topbar.isVisible(),false);
  }
  assert.equal(await dialog.getByLabel('Выполненные работы',{exact:true}).count(),0,'No initial result form');assert.equal(await dialog.getByLabel('Обязательная причина',{exact:true}).count(),0,'No initial cancellation form');
  assert((await dialog.locator('.ticket-timeline-row').first().innerText()).includes('На месте. Проверяю'));assert.equal(await dialog.locator('.ticket-timeline-row').count(),3,'Comments and events are one timeline without duplicate comment markers');
  const layout=async label=>{const outside=await page.locator('.ticket-detail-page').evaluate(root=>[...root.querySelectorAll('button,input,select,textarea')].filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.textContent||e.getAttribute('aria-label')));assert.deepEqual(outside,[],label);};
  for(const width of [2560,1920,1440,1200,1024,900,860,768,540,412,360,320]){await page.setViewportSize({width,height:915});await layout(role+' '+width);if(worker&&(width===1920||width===412))await page.screenshot({path:`/tmp/lift-ticket-detail-${width===412?'mobile':'desktop'}.png`,fullPage:true});}
  await page.setViewportSize({width:412,height:915});
  const scale=await page.evaluate(()=>({locked:document.documentElement.classList.contains('pwa-fixed-scale'),viewport:document.querySelector('meta[name="viewport"]').content,wheel:document.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,cancelable:true})),key:document.dispatchEvent(new KeyboardEvent('keydown',{key:'+',ctrlKey:true,cancelable:true})),scroll:document.dispatchEvent(new WheelEvent('wheel',{deltaY:100,cancelable:true}))}));assert(scale.locked&&scale.viewport.includes('maximum-scale=1')&&scale.viewport.includes('viewport-fit=cover'));assert.equal(scale.wheel,false);assert.equal(scale.key,false);assert.equal(scale.scroll,true);
  if(worker){
   const cdp=await context.newCDPSession(page);await cdp.send('Input.synthesizePinchGesture',{x:200,y:300,scaleFactor:1.6,relativeSpeed:800,gestureSourceType:'touch'});assert(Math.abs(await page.evaluate(()=>visualViewport.scale)-1)<.02,'Installed PWA must remain at 1x after native pinch');
   await dialog.getByLabel('Добавить комментарий',{exact:true}).fill('Проверка хронологии');await dialog.getByRole('button',{name:'Отправить комментарий',exact:true}).click();await dialog.getByText('Комментарий сохранён.',{exact:true}).waitFor();assert((await dialog.locator('.ticket-timeline-row').first().innerText()).includes('Проверка хронологии'));
   await dialog.getByRole('button',{name:'Добавить результат',exact:true}).click();let action=page.getByRole('dialog',{name:'Результат ремонта',exact:true});await action.waitFor();assert.equal(await dialog.isVisible(),false,'The ticket is hidden while its mobile action is open');await action.getByLabel('Выполненные работы',{exact:true}).fill('Отрегулирован привод, проверены двери.');await action.getByRole('button',{name:'Назад к заявке',exact:true}).click();await dialog.getByRole('button',{name:'Добавить результат',exact:true}).click();action=page.getByRole('dialog',{name:'Результат ремонта',exact:true});assert.equal(await action.getByLabel('Выполненные работы',{exact:true}).inputValue(),'Отрегулирован привод, проверены двери.');
   await action.getByLabel('Фотографии ремонта (необязательно)',{exact:true}).setInputFiles({name:'repair.png',mimeType:'image/png',buffer:png});await action.getByRole('button',{name:'Сохранить результат и завершить',exact:true}).click();await action.getByRole('alert').waitFor();assert.equal(writes.filter(w=>w.path.endsWith('/complete/')).length,0,'Failed attachment cannot complete a ticket');await action.getByRole('button',{name:'Сохранить результат и завершить',exact:true}).click();await action.waitFor({state:'hidden'});await dialog.getByRole('heading',{name:'Выполненные работы',exact:true}).waitFor();assert.equal(ticket.status,'DONE');assert.equal(uploads.length,2);assert.equal(uploads[0],uploads[1]);assert.equal(await dialog.getByRole('button',{name:'Добавить результат',exact:true}).count(),0);
  }else if(admin){
   await dialog.getByRole('button',{name:'Действия заявки',exact:true}).click();
   await dialog.locator('.ticket-more-menu').getByRole('button',{name:'Исправить заявку',exact:true}).click();
   const correction=page.getByRole('dialog',{name:'Исправить заявку',exact:true});
   const draft='Уточнение заявителя сохранено в черновике';
   await correction.getByLabel('Описание',{exact:true}).fill(draft);
   await correction.getByLabel('Причина исправления',{exact:true}).fill('Уточнение по звонку');
   const original=ticket.updated_at;
   const peer=await context.newPage();
   await peer.goto(origin+'/#tickets');
   const second=await peer.evaluate(async ({original})=>fetch('/api/tickets/248/correct/',{method:'POST',headers:{'Content-Type':'application/json','X-Organization-ID':'1','X-CSRFToken':'fixture'},body:JSON.stringify({title:'Другое название от коллеги',reason:'Уточнение со второго клиента',expected_updated_at:original})}).then(response=>response.status),{original});
   assert.equal(second,200,'second authorized client first commits its edit');await peer.close();
   const save=correction.getByRole('button',{name:'Сохранить исправления',exact:true});
   await save.click();await correction.getByRole('alert').waitFor();
   assert.equal(await correction.getByLabel('Описание',{exact:true}).inputValue(),draft);
   const compare=correction.getByRole('button',{name:'Сверить изменения',exact:true});
   if(!await compare.count()){
    const response=page.waitForResponse(r=>r.url().endsWith('/api/tickets/248/correct/')&&r.status()===409);
    await save.click();await response;
    const corrections=writes.filter(w=>w.path==='tickets/248/correct/');
    assert.equal(corrections.at(-1).body.expected_updated_at,original);
    assert.fail('same stale revision repeats 409; no comparison action exists');
   }
   await compare.click();
   assert.equal(await correction.getByLabel('Описание',{exact:true}).inputValue(),draft);
   assert.equal(await correction.getByLabel('Название',{exact:true}).inputValue(),'Другое название от коллеги');
   await save.click();await correction.waitFor({state:'hidden'});
   assert.equal(ticket.title,'Другое название от коллеги');assert.equal(ticket.description,draft);
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Назначить исполнителя',exact:true}).click();let action=page.getByRole('dialog',{name:'Назначить исполнителя',exact:true});await action.getByLabel('Механик',{exact:true}).selectOption('2');await action.getByLabel('Причина переназначения',{exact:true}).fill('Замена по графику');await action.getByRole('button',{name:'Назначить',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.assigned_to,2);
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Отменить заявку',exact:true}).click();action=page.getByRole('dialog',{name:'Отменить заявку',exact:true});assert(await action.getByRole('button',{name:'Отменить с причиной',exact:true}).isDisabled());await action.getByLabel('Обязательная причина',{exact:true}).fill('Дублирующее обращение');await action.getByRole('button',{name:'Отменить с причиной',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'CANCELED');
   ticket.status='STOPPED';await page.reload();await openTicket();await dialog.getByRole('region',{name:'Действия на месте'}).getByRole('button',{name:'Завершить заявку',exact:true}).click();action=page.getByRole('dialog',{name:'Результат ремонта',exact:true});await action.getByLabel('Выполненные работы',{exact:true}).fill('Проверено администратором');await action.getByRole('button',{name:'Сохранить результат и завершить',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'DONE');assert.equal(ticket.assigned_to,2);
   await dialog.getByRole('button',{name:'Действия заявки',exact:true}).click();
   await dialog.locator('.ticket-more-menu').getByRole('button',{name:'Исправить заявку',exact:true}).click();
   const overlap=page.getByRole('dialog',{name:'Исправить заявку',exact:true});
   const yours='Локальный вариант описания';
   await overlap.getByLabel('Описание',{exact:true}).fill(yours);
   await overlap.getByLabel('Причина исправления',{exact:true}).fill('Уточнение заявителя');
   const peerAgain=await context.newPage();
   await peerAgain.goto(origin+'/#tickets');
   const nextServerRevision=ticket.updated_at;
   assert.equal(await peerAgain.evaluate(async stamp=>fetch('/api/tickets/248/correct/',{method:'POST',headers:{'Content-Type':'application/json','X-Organization-ID':'1','X-CSRFToken':'fixture'},body:JSON.stringify({description:'Версия описания коллеги',reason:'Уточнение второго клиента',expected_updated_at:stamp})}).then(r=>r.status),nextServerRevision),200);
   await peerAgain.close();
   await overlap.getByRole('button',{name:'Сохранить исправления',exact:true}).click();
   await overlap.getByRole('alert').waitFor();
   await overlap.getByRole('button',{name:'Сверить изменения',exact:true}).click();
   await overlap.getByRole('status').filter({hasText:'Совпали правки: Описание'}).waitFor();
   assert.equal(await overlap.getByLabel('Описание',{exact:true}).inputValue(),yours);
   assert(await overlap.getByRole('button',{name:'Сохранить исправления',exact:true}).isDisabled());
   assert.equal(ticket.description,'Версия описания коллеги');
  }else if(duty){
   await dialog.getByRole('button',{name:'Подтвердить застревание',exact:true}).click();await dialog.getByRole('button',{name:'Принять заявку',exact:true}).click();await dialog.getByRole('button',{name:'Добавить результат',exact:true}).waitFor();
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Изменить тип заявки',exact:true}).click();const typeForm=page.getByRole('dialog',{name:'Изменить тип заявки',exact:true});await typeForm.getByLabel('Тип заявки',{exact:true}).selectOption('NORMAL');await typeForm.getByLabel('Причина изменения типа',{exact:true}).fill('Люди освобождены, ремонт дверей');assert(await typeForm.getByRole('button',{name:'Сохранить тип заявки',exact:true}).isDisabled());await typeForm.getByLabel('Люди освобождены из кабины',{exact:true}).check();await typeForm.getByRole('button',{name:'Сохранить тип заявки',exact:true}).click();await typeForm.waitFor({state:'hidden'});assert.equal(ticket.priority,'NORMAL');assert.equal(ticket.status,'IN_PROGRESS');await dialog.locator('.ticket-alert').waitFor({state:'hidden'});
   await dialog.getByRole('button',{name:'Уточнить лифт',exact:true}).click();let action=page.getByRole('dialog',{name:'Уточнить лифт',exact:true});await action.getByLabel('Лифт в доме заявки',{exact:true}).selectOption('10');assert.equal(await action.getByLabel('Лифт в доме заявки',{exact:true}).locator('option[value="20"]').count(),0);await action.getByRole('button',{name:'Сохранить лифт',exact:true}).click();await action.waitFor({state:'hidden'});
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Лифт остановлен',exact:true}).click();action=page.getByRole('dialog',{name:'Лифт остановлен',exact:true});await action.getByLabel('Причина остановки',{exact:true}).fill('Неисправен привод дверей');await action.getByRole('button',{name:'Сохранить остановку',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'STOPPED');await dialog.getByRole('button',{name:'Продолжить ремонт',exact:true}).click();await dialog.getByRole('button',{name:'Добавить результат',exact:true}).waitFor();
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Длительный ремонт',exact:true}).click();action=page.getByRole('dialog',{name:'Длительный ремонт',exact:true});await action.getByLabel('Причина длительного ремонта',{exact:true}).fill('Ожидание привода дверей');await action.getByLabel('Ожидаемая дата (необязательно)',{exact:true}).fill('2026-12-04');await action.getByRole('button',{name:'Сохранить длительный ремонт',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'LONG_REPAIR');
  }else{assert.equal(await dialog.getByRole('button',{name:'Добавить результат',exact:true}).count(),0);assert.equal(await dialog.getByLabel('Добавить комментарий',{exact:true}).count(),0);assert.equal(await dialog.getByRole('button',{name:'Добавить фото',exact:true}).count(),0);}
  assert.deepEqual(errors,[],role+' runtime errors');console.log('PASS ticket detail '+role+': timeline, permissions, action forms, 320–2560, installed PWA fixed scale');await context.close();
 }
 const regular=await browser.newContext();page=await regular.newPage();await page.goto(origin+'/#tickets');const normal=await page.evaluate(()=>({locked:document.documentElement.classList.contains('pwa-fixed-scale'),viewport:document.querySelector('meta[name="viewport"]').content,wheel:document.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,cancelable:true})),key:document.dispatchEvent(new KeyboardEvent('keydown',{key:'+',ctrlKey:true,cancelable:true}))}));assert(!normal.locked&&!normal.viewport.includes('user-scalable=no'));assert(normal.wheel&&normal.key);await regular.close();await browser.close();
 }catch(e){if(page&&!page.isClosed())await page.screenshot({path:'/tmp/lift-ticket-detail-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
