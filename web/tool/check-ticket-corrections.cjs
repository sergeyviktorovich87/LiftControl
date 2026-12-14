const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({executablePath:process.env.PUSH_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;try{
 page=await browser.newPage({viewport:{width:390,height:844}});const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&m.text().includes('same key'))errors.push(m.text());});
 const ticket={id:248,building:1,elevator:1,address:'Ленина, 24',title:'Неточный текст',description:'Неверное описание',priority:'NORMAL',status:'IN_PROGRESS',assigned_to:2,can_correct:true,can_complete:true,can_assign:true,can_change_type:true,created_at:'2026-11-27T00:00:00Z',updated_at:'2026-11-28T01:00:00Z'};let attempts=0;const events=[];
 await page.route('**/api/**',async route=>{const req=route.request(),p=new URL(req.url()).pathname;let value={};
 if(p==='/api/tickets/248/')value=ticket;
 else if(p.endsWith('/history/'))value={events,comments:[]};
 else if(p==='/api/media/')value={results:[],count:0,next:null};
 else if(p.endsWith('/correct/')){const body=req.postDataJSON();assert.equal(body.expected_updated_at,ticket.updated_at);assert(!('status'in body));assert.equal(body.building,2);assert.equal(body.elevator,2);assert.equal(body.second_elevator,3);assert.deepEqual(body.extra_elevators,[4]);assert.equal(body.assigned_to,3);assert.equal(body.priority,'HIGH');attempts++;if(attempts===1){await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Сбой связи'})});return;}Object.assign(ticket,{...body,address:'Амурская, 40',updated_at:'2026-11-28T02:00:00Z'});events.push({id:1,action:'corrected',reason:body.reason,actor:'Дежурный',created_at:ticket.updated_at});value=ticket;}
 await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});});
 await page.goto('http://127.0.0.1:5173/tool/duty-actions-preview.html');const detail=page.getByRole('dialog',{name:'Заявка #248',exact:true});await detail.getByRole('heading',{name:'Неточный текст',exact:true}).waitFor();
 await detail.getByRole('button',{name:'Ещё действия',exact:true}).click();await detail.getByRole('button',{name:'Исправить заявку',exact:true}).locator('visible=true').click();const form=page.getByRole('dialog',{name:'Исправить заявку',exact:true});
 for(const width of [320,390,768,1440]){await page.setViewportSize({width,height:844});assert(await form.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'correction overflow '+width);}
 await page.setViewportSize({width:390,height:844});const save=form.getByRole('button',{name:'Сохранить исправления'});assert(await save.isDisabled());const address=form.getByRole('combobox',{name:'Адрес дома *',exact:true});assert.equal(await address.inputValue(),'Ленина, 24');await address.fill('Амурская');await form.getByRole('option',{name:'Амурская, 40',exact:true}).click();
 await form.getByRole('button',{name:'Лифт пока неизвестен',exact:true}).click();await form.getByRole('button',{name:'Выбрать лифт',exact:true}).click();
 await form.getByRole('button',{name:'Левый',exact:true}).click();await form.getByRole('button',{name:'Правый',exact:true}).click();await form.getByRole('button',{name:'Грузовой',exact:true}).click();
 await form.getByLabel('Тип заявки / приоритет',{exact:true}).selectOption('HIGH');await form.getByLabel('Исполнитель',{exact:true}).selectOption('3');
 await form.getByLabel('Название',{exact:true}).fill('Проверить привод дверей');await form.getByLabel('Описание',{exact:true}).fill('Ошибка исправлена');await form.getByLabel('Причина исправления').fill('Ошибся при вводе');await page.screenshot({path:'/tmp/lift-ticket-correction-form.png'});await save.click();await form.getByRole('alert').waitFor();assert.equal(await form.getByLabel('Описание',{exact:true}).inputValue(),'Ошибка исправлена');await save.click();await form.waitFor({state:'hidden'});await detail.getByRole('heading',{name:'Проверить привод дверей',exact:true}).waitFor();await detail.getByText('Ошибся при вводе',{exact:true}).waitFor();assert.equal(ticket.status,'IN_PROGRESS');assert.equal(attempts,2);await page.screenshot({path:'/tmp/lift-ticket-correction-mobile.png'});
 assert.equal(ticket.address,'Амурская, 40');assert.deepEqual(errors,[]);
 if(process.argv.includes('--correction-only')){console.log('PASS ticket correction: address, three lifts, priority, assignee, retries and audit');await browser.close();return;}
 // Exercise real App sibling reconciliation: repeated home/tickets transitions and live refresh.
 await page.unroute('**/api/**');let refreshes=0,swaps=[],swapWrites=[],failedCancel=false;
 const user={id:3,name:'Шатравка В.',role:'MECHANIC',organization:'Эверест',organization_id:1,technician:2,on_duty:true,timezone:'Asia/Chita',can_create_ticket:true,duty_shift:{id:1,technician:2,technician_name:'Шатравка В.',start:'2026-11-28T00:00:00Z',end:'2026-11-29T00:00:00Z',acknowledged_at:'2026-11-28T00:45:00Z'}};
 await page.route('**/api/**',async route=>{const p=new URL(route.request().url()).pathname;let value=[];if(p==='/api/duty-swaps/')value=swaps;else if(p==='/api/duty-swaps/9/accept/'||p==='/api/duty-swaps/9/cancel/'){swapWrites.push(p);if(p.endsWith('/cancel/')&&!failedCancel){failedCancel=true;await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Временно не удалось отменить'})});return;}swaps=[];value={ok:true};}else if(p==='/api/me/'){value=user;refreshes++;}else if(p==='/api/tickets/')value=[ticket];else if(p==='/api/technicians/')value=[{id:2,full_name:user.name,active:true}];await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});});
 await page.goto('http://127.0.0.1:5173/#home');await page.locator('.duty-status-compact').waitFor();
 const dutyBlocks=page.locator('.topbar-duty, .duty-status-compact');
 for(let i=0;i<15;i++){
  await page.evaluate(()=>{location.hash='tickets';window.dispatchEvent(new Event('focus'));});
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  assert.equal(await dutyBlocks.count(),0,'No duty banner on Tickets');
  await page.evaluate(()=>{location.hash='home';window.dispatchEvent(new Event('focus'));});
  await page.locator('.duty-status-compact').waitFor();
  assert.equal(await page.locator('.duty-status-compact').count(),1,'One duty action block on Home');
  assert.equal(await page.locator('.topbar-duty').count(),1,'One duty badge on Home');
  assert.equal(await page.getByRole('button',{name:'Запросить подмену',exact:true}).count(),0);
 }
 await page.evaluate(()=>location.hash='duty');await page.getByRole('heading',{name:'Дежурства',exact:true}).waitFor();
 await page.getByRole('button',{name:'Запросить подмену',exact:true}).click();await page.getByRole('dialog',{name:'Запросить подмену',exact:true}).waitFor();await page.getByRole('dialog').getByRole('button',{name:'Закрыть',exact:true}).click();
 swaps=[{id:9,shift:1,status:'PENDING',source:1,target:2,source_name:'Другой механик',target_name:user.name,start:user.duty_shift.start,reason:'Нужна замена'}];
 await page.goto('http://127.0.0.1:5173/#home');await page.getByRole('button',{name:'Подтвердить подмену',exact:true}).waitFor();await page.getByRole('button',{name:'Отклонить',exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Запросить подмену',exact:true}).count(),0);await page.getByRole('button',{name:'Подтвердить подмену',exact:true}).click();await page.getByRole('button',{name:'Подтвердить подмену',exact:true}).waitFor({state:'hidden'});
 swaps=[{id:9,shift:1,status:'PENDING',source:2,target:1,source_name:user.name,target_name:'Другой механик',start:user.duty_shift.start,reason:'Нужна замена'}];
 await page.goto('http://127.0.0.1:5173/#home');await page.reload();await page.getByRole('button',{name:'Отменить запрос',exact:true}).click();await page.getByRole('alert').filter({hasText:'Временно не удалось отменить'}).waitFor();await page.getByRole('button',{name:'Отменить запрос',exact:true}).click();await page.getByRole('button',{name:'Отменить запрос',exact:true}).waitFor({state:'hidden'});assert.equal(swapWrites.length,3);
 assert.deepEqual(errors,[]);await page.screenshot({path:'/tmp/lift-duty-single-block.png'});console.log('PASS correction form, mobile/desktop, failed request retry, history, unchanged work; 30 real App navigations with live refresh, no duplicate duty blocks or React key errors');
 await browser.close();}catch(e){if(page)await page.screenshot({path:'/tmp/lift-ticket-corrections-failed.png',fullPage:true});await browser.close();throw e;}})().catch(e=>{console.error(e);process.exit(1);});
