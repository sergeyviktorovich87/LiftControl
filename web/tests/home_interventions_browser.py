"""Run with the rebuilt PWA in Django's static tree and Playwright installed."""
import asyncio
from datetime import timedelta
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = 'http://127.0.0.1:18089'
sys.path.insert(0, str(ROOT / 'backend'))


async def verify(company, manager, mechanic, overdue, stopped):
    from playwright.async_api import async_playwright, expect
    exe = os.getenv('LIFTCONTROL_CHROMIUM_PATH')
    async with async_playwright() as p:
        browser = await p.chromium.launch(**({'executable_path':exe} if exe else {}))
        for width in [320,390,1440]:
            context = await browser.new_context(viewport={'width':width,'height':920}, reduced_motion='reduce')
            await context.add_cookies([{'name':'sessionid','value':manager,'url':ORIGIN,'httpOnly':True}])
            page = await context.new_page()
            failures = []
            page.on('pageerror', lambda error:failures.append(str(error)))
            await page.goto(f'{ORIGIN}/?organization={company}#home')
            await expect(page.get_by_role('heading',name='Заявки за сегодня')).to_be_visible()
            alarm = page.get_by_role('button',name='Открытые застревания',exact=False)
            await expect(alarm).to_be_visible()
            await alarm.click()
            await expect(page.locator('.daily-ticket').filter(has_text='Сигнал из кабины')).to_be_visible()
            await page.get_by_role('button',name='Вернуться к заявкам за сегодня',exact=True).click()
            await page.get_by_role('button',name='Открытые',exact=True).click()
            await expect(page.locator('.daily-ticket').filter(has_text='Не закрывается дверь').locator('.badge')).to_have_text('Не принята')
            await expect(page.locator('.daily-interventions')).to_have_count(0)
            repair = page.get_by_role('region',name='В ремонте',exact=True)
            if width <= 1050:
                await repair.locator('.daily-condition-heading').click()
            await expect(repair).to_contain_text('Ждём плату')
            await repair.get_by_role('button').filter(has_text='Ждём плату').click()
            dialog = page.get_by_role('dialog',name=f'Заявка #{overdue}')
            await expect(dialog).to_contain_text('Ждём плату')
            await dialog.get_by_role('button',name='Закрыть').click()
            await repair.get_by_role('button').filter(has_text='Остановлен для осмотра').click()
            await expect(page.get_by_role('dialog')).to_contain_text(stopped)
            assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not failures, failures
            await context.close()
            print(f'Панель руководителя, Chromium {width}: открытые заявки, застревания и оба перехода из ремонта проверены.')
        context = await browser.new_context(viewport={'width':390,'height':920})
        await context.add_cookies([{'name':'sessionid','value':mechanic,'url':ORIGIN,'httpOnly':True}])
        page = await context.new_page()
        await page.goto(f'{ORIGIN}/?organization={company}#home')
        await expect(page.get_by_role('complementary',name='Состояние лифтов')).to_be_visible()
        assert await page.get_by_role('region',name='Нужно вмешаться').count()==0
        print('Обычный механик: прежняя главная без блока руководителя.')
        await browser.close()


def main():
    with tempfile.TemporaryDirectory(prefix='liftcontrol-home-interventions-') as tmp:
        os.environ.update(DJANGO_DEBUG='True',DB_ENGINE='sqlite',DJANGO_SQLITE_PATH=str(Path(tmp)/'demo.sqlite3'),
                          DJANGO_MEDIA_ROOT=str(Path(tmp)/'media'),DJANGO_SETTINGS_MODULE='liftcontrol.settings',
                          DJANGO_ALLOWED_HOSTS='localhost,127.0.0.1')
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from zoneinfo import ZoneInfo
        from core.models import Organization, Building, Elevator, Ticket, Technician, Membership

        call_command('migrate',verbosity=0)
        company = Organization.objects.create(name='Учебная организация',timezone='Asia/Yakutsk')
        manager = get_user_model().objects.create_user(username='duty-demo-manager')
        mechanic = get_user_model().objects.create_user(username='duty-demo-mechanic')
        person = Technician.objects.create(organization=company,full_name='Тестовый механик')
        Membership.objects.create(user=manager,organization=company,role='DIRECTOR')
        Membership.objects.create(user=mechanic,organization=company,role='MECHANIC',technician=person)
        building = Building.objects.create(organization=company,address='Учебная улица, 10')
        elevator = Elevator.objects.create(organization=company,building=building,entrance='1',inventory_number='ДЕМО-1')
        stopped = Elevator.objects.create(organization=company,building=building,entrance='2',inventory_number='ДЕМО-2',
                                          stopped_at=timezone.now()-timedelta(hours=4),stop_reason='Остановлен для осмотра')
        common = {'organization':company, 'building':building}
        Ticket.objects.create(**common, elevator=elevator, title='Сигнал из кабины',priority='ENTRAPMENT')
        Ticket.objects.create(**common, title='Заявка без исполнителя')
        Ticket.objects.create(**common, elevator=elevator, title='Не закрывается дверь',assigned_to=person)
        overdue = Ticket.objects.create(**common, elevator=elevator, title='Замена платы',
            assigned_to=person,status='LONG_REPAIR',long_repair_reason='Ждём плату',
            stopped_at=timezone.now()-timedelta(days=3),
            expected_repair_date=timezone.localdate(timezone=ZoneInfo(company.timezone))-timedelta(days=1))
        sessions=[]
        for user in [manager,mechanic]:
            c=Client()
            c.force_login(user)
            sessions.append(c.cookies['sessionid'].value)
        with (Path(tmp)/'server.log').open('w+') as log:
            proc=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18089','--noreload'],
                                  cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(40):
                    if proc.poll() is not None: raise RuntimeError('Server failed to start')
                    try:
                        urlopen(ORIGIN+'/api/health/',timeout=1).close()
                        break
                    except OSError:
                        time.sleep(.25)
                else: raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,*sessions,overdue.pk,stopped.inventory_number))
            except Exception:
                log.seek(0)
                print(log.read(),file=sys.stderr)
                raise
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__=='__main__':
    main()
