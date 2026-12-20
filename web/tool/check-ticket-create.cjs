const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=','base64');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.TICKET_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let active;
 try{for(const role of ['ADMIN','MECHANIC','DISPATCHER']){
  const context=await browser.newContext({viewport:{width:role==='DISPATCHER'?390:1440,height:1000},locale:'ru-RU'});await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true}));const page=await context.newPage();active=page;const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const paths=[];const tickets=[],commands=[],uploads=[],identified=[], operations=new Map();let lostCreate=false,lostUpload=false,dropNextSuccessfulCreate=false;
  const buildings=[{id:1,address:'Игнатьевское шоссе, 14',name:'Дом'},{id:2,address:'Другая улица, 1',name:'Другой дом'}];
  const lifts=[{id:10,building:1,active:true,factory_number:'AM-123',display_number:'Лифт №1',entrance:'2 (левый)',assigned_technician:null},{id:11,building:1,active:true,display_number:'Лифт №2',entrance:'2 (грузовой)',assigned_technician:null},{id:12,building:1,active:true,display_number:'Лифт №3',entrance:'3 (правый)',assigned_technician:null},{id:20,building:2,active:true,factory_number:'OTHER',display_number:'Другой лифт',entrance:'1'}];
  await page.route('**/api/**',async route=>{
   const req=route.request(),path=new URL(req.url()).pathname.replace('/api/','');paths.push(path);let value=[];const post=req.method()==='POST',body=post&&req.headers()['content-type']?.includes('application/json')?req.postDataJSON():post?req.postData():null;
   if(path==='me/')value={id:1,name:'Сергей',role,organization:'Эверест',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'ticket-test',can_create_ticket:true,can_manage:role!=='MECHANIC',warehouse_api:1,can_manage_access:role==='ADMIN',on_duty:role==='MECHANIC',technician:role==='MECHANIC'?1:null,notification_counts_api:1};
   else if(path==='notifications/counts/')value={unread:0,sections:{}};
   else if(path==='buildings/')value=buildings;
   else if(path==='elevators/')value=lifts;
   else if(path==='technicians/')value=[{id:1,full_name:'Владимир Шатравка',role:'MECHANIC',active:true,can_receive_tasks:true}];
   else if(path==='tickets/')value=tickets;
   else if(path==='mobile/sync/'){
    commands.push(body);let row=operations.get(body.id);if(!row){assert(body.body.building===1||body.body.building===null);row={id:tickets.length+1,...body.body,status:'NEW',address:body.body.building?buildings[0].address:'',elevator_label:body.body.elevator?'Лифт №1':'Лифт не уточнён',created_at:new Date().toISOString(),can_identify_lift:!!body.body.building&&!body.body.elevator,photos:[]};operations.set(body.id,row);tickets.unshift(row);}
    if(dropNextSuccessfulCreate){dropNextSuccessfulCreate=false;await route.abort();return;}
    if(!lostCreate){lostCreate=true;await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Ответ сервера потерян'})});return;}
    value={ticket:row,replayed:true};
   }else if(path==='media/uploads/'){
    const id=body.match(/name="upload_id"\r\n\r\n([^\r]+)/)?.[1];assert(id);assert(body.includes('name="target_id"\r\n\r\n1'));uploads.push(id);
    if(!lostUpload){lostUpload=true;await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Ответ загрузки потерян'})});return;}
    if(uploads.length===2){await route.fulfill({status:400,contentType:'application/json',body:JSON.stringify({detail:'Этот файл отклонён'})});return;}
    value={asset:{id:'fixture'},replayed:true};
   }else if(/^tickets\/\d+\/$/.test(path))value=tickets.find(t=>t.id===Number(path.split('/')[1]));
   else if(/^tickets\/\d+\/history\/$/.test(path))value={events:[],comments:[]};
   else if(path==='tickets/1/identify-lift/'){
    assert.equal(body.elevator,10);identified.push(body.elevator);const row=tickets.find(t=>t.id===1);row.elevator=10;row.elevator_label='Лифт №1';row.can_identify_lift=false;value=row;
   }
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  });
  const open=async()=>{await page.getByRole('button',{name:'Новая заявка',exact:true}).click();await page.getByRole('dialog',{name:'Новая заявка',exact:true}).waitFor();};
  if(role==='DISPATCHER'){
   const root=process.env.TICKET_ORIGIN||'http://127.0.0.1:5173';
   for(const forbidden of ['parts','documents','lift-documents']){
    await page.goto(root+'/#'+forbidden);await page.waitForURL(/#home$/);
    await page.getByRole('button',{name:'Новая заявка',exact:true}).waitFor();
    if(forbidden==='parts'){
     const release=page.getByRole('dialog',{name:'Что нового',exact:true});
     await release.getByRole('button',{name:'Понятно',exact:true}).click();
     await release.waitFor({state:'hidden'});
    }
   }
   await page.getByRole('button',{name:'Открыть боковое меню',exact:true}).click();
   const menu=page.getByRole('navigation',{name:'Разделы',exact:true});
   await menu.getByRole('button',{name:'Графики дежурств',exact:true}).waitFor();
   assert.equal(await menu.getByRole('button',{name:/^(Склад|Запчасти|Документы|Документация)$/}).count(),0);
   assert.equal(paths.some(path=>/^(parts|documents)\//.test(path)),false);
   await page.getByRole('button',{name:'Закрыть боковое меню',exact:true}).click();
   await page.goto(root+'/#reports');
   await page.getByRole('heading',{name:'Отчёты',exact:true}).waitFor();
   assert.equal(await page.getByText('Журнал отдельного лифта',{exact:false}).count(),0);
   await page.goto(root+'/#objects');
   const house=page.getByRole('button',{name:/^Игнатьевское шоссе, 14/});
   await house.waitFor();
   if(await house.getAttribute('aria-expanded')==='false')await house.click();
   const liftTile=page.locator('button.object-lift-name').filter({hasText:/[AА][MМ]-123/});
   await liftTile.click();
   const liftCard=page.getByRole('dialog',{name:'Карточка лифта',exact:true});
   await liftCard.getByRole('button',{name:/^Обслуживание/}).click();
   const service=page.getByRole('dialog',{name:'Обслуживание',exact:true});
   await service.getByRole('button',{name:/^План ТО/}).waitFor();
   assert.equal(await service.getByRole('button',{name:/^Журнал ТО/}).count(),0);
  }
  await page.goto((process.env.TICKET_ORIGIN||'http://127.0.0.1:5173')+'/#tickets');await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();await open();let form=page.locator('.ticket-create-form');
  assert.equal(await form.getByText('Где нужна помощь',{exact:true}).count(),0);assert.equal(await form.getByText('Заявка на дом',{exact:true}).count(),0);
  const address=form.getByLabel('Адрес дома *',{exact:true});
  await page.setViewportSize({width:390,height:420});
  await address.fill('игнатьевское 14');
  const suggestion=form.getByRole('option',{name:'Игнатьевское шоссе, 14',exact:true});
  await suggestion.waitFor();
  await page.waitForFunction(()=>{
   const input=document.querySelector('.address-picker input').getBoundingClientRect();
   const element=document.querySelector('.address-picker-results [role="option"]');
   if(!element)return false;
   const row=element.getBoundingClientRect(), y=row.top+row.height/2;
   return row.top>=input.bottom&&element.contains(document.elementFromPoint(row.left+20,y));
  });
  await suggestion.click();
  assert.equal(await address.inputValue(),'Игнатьевское шоссе, 14');
  assert.equal(await address.getAttribute('aria-expanded'),'false');
  await page.setViewportSize({width:1440,height:1000});
  assert.equal(await form.getByRole('button',{name:'Выбрать лифт',exact:true}).getAttribute('aria-pressed'),'true');
  const executor=form.getByLabel('Исполнитель',{exact:true});assert(await executor.isVisible());assert.equal(await executor.evaluate(el=>!!el.closest('details')),false);await executor.selectOption('1');
  await form.getByRole('button',{name:'Лифт пока неизвестен',exact:true}).click();assert.equal(await executor.inputValue(),'1');
  await form.getByLabel('Подъезд, если известен',{exact:true}).fill('2');await form.getByLabel('Этаж',{exact:true}).fill('1');await form.getByLabel('Описание *',{exact:true}).fill('Житель сообщил, что лифт не вызывается. Какой именно — неизвестно.');
  await form.getByLabel('Вложения новой заявки',{exact:true}).setInputFiles([{name:'request.png',mimeType:'image/png',buffer:png},{name:'second.png',mimeType:'image/png',buffer:png}]);await form.getByRole('button',{name:'Создать заявку',exact:true}).waitFor({state:'visible'});
  for(const width of [2560,1920,1440,1024,900,768,540,412,360,320]){
   await page.setViewportSize({width,height:915});
   const result=await page.locator('.ticket-create').evaluate(root=>{const elements=[...root.querySelectorAll('input,select,textarea,button')].filter(e=>e.getClientRects().length);return elements.filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.getAttribute('aria-label')||e.textContent);});assert.deepEqual(result,[],role+' '+width+' horizontal overflow');
   if(width===1920||width===412)await page.screenshot({path:`/tmp/lift-ticket-create-${role.toLowerCase()}-${width===412?'mobile':'desktop'}.png`,fullPage:true});
  }
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();await form.getByRole('alert').waitFor();await form.getByRole('button',{name:'Повторить сохранение',exact:true}).click();await form.getByRole('alert').filter({hasText:'уже создана'}).waitFor();
  await form.getByRole('button',{name:'Повторить сохранение',exact:true}).click();
  await form.getByRole('alert').filter({hasText:'Этот файл отклонён'}).waitFor();
  await form.getByRole('button',{name:'Убрать request.png',exact:true}).click();
  await form.getByRole('button',{name:'Повторить сохранение',exact:true}).click();await form.waitFor({state:'hidden'});
  assert.equal(tickets.length,1);assert.equal(commands.length,2);assert.equal(commands[0].id,commands[1].id);assert.equal(commands[0].body.elevator,null);assert.equal(commands[0].body.entrance_hint,'2');assert.equal(uploads.length,3);assert.equal(uploads[0],uploads[1]);assert.notEqual(uploads[1],uploads[2]);
  await page.locator('.tickets-history-list .home-ticket').click();let dialog=page.getByRole('dialog',{name:'Заявка #1',exact:true});await dialog.waitFor();
  assert.equal(await dialog.getByRole('button',{name:'Открыть карточку лифта',exact:true}).count(),0);
  await dialog.getByRole('button',{name:'Уточнить лифт',exact:true}).click();dialog=page.getByRole('dialog',{name:'Уточнить лифт',exact:true});
  await dialog.getByLabel('Лифт в доме заявки',{exact:true}).selectOption('10');assert.equal(await dialog.getByLabel('Лифт в доме заявки',{exact:true}).locator('option[value="20"]').count(),0);
  await dialog.getByRole('button',{name:'Сохранить лифт',exact:true}).click();await dialog.waitFor({state:'hidden'});dialog=page.getByRole('dialog',{name:'Заявка #1',exact:true});await dialog.getByText('Лифт уточнён. История заявки сохранена.',{exact:true}).waitFor();assert.equal(identified.length,1);assert.equal(tickets[0].id,1);await dialog.getByRole('button',{name:'Закрыть',exact:true}).last().click();
  const prepareSyntheticEntrapment=async()=>{
   await open();form=page.locator('.ticket-create-form');
   await form.getByLabel('Адрес дома *',{exact:true}).fill('Игнатьевское шоссе, 14');
   await form.getByRole('button',{name:'Выбрать лифт',exact:true}).click();
   await form.getByRole('region',{name:'Лифт в выбранном доме',exact:true}).locator('.ticket-elevator-card').filter({hasText:'Левый'}).click();
   await form.getByRole('button',{name:'Застревание',exact:true}).click();
   assert(!(await form.getByLabel('Описание · необязательно',{exact:true}).evaluate(el=>el.required)));
   await form.getByLabel('Описание · необязательно',{exact:true}).fill('Синтетическое событие №1');
  };
  await prepareSyntheticEntrapment();
  dropNextSuccessfulCreate=true;
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();
  await form.getByRole('alert').waitFor();
  const unresolved=commands.at(-1), beforeReopen=tickets.length;
  assert.equal(unresolved.body.priority,'ENTRAPMENT');
  assert.equal(beforeReopen,2,'first accepted send reached the synthetic server');
  const discardPrompt=new Promise(resolve=>{
   page.once('dialog',async dialog=>{try{assert.match(dialog.message(),/несохранённые изменения/);await dialog.accept();resolve();}catch(e){await dialog.dismiss();throw e;}});
  });
  await form.getByRole('button',{name:'Отмена',exact:true}).click();
  await discardPrompt;
  await form.waitFor({state:'hidden'});
  const storageKey='liftcontrol-ticket-create:1:1';
  const stored=await page.evaluate(key=>sessionStorage.getItem(key),storageKey);
  assert(stored&&!stored.includes('Синтетическое событие'));
  assert.deepEqual(Object.keys(JSON.parse(stored)).sort(),['digest','id','occurred_at']);
  // A fresh document verifies that the opaque pending operation also survives
  // a reload of this tab, not just a React component mount.
  await page.goto('about:blank');
  await page.goto((process.env.TICKET_ORIGIN||'http://127.0.0.1:5173')+'/#tickets');
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  await prepareSyntheticEntrapment();
  await form.getByText('Предыдущая отправка не подтверждена и могла дойти.',{exact:false}).waitFor();
  await form.getByLabel('Описание · необязательно',{exact:true}).fill('Изменение незавершённого вызова');
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();
  await form.getByRole('alert').filter({hasText:'ещё не подтверждена'}).waitFor();
  assert.equal(commands.at(-1).id,unresolved.id,'do not accidentally create a second ticket with an edited payload');
  await form.getByLabel('Описание · необязательно',{exact:true}).fill('Синтетическое событие №1');
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();
  await form.waitFor({state:'hidden'});
  assert.equal(await page.evaluate(key=>sessionStorage.getItem(key),storageKey),null);
  assert.equal(commands.at(-1).id,unresolved.id,'reopening must replay the original UUID');
  assert.equal(commands.at(-1).occurred_at,unresolved.occurred_at);
  assert.equal(tickets.length,beforeReopen,'same report must not create another entrapment');
  assert.equal(commands.at(-1).body.elevator,10);
  assert.equal(commands.at(-1).body.description,'Синтетическое событие №1');
  await open();form=page.locator('.ticket-create-form');await form.getByLabel('Исполнитель',{exact:true}).selectOption('1');await form.getByLabel('Адрес дома *',{exact:true}).fill('Игнатьевское шоссе, 14');await form.getByRole('region',{name:'Лифт в выбранном доме',exact:true}).locator('.ticket-elevator-card').filter({hasText:'Левый'}).click();assert.equal(await form.getByLabel('Исполнитель',{exact:true}).inputValue(),'1');await form.getByRole('button',{name:'Без адреса',exact:true}).click();assert.equal(await form.getByLabel('Адрес дома *',{exact:true}).count(),0);assert.equal(await form.getByRole('region',{name:'Лифт в выбранном доме',exact:true}).count(),0);await form.getByLabel('Описание *',{exact:true}).fill('Забрать плату из ремонта');await form.getByRole('button',{name:'Создать заявку',exact:true}).click();await form.waitFor({state:'hidden'});assert.equal(commands.at(-1).body.building,null);assert.equal(commands.at(-1).body.elevator,null);assert.equal(commands.at(-1).body.assigned_to,1);assert.equal(commands.at(-1).body.entrance_hint,'');assert.equal(tickets.length,3);
  await open();form=page.locator('.ticket-create-form');
  await form.getByLabel('Адрес дома *',{exact:true}).fill('Игнатьевское шоссе, 14');
  await form.getByRole('button',{name:'Выбрать все',exact:true}).click();
  await form.getByRole('button',{name:'Подъезд 3',exact:true}).click();
  await form.locator('.ticket-elevator-card').filter({hasText:'Правый'}).click();
  await form.getByText('Одна заявка · 3 лифта',{exact:true}).waitFor();
  await form.getByRole('button',{name:'Другой вопрос',exact:true}).click();
  await form.getByLabel('Описание *',{exact:true}).fill('Оба лифта не реагируют на вызов');
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();await form.waitFor({state:'hidden'});
  assert.equal(tickets.length,4);assert.equal(commands.at(-1).body.elevator,10);assert.equal(commands.at(-1).body.second_elevator,11);assert.deepEqual(commands.at(-1).body.extra_elevators,[12]);
  await prepareSyntheticEntrapment();
  await form.getByLabel('Описание · необязательно',{exact:true}).fill('Синтетическое событие №2');
  dropNextSuccessfulCreate=true;
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();
  await form.getByRole('alert').waitFor();
  const previousEvent=commands.at(-1);
  assert.equal(tickets.length,5);
  await form.getByRole('button',{name:'Оформить отдельную заявку',exact:true}).click();
  await form.getByLabel('Описание · необязательно',{exact:true}).fill('Синтетическое событие №3 — другой вызов');
  await form.getByRole('button',{name:'Создать заявку',exact:true}).click();
  await form.waitFor({state:'hidden'});
  assert.notEqual(commands.at(-1).id,previousEvent.id);
  assert.equal(commands.at(-1).body.priority,'ENTRAPMENT');
  assert.equal(tickets.length,6,'an explicitly separate emergency is never blocked');
  assert.deepEqual(errors,[],role+' runtime errors');console.log('PASS ticket creation '+role+': 320–2560, house without lift, exact lift, entrapment, creation and upload replay, identify same ticket');await context.close();
 }
 await browser.close();}catch(e){if(active&&!active.isClosed())await active.screenshot({path:'/tmp/lift-ticket-create-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
