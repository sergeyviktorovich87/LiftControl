const assert = require('node:assert/strict');
const {chromium} = require('playwright');

const origin = 'http://127.0.0.1:5173';
const organization = 1;
const time = '2026-12-16T04:30:00Z';
const profile = {
  id: 1, organization_id: organization, organization: 'Эверест', organizations: [],
  timezone: 'Asia/Chita', role: 'ADMIN', can_manage: true, can_manage_access: true,
  can_commissioning: true, can_export_chat: true, chat_design_api: 1, csrf: 'audit',
  home_feed_api: 1, message_receipts_api: 1, can_create_ticket: true,
};
const lifts = [1, 2, 3, 4].map(id => ({
  id, building: 1, active: true, factory_number: 'SN-' + id, entrance: String(id),
  assigned_technician: 2, organization,
}));
const ticket = {
  id: 42, organization, building: 1, elevator: 1, second_elevator: 2, extra_elevators: [3, 4],
  title: 'Проверить несколько лифтов', address: 'Амурская, 1', created_at: time,
  status: 'NEW', priority: 'NORMAL', assigned_to: 1, technician_name: 'Текущий механик',
  can_assign: true, can_mark_repair: true, can_change_type: true, photos: [],
};
const people = [
  {id: 1, active: true, full_name: 'Текущий механик'},
  {id: 2, active: true, full_name: 'Закреплённый механик'},
];

async function intercept(page, handler) {
  await page.route('**/api/**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.slice(5);
    const respond = (value, status = 200) => route.fulfill({status, json: value});
    if (await handler(path, req.method(), url.searchParams, req, respond)) return;
    if (path === 'me/') return respond(profile);
    if (path === 'tickets/') return respond([ticket]);
    if (path === 'technicians/') return respond(people);
    if (path === 'elevators/') return respond(lifts);
    if (path === 'buildings/') return respond([{id: 1, address: ticket.address, name: 'Дом'}]);
    if (path === 'notifications/counts/') return respond({unread: 0, sections: {}});
    return respond([]);
  });
}

async function checkRepairAndMedia(browser, alarm) {
  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  await page.clock.install();
  let current = {...ticket};
  if (alarm) current = {...current, priority: 'ENTRAPMENT', second_elevator: null, extra_elevators: []};
  let failRead = false;
  const writes = [];
  let assets = ['A', 'B', 'C', 'D'].map(id => ({id, name: id, url: '#', content_type: 'video/webm'}));
  await intercept(page, async (path, method, query, req, send) => {
    if (path === 'tickets/42/') { await send(failRead ? {detail:'Сбой чтения'} : current, failRead ? 503 : 200); return true; }
    if (path === 'tickets/42/history/') { await send({events: [], comments: []}); return true; }
    if (path === 'media/') {
      const offset = Number(query.get('offset')) || 0;
      const next = offset + 2 < assets.length ? offset + 2 : null;
      await send({results: assets.slice(offset, offset + 2), next, count: assets.length});
      return true;
    }
    if (method === 'POST' && /(?:mark-repair|transfer-to-repair)\/$/.test(path)) {
      writes.push(req.postDataJSON());
      current = {...current, can_mark_repair: false, priority: 'NORMAL'};
      failRead = true;
      await send(current);
      return true;
    }
  });
  await page.goto(origin+'/#tickets');
  await page.locator('.tickets-history-list .home-ticket').click();
  const label = alarm ? 'Перевести в ремонт' : 'Передать в ремонт';
  await page.getByRole('button', {name: label, exact: true}).first().click();
  const action = page.getByRole('dialog', {name: label, exact: true});
  assert.equal(await action.getByLabel('Исполнитель', {exact:true}).inputValue(), '');
  assert.equal(await action.locator('option[value="2"]').textContent(), 'Закреплённый механик · закреплённый механик');
  if (alarm) await action.getByLabel('Люди освобождены из кабины').check();
  else await action.getByLabel('Причина ремонта').fill('Нужны дополнительные работы');
  await action.getByRole('button', {name: label, exact: true}).click();
  await page.getByText('Сохранено, не удалось обновить карточку', {exact:false}).waitFor();
  assert.equal(writes.length, 1);
  assert(!('assigned_to' in writes[0]));
  failRead = false;
  await page.getByRole('button', {name: 'Повторить загрузку карточки'}).click();
  await page.getByRole('button', {name: 'Повторить загрузку карточки'}).waitFor({state:'hidden'});
  assert.equal(writes.length, 1);
  if (!alarm) {
    await page.getByRole('button', {name: 'Показать ещё', exact: true}).click();
    await page.locator('.ticket-gallery [title="D"]').waitFor();
    assets = assets.filter(row => row.id !== 'B');
    assets.unshift({id:'E',name:'E',url:'#',content_type:'video/webm'});
    await page.clock.fastForward(11000);
    await page.locator('.ticket-gallery [title="E"]').waitFor();
    assert.deepEqual(await page.locator('.ticket-gallery a').evaluateAll(rows => rows.map(row=>row.title)), ['E','A','C','D']);
  }
  await page.close();
}

async function checkHomeAndObjects(browser) {
  const page = await browser.newPage();
  let finishCondition;
  const held = new Promise(resolve => {finishCondition=resolve;});
  let conditionStarted = false;
  await intercept(page, async (path, method, query, req, send) => {
    if (path === 'home/feed/') {
      await send({results:[ticket],count:1,page:1,through:time,counts:{all:1},preferences:{refresh_seconds:120}});
      return true;
    }
    if (path === 'home/condition/') {
      conditionStarted=true;
      await held;
      await send({detail:'Отказ'}, 503);
      return true;
    }
    if (path === 'tickets/') {
      await send([ticket,{...ticket,id:43,organization:2,title:'Чужая организация'}]);
      return true;
    }
  });
  try {
    await page.goto(origin+'/#home');
    await page.locator('.daily-list .home-ticket').filter({hasText:ticket.title}).waitFor();
    assert(conditionStarted);
    await page.getByText('Загрузка состояния лифтов…').waitFor();
    finishCondition();
    await page.getByText('Не удалось обновить состояние лифтов.', {exact:false}).waitFor();
    assert(await page.locator('.daily-list .home-ticket').filter({hasText:ticket.title}).isVisible());
    await page.goto(origin+'/#objects');
    const house=page.locator('.object-house-toggle');
    await house.waitFor();
    if(await house.getAttribute('aria-expanded')==='false')await house.click();
    for (const id of [3,4]) {
      const row = page.locator('.object-lift-row').filter({hasText:'SN-'+id});
      await row.locator('.object-lift-tickets button').click();
      const dialog=page.getByRole('dialog',{name:'Заявки объекта',exact:true});
      await dialog.getByText(ticket.title,{exact:false}).waitFor();
      assert.equal(await dialog.getByText('Чужая организация',{exact:false}).count(),0);
      await dialog.getByRole('button',{name:'Закрыть',exact:true}).click();
    }
  } finally {finishCondition();await page.close();}
}

async function checkChat(browser, commissioning) {
  const page = await browser.newPage();
  const route=commissioning?'commissioning/chat/':'chat/';
  const hash=commissioning?'commissioning-chat':'chat';
  const acknowledgements=[], requests=[];
  let phase=0, legacyGets=0;
  const row=(id,body,rev)=>({id,body,author:2,author_name:'Коллега',created_at:time,attachments:[],sync_version:rev.repeat(24)});
  await intercept(page, async (path, method, query, req, send) => {
    if (path === 'me/') {await send({...profile,chat_sync_api:1});return true;}
    if (path === route && method === 'GET') {legacyGets++; await send([]);return true;}
    if (path === route+'sync/') {
      const data=req.postDataJSON();requests.push(data);
      let result={messages:[],deleted:[],cursor:data.after||2,oldest:data.before||2,more:false,pinned:null};
      if(data.head)result={...result,messages:[row(2,'Начальное сообщение','a')],more:true};
      if(data.before)result={...result,messages:[row(1,'Из истории','b')],oldest:1};
      if(phase===1&&data.after===2){await send({detail:'Сеть недоступна'},503);return true;}
      if(phase===2&&data.after===2)result={...result,messages:[row(2,'Исправлено','c'),row(3,'Новое сообщение','d')],cursor:3,
        deleted:[1],pinned:{id:3,body:'Новое сообщение'}};
      await send(result);return true;
    }
    if(path==='notifications/receipts/'){const request=req.postDataJSON();if(!request.read)acknowledgements.push(...request.ids);await send({ok:true});return true;}
  });
  await page.goto(origin+'/#'+hash);
  await page.getByText('Начальное сообщение',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Загрузить предыдущие сообщения'}).click();
  await page.getByText('Из истории',{exact:true}).waitFor();
  phase=1;
  await page.evaluate(()=>window.dispatchEvent(new Event('online')));
  await page.getByText('Сеть недоступна',{exact:true}).waitFor();
  phase=2;
  const receipt=page.waitForResponse(response=>response.url().endsWith('/notifications/receipts/') && !response.request().postDataJSON().read && response.request().postDataJSON().ids.includes(3));
  await page.evaluate(()=>window.dispatchEvent(new Event('online')));
  await page.getByText('Исправлено',{exact:true}).waitFor();
  assert.equal(await page.getByText('Из истории',{exact:true}).count(),0);
  assert(await page.locator('.messenger-pinned').getByText('Новое сообщение',{exact:false}).isVisible());
  await receipt;
  assert.equal(legacyGets,0);
  assert(requests.some(data=>data.after===2&&data.known['2']==='a'.repeat(24)));
  assert.deepEqual(acknowledgements,[2,1,3]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.AUDIT_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});
  try {
    await checkRepairAndMedia(browser,false);
    await checkRepairAndMedia(browser,true);
    console.log('PASS repair, write vs read failure and attachment paging');
    await checkHomeAndObjects(browser);
    console.log('PASS slow/failed condition and third/fourth lift with organization isolation');
    await checkChat(browser,false);
    await checkChat(browser,true);
    console.log('PASS incremental chats, history, deletion, edit, pin, reconnection and unique receipts');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
