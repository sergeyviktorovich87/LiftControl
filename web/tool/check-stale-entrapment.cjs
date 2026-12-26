const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({executablePath:process.env.PUSH_CHROME||'/usr/bin/chromium',args:['--no-sandbox']});
try {
 const page=await browser.newPage({viewport:{width:390,height:844}});
 const ticket={id:248,building:1,elevator:1,address:'Синтетический адрес A',title:'Застревание',description:'Проверка',priority:'ENTRAPMENT',status:'IN_PROGRESS',assigned_to:2,can_correct:true,can_complete:true,can_assign:true,can_change_type:true,can_cancel:true,created_at:'2026-11-27T00:00:00Z',updated_at:'2026-11-28T01:00:00Z'};
 const posts=[];let fail=false;
 await page.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;let value={};
  if(p==='/api/tickets/248/')value=ticket;
  else if(p.endsWith('/history/'))value={events:[],comments:[]};
  else if(p==='/api/media/')value={results:[],count:0,next:null};
  else if(p.endsWith('/complete/')){
   posts.push(req.postDataJSON());
   if(fail){await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Заявка изменилась'})});return;}
   value=ticket;
  }
  await route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
 });
 await page.goto('http://127.0.0.1:5173/tool/duty-actions-preview.html');
 const detail=page.getByRole('dialog',{name:'Заявка #248',exact:true});await detail.getByRole('heading',{name:'Застревание',exact:true}).waitFor();
 const open=()=>detail.getByRole('button',{name:'Добавить результат',exact:true}).locator('visible=true').click();
 await open();
 const form=page.getByRole('dialog',{name:'Результат ремонта',exact:true});
 await form.getByLabel('Выполненные работы').fill('Люди освобождены');
 const check=form.getByLabel('Люди освобождены из кабины');
 await check.check();
 Object.assign(ticket,{address:'Синтетический адрес B',elevator:2,updated_at:'2026-11-28T02:00:00Z'});
 await form.waitFor({state:'hidden',timeout:15000});
 assert.equal(posts.length,0);
 await open();
 assert.equal(await check.isChecked(),false);
 await form.getByLabel('Выполненные работы').fill('Люди освобождены');
 await check.check();
 // Correction immediately before submit, before the next ten-second refresh.
 const stamp=ticket.updated_at;
 Object.assign(ticket,{address:'Синтетический адрес C',elevator:3,updated_at:'2026-11-28T03:00:00Z'});fail=true;
 await form.getByRole('button',{name:'Сохранить результат и завершить'}).click();
 await form.waitFor({state:'hidden'});assert.equal(posts.length,1);assert.equal(posts[0].expected_updated_at,stamp);assert.equal(posts[0].people_released,true);
 await open();assert.equal(await check.isChecked(),false);
 console.log('PASS corrected entrapment invalidates checked release; race submits original snapshot, 409 closes, re-open unchecked');
} finally {await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
