const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=','base64');
const mp4=Buffer.from('AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAOxbW9vdgAAAGxtdmhkAAAAAAAAAAAAAAAAAAAD6AAAA+gAAQAAAQAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAAtx0cmFrAAAAXHRraGQAAAADAAAAAAAAAAAAAAABAAAAAAAAA+gAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAEAAAABAAAAAAAAkZWR0cwAAABxlbHN0AAAAAAAAAAEAAAPoAAAIAAABAAAAAAJUbWRpYQAAACBtZGhkAAAAAAAAAAAAAAAAAAAoAAAAKABVxAAAAAAALWhkbHIAAAAAAAAAAHZpZGUAAAAAAAAAAAAAAABWaWRlb0hhbmRsZXIAAAAB/21pbmYAAAAUdm1oZAAAAAEAAAAAAAAAAAAAACRkaW5mAAAAHGRyZWYAAAAAAAAAAQAAAAx1cmwgAAAAAQAAAb9zdGJsAAAAv3N0c2QAAAAAAAAAAQAAAK9hdmMxAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAEAAQABIAAAASAAAAAAAAAABFUxhdmM2MS4xOS4xMDEgbGlieDI2NAAAAAAAAAAAAAAAGP//AAAANWF2Y0MBZAAK/+EAGGdkAAqs2UQmwEQAAAMABAAAAwBQPEiWWAEABmjr48siwP34+AAAAAAQcGFzcAAAAAEAAAABAAAAFGJ0cnQAAAAAAAAa6AAAAAAAAAAYc3R0cwAAAAAAAAABAAAACgAABAAAAAAUc3RzcwAAAAAAAAABAAAAAQAAAGBjdHRzAAAAAAAAAAoAAAABAAAIAAAAAAEAABQAAAAAAQAACAAAAAABAAAAAAAAAAEAAAQAAAAAAQAAFAAAAAABAAAIAAAAAAEAAAAAAAAAAQAABAAAAAABAAAIAAAAABxzdHNjAAAAAAAAAAEAAAABAAAACgAAAAEAAAA8c3RzegAAAAAAAAAAAAAACgAAAt0AAAAOAAAADAAAAAwAAAAMAAAAFAAAAA4AAAAMAAAADAAAABQAAAAUc3RjbwAAAAAAAAABAAAD4QAAAGF1ZHRhAAAAWW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAG1kaXJhcHBsAAAAAAAAAAAAAAAALGlsc3QAAAAkqXRvbwAAABxkYXRhAAAAAQAAAABMYXZmNjEuNy4xMDMAAAAIZnJlZQAAA2VtZGF0AAACrgYF//+q3EXpvebZSLeWLNgg2SPu73gyNjQgLSBjb3JlIDE2NCByMzEwOCAzMWUxOWY5IC0gSC4yNjQvTVBFRy00IEFWQyBjb2RlYyAtIENvcHlsZWZ0IDIwMDMtMjAyMyAtIGh0dHA6Ly93d3cudmlkZW9sYW4ub3JnL3gyNjQuaHRtbCAtIG9wdGlvbnM6IGNhYmFjPTEgcmVmPTMgZGVibG9jaz0xOjA6MCBhbmFseXNlPTB4MzoweDExMyBtZT1oZXggc3VibWU9NyBwc3k9MSBwc3lfcmQ9MS4wMDowLjAwIG1peGVkX3JlZj0xIG1lX3JhbmdlPTE2IGNocm9tYV9tZT0xIHRyZWxsaXM9MSA4eDhkY3Q9MSBjcW09MCBkZWFkem9uZT0yMSwxMSBmYXN0X3Bza2lwPTEgY2hyb21hX3FwX29mZnNldD0tMiB0aHJlYWRzPTIgbG9va2FoZWFkX3RocmVhZHM9MSBzbGljZWRfdGhyZWFkcz0wIG5yPTAgZGVjaW1hdGU9MSBpbnRlcmxhY2VkPTAgYmx1cmF5X2NvbXBhdD0wIGNvbnN0cmFpbmVkX2ludHJhPTAgYmZyYW1lcz0zIGJfcHlyYW1pZD0yIGJfYWRhcHQ9MSBiX2JpYXM9MCBkaXJlY3Q9MSB3ZWlnaHRiPTEgb3Blbl9nb3A9MCB3ZWlnaHRwPTIga2V5aW50PTI1MCBrZXlpbnRfbWluPTEwIHNjZW5lY3V0PTQwIGludHJhX3JlZnJlc2g9MCByY19sb29rYWhlYWQ9NDAgcmM9Y3JmIG1idHJlZT0xIGNyZj0yMy4wIHFjb21wPTAuNjAgcXBtaW49MCBxcG1heD02OSBxcHN0ZXA9NCBpcF9yYXRpbz0xLjQwIGFxPTE6MS4wMACAAAAAJ2WIhAAR//7n4/wKaysRxL9NUCjN6bXcqLo1x7YozakvH3bhD2xGfwAAAApBmiRsQQ/+qlfeAAAACEGeQniHfwW9AAAACAGeYXRDfwd8AAAACAGeY2pDfwd9AAAAEEGaaEmoQWiZTAh3//6pnTUAAAAKQZ6GRREsO/8FvQAAAAgBnqV0Q38HfQAAAAgBnqdqQ38HfAAAABBBmqlJqEFsmUwIb//+p4+I','base64');
const webm=Buffer.from('GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAALfEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHWTbuMU6uEElTDZ1OsggEjTbuMU6uEHFO7a1OsggLJ7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmsCrXsYMPQkBNgIxMYXZmNjEuNy4xMDNXQYxMYXZmNjEuNy4xMDNEiYhAj0AAAAAAABZUrmvIrgEAAAAAAAA/14EBc8WIG2IFOxXW0TqcgQAitZyDdW5kiIEAhoVWX1ZQOIOBASPjg4QF9eEA4JCwgUC6gUCagQJVsIRVuYEBElTDZ/tzc59jwIBnyJlFo4dFTkNPREVSRIeMTGF2ZjYxLjcuMTAzc3PWY8CLY8WIG2IFOxXW0TpnyKFFo4dFTkNPREVSRIeUTGF2YzYxLjE5LjEwMSBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAxLjAwMDAwMDAwMAAfQ7Z1QSDngQCjw4EAAICQAwCdASpAAEAAAEcIhYWIhYSIAgICdaoD+AIG6EFcMdITAFVYAP7/TRL//FhX8WFfxYV/8WFf/PzO7cX85gCjloEAZADRAQAFEKwAGAAYWC/0AAiOgACjloEAyADRAQAFEKwAGAAYWC/0AAiOgACjloEBLADRAQAFEKwAGAAYWC/0AAiOgACjloEBkADRAQAFEKwAGAAYWC/0AAiOgACjloEB9ADRAQAFEKwAGAAYWC/0AAiOgACjloECWADRAQAFEKwAGAAYWC/0AAiOgACjloECvADRAQAFEBAUYABhYL/QACI6AACjloEDIADRAQAFEKwAGAAYWC/0AAiOgACjloEDhADRAQAFEKwAGAAYWC/0AAiOgAAcU7trkbuPs4EAt4r3gQHxggGj8IED','base64');
const origin=process.env.TICKET_ORIGIN||'http://127.0.0.1:5173';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.TICKET_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;
 try{
 for(const role of ['ASSIGNEE','ADMIN','READER','DUTY']){
  const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU',isMobile:true,hasTouch:true});await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true}));page=await context.newPage();const errors=[],writes=[],uploads=[];page.on('pageerror',e=>errors.push(e.message));
  const admin=role==='ADMIN',worker=role==='ASSIGNEE',duty=role==='DUTY';let lostUpload=false,videoFailure=false,videoRequests=0,videoGate=null,releaseVideo=null,ticketDenied=false;
  const profile={id:1,name:'Владимир',role:admin?'ADMIN':'MECHANIC',organization:'Эверест',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'fixture',can_create_ticket:admin||duty,can_manage:admin,can_manage_access:admin,on_duty:duty,technician:admin?null:1,notification_counts_api:1};
  let ticket={id:248,building:1,elevator:duty?null:10,address:'50 лет Октября, 265/2',elevator_factory_number:duty?'':'AM-2041',elevator_label:duty?'Лифт не уточнён':'AM-2041',title:'Не закрываются двери кабины',description:'Двери открываются повторно после команды закрытия. Лифт не уезжает с первого этажа.',status:admin||duty?'NEW':'IN_PROGRESS',priority:duty?'ENTRAPMENT':'NORMAL',created_by:9,created_by_name:'Диспетчер',created_at:'2026-11-27T00:12:00Z',accepted_at:worker?'2026-11-27T00:18:00Z':null,assigned_to:1,technician_name:'Владимир Шатравка',photos:[],repair:'',delivery:{state:'read',read_at:'2026-11-27T00:18:00Z'},entrapment_acknowledged:false};
  // Exercise the real card with duplicate, distinct, blank and truncated urgent copy.
  let expectedHeading=ticket.title,expectedDescription=ticket.description;
  if(worker){ticket.description='Проверить синтетическую кабину';ticket.title='Неисправность:  Проверить  синтетическую кабину';expectedHeading='Неисправность';expectedDescription=ticket.description;}
  if(admin){ticket.title='Неисправность: Ошибка eA';ticket.description='Ошибка EA';expectedHeading=ticket.title;expectedDescription=ticket.description;}
  if(role==='READER'){ticket.title='Проверить синтетический привод';ticket.description='  ';expectedHeading=ticket.title;expectedDescription='Описание не указано.';}
  if(duty){const first='Синтетическое срочное обращение: '+ 'наблюдение '.repeat(24);ticket.description=first+'\nПолный текст обращения сохранён.';ticket.title='Застревание: '+first.slice(0,170);expectedHeading='Застревание';expectedDescription=ticket.description;}
  const flags=()=>({...ticket,can_change_type:(admin||worker||duty)&&['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status),can_accept:duty&&ticket.status==='NEW',can_acknowledge_entrapment:duty&&ticket.status==='NEW',can_complete:admin&&['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status)||(worker||duty)&&['IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status),can_stop:(worker||duty)&&!!ticket.elevator&&ticket.status==='IN_PROGRESS',can_resume:(worker||duty)&&['STOPPED','LONG_REPAIR'].includes(ticket.status),can_assign:(admin||duty)&&['NEW','IN_PROGRESS','STOPPED','LONG_REPAIR'].includes(ticket.status),can_mark_repair:(admin||duty)&&!!ticket.elevator&&ticket.priority!=='ENTRAPMENT'&&['NEW','IN_PROGRESS'].includes(ticket.status)&&!ticket.in_repair,can_cancel:admin||duty&&ticket.status!=='DONE',can_identify_lift:(admin||duty)&&!ticket.elevator&&['NEW','IN_PROGRESS'].includes(ticket.status)});
  const log={events:[{id:1,action:'created',actor:'Диспетчер',created_at:'2026-11-27T00:12:00Z'},{id:2,action:'accepted',actor:'Владимир Шатравка',created_at:'2026-11-27T00:18:00Z'},{id:3,action:'commented',actor:'Владимир Шатравка',created_at:'2026-11-27T00:27:00Z'}],comments:[{id:8,author:'Владимир Шатравка',author_id:2,body:'На месте. Проверяю привод дверей.',kind:'COMMENT',created_at:'2026-11-27T00:27:00Z'}]};
  let media=[{id:'one',name:'Двери кабины',content_type:'image/png',url:'/fixture.png',preview_url:'/fixture.png'},{id:'two',name:'Привод дверей',content_type:'image/png',url:'/fixture.png',preview_url:'/fixture.png'}];
  if(worker)media.push({id:'video',name:'Видео заявки',content_type:'video/mp4',url:'/api/media/video/download/?organization=1',preview_url:'/fixture.png'},{id:'webm',name:'Видео без миниатюры',content_type:'video/webm',url:'/api/media/webm/download/?organization=1',preview_url:null});
  await page.route('**/fixture.png',r=>r.fulfill({contentType:'image/png',body:png}));
  await page.route('**/api/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname.replace('/api/',''),post=req.method()==='POST';let value=[];const body=post&&req.headers()['content-type']?.includes('application/json')?req.postDataJSON():post?req.postData():null;if(post)writes.push({path,body});
   if(path==='me/')value=profile;
   else if(path==='notifications/counts/')value={unread:0,sections:{}};
   else if(path==='buildings/')value=[{id:1,address:ticket.address,name:'Дом'}];
   else if(path==='elevators/')value=[{id:10,building:1,active:true,factory_number:'AM-2041',entrance:'2',assigned_technician:2},{id:20,building:2,active:true,factory_number:'OTHER'}];
   else if(path==='technicians/')value=[{id:1,full_name:'Владимир Шатравка',active:true,can_receive_tasks:true},{id:2,full_name:'Иван Кантемиров',active:true,can_receive_tasks:true},{id:3,full_name:'Тестовый механик 3',active:true,can_receive_tasks:true}];
   else if(path==='tickets/')value=[flags()];
   else if(path==='tickets/248/'){
    if(ticketDenied){await route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Access revoked'})});return;}
    value={...flags(),assignee_avatar_url:'/api/staff/1/avatar/?organization=1&v=fixture'};
   }
   else if(path==='staff/1/avatar/'){await route.fulfill({contentType:'image/png',body:png});return;}
   else if(path==='tickets/248/history/')value=log;
   else if(path==='media/video/download/'||path==='media/webm/download/'){
     const bytes=path==='media/video/download/'?mp4:webm,mime=bytes===mp4?'video/mp4':'video/webm';
     const headers={'content-security-policy':"default-src 'none'; sandbox",'cache-control':'private, no-store','x-content-type-options':'nosniff','accept-ranges':'bytes'};
     assert.equal(new URL(req.url()).searchParams.get('organization'),'1');videoRequests++;
     if(videoGate)await videoGate;
     if(videoFailure){await route.fulfill({status:503,contentType:'text/plain',body:'Temporary failure'});return;}
     const range=req.headers()['range'],match=range?.match(/^bytes=(\d+)-(\d*)$/);
     if(match){const start=Number(match[1]),end=match[2]?Math.min(Number(match[2]),bytes.length-1):bytes.length-1;await route.fulfill({status:206,contentType:mime,headers:{...headers,'content-range':`bytes ${start}-${end}/${bytes.length}`},body:bytes.subarray(start,end+1)});}
     else await route.fulfill({contentType:mime,headers,body:bytes});return;
    }
    else if(path==='media/')value={results:media,count:media.length,next:null};
   else if(path==='tickets/248/comment/'){log.comments.push({id:9,author:'Владимир',author_id:1,body:body.body,created_at:'2026-11-27T00:29:00Z'});value={ok:true};}
   else if(path==='media/uploads/'){
    const id=body.match(/name="upload_id"\r\n\r\n([^\r]+)/)?.[1];assert(id);uploads.push(id);if(!lostUpload){lostUpload=true;media.push({id:'result',name:'Результат ремонта',content_type:'image/png',url:'/fixture.png'});await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Ответ загрузки потерян'})});return;}value={asset:media.at(-1),replayed:true};
   }else if(path==='tickets/248/complete/'){ticket.status='DONE';ticket.repair=body.work_description;ticket.completed_at=new Date().toISOString();value=flags();}
   else if(path==='tickets/248/mark-repair/'){if(Object.hasOwn(body,'assigned_to'))ticket.assigned_to=body.assigned_to;ticket.in_repair=true;ticket.technician_name=ticket.assigned_to===2?'Тестовый механик 2':'Тестовый дежурный';value=flags();}
   else if(path==='tickets/248/transfer-to-repair/'){assert.equal(body.people_released,true);assert.equal(body.expected_updated_at,ticket.updated_at);if(Object.hasOwn(body,'assigned_to'))ticket.assigned_to=body.assigned_to;ticket.priority='NORMAL';ticket.status='NEW';ticket.in_repair=true;value=flags();}
   else if(path==='tickets/248/change-type/'){assert(body.people_released===true);assert.equal(body.priority,'NORMAL');ticket.priority=body.priority;log.events.push({id:10,action:'type_changed',before:'ENTRAPMENT',after:'NORMAL',reason:body.reason,actor:'Владимир',created_at:new Date().toISOString()});value=flags();}
   else if(path==='tickets/248/stop/'){ticket.status='STOPPED';ticket.stopped_at=new Date().toISOString();ticket.stop_reason=body.reason;value=flags();}
   else if(path==='tickets/248/resume/'){ticket.status='IN_PROGRESS';value=flags();}
   else if(path==='tickets/248/long-repair/'){ticket.status='LONG_REPAIR';ticket.long_repair_reason=body.reason;ticket.expected_repair_date=body.expected_date;value=flags();}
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
  await openTicket();const dialog=page.getByRole('dialog',{name:'Заявка #248',exact:true});await dialog.locator('.ticket-detail-main > .ticket-detail-section').first().waitFor();
  const faultSection=dialog.locator('.ticket-detail-main > .ticket-detail-section').first();
  assert.equal(await faultSection.locator('h2').textContent(),expectedHeading,'Fault heading should not repeat description');
  assert.equal(await faultSection.locator('.ticket-description').textContent(),expectedDescription,'Full description should remain intact');
  await dialog.locator('.ticket-assignee img').waitFor();
  assert(await topbar.isVisible(),'The desktop header remains above the ticket workspace');
  assert.equal(await page.locator('.shell > main').isVisible(),false);
  const headerBack=dialog.locator(':scope > header > .dialog-back'),headerClose=dialog.locator(':scope > header > .icon-button'),headerTitle=dialog.locator(':scope > header > h2');
  for(const width of [1440,720,390,320]){
   await page.setViewportSize({width,height:915});
   await headerBack.waitFor();
   assert.equal(await faultSection.locator('h2').textContent(),expectedHeading);
   assert.equal(await faultSection.locator('.ticket-description').textContent(),expectedDescription);
   assert(await faultSection.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'Fault text stays within '+width);
   assert.equal(await headerBack.getAttribute('aria-label'),'Назад','Icon-only Back retains accessible name');
   assert.equal(await headerBack.getAttribute('title'),'Назад');
   assert.equal((await headerBack.innerText()).trim(),'','No visible Back label');
   assert.equal(await headerBack.locator('svg').count(),1);
   const backBox=await headerBack.boundingBox(),closeBox=await headerClose.boundingBox(),titleBox=await headerTitle.boundingBox();
   assert(backBox.width>=44&&backBox.height>=44,'Back has a full touch target');
   assert(closeBox.width>=44&&closeBox.height>=44,'Close has a full touch target');
   assert(Math.abs((titleBox.x+titleBox.width/2)-(backBox.x+closeBox.x+closeBox.width)/2)<2,'Title stays centered between symmetric controls');
  }
  await headerBack.focus();
  assert(await headerBack.evaluate(el=>document.activeElement===el),'Back remains keyboard focusable');
  await headerBack.press('Enter');
  await dialog.waitFor({state:'hidden'});
  await openTicket();
  await dialog.waitFor();
  await page.setViewportSize({width:390,height:915});
  await dialog.locator('.ticket-mobile-assignee img').waitFor();
  assert.equal(await topbar.isVisible(),false,'The previous mobile header is hidden behind the ticket');
  const wallpaper=page.locator('.workspace-wallpaper');
  assert(await wallpaper.isVisible(),'The selected wallpaper remains visible behind the ticket');
  const content=dialog.locator('.dialog-content'),footer=dialog.locator('.ticket-detail-mobile-bar');
  assert(await footer.isVisible());
  assert((await content.boundingBox()).y+(await content.boundingBox()).height<=(await footer.boundingBox()).y,'The action bar does not cover the scrolling content');
  if(worker){
   const attachment=dialog.locator('.ticket-gallery a[title="Видео заявки"]');
   await attachment.waitFor();
   await attachment.click();
   const videoDialog=page.getByRole('dialog',{name:'Просмотр видео',exact:true});
   await videoDialog.waitFor({timeout:5000});
   assert.equal(context.pages().length,1,'Ticket video must stay in PWA');
   const video=videoDialog.locator('video');
   assert.equal(await video.getAttribute('aria-label'),'Видео заявки');assert.equal(await video.getAttribute('tabindex'),'0');
   await page.waitForFunction(()=>{const v=document.querySelector('.photo-viewer video');return v?.readyState>=1&&v.duration>.5;});
   assert(await video.evaluate(v=>v.play().then(()=>true)));
   await page.waitForFunction(()=>document.querySelector('.photo-viewer video')?.currentTime>0);
   assert(videoRequests>0);
   await videoDialog.getByRole('button',{name:'Назад',exact:true}).click();
   await videoDialog.waitFor({state:'hidden'});
   await dialog.waitFor();
   videoFailure=true;videoGate=new Promise(resolve=>{releaseVideo=resolve;});
   await attachment.click();await videoDialog.waitFor();await video.focus();
   await videoDialog.getByRole('status').getByText('Загрузка задерживается. Повторить или скачать.',{exact:true}).waitFor({timeout:18000});
   assert.equal(await videoDialog.locator('.video-stage-notice').evaluate(el=>getComputedStyle(el).pointerEvents),'none');
   assert(await video.evaluate(el=>document.activeElement===el),'Slow load and background refresh must preserve video focus');
   releaseVideo();videoGate=null;
   await videoDialog.getByRole('alert').getByText('Не удалось открыть видео',{exact:true}).waitFor();
   assert(await videoDialog.getByRole('button',{name:'Повторить',exact:true}).evaluate(el=>document.activeElement===el),'Failed focused player transfers focus to Retry');
   const download=new URL(await videoDialog.getByRole('link',{name:'Скачать файл'}).getAttribute('href'));
   assert.equal(download.searchParams.get('organization'),'1');assert.equal(download.searchParams.get('download'),'1');
   videoFailure=false;await videoDialog.getByRole('button',{name:'Повторить',exact:true}).click();
   assert(await video.evaluate(el=>document.activeElement===el),'Retry restores video focus');
   await page.waitForFunction(()=>{const v=document.querySelector('.photo-viewer video');return v?.readyState>=1&&v.duration>.5;});
   await videoDialog.getByRole('button',{name:'Назад',exact:true}).click();await videoDialog.waitFor({state:'hidden'});await dialog.waitFor();
   videoGate=new Promise(resolve=>{releaseVideo=resolve;});
   await dialog.locator('.ticket-gallery a[title="Видео без миниатюры"]').click();
   await videoDialog.waitFor();await video.evaluate(el=>el.dispatchEvent(new Event('stalled')));
   const delayedRetry=videoDialog.getByRole('button',{name:'Повторить',exact:true});
   await delayedRetry.waitFor();await delayedRetry.focus();releaseVideo();videoGate=null;
   await page.waitForFunction(()=>{const v=document.querySelector('.photo-viewer video');return v?.readyState>=1&&v.duration>.5;});
   assert(await video.evaluate(v=>v.play().then(()=>true)));
   await page.waitForFunction(()=>document.querySelector('.photo-viewer video')?.currentTime>0);
   assert(await video.evaluate(el=>document.activeElement===el),'Ready player retains focus when previously focused delayed Retry disappears');
   await videoDialog.getByRole('button',{name:'Назад',exact:true}).click();await videoDialog.waitFor({state:'hidden'});await dialog.waitFor();
   console.log('PASS ticket H264/VP8 video metadata, playback, same-org URL, protected CSP, transient failure, retry and original download');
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
   await dialog.locator('.ticket-gallery a[title="Видео заявки"]').click();
   const revocationViewer=page.getByRole('dialog',{name:'Просмотр видео',exact:true});
   await revocationViewer.waitFor();
   ticketDenied=true;
   await revocationViewer.waitFor({state:'hidden',timeout:18000});
   await dialog.waitFor({state:'hidden'});
   assert.equal(await page.locator('#root').evaluate(el=>el.inert),false,'Access revocation closes viewer and releases inert root');
   console.log('PASS ticket video closes on ticket access revocation');
  }else if(admin){
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Назначить исполнителя',exact:true}).click();let action=page.getByRole('dialog',{name:'Назначить исполнителя',exact:true});await action.getByLabel('Механик',{exact:true}).selectOption('2');await action.getByLabel('Причина переназначения',{exact:true}).fill('Замена по графику');await action.getByRole('button',{name:'Назначить',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.assigned_to,2);
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Отменить заявку',exact:true}).click();action=page.getByRole('dialog',{name:'Отменить заявку',exact:true});assert(await action.getByRole('button',{name:'Отменить с причиной',exact:true}).isDisabled());await action.getByLabel('Обязательная причина',{exact:true}).fill('Дублирующее обращение');await action.getByRole('button',{name:'Отменить с причиной',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'CANCELED');
   ticket.status='STOPPED';await page.reload({waitUntil:'domcontentloaded'});await topbar.waitFor();await openTicket();await dialog.getByRole('region',{name:'Действия на месте'}).getByRole('button',{name:'Завершить заявку',exact:true}).click();action=page.getByRole('dialog',{name:'Результат ремонта',exact:true});await action.getByLabel('Выполненные работы',{exact:true}).fill('Проверено администратором');await action.getByRole('button',{name:'Сохранить результат и завершить',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'DONE');assert.equal(ticket.assigned_to,2);
  }else if(duty){
   await dialog.getByRole('button',{name:'Подтвердить застревание',exact:true}).click();await dialog.getByRole('button',{name:'Принять заявку',exact:true}).click();await dialog.getByRole('button',{name:'Добавить результат',exact:true}).waitFor();
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Изменить тип заявки',exact:true}).click();const typeForm=page.getByRole('dialog',{name:'Изменить тип заявки',exact:true});await typeForm.getByLabel('Тип заявки',{exact:true}).selectOption('NORMAL');await typeForm.getByLabel('Причина изменения типа',{exact:true}).fill('Люди освобождены, ремонт дверей');assert(await typeForm.getByRole('button',{name:'Сохранить тип заявки',exact:true}).isDisabled());await typeForm.getByLabel('Люди освобождены из кабины',{exact:true}).check();await typeForm.getByRole('button',{name:'Сохранить тип заявки',exact:true}).click();await typeForm.waitFor({state:'hidden'});assert.equal(ticket.priority,'NORMAL');assert.equal(ticket.status,'IN_PROGRESS');await dialog.locator('.ticket-alert').waitFor({state:'hidden'});
   await dialog.getByRole('button',{name:'Уточнить лифт',exact:true}).click();let action=page.getByRole('dialog',{name:'Уточнить лифт',exact:true});await action.getByLabel('Лифт в доме заявки',{exact:true}).selectOption('10');assert.equal(await action.getByLabel('Лифт в доме заявки',{exact:true}).locator('option[value="20"]').count(),0);await action.getByRole('button',{name:'Сохранить лифт',exact:true}).click();await action.waitFor({state:'hidden'});
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Лифт остановлен',exact:true}).click();action=page.getByRole('dialog',{name:'Лифт остановлен',exact:true});await action.getByLabel('Причина остановки',{exact:true}).fill('Неисправен привод дверей');await action.getByRole('button',{name:'Сохранить остановку',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'STOPPED');await dialog.getByRole('button',{name:'Продолжить ремонт',exact:true}).click();await dialog.getByRole('button',{name:'Добавить результат',exact:true}).waitFor();
   await dialog.getByRole('button',{name:'Ещё действия',exact:true}).click();await dialog.getByRole('button',{name:'Длительный ремонт',exact:true}).click();action=page.getByRole('dialog',{name:'Длительный ремонт',exact:true});await action.getByLabel('Причина длительного ремонта',{exact:true}).fill('Ожидание привода дверей');await action.getByLabel('Ожидаемая дата (необязательно)',{exact:true}).fill('2026-12-04');await action.getByRole('button',{name:'Сохранить длительный ремонт',exact:true}).click();await action.waitFor({state:'hidden'});assert.equal(ticket.status,'LONG_REPAIR');
   // Synthetic duty repair fixtures: visible prefill only, explicit keep and
   // alternate selection must survive; confirm no automatic mutation.
   const resetRepair=async(priority,width)=>{
    Object.assign(ticket,{priority,status:priority==='ENTRAPMENT'?'NEW':'IN_PROGRESS',assigned_to:1,technician_name:'Тестовый дежурный',elevator:10,elevator_label:'AM-2041',elevator_factory_number:'AM-2041',in_repair:false,updated_at:'2026-11-27T00:31:00Z'});
    await page.setViewportSize({width,height:915});await page.reload({waitUntil:'domcontentloaded'});await topbar.waitFor();await openTicket();
    await dialog.locator('.ticket-detail-main > .ticket-detail-section').first().waitFor();
   };
   for(const [width,selection] of [[390,''],[720,'2'],[1440,'3']]){
    await resetRepair('NORMAL',width);
    const before=writes.filter(w=>w.path.endsWith('/mark-repair/')).length;
    await dialog.getByRole('region',{name:'Действия на месте'}).getByRole('button',{name:'Передать в ремонт',exact:true}).click();
    const repair=page.getByRole('dialog',{name:'Передать в ремонт',exact:true});
    const picker=repair.getByLabel('Исполнитель',{exact:true});
    assert.equal(await picker.inputValue(),'2','Duty repair preselects uniquely pinned mechanic');
    assert.equal(writes.filter(w=>w.path.endsWith('/mark-repair/')).length,before,'Opening the form does not send');
    await picker.selectOption(selection);await repair.getByLabel('Причина ремонта',{exact:true}).fill('Синтетический ремонт');
    await repair.getByRole('button',{name:'Передать в ремонт',exact:true}).click();await repair.waitFor({state:'hidden'});
    const posted=writes.filter(w=>w.path.endsWith('/mark-repair/')).at(-1).body;
    assert.deepEqual(posted,selection?{reason:'Синтетический ремонт',assigned_to:Number(selection)}:{reason:'Синтетический ремонт'});
    assert.equal(ticket.assigned_to,selection?Number(selection):1);
   }
   await resetRepair('ENTRAPMENT',390);
   const beforeTransfer=writes.filter(w=>w.path.endsWith('/transfer-to-repair/')).length;
   await dialog.getByRole('region',{name:'Действия на месте'}).getByRole('button',{name:'Перевести в ремонт',exact:true}).click();
   const transfer=page.getByRole('dialog',{name:'Перевести в ремонт',exact:true});
   assert.equal(await transfer.getByLabel('Исполнитель',{exact:true}).inputValue(),'2');
   const submit=transfer.getByRole('button',{name:'Перевести в ремонт',exact:true});
   assert(await submit.isDisabled(),'Emergency release still explicitly required');
   assert.equal(writes.filter(w=>w.path.endsWith('/transfer-to-repair/')).length,beforeTransfer);
   await transfer.getByLabel('Люди освобождены из кабины',{exact:true}).check();
   await submit.click();await transfer.waitFor({state:'hidden'});
   assert.equal(ticket.assigned_to,2);assert.equal(ticket.priority,'NORMAL');
   assert.deepEqual(writes.filter(w=>w.path.endsWith('/transfer-to-repair/')).at(-1).body,{description:'',people_released:true,assigned_to:2,expected_updated_at:'2026-11-27T00:31:00Z'});
  }else{assert.equal(await dialog.getByRole('button',{name:'Добавить результат',exact:true}).count(),0);assert.equal(await dialog.getByLabel('Добавить комментарий',{exact:true}).count(),0);assert.equal(await dialog.getByRole('button',{name:'Добавить фото',exact:true}).count(),0);}
  assert.deepEqual(errors,[],role+' runtime errors');console.log('PASS ticket detail '+role+': timeline, permissions, action forms, 320–2560, installed PWA fixed scale');await context.close();
 }
 const regular=await browser.newContext();page=await regular.newPage();await page.goto(origin+'/#tickets');const normal=await page.evaluate(()=>({locked:document.documentElement.classList.contains('pwa-fixed-scale'),viewport:document.querySelector('meta[name="viewport"]').content,wheel:document.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,cancelable:true})),key:document.dispatchEvent(new KeyboardEvent('keydown',{key:'+',ctrlKey:true,cancelable:true}))}));assert(!normal.locked&&!normal.viewport.includes('user-scalable=no'));assert(normal.wheel&&normal.key);await regular.close();await browser.close();
 }catch(e){if(page&&!page.isClosed())await page.screenshot({path:'/tmp/lift-ticket-detail-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
