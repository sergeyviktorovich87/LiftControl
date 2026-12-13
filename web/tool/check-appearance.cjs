const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.SETTINGS_CHROME_EXECUTABLE||'/usr/bin/chromium',args:['--no-sandbox']});let page;
 try{
  const context=await browser.newContext({viewport:{width:390,height:844},locale:'ru-RU',hasTouch:true,
   userAgent:'Mozilla/5.0 (Linux; Android 17) Chrome/150.0.0.0 Mobile Safari/537.36'});
  await context.addInitScript(()=>{
   window.testOrientationRequests=[];
   window.testOrientationType='portrait-primary';
   Object.defineProperty(window.screen.orientation,'type',{get:()=>window.testOrientationType});
   Object.defineProperty(window.screen.orientation,'lock',{value:async mode=>window.testOrientationRequests.push(mode)});
   const matchMedia=window.matchMedia.bind(window);
   window.matchMedia=query=>{
    const result=matchMedia(query);
    if(sessionStorage.getItem('test-pwa-mode')&&query.includes('(display-mode: '+sessionStorage.getItem('test-pwa-mode')+')')){
     Object.defineProperty(result,'matches',{value:true});
    }
    return result;
   };
  });
  page=await context.newPage();const errors=[],external=[];page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(!r.url().startsWith('http://127.0.0.1:5173/')&&!r.url().startsWith('data:'))external.push(r.url());});
  let organization=1,userId=1;
  const companies=[{id:1,name:'Эверест',role:'ADMIN'},{id:2,name:'Организация с очень длинным названием для проверки переноса текста',role:'ADMIN'}];
  await page.route('**/api/**',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname.replace('/api/','');let data=[];
   if(path==='me/')data={id:userId,name:'Сергей',role:'ADMIN',organization:companies[organization-1].name,organization_id:organization,organizations:companies,timezone:'Asia/Chita',csrf:'appearance-test',can_manage:true,can_manage_access:true,can_create_ticket:true,notification_counts_api:1};
   else if(path==='organizations/switch/'){organization=request.postDataJSON().organization;data={ok:true};}
   else if(path==='notifications/counts/')data={unread:0,sections:{}};
   else if(path==='media/')data={results:[],next:null};
   else if(path==='media/stats/')data={total:0,photos:0,videos:0,previews:0};
   else if(path==='tickets/')data=[{id:1,building:1,elevator:1,address:'50 лет Октября, 265',title:'Люди в кабине',status:'NEW',priority:'ENTRAPMENT',assigned_to:1,created_at:new Date().toISOString()},{id:2,building:null,elevator:null,address:'',title:'Забрать плату из ремонта',status:'NEW',priority:'NORMAL',assigned_to:1,created_at:new Date().toISOString()}];
   else if(path==='buildings/')data=[{id:1,address:'50 лет Октября, 265'}];
   else if(path==='elevators/')data=[{id:1,building:1,entrance:'2',active:true,factory_number:'TEST-1'}];
   else if(path==='technicians/')data=[{id:1,full_name:'С. Николаи',active:true,can_receive_tasks:true}];
   await route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
  });
  const origin=process.env.SETTINGS_TEST_ORIGIN||'http://127.0.0.1:5173';
  const open=async hash=>{await page.goto(origin+'/'+hash);};
  const appearance=()=>page.getByRole('region',{name:'Личные настройки оформления',exact:true});
  const fit=async label=>{assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Page overflow '+label);const bad=await page.locator('.appearance-controls').evaluateAll(roots=>roots.flatMap(root=>[...root.querySelectorAll('button,input,select')].filter(e=>e.getClientRects().length).filter(e=>{const b=e.getBoundingClientRect();return b.left< -1||b.right>innerWidth+1;}).map(e=>e.getAttribute('aria-label')||e.textContent)));assert.deepEqual(bad,[],'Controls overflow '+label);};
  await open('#tickets');await page.locator('.tickets-history-list .home-ticket-address b').first().waitFor();
  assert.equal(await page.title(),'Эверест');assert(!(await page.locator('body').innerText()).includes('Лифт Контроль'));
  const before=await page.locator('.tickets-history-list .home-ticket-address b').first().evaluate(e=>parseFloat(getComputedStyle(e).fontSize));
  await open('#settings/appearance');await appearance().waitFor();
  const checkDefaults=async()=>{
   for(const name of ['Тёмная','Цвет: Синий','Обычно','Набережная'])
    assert.equal(await appearance().getByRole('button',{name,exact:true}).getAttribute('aria-pressed'),'true');
   assert.equal(await page.getByRole('slider',{name:'Размер текста',exact:true}).inputValue(),'100');
   assert.equal(await page.getByRole('slider',{name:'Прозрачность фона',exact:true}).inputValue(),'75');
   assert(await appearance().getByRole('checkbox',{name:'Запретить поворот экрана'}).isChecked());
  };
  await checkDefaults();
  assert.deepEqual(await page.evaluate(()=>window.testOrientationRequests),[],'A regular tab keeps browser orientation');
  await appearance().getByRole('button',{name:'Открыть на весь экран',exact:true}).click();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='portrait-primary');
  assert(await page.evaluate(()=>document.fullscreenElement===document.documentElement));
  await page.evaluate(()=>sessionStorage.setItem('test-pwa-mode','standalone'));
  await page.reload();
  await appearance().waitFor();
  assert.deepEqual(await page.evaluate(()=>window.testOrientationRequests),[],'Old standalone shortcut needs user activation');
  await appearance().locator('.appearance-identity').click();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='portrait-primary');
  assert(await page.evaluate(()=>document.fullscreenElement===document.documentElement));
  await appearance().getByText('Вертикальное положение зафиксировано.',{exact:true}).waitFor();
  await page.evaluate(()=>{
   window.testOrientationType='landscape-primary';
   window.screen.orientation.dispatchEvent(new Event('change'));
  });
  await appearance().getByText('Устройство продолжает поворачивать экран.',{exact:false}).waitFor();
  await page.evaluate(()=>sessionStorage.setItem('test-pwa-mode','fullscreen'));
  await page.reload();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='portrait-primary');
  const orientation=appearance().getByRole('checkbox',{name:'Запретить поворот экрана'});
  await orientation.uncheck();
  assert.equal(await page.evaluate(()=>window.testOrientationRequests.at(-1)),'portrait-primary','Draft leaves the active orientation alone');
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='any');
  await page.reload();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='any');
  assert.equal(await orientation.isChecked(),false);
  await page.getByRole('button',{name:'Сбросить',exact:true}).click();
  assert(await orientation.isChecked());
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  await page.waitForFunction(()=>window.testOrientationRequests.at(-1)==='portrait-primary');
  await page.evaluate(()=>sessionStorage.removeItem('test-pwa-mode'));
  await page.reload();
  await checkDefaults();
  await appearance().getByRole('button',{name:'Светлая',exact:true}).click();
  await page.getByRole('button',{name:'Цвет: Синий',exact:true}).click();
  await page.getByLabel('Шрифт интерфейса',{exact:true}).selectOption('roboto');
  const slider=page.getByRole('slider',{name:'Размер текста',exact:true});await slider.press('Home');for(let i=0;i<7;i++)await slider.press('ArrowRight');
  await appearance().getByRole('button',{name:'Компактно',exact:true}).click();await page.getByRole('switch',{name:'Повышенный контраст',exact:true}).check();
  assert.equal(await page.locator('html').getAttribute('data-theme'),'dark','Draft affects only preview');
  assert.equal(await page.locator('[data-appearance-preview]').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1.25');
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
  assert.equal(await page.locator('html').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1.25');
  await open('#tickets');await page.locator('.tickets-history-list .home-ticket-address b').first().waitFor();
  const after=await page.locator('.tickets-history-list .home-ticket-address b').first().evaluate(e=>parseFloat(getComputedStyle(e).fontSize));assert(Math.abs(after/before-1.25)<.01,'Text size applies to existing ticket rows');
  await page.reload();await page.locator('.tickets-history-list .home-ticket-address b').first().waitFor();assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
  await page.evaluate(()=>document.fonts.load('16px Roboto','Люди в кабине 123'));assert(await page.evaluate(()=>document.fonts.check('16px Roboto','Люди в кабине 123')));
  const variants=[{font:'inter',scale:90,density:'compact',mode:'light',color:'#ffffff'},{font:'roboto',scale:140,density:'spacious',mode:'dark',color:'#ffff00'},{font:'pt',scale:140,density:'compact',mode:'light',color:'#2563eb'},{font:'system',scale:125,density:'normal',mode:'auto',color:'#7c3aed'}];
  for(const variant of variants){
   await page.evaluate(v=>{const key='workspace.appearance.v1:1:1';localStorage.setItem(key,JSON.stringify({...v,contrast:true}));window.dispatchEvent(new StorageEvent('storage',{key}));},variant);
   for(const width of [320,390,768,1440,2560]){
    await page.setViewportSize({width,height:960});await open('#settings/appearance');await appearance().waitFor();await fit(JSON.stringify({...variant,width}));
    await open('#tickets');await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();await fit('tickets '+width);
    if(width===320&&variant.scale===90){await page.locator('html').evaluate(e=>e.classList.add('pwa-fixed-scale'));assert(await page.getByRole('searchbox',{name:'Поиск заявок',exact:true}).evaluate(e=>parseFloat(getComputedStyle(e).fontSize)>=16),'Touch inputs keep 16px minimum at small scale');}
    if(width===390){const ratios=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=canvas.height=1;const ctx=canvas.getContext('2d');const rgb=c=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=c;ctx.fillRect(0,0,1,1);return Array.from(ctx.getImageData(0,0,1,1).data).slice(0,3).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});};const lum=c=>rgb(c).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);const ratio=(a,b)=>(Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05);const button=document.querySelector('.tickets-states button[aria-pressed=true]'),row=document.querySelector('.tickets-history-list .home-ticket-critical'),meta=row.querySelector('.home-ticket-address');return [ratio(getComputedStyle(button).color,getComputedStyle(button).backgroundColor),ratio(getComputedStyle(meta).color,getComputedStyle(row).backgroundColor)];});assert(ratios.every(v=>v>=4.5),'Rendered controls and emergency metadata contrast '+ratios);}
    if(width===390&&variant.font==='roboto')await page.screenshot({path:'/tmp/organization-appearance-mobile.png',fullPage:true});
   }
  }
  await page.setViewportSize({width:1440,height:1100});await open('#settings/appearance');await appearance().waitFor();await page.screenshot({path:'/tmp/organization-appearance-desktop.png',fullPage:true});
  await page.getByRole('combobox',{name:'Организация',exact:true}).selectOption('2');await page.waitForURL('**/?organization=2#home');
  await page.waitForFunction(()=>document.title.startsWith('Организация с очень'));assert.equal(await page.locator('html').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1','Other organization has separate preferences');
  assert((await page.locator('link[rel=manifest]').getAttribute('href')).includes('organization=2'));assert.equal(await page.locator('link[rel=manifest]').getAttribute('crossorigin'),'use-credentials');
  await page.setViewportSize({width:320,height:960});await open('#settings/appearance');await appearance().waitFor();await fit('Long organization name');
  organization=1;userId=2;await page.reload();await appearance().waitFor();assert.equal(await page.locator('html').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1','Another user cannot inherit saved preferences');
  userId=1;await page.reload();await appearance().waitFor();assert.equal(await page.locator('html').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1.25');
  await page.getByRole('button',{name:'Сбросить',exact:true}).click();await checkDefaults();await page.getByRole('button',{name:'Применить',exact:true}).click();assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');assert.equal(await page.locator('html').evaluate(e=>e.style.getPropertyValue('--ui-font-scale')),'1');
  const wallpaperPreview=page.locator('.appearance-preview .wallpaper-backdrop');
  const wallpaper=page.locator('#root > .workspace-wallpaper');
  const transparency=page.getByRole('slider',{name:'Прозрачность фона'});
  await page.getByRole('button',{name:'Река и сопки',exact:true}).click();
  await wallpaperPreview.waitFor();
  assert.equal(await wallpaperPreview.evaluate(e=>e.style.opacity),'0.25');
  await transparency.press('End');
  assert.equal(await wallpaperPreview.count(),0,'100% transparency hides the photo');
  await transparency.press('ArrowLeft');await transparency.press('ArrowLeft');
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  await open('#home');await wallpaper.waitFor();
  assert.equal(await wallpaper.evaluate(e=>e.style.opacity),'0.02');
  const wallpaperTop=await wallpaper.evaluate(e=>e.getBoundingClientRect().top);
  await page.evaluate(()=>{
   const spacer=document.createElement('div');spacer.id='wallpaper-scroll-test';spacer.style.height='150vh';
   document.querySelector('main').append(spacer);window.scrollTo(0,600);
  });
  assert(await page.evaluate(()=>window.scrollY>100),'The page itself has scrolled');
  assert.equal(await wallpaper.evaluate(e=>e.getBoundingClientRect().top),wallpaperTop);
  const surface=locator=>locator.evaluate(e=>{
   const style=getComputedStyle(e),canvas=document.createElement('canvas');
   canvas.width=canvas.height=1;
   const context=canvas.getContext('2d');context.fillStyle=style.backgroundColor;
   context.fillRect(0,0,1,1);
   return {alpha:context.getImageData(0,0,1,1).data[3],opacity:style.opacity};
  });
  const checkSurface=async(locator,label)=>{
   const colors=await surface(locator);
   assert(colors.alpha>0&&colors.alpha<255,label+' uses a translucent surface');
   assert.equal(colors.opacity,'1',label+' keeps foreground opaque');
  };
  await checkSurface(page.locator('.home-workspace .home-ticket').first(),'Home ticket');
  await page.evaluate(()=>{window.scrollTo(0,0);document.querySelector('#wallpaper-scroll-test').remove();});
  const backdrop=await wallpaper.elementHandle();
  await open('#tickets');
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  await checkSurface(page.locator('.tickets-search'),'Ticket search');
  assert(await backdrop.evaluate(e=>e===document.querySelector('.workspace-wallpaper')),'The background stays mounted between pages');
  assert.equal(await wallpaper.evaluate(e=>getComputedStyle(e).position),'fixed');
  await page.getByRole('button',{name:'Новая заявка',exact:true}).click();
  const ticketForm=page.getByRole('dialog',{name:'Новая заявка',exact:true});
  await checkSurface(ticketForm,'Full-screen ticket form');
  assert.equal(await page.locator('.shell main').evaluate(e=>getComputedStyle(e).visibility),'hidden');
  await ticketForm.getByRole('button',{name:'Закрыть',exact:true}).click();
  await ticketForm.waitFor({state:'hidden'});
  await page.getByRole('heading',{name:'Заявки',exact:true}).waitFor();
  await open('#chat');
  await page.getByRole('heading',{name:'Чат',exact:true}).waitFor();
  assert.equal((await surface(page.locator('.messenger-body'))).alpha,0,'Chat history shows the wallpaper');
  await checkSurface(page.locator('.messenger-header'),'Chat header');
  await page.getByRole('button',{name:'Меню чата',exact:true}).click();
  await page.getByRole('button',{name:'Вложения чата',exact:true}).click();
  await page.getByRole('button',{name:'Закрыть вложения',exact:true}).waitFor();
  await open('#settings/appearance');
  await appearance().waitFor();
  await checkSurface(page.locator('.appearance-controls'),'Appearance settings');
  assert.equal(await wallpaper.evaluate(e=>e.style.opacity),'0.02');
  const upload=appearance().locator('input[type=file]');
  await upload.setInputFiles({name:'invalid.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg/>')});
  await appearance().getByRole('alert').getByText('Выберите фото в JPG, PNG или WebP.').waitFor();
  await upload.setInputFiles({name:'invalid.jpg',mimeType:'image/jpeg',buffer:Buffer.from('<svg/>')});
  await appearance().getByRole('alert').getByText('Файл не распознан как фото в JPG, PNG или WebP.').waitFor();
  const testPhoto=await page.evaluate(()=>{
   const canvas=document.createElement('canvas');canvas.width=4;canvas.height=3;
   const context=canvas.getContext('2d');context.fillStyle='#648572';context.fillRect(0,0,4,3);
   return canvas.toDataURL('image/png').split(',')[1];
  });
  await upload.setInputFiles({name:'test.png',mimeType:'image/png',buffer:Buffer.from(testPhoto,'base64')});
  await page.getByRole('button',{name:'Своё фото',exact:true}).waitFor();
  assert((await wallpaperPreview.getAttribute('src')).startsWith('data:image/jpeg;base64,'));
  await fit('Custom wallpaper 320');
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  await open('#home');await page.reload();await wallpaper.waitFor();
  assert((await wallpaper.getAttribute('src')).startsWith('data:image/jpeg;base64,'));
  organization=2;
  await page.reload();
  await page.waitForFunction(()=>document.title.startsWith('Организация с очень'));
  await wallpaper.waitFor();
  assert((await wallpaper.getAttribute('src')).includes('city'),'Another organization gets the default Embankment photo');
  organization=1;
  await page.reload();
  await wallpaper.waitFor();
  await open('#settings/appearance');
  await page.getByRole('button',{name:'Удалить своё фото',exact:true}).click();
  await page.getByRole('button',{name:'Применить',exact:true}).click();
  assert(!JSON.parse(await page.evaluate(()=>localStorage.getItem('workspace.appearance.v1:1:1'))).customWallpaper);
  await open('#tickets');assert.equal(await wallpaper.count(),0);
  const search=page.locator('.tickets-search');
  assert.equal((await surface(search)).alpha,255,'Solid surfaces return when the wallpaper is disabled');
  await open('#home');assert.equal(await wallpaper.count(),0);
  assert.deepEqual(errors,[]);assert.deepEqual(external,[],'Fonts and UI make no external requests');
  console.log('PASS wallpapers and appearance: organization name/title/manifest, scoped persistence, preview/apply/reset, real font scaling and self-hosted Cyrillic fonts, light/dark/system, four fonts, 90–140%, density, contrast, 320–2560');
 }catch(error){if(page&&!page.isClosed())await page.screenshot({path:'/tmp/organization-appearance-failed.png',fullPage:true});throw error;}
 finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
