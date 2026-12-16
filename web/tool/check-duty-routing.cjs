const{chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({executablePath:process.env.PUSH_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const shift={id:7,technician:2,technician_name:'Шатравка В.',start:'2026-11-28T00:00:00Z',end:'2026-11-29T00:00:00Z',assignment_mode:'LIFT',updated_at:'2026-11-28T00:01:00Z',acknowledged_at:'2026-11-28T00:02:00Z'};
 const user={id:1,name:'Руководитель',role:'ADMIN',can_manage:true,organization:'Эверест',organization_id:1,technician:null,on_duty:false,timezone:'Asia/Chita',server_time:'2026-11-28T06:00:00Z',duty_start:'09:00',duty_assignment_api:1,home_condition_api:1,duty_roster_api:1,duty_shift:shift,can_create_ticket:true};
 const ticket={id:248,building:1,elevator:1,address:'Ленина, 24',title:'Проверка дверей',description:'Проверить привод дверей',priority:'NORMAL',status:'IN_PROGRESS',assigned_to:2,technician_name:shift.technician_name,can_mark_repair:true,can_assign:true,can_complete:true,can_record_work:true,created_at:shift.start,updated_at:shift.updated_at};let attempts=0,createdBody;const events=[];
 await page.route('**/api/**',async route=>{const req=route.request(),p=new URL(req.url()).pathname;let value=[];
 if(p==='/api/me/')value=user;
 else if(p==='/api/duty/roster/')value=[{date:'2026-11-28',start:shift.start,end:shift.end,shifts:[shift],unavailable:[]}];
 else if(p==='/api/duty/7/')value=shift;
 else if(p==='/api/duty/7/assignment/'){const body=req.postDataJSON();attempts++;assert.equal(body.assignment_mode,'DUTY');if(attempts===1){await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Временный сбой связи'})});return;}if(attempts===2){shift.updated_at='2026-11-28T06:01:00Z';await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Смена изменилась'})});return;}assert.equal(body.expected_updated_at,shift.updated_at);shift.assignment_mode='DUTY';shift.updated_at='2026-11-28T06:02:00Z';value=shift;}
 else if(p==='/api/buildings/')value=[{id:1,address:'Ленина, 24'}];
 else if(p==='/api/elevators/')value=[{id:1,building:1,entrance:'2',factory_number:'42',active:true,assigned_technician:3}];
 else if(p==='/api/technicians/')value=[{id:2,full_name:shift.technician_name,role:'MECHANIC',active:true},{id:3,full_name:'Механик участка',role:'MECHANIC',active:true}];
 else if(p==='/api/tickets/')value=[ticket];
 else if(p==='/api/tickets/248/')value=ticket;
 else if(p==='/api/tickets/248/history/')value={events,comments:[]};
 else if(p==='/api/media/')value={results:[],count:0,next:null};
 else if(p==='/api/home/condition/')value={repairs:ticket.in_repair?[{id:1,ticket_id:248,address:ticket.address,entrance:'2',reason:'Требуется замена привода',status:ticket.status}]:[],attention:[]};
 else if(p==='/api/mobile/sync/'){createdBody=req.postDataJSON().body;assert(!createdBody.assigned_to);value={ticket:{...createdBody,id:301,status:'NEW',assigned_to:2,address:ticket.address}};}
 else if(p==='/api/tickets/248/mark-repair/'){const body=req.postDataJSON();assert.equal(body.reason,'Требуется замена привода');assert.equal(body.assigned_to,2);assert(!('people_released'in body));ticket.in_repair=true;ticket.can_mark_repair=false;events.push({id:1,action:'repair_requested',reason:body.reason,actor:shift.technician_name,created_at:shift.updated_at});value=ticket;}
 await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});});
 await page.goto('http://127.0.0.1:5173/#duty');const form=page.getByRole('form',{name:'Распределение заявок на смену'});await form.waitFor();
 for(const width of[320,390,768,1440,2560]){await page.setViewportSize({width,height:1000});assert(await form.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'routing form overflow '+width);}
 await page.setViewportSize({width:1440,height:1000});await form.getByRole('radio',{name:/Все заявки дежурному/}).check();const save=form.getByRole('button',{name:'Сохранить смену',exact:true});await save.click();await form.getByRole('alert').filter({hasText:'Временный сбой связи'}).waitFor();assert(await form.getByRole('radio',{name:/Все заявки дежурному/}).isChecked());await save.click();await form.getByRole('alert').filter({hasText:'Смена изменилась'}).waitFor();await form.getByRole('button',{name:'Обновить настройку'}).click();await form.getByRole('radio',{name:/Обычные правила организации/}).check();await form.getByRole('radio',{name:/Все заявки дежурному/}).check();await save.click();await page.getByText('Распределение заявок сохранено',{exact:true}).waitFor();assert.equal(attempts,3);await page.screenshot({path:'/tmp/lift-duty-routing-desktop.png',fullPage:true});
 user.role='MECHANIC';user.name=shift.technician_name;user.technician=2;user.on_duty=true;user.can_manage=false;
 await page.goto('http://127.0.0.1:5173/#home');await page.reload();await page.getByText('Все новые заявки — вам',{exact:true}).waitFor();await page.getByRole('region',{name:'В ремонте',exact:true}).getByText('Лифтов в ремонте нет.',{exact:true}).waitFor();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:'/tmp/lift-duty-routing-mobile.png',fullPage:true});await page.getByRole('button',{name:'Новая заявка',exact:true}).click();const create=page.getByRole('dialog',{name:'Новая заявка',exact:true});await create.getByLabel('Адрес дома *',{exact:true}).fill('Ленина, 24');await create.getByLabel('Адрес дома *',{exact:true}).press('Tab');await create.getByRole('button',{name:'Лифт пока неизвестен',exact:true}).click();await create.getByLabel('Описание *',{exact:true}).fill('Проверить вызов');assert(await create.getByLabel('Исполнитель',{exact:true}).isVisible());assert(await create.getByLabel('Исполнитель',{exact:true}).isDisabled());await create.getByRole('button',{name:'Создать заявку',exact:true}).click();await create.waitFor({state:'hidden'});assert(createdBody);
 await page.locator('.home-ticket').filter({hasText:'Проверка дверей'}).click();const detail=page.getByRole('dialog',{name:'Заявка #248',exact:true});await detail.getByRole('button',{name:'Передать в ремонт',exact:true}).click();const repair=page.getByRole('dialog',{name:'Передать в ремонт',exact:true});assert.equal(await repair.getByRole('checkbox').count(),0);assert(await repair.getByRole('button',{name:'Передать в ремонт',exact:true}).isDisabled());const assignee=repair.getByLabel('Исполнитель',{exact:true});assert.equal(await assignee.inputValue(),'3');await assignee.selectOption('2');await repair.getByLabel('Причина ремонта').fill('Требуется замена привода');await repair.getByRole('button',{name:'Передать в ремонт',exact:true}).click();await repair.waitFor({state:'hidden'});assert.equal(ticket.status,'IN_PROGRESS');assert.equal(ticket.assigned_to,2);await detail.getByText('Передана в ремонт',{exact:true}).waitFor();await detail.getByText('В ремонте',{exact:true}).waitFor();await detail.getByRole('button',{name:'Закрыть',exact:true}).click();await page.getByRole('region',{name:'В ремонте',exact:true}).getByText('Требуется замена привода',{exact:true}).waitFor();await page.goto('http://127.0.0.1:5173/#tickets');
 const tickets=page.locator('.tickets-history-list');
 const row=tickets.locator('.home-ticket').filter({hasText:'№248'});
 await row.getByText('Лифт в ремонте',{exact:true}).waitFor();
 await page.getByRole('button',{name:'Дополнительные фильтры заявок',exact:true}).click();
 await page.getByLabel('Статус',{exact:true}).selectOption('progress');
 await row.waitFor({state:'hidden'});
 await page.getByLabel('Статус',{exact:true}).selectOption('repair');
 await row.getByText('Лифт в ремонте',{exact:true}).waitFor();
 await page.setViewportSize({width:1440,height:1000});
 await row.getByText('Лифт в ремонте',{exact:true}).waitFor();
 assert.deepEqual(errors,[]);
 console.log('PASS per-shift routing UI 320–2560, retry/409 refresh, mechanic banner, locked automatic assignee, empty repairs for ordinary work and separate explicit repair action');await browser.close();
 }catch(e){if(page)await page.screenshot({path:'/tmp/lift-duty-routing-failed.png',fullPage:true});await browser.close();throw e;}})().catch(e=>{console.error(e);process.exit(1);});
