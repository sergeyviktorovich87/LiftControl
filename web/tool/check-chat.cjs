const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHAT_CHROME_EXECUTABLE||undefined,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 let rows=Array.from({length:35},(_,i)=>({id:i+1,body:i===0?'График дежурств на декабрь':'На Ленина, 213 закончил. Фото прикрепил. Сообщение '+(i+1),author:i%3===0?1:2,author_name:i%3===0?'Сергей':'Алексей',created_at:'2026-11-24T10:'+String(i).padStart(2,'0')+':00Z',attachments:[],receipt:{total:2,delivered:2,read:1},pinned:i===0}));
 let pinned=rows[0];let posted=[];let errors=[];let chatReads=0;
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{const req=route.request();const path=new URL(req.url()).pathname.replace('/api/','');let value=[];
 if(path==='me/') value={id:1,name:'Сергей',organization:'Мегаполис',organization_id:1,role:'ADMIN',timezone:'Asia/Chita',can_manage:true,can_manage_access:true,can_export_chat:true,chat_design_api:1,can_commissioning:true};
 else if(path==='chat/pinned/') value={message:pinned};
 else if(path==='chat/'&&req.method()==='POST'){const data=req.postDataJSON();posted.push(data);value={...rows[0],...data,id:rows.length+1,created_at:new Date().toISOString(),reply:data.reply_to?{id:data.reply_to,body:'Цитата',author_name:'Алексей'}:null};rows.push(value);}
 else if(path==='chat/'){chatReads++;value=rows;}
 else if(/^chat\/\d+\/pin\/$/.test(path)){pinned=rows.find(r=>r.id===Number(path.split('/')[1]));value=pinned;}
 else if(/^chat\/\d+\/$/.test(path))value=rows.find(r=>r.id===Number(path.split('/')[1]));
 else if(path.startsWith('notifications/'))value={unread:0,chat:0};
 await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
 });
 await page.goto('http://127.0.0.1:5173/');
 await page.getByRole('button',{name:'Чат',exact:true}).first().click();
 await page.getByRole('heading',{name:'Чат',exact:true}).waitFor();
 await page.locator('.messenger-bubble').last().waitFor();
 const assert=(v,m)=>{if(!v)throw Error(m);};
 await page.locator('.messenger-pinned').waitFor();
 assert(await page.locator('.messenger-pinned').count()===1,'Pinned strip missing');
 await page.screenshot({path:'/tmp/liftcontrol-chat-desktop.png'});
 const scroll=page.locator('.messenger-scroll');
 await scroll.evaluate(el=>el.scrollTop=100);await page.waitForTimeout(100);
 const previous=await scroll.evaluate(el=>el.scrollTop);
 rows.push({...rows[1],id:36,body:'Новое сообщение'});
 await page.bringToFront();
 try { await page.locator('#chat-message-36').waitFor({state:'attached',timeout:16000}); } catch(e) {console.log(JSON.stringify({chatReads,visibility:await page.evaluate(()=>document.visibilityState),scroll:await scroll.evaluate(el=>({top:el.scrollTop,height:el.scrollHeight,client:el.clientHeight})),errors}));throw e;}
 await page.waitForTimeout(150);
 console.log(JSON.stringify({chatReads,visibility:await page.evaluate(()=>document.visibilityState),scroll:await scroll.evaluate(el=>({top:el.scrollTop,height:el.scrollHeight,client:el.clientHeight})),counter:await page.locator('.messenger-down').count()}));
 const after=await scroll.evaluate(el=>el.scrollTop);
 assert(Math.abs(after-previous)<4,'Polling moved scroll position '+previous+' -> '+after);
 assert(await page.locator('.messenger-down').count()===1,'New messages counter missing');
 await page.locator('.messenger-down').click();
 await page.locator('.messenger-bubble').last().hover();
 await page.getByRole('button',{name:'Ответить',exact:true}).last().click();
 await page.getByRole('textbox',{name:'Сообщение',exact:true}).fill('Принял, спасибо');
 await page.getByRole('textbox',{name:'Сообщение',exact:true}).press('Enter');
 await page.waitForTimeout(250);
 assert(posted.length===1&&posted[0].reply_to===36,'Reply reference lost');
 await page.setViewportSize({width:360,height:800});
 await page.screenshot({path:'/tmp/liftcontrol-chat-narrow.png'});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'Horizontal overflow');
 const composer=page.getByRole('textbox',{name:'Сообщение',exact:true});
 const bounds=await page.locator('.messenger-compose').boundingBox();
 assert(Math.abs(bounds.y+bounds.height-800)<2,'Composer must reach the viewport bottom');
 assert(await page.locator('input[capture="environment"]').count()===1,'Missing rear camera control');
 await composer.fill('Черновик с объекта');
 await page.getByRole('button',{name:'Открыть боковое меню'}).click();
 await page.locator('.sidebar nav button').filter({hasText:'Главная'}).click();
 await page.getByRole('button',{name:'Открыть чат',exact:true}).click();
 assert(await composer.inputValue()==='Черновик с объекта','Draft lost after navigation');
 await page.context().setOffline(true);
 await composer.press('Enter');
 await page.getByText('Ожидает сети',{exact:true}).waitFor();
 assert(posted.length===1,'Offline message sent before reconnect');
 await page.context().setOffline(false);
 await page.waitForFunction(()=>!document.querySelector('.messenger-bubble.pending'));
 assert(posted.length===2&&posted[1].client_id&&posted[1].body==='Черновик с объекта','Queued message lost on reconnect');
 assert(errors.length===0,'JS errors: '+errors.join(';'));
 console.log(JSON.stringify({desktop:true,narrow:true,reply:true,scrollPreserved:true,jsErrors:errors}));

 const recovery=await browser.newPage({viewport:{width:980,height:850}});
 const tail=[{...rows[1],id:102,body:'Новое сообщение 102'},{...rows[2],id:103,body:'Новое сообщение 103'}];
 const old={...rows[0],id:42,body:'Ссылка из уведомления'};
 const mid={...rows[0],id:101,body:'Закреплённое сообщение'};
 const knownBatches=[];
 let firstLink=null,heldPin=null,linkRequests=0,heldReceipt=null,receiptBatches=[],delta=[],deleted=[],denied=false,pin=mid;
 const fulfilled=(route,value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
 await recovery.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname.replace('/api/','');
  if(path==='me/')return fulfilled(route,{id:1,name:'Сергей',organization:'Мегаполис',organization_id:1,role:'ADMIN',timezone:'Asia/Chita',chat_design_api:1,chat_sync_api:1,message_receipts_api:1});
  if(path==='chat/sync/'){
   const payload=req.postDataJSON();
   if(payload.known){assert(Object.keys(payload.known).length<=200);knownBatches.push(payload.known);}
   if(denied)return fulfilled(route,{detail:'Доступ отозван'},403);
   return fulfilled(route,{deleted:deleted.filter(id=>Object.hasOwn(payload.known||{},id)),pinned:pin,messages:payload.head?tail:payload.before?[{...mid,body:'Обновлённое закреплённое сообщение'}]:delta,more:!!payload.head,cursor:103,oldest:payload.before?101:102});
  }
  if(path==='chat/42/'){
   if(++linkRequests===1){firstLink=route;return;}
   return fulfilled(route,old);
  }
  if(/^chat\/(101|81|202)\/$/.test(path)){heldPin=route;return;}
  if(path==='notifications/receipts/'){const ids=req.postDataJSON().ids;receiptBatches.push(ids);if(ids.includes(104)&&!heldReceipt){heldReceipt=route;return;}return fulfilled(route,{});}
  if(path.startsWith('notifications/'))return fulfilled(route,{unread:0,chat:0});
  return fulfilled(route,[]);
 });
 const linkRequested=recovery.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/chat/42/'));
 await recovery.goto('http://127.0.0.1:5173/?message=42#chat');
 // The first jump response is still in flight: tail must already be visible.
 await recovery.locator('#chat-message-103').waitFor();
 await linkRequested;
 for(let i=0;i<30&&!firstLink;i++)await recovery.waitForTimeout(20);
 assert(firstLink,'Deep link request was not exercised');
 delta=[{...old,id:104,body:'Сообщение при задержанной ссылке'}];
 await recovery.evaluate(()=>window.dispatchEvent(new Event('online')));
 await recovery.locator('#chat-message-104').waitFor();
 for(let i=0;i<80&&!heldReceipt;i++)await recovery.waitForTimeout(20);
 assert(heldReceipt,'Receipt for the arrived row must be in flight: '+JSON.stringify(receiptBatches));
 delta=[{...old,id:106,body:'Сообщение при задержанной квитанции'}];
 await recovery.evaluate(()=>window.dispatchEvent(new Event('online')));
 await recovery.locator('#chat-message-106').waitFor();
 assert(!receiptBatches.some(ids=>ids.includes(106)),'New receipt started before the first finished: '+JSON.stringify(receiptBatches));
 const queuedReceipt=recovery.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/notifications/receipts/')&&req.postDataJSON().ids.includes(106));
 await fulfilled(heldReceipt,{});await queuedReceipt;
 delta=[];
 await fulfilled(firstLink,{detail:'Временный сбой загрузки ссылки'},503);
 await recovery.getByText('Временный сбой загрузки ссылки',{exact:true}).waitFor();
 await recovery.locator('#chat-message-42').waitFor({state:'attached',timeout:16000});
 assert(await recovery.locator('#chat-message-102').count()===1&&await recovery.locator('#chat-message-103').count()===1,
  'Head batch went missing when deep link recovered');
 await Promise.all([
  recovery.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/chat/101/')),
  recovery.locator('.messenger-pinned').click(),
 ]);
 for(let i=0;i<30&&!heldPin;i++)await recovery.waitForTimeout(20);
 assert(heldPin,'Pinned target request was not intercepted');
 await recovery.getByRole('button',{name:'Загрузить предыдущие сообщения'}).click();
 await recovery.locator('#chat-message-101').waitFor({state:'attached'});
 const responseDelivered=recovery.waitForResponse(response=>new URL(response.url()).pathname.endsWith('/chat/101/'));
 await fulfilled(heldPin,mid);await responseDelivered;
 await recovery.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const idOrder=()=>recovery.locator('.messenger-bubble[id^="chat-message-"]').evaluateAll(els=>els.map(e=>Number(e.id.replace('chat-message-',''))));
 assert(JSON.stringify(await idOrder())===JSON.stringify([42,101,102,103,104,106]),'Overlapping history and pin responses duplicated or moved a message');
 assert((await recovery.locator('#chat-message-101').textContent()).includes('Обновлённое закреплённое сообщение'),'Old pin GET overwrote newer history');
 const waitPin=async (id,title)=>{
  heldPin=null;pin={...mid,id,body:title};
  await recovery.evaluate(()=>window.dispatchEvent(new Event('online')));
  await recovery.locator('.messenger-pinned').getByText(title,{exact:false}).waitFor();
  await Promise.all([recovery.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/chat/'+id+'/')),recovery.locator('.messenger-pinned').click()]);
  for(let i=0;i<30&&!heldPin;i++)await recovery.waitForTimeout(20);
  assert(heldPin,'Detail request was not held');
 };
 const releasePin=async id=>{
  const response=recovery.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/chat/'+id+'/'));
  await fulfilled(heldPin,{...mid,id});await response;
  await recovery.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 };
 await waitPin(81,'Запись для теста удаления');
 assert.equal(await recovery.locator('#chat-message-81').count(),0,'Old pinned detail was never in loaded history');
 assert(!knownBatches.some(known=>Object.hasOwn(known,81)),'Old ID was never known before this detail fetch');
 deleted=[81];delta=[{...old,id:105,body:'Синхронизация удаления'}];pin=null;
 await recovery.evaluate(()=>window.dispatchEvent(new Event('online')));
 await recovery.locator('#chat-message-105').waitFor();
 assert(knownBatches.some(known=>known[81]===''),'Pending ID must be in known for the server to return its tombstone');
 await releasePin(81);
 assert(await recovery.locator('#chat-message-81').count()===0,'Old detail resurrected deleted message');
 deleted=[];delta=[];
 await waitPin(202,'Запись для теста отзыва');
 denied=true;
 await recovery.evaluate(()=>window.dispatchEvent(new Event('online')));
 await recovery.getByText('Доступ отозван',{exact:true}).waitFor();
 await releasePin(202);
 assert(await recovery.locator('#chat-message-202').count()===0,'Old detail bypassed a newer denial');
 assert(await recovery.locator('.messenger-pinned').count()===0,'Pinned strip must disappear on denial');
 await recovery.close();
 await browser.close();
})();
