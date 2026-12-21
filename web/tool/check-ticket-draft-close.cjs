const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const version=require('../package.json').version;
const origin=process.env.TICKET_ORIGIN||'http://127.0.0.1:5173';
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=','base64');
const engine=process.argv.includes('--webkit')?webkit:chromium;
(async()=>{
 const browser=await engine.launch(engine===chromium?{
  executablePath:process.env.TICKET_CHROME,
  args:['--no-sandbox']
 }:{});
 try{for(const width of [320,390]){
  const context=await browser.newContext({viewport:{width,height:780},locale:'ru-RU',hasTouch:true,serviceWorkers:'block'});
  const page=await context.newPage(),errors=[],prompts=[];
  let discard=false;
  page.on('pageerror',error=>errors.push(error.message));
  page.on('dialog',async dialog=>{prompts.push(dialog.message());if(discard)await dialog.accept();else await dialog.dismiss();});
  await page.addInitScript(v=>{Object.defineProperty(navigator,'standalone',{get:()=>true});localStorage.setItem('liftcontrol-whats-new.latest',v);},version);
  const profile={id:1,name:'Демо',role:'DISPATCHER',organization:'Демо',organization_id:1,organizations:[],timezone:'Asia/Yakutsk',
   csrf:'ticket-test',can_create_ticket:true,can_manage:true,notification_counts_api:1,ticket_routing:{reason:'shift',available:true},
   duty_shift:{technician_name:'Дежурный',end:'2099-01-02T00:00:00Z'}};
  await page.route('**/api/**',route=>{
   const path=new URL(route.request().url()).pathname;
   let value=[];
   if(path==='/api/me/')value=profile;
   if(path==='/api/health/')value={version};
   if(path==='/api/notifications/counts/')value={unread:0,sections:{}};
   return route.fulfill({json:value});
  });
  await page.goto(origin+'/#tickets');
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  const form=page.getByRole('dialog',{name:'Новая заявка',exact:true});
  const open=async()=>{await page.getByRole('button',{name:'Новая заявка',exact:true}).click();await form.waitFor();};
  const close=()=>form.getByRole('button',{name:'Закрыть',exact:true}).click();
  const waitGuard=async act=>{
   const next=page.waitForEvent('dialog',{timeout:3500});
   await act();
   const dialog=await next;
   assert.match(dialog.message(),/несохранённые изменения/);
   await page.waitForFunction(()=>history.state?.lcLayers?.length===1);
   await form.waitFor();
  };
  await open();await close();await form.waitFor({state:'hidden',timeout:4500});assert.deepEqual(prompts,[]);
  await open();
  const absent=form.getByRole('button',{name:'Без адреса',exact:true});
  const urgent=form.getByRole('button',{name:'Застревание',exact:true});
  const attachment=form.getByLabel('Вложения новой заявки',{exact:true});
  await absent.click();await urgent.click();
  // No form control was typed into; clicking X must still warn.
  await waitGuard(close);
  assert.equal(await urgent.getAttribute('aria-pressed'),'true');
  await attachment.setInputFiles({name:'demo.png',mimeType:'image/png',buffer:png});
  await form.getByText('demo.png',{exact:true}).waitFor();
  // System/browser Back must use the same guard, and cancellation restores the entry.
  await waitGuard(()=>page.evaluate(()=>history.back()));
  assert.equal(await urgent.getAttribute('aria-pressed'),'true');
  assert.equal(await absent.getAttribute('aria-pressed'),'true');
  await form.getByText('demo.png',{exact:true}).waitFor();
  discard=true;await close();await form.waitFor({state:'hidden'});
  await open();assert.equal(await urgent.getAttribute('aria-pressed'),'false');
  assert.equal(await form.getByText('demo.png',{exact:true}).count(),0);
  // Attachment-only is dirty even though the file input is cleared after selection.
  await attachment.setInputFiles({name:'only-photo.png',mimeType:'image/png',buffer:png});
  await form.getByText('only-photo.png',{exact:true}).waitFor();
  discard=false;await waitGuard(close);
  await form.getByText('only-photo.png',{exact:true}).waitFor();
  await form.getByRole('button',{name:'Убрать only-photo.png',exact:true}).click();
  await close();await form.waitFor({state:'hidden'});
  assert.equal(prompts.length,4);
  assert.deepEqual(errors,[]);
  console.log('PASS ticket draft close: '+engine.name()+' '+width+'px');
  await context.close();
 }}finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
