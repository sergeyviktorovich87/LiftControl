const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const origin=process.env.TICKET_ORIGIN||'http://127.0.0.1:5173';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.TICKET_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});let page;
 try{
 for(const role of ['ADMIN','MECHANIC']){
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true}));page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const ago=n=>new Date(Date.now()-n*60000).toISOString();
  const rows=[
   {id:245,address:'50 лет Октября, 265',title:'Не работает кнопка вызова',elevator:10,status:'NEW',priority:'NORMAL',created_at:ago(1)},
   {id:246,address:'Игнатьевское шоссе, 14/10, корпус с длинным обозначением',title:'Шум при движении',elevator:11,status:'IN_PROGRESS',priority:'NORMAL',assigned_to:2,created_at:ago(35)},
   {id:247,address:'Ленина, 17',title:'Не закрываются двери',elevator:10,status:'IN_PROGRESS',priority:'NORMAL',assigned_to:1,created_at:ago(18)},
   {id:248,address:'50 лет Октября, 265/2',title:'Люди в кабине, 5 этаж',description:'Заявка на дом, застревание на 5 этаже',elevator:null,entrance_hint:'2',status:'NEW',priority:'ENTRAPMENT',assigned_to:1,created_at:ago(4)},
   {id:240,address:'Архивный адрес',title:'Выполненная заявка',elevator:10,status:'DONE',priority:'NORMAL',created_at:ago(240)},
   {id:241,address:'Архивный адрес',title:'Отменённая заявка',elevator:null,status:'CANCELED',priority:'NORMAL',created_at:ago(250)},
  ].map(t=>({building:1,created_by:9,photos:[],...t}));
  await page.route('**/api/**',async route=>{
   const url=new URL(route.request().url());const path=url.pathname.replace('/api/','');let value=[];
   if(path==='me/')value={id:1,name:'Сергей',role,organization:'Эверест',organization_id:1,organizations:[],timezone:'Asia/Chita',csrf:'fixture',technician:role==='MECHANIC'?1:null,can_create_ticket:role==='ADMIN',can_manage:role==='ADMIN',can_manage_access:role==='ADMIN',notification_counts_api:1,ticket_history_api:1};
   else if(path==='home/feed/'){
    assert.equal(url.searchParams.get('view'),'history');
    const state=url.searchParams.get('state'), term=url.searchParams.get('search').toLowerCase();
    const priority=url.searchParams.get('priority'),assignee=url.searchParams.get('assignee');
    const mine=url.searchParams.get('mine')==='1';
    const filtered=rows.filter(t=>(state==='all'||state==='open'&&!['DONE','CANCELED'].includes(t.status)
     ||state==='done'&&t.status==='DONE'||state==='canceled'&&t.status==='CANCELED')
     &&[t.id,t.address,t.title].join(' ').toLowerCase().includes(term)
     &&(!priority||priority===t.priority)&&(!assignee||assignee===String(t.assigned_to))
     &&(!mine||(t.assigned_to||(!['DONE','CANCELED'].includes(t.status)&&t.elevator===10&&1))===1))
     .sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)||b.id-a.id);
    const page=Number(url.searchParams.get('page'));
    value={count:filtered.length,page,page_size:20,results:filtered.slice((page-1)*20,page*20)};
   }
   else if(path==='tickets/')value=rows;
   else if(/^tickets\/\d+\/$/.test(path))value=rows.find(t=>t.id===Number(path.split('/')[1]));
   else if(path.endsWith('/history/'))value={events:[],comments:[]};
   else if(path==='buildings/')value=[{id:1,address:'50 лет Октября, 265/2',name:'Дом'}];
   else if(path==='elevators/')value=[{id:10,building:1,active:true,factory_number:'AM-2041',entrance:'1',assigned_technician:1},{id:11,building:1,active:true,entrance_kind:'LIFT',entrance:'20',factory_number:'LONG-FACTORY-12345678901234567890',assigned_technician:2}];
   else if(path==='technicians/')value=[{id:1,full_name:'Владимир Шатравка',active:true,can_receive_tasks:true},{id:2,full_name:'Иван Кантемиров',active:true,can_receive_tasks:true}];
   else if(path==='notifications/counts/')value={unread:0,sections:{}};
   else if(path==='media/')value={results:[],count:0,next:null};
   await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto(origin+'/#tickets');
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  const list=page.getByRole('region',{name:'Список заявок',exact:true});
  const cards=list.locator('.home-ticket');
  const waitCount=count=>page.waitForFunction(([selector,total])=>document.querySelectorAll(selector).length===total,['.tickets-history-list .home-ticket',count]);
  await waitCount(6);
  assert.match(await cards.first().innerText(),/№245/);
  assert(await list.locator('.home-ticket-critical').getByText('Застревание',{exact:true}).isVisible());
  assert.equal(await page.getByText('Архив заявок',{exact:true}).count(),0);
  for(const [width,height] of [[2560,1440],[1440,1000],[1100,768],[926,430],[768,1024],[390,844],[320,640]]){
   await page.setViewportSize({width,height});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'History overflow '+width);
   for(const card of await cards.all()){const box=await card.boundingBox();assert(box.x>=0&&box.x+box.width<=width+1);}
  }
  await page.getByRole('button',{name:'Выполненные',exact:true}).click();
  await waitCount(1);assert.match(await cards.first().innerText(),/№240/);
  await page.getByRole('button',{name:'Отменённые',exact:true}).click();
  await cards.filter({hasText:'№241'}).waitFor();
  await page.getByRole('button',{name:'Все',exact:true}).click();
  await waitCount(6);
  const search=page.getByRole('searchbox',{name:'Поиск заявок',exact:true});
  await search.fill('248');await waitCount(1);await cards.first().click();
  const ticket=page.getByRole('dialog',{name:'Заявка #248',exact:true});await ticket.waitFor();
  await ticket.getByRole('button',{name:'Закрыть',exact:true}).click();
  await page.getByRole('button',{name:'Очистить поиск заявок',exact:true}).click();
  await page.getByRole('button',{name:'Дополнительные фильтры заявок',exact:true}).click();
  assert.equal(await page.getByLabel('Только мои заявки',{exact:true}).count(),role==='ADMIN'?0:1);
  if(role==='MECHANIC'){await page.getByLabel('Только мои заявки',{exact:true}).check();await waitCount(3);await page.getByLabel('Только мои заявки',{exact:true}).uncheck();}
  await page.getByLabel('Тип в списке заявок',{exact:true}).selectOption('ENTRAPMENT');await waitCount(1);
  await page.getByRole('button',{name:'Сбросить фильтры',exact:true}).click();await waitCount(6);
  assert.equal(await page.getByRole('button',{name:'Новая заявка',exact:true}).count(),role==='ADMIN'?1:0);
  if(role==='ADMIN'){
   await page.getByRole('button',{name:'Новая заявка',exact:true}).click();
   const form=page.getByRole('dialog',{name:'Новая заявка',exact:true});await form.waitFor();
   await form.getByRole('button',{name:'Закрыть',exact:true}).click();
   await page.setViewportSize({width:390,height:844});
   await page.screenshot({path:'/tmp/lift-tickets-list-mobile.png',fullPage:true});
   await page.setViewportSize({width:320,height:740});
   await page.screenshot({path:'/tmp/lift-tickets-list-narrow.png',fullPage:true});
   for(let i=0;i<100;i++)rows.push({...rows[0],id:1000+i,title:'Проверка большого списка '+i});
   await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
   await waitCount(20);
   await page.getByRole('button',{name:'Следующая',exact:true}).click();
   await page.getByText('2 / 6',{exact:true}).waitFor();await waitCount(20);
   await search.fill('1001');await waitCount(1);
  }
  assert.deepEqual(errors,[],role+' runtime errors');console.log('PASS tickets mobile '+role+': 320–2560, shared cards, chronological order, filters, role-aware creation and page bounds');await context.close();
 }
 await browser.close();
 }catch(e){if(page&&!page.isClosed())await page.screenshot({path:'/tmp/lift-tickets-list-failed.png',fullPage:true});await browser.close();throw e;}
})().catch(e=>{console.error(e);process.exit(1);});
