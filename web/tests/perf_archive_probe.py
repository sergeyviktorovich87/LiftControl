"""Disposable synthetic archive probe: SQL, browser requests and scroll geometry."""
import asyncio
import json
from datetime import timedelta
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
ORIGIN='http://127.0.0.1:18092'


async def verify(company, session):
    from playwright.async_api import async_playwright,expect
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        context=await browser.new_context(viewport={'width':390,'height':920},has_touch=True,is_mobile=True,service_workers='block')
        await context.add_cookies([{'name':'sessionid','value':session,'url':ORIGIN}])
        page=await context.new_page()
        await page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
        samples=[]; phase='cold-home'
        async def sample_size(response):
            try:return len(await response.body())
            except Exception:return None
        def collect(response):
            if '/api/' not in response.url:return
            samples.append((phase,response.url,asyncio.create_task(sample_size(response))))
        page.on('response',collect)
        start=time.perf_counter()
        await page.goto(f'{ORIGIN}/?organization={company}#home')
        changes=page.get_by_role('dialog',name='Что нового',exact=True)
        rows=page.locator('.daily-ticket')
        await expect(rows).to_have_count(10,timeout=20000)
        if await changes.is_visible():await changes.get_by_role('button',name='Понятно',exact=True).click()
        cold_ms=round((time.perf_counter()-start)*1000,1)
        await rows.last.scroll_into_view_if_needed()
        phase='scroll-503-recovery'
        alarm=page.locator('.home-alarms')
        async def geometry():
            return await page.evaluate("(() => {const a=document.querySelector('.home-alarms'),r=[...document.querySelectorAll('.daily-ticket')].at(-1);return [scrollY,a.getBoundingClientRect().top+scrollY,r.getBoundingClientRect().top+scrollY]})()")
        before=await geometry()
        counts=await alarm.locator('strong').inner_text()
        feed=re.compile(r'/api/home/feed/\\?')
        fail_only=True
        async def delay(route):
            await asyncio.sleep(.8)
            if fail_only:await route.fulfill(status=503,json={'detail':'Temporary synthetic failure'})
            else:await route.continue_()
        await page.route(feed,delay)
        for status in (503,200):
            async with page.expect_response(lambda r:'/api/home/feed/' in r.url and r.status==status,timeout=14000) as response:
                await page.evaluate("dispatchEvent(new Event('focus'))")
            await (await response.value).finished()
            await page.wait_for_timeout(350)
            assert await geometry()==before,((await geometry()),before)
            assert await alarm.locator('strong').inner_text()==counts
            fail_only=False
        await page.unroute(feed,delay)
        phase='ticket-open'
        start=time.perf_counter()
        await rows.last.click()
        ticket=page.get_by_role('dialog',name=re.compile('^Заявка #'))
        await expect(ticket).to_be_visible(timeout=12000)
        open_ms=round((time.perf_counter()-start)*1000,1)
        await page.wait_for_timeout(12500)
        phase='chat-background'
        await page.goto(f'{ORIGIN}/?organization={company}#chat')
        await page.wait_for_timeout(12500)
        totals={}
        for label,url,coroutine in samples:
            path=url.split(ORIGIN,1)[-1].split('?',1)[0]
            key=label+' '+path
            size=await coroutine
            row=totals.setdefault(key,{'requests':0,'uncompressed_bytes':0,'unknown_bodies':0})
            row['requests']+=1
            if size is None:row['unknown_bodies']+=1
            else:row['uncompressed_bytes']+=size
        print('LC_PERF_BROWSER',json.dumps({'viewport':390,'cold_rows_ms':cold_ms,'ticket_dialog_ms':open_ms,'geometry':before,'alarm_count':counts,'samples':totals}),flush=True)
        await context.close()
        await browser.close()

def main():
    with tempfile.TemporaryDirectory(prefix='liftcontrol-home-daily-') as folder:
        os.environ.update(DJANGO_DEBUG='True',DB_ENGINE='sqlite',DJANGO_SQLITE_PATH=str(Path(folder)/'test.sqlite3'),DJANGO_MEDIA_ROOT=str(Path(folder)/'media'),DJANGO_SETTINGS_MODULE='liftcontrol.settings',DJANGO_ALLOWED_HOSTS='localhost,127.0.0.1')
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from core.models import Organization,Building,Elevator,Technician,Membership,Ticket,TicketEvent,HomePreference,DutyShift,DutyRoster
        call_command('migrate',verbosity=0)
        company=Organization.objects.create(name='Главная — проверка',timezone='Asia/Chita')
        from core.duty_routing import DEFAULT
        DutyRoster.objects.create(organization=company,config={'routing':{**DEFAULT,'start':'07:45'}})
        person=Technician.objects.create(organization=company,full_name='Проверочный механик')
        now=timezone.now()
        DutyShift.objects.create(organization=company,technician=person,start=now-timedelta(hours=1),
                                 end=now+timedelta(hours=1),acknowledged_at=now)
        accepted_time=now.astimezone(ZoneInfo(company.timezone)).strftime('%H:%M')
        building=Building.objects.create(organization=company,address='Учебная улица, 10')
        lift=Elevator.objects.create(organization=company,building=building,entrance='2',inventory_number='HOME-2')
        for index in range(50):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=lift,title='Выполненная сегодня' if index==0 else f'Сегодня {index}',status='DONE' if index==0 else 'IN_PROGRESS' if index==11 else 'NEW')
        TicketEvent.objects.create(organization=company,ticket=ticket,action='repair_requested')
        old_lift=Elevator.objects.create(organization=company,building=building,entrance='3',inventory_number='HOME-3')
        for days,(title,priority,status) in enumerate([('Ночное застревание','ENTRAPMENT','NEW'),('Старый ремонт','NORMAL','LONG_REPAIR')],start=2):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=old_lift if status=='LONG_REPAIR' else lift,title=title,priority=priority,status=status,long_repair_reason='Ждём плату' if status=='LONG_REPAIR' else '')
            Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now()-timedelta(days=days))
        sessions=[]
        for role in ('MECHANIC',):
            user=get_user_model().objects.create_user('home-'+role)
            Membership.objects.create(organization=company,user=user,role=role,technician=person if role=='MECHANIC' else None)
            client=Client();client.force_login(user);sessions.append(client.cookies['sessionid'].value)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        def add_archive(start,end):
            rows=Ticket.objects.bulk_create([Ticket(organization=company,building=building,elevator=lift,title=f'Архив {n}',description='Учебная заявка ' * 35,status='DONE',priority='ENTRAPMENT' if n % 8 == 0 else 'NORMAL') for n in range(start,end)])
            Ticket.objects.filter(pk__in=[row.pk for row in rows]).update(created_at=now-timedelta(days=30))
        def measure(size):
            for path in ('/api/tickets/','/api/home/feed/?view=today&limit=10','/api/home/condition/'):
                start=time.perf_counter()
                with CaptureQueriesContext(connection) as capture: response=client.get(path,HTTP_X_ORGANIZATION_ID=str(company.pk),HTTP_HOST='127.0.0.1')
                sample={'archive':size,'path':path,'status':response.status_code,'bytes':len(response.content),'queries':len(capture.captured_queries),'ms':round((time.perf_counter()-start)*1000,1)}
                print('LC_PERF_SQL',json.dumps(sample),flush=True)
                assert response.status_code==200,sample
        add_archive(0,200);measure(200)
        add_archive(200,1000);measure(1000)
        with (Path(folder)/'server.log').open('w+') as log:
            process=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18092','--noreload'],cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(50):
                    if process.poll() is not None:raise RuntimeError('Server failed')
                    try:urlopen(ORIGIN+'/api/health/',timeout=1).close();break
                    except OSError:time.sleep(.2)
                else:raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,sessions[0]))
            except Exception:
                log.seek(0);print(log.read(),file=sys.stderr);raise
            finally:process.terminate();process.wait(timeout=10)


if __name__=='__main__':main()
