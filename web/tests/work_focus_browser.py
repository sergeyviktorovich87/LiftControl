"""Run the real panel on a throwaway database. Requires built Vite assets and Playwright."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = 'http://127.0.0.1:18087'
sys.path.insert(0, str(ROOT / 'backend'))

async def scenarios(company, sessions, project, other_project):
    from playwright.async_api import async_playwright, expect
    baseline = os.environ.get('WORK_FOCUS_BASELINE') == '1'
    captures = os.environ.get('WORK_FOCUS_CAPTURES')
    async with async_playwright() as p:
        exe = os.environ.get('LIFTCONTROL_CHROMIUM_PATH')
        browser = await p.chromium.launch(**({'executable_path': exe} if exe else {}))
        for width in (390,) if baseline else (320,390,1440):
            errors = []
            mechanic = await browser.new_context(viewport={'width': width,'height': 880})
            await mechanic.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN,'httpOnly':True}])
            page = await mechanic.new_page()
            page.on('pageerror',lambda exc:errors.append(str(exc)))
            await page.goto(f'{ORIGIN}/?organization={company}#home')
            await expect(page.get_by_role('heading',name='Главная',exact=True)).to_be_visible()
            own = page.get_by_role('button',name='Мои',exact=True)
            async def no_overflow():
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            await no_overflow()
            if baseline:
                await expect(own).to_have_attribute('aria-pressed','false')
                await expect(page.locator('.home-ticket').filter(has_text='Чужой ремонт')).to_be_visible()
                print('Исходная главная: сначала вся очередь, для своих работ нужен отдельный тап.')
            else:
                await expect(own).to_have_attribute('aria-pressed','false')
                await own.click()
                await expect(page.locator('.home-ticket').filter(has_text='Свой ремонт')).to_be_visible()
                await expect(page.get_by_text('К принятию',exact=True)).to_be_visible()
                await expect(page.get_by_text('Можно внести результат',exact=True)).to_be_visible()
                assert await page.locator('.home-ticket').filter(has_text='Чужой ремонт').count()==0
                if captures and width==390:
                    await page.screenshot(path=str(Path(captures)/'LiftControl-мои-заявки.png'),animations='disabled')
                await page.get_by_role('button',name='Открытые застревания',exact=False).click()
                await expect(page.locator('.home-ticket').filter(has_text='Сигнал из кабины')).to_be_visible()
                assert await page.locator('.home-ticket').count()==1
                await page.locator('.home-ticket').click()
                await expect(page.get_by_text('Застревание: люди в кабине.',exact=False)).to_be_visible()
            assert not errors, errors
            await mechanic.close()
            if not baseline and width==390:
                duty = await browser.new_context(viewport={'width':width,'height':880})
                await duty.add_cookies([{'name':'sessionid','value':sessions[2],'url':ORIGIN,'httpOnly':True}])
                duty_page=await duty.new_page()
                await duty_page.goto(f'{ORIGIN}/?organization={company}#home')
                await expect(duty_page.get_by_role('button',name='Все',exact=True)).to_have_attribute('aria-pressed','true')
                await expect(duty_page.locator('.home-ticket').filter(has_text='Свой ремонт')).to_be_visible()
                await duty.close()
                print('Дежурному по умолчанию остаётся видна вся очередь.')
            adjuster = await browser.new_context(viewport={'width': width,'height': 880})
            await adjuster.add_cookies([{'name':'sessionid','value':sessions[1],'url':ORIGIN,'httpOnly':True}])
            page = await adjuster.new_page()
            page.on('pageerror',lambda exc:errors.append(str(exc)))
            await page.goto(f'{ORIGIN}/?organization={company}#commissioning/project/{project}')
            await expect(page.get_by_role('heading',name='Объект «Север»',exact=True)).to_be_visible()
            await no_overflow()
            rows = page.locator('.comm-lift-row')
            if baseline:
                await expect(rows).to_have_count(3)
                assert await page.get_by_role('group',name='Фильтры готовности лифтов').count()==0
                assert await rows.filter(has_text='Лифт №2').get_by_text('Не готово питание').count()==0
                print('Исходная пусконаладка: на строке только значок, причина видна после входа в карточку.')
            else:
                tabs = page.get_by_role('group',name='Фильтры готовности лифтов')
                await tabs.get_by_role('button',name='Препятствия 1').click()
                await expect(rows).to_have_count(1)
                await expect(rows.first.get_by_text('Мешает: Не готово питание')).to_be_visible()
                if captures and width==390:
                    bounds=await rows.first.bounding_box()
                    assert bounds and bounds['y']+bounds['height']<880, bounds
                    await page.screenshot(path=str(Path(captures)/'LiftControl-препятствия-пусконаладки.png'),animations='disabled')
                await rows.first.click()
                if width<=760:
                    await page.get_by_role('button',name='К списку лифтов').click()
                else:
                    await page.go_back()
                await expect(tabs.get_by_role('button',name='Препятствия 1')).to_have_attribute('aria-pressed','true')
                await tabs.get_by_role('button',name='100% без препятствий 1',exact=True).click()
                await expect(rows).to_have_count(1)
                await expect(rows.first.get_by_text('Лифт №1',exact=True)).to_be_visible()
                await expect(page.get_by_text('100% по отчётам не означает, что лифт сдан.')).to_be_visible()
                await tabs.get_by_role('button',name='Мои 2',exact=True).click()
                await expect(rows).to_have_count(2)
                assert await page.locator('.comm-mobile-action').count()==0
                await rows.filter(has_text='Лифт №2').click()
                await page.get_by_role('button',name='Обновить прогресс').click()
                await expect(page.get_by_role('dialog')).to_contain_text('Лифт №2')
                await page.goto(f'{ORIGIN}/?organization={company}#commissioning/project/{other_project}')
                await expect(page.get_by_role('heading',name='Объект «Юг»',exact=True)).to_be_visible()
                await page.get_by_role('button',name='Общие препятствия',exact=False).click()
                await expect(page.get_by_role('heading',name='Общие вопросы объекта')).to_be_visible()
                await expect(page.get_by_text('Не открыт доступ на объект',exact=True)).to_be_visible()
                await no_overflow()
            await adjuster.close()
            assert not errors, errors
            print(f'Chromium {width}: сценарии механика и наладчика пройдены.')
        await browser.close()

def main():
    with tempfile.TemporaryDirectory(prefix='liftcontrol-work-focus-') as tmp:
        os.environ.update(DJANGO_DEBUG='True',DB_ENGINE='sqlite',
            DJANGO_SQLITE_PATH=str(Path(tmp)/'demo.sqlite3'),DJANGO_MEDIA_ROOT=str(Path(tmp)/'media'),
            DJANGO_SETTINGS_MODULE='liftcontrol.settings',DJANGO_ALLOWED_HOSTS='localhost,127.0.0.1')
        import django
        django.setup()
        from django.core.management import call_command
        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.utils import timezone
        from datetime import timedelta
        from core.models import (Organization,Technician,Membership,Elevator,Building,Ticket,DutyShift,
            CommissioningProject,CommissioningLift,CommissioningAssignment,CommissioningNeed)
        call_command('migrate',verbosity=0)
        org = Organization.objects.create(name='Демо для проверки интерфейса',timezone='Asia/Yakutsk')
        user = get_user_model()
        mechanic = user.objects.create_user(username='focus_mechanic',first_name='Тестовый механик')
        adjuster = user.objects.create_user(username='focus_adjuster',first_name='Тестовый наладчик')
        mine = Technician.objects.create(organization=org,full_name='Тестовый механик')
        outsider = Technician.objects.create(organization=org,full_name='Другой механик')
        current_duty = user.objects.create_user(username='focus_duty',first_name='Дежурный механик')
        Membership.objects.create(user=current_duty,organization=org,role='MECHANIC',technician=outsider)
        now=timezone.now()
        DutyShift.objects.create(organization=org,technician=outsider,start=now-timedelta(hours=1),end=now+timedelta(hours=23))
        Membership.objects.create(user=mechanic,organization=org,role='MECHANIC',technician=mine)
        Membership.objects.create(user=adjuster,organization=org,role='ADJUSTER',can_commissioning=True)
        home = Building.objects.create(organization=org,address='Учебная улица, 10')
        lift = Elevator.objects.create(organization=org,building=home,inventory_number='DEMO-1',assigned_technician=mine)
        for title,status,person in [('Свой ремонт','IN_PROGRESS',mine),('Своё новое обращение','NEW',mine),('Чужой ремонт','IN_PROGRESS',outsider)]:
            Ticket.objects.create(organization=org,building=home,elevator=lift,title=title,status=status,assigned_to=person)
        Ticket.objects.create(organization=org,building=home,elevator=lift,title='Сигнал из кабины',priority='ENTRAPMENT')
        project = CommissioningProject.objects.create(organization=org,name='Объект «Север»',address='Учебная улица, 20')
        other = CommissioningProject.objects.create(organization=org,name='Объект «Юг»',address='Учебная улица, 30')
        for i,pct in enumerate([100,100,65],1):
            row = CommissioningLift.objects.create(project=project,label=f'Лифт №{i}',progress=pct)
            if i>1: CommissioningAssignment.objects.create(lift=row,user=adjuster)
            if i==2: CommissioningNeed.objects.create(project=project,lift=row,author=adjuster,description='Не готово питание',blocking=True)
        CommissioningLift.objects.create(project=other,label='Лифт №4',progress=100)
        CommissioningNeed.objects.create(project=other,author=adjuster,description='Не открыт доступ на объект',blocking=True)
        sessions=[]
        for account in [mechanic,adjuster,current_duty]:
            client=Client()
            client.force_login(account)
            sessions.append(client.cookies['sessionid'].value)
        with (Path(tmp)/'server.log').open('w') as log:
            proc = subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18087','--noreload'],
                cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(40):
                    if proc.poll() is not None: raise RuntimeError('Local server did not start')
                    try:
                        urlopen(ORIGIN+'/api/health/',timeout=1).close()
                        break
                    except OSError:
                        time.sleep(.25)
                else: raise RuntimeError('Local server timeout')
                asyncio.run(scenarios(org.pk,sessions,project.pk,other.pk))
            finally:
                proc.terminate()
                proc.wait(timeout=10)

if __name__ == '__main__':
    main()
