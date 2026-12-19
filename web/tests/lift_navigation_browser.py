"""Real API + history integration; uses an isolated temporary SQLite database."""
import asyncio
import hashlib
import io
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
ORIGIN='http://127.0.0.1:18091'

async def verify(company, sessions, ticket, entrapment):
    from playwright.async_api import async_playwright, expect
    async with async_playwright() as playwright:
        engines=[('chromium',playwright.chromium,({'executable_path':os.environ['LIFTCONTROL_CHROMIUM_PATH']} if os.environ.get('LIFTCONTROL_CHROMIUM_PATH') else {}),[320,390,1440])]
        if os.environ.get('LIFTCONTROL_TEST_WEBKIT')=='1': engines.append(('webkit',playwright.webkit,{},[390]))
        for engine_name,engine,options,widths in engines:
            browser=await engine.launch(headless=True,**options)
            for width in widths:
                context=await browser.new_context(viewport={'width':width,'height':920})
                await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN,'httpOnly':True}])
                page=await context.new_page()
                if width<=390: await page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                await page.goto(f'{ORIGIN}/?organization={company}#objects')
                await page.get_by_label('Поиск лифтов',exact=True).fill('NAV-LIFT')
                await page.locator('.object-lift-name').first.click()
                card=page.get_by_role('dialog',name='Карточка лифта',exact=True)
                await expect(card).to_be_visible()
                await expect(card.get_by_role('heading',name='Подъезд 2',exact=True)).to_be_visible()
                await expect(card.locator('.lift-menu-row')).to_have_count(6)
                await expect(card.locator('.tabs')).to_have_count(0)
                await page.screenshot(path=f'/tmp/lift-card-{engine_name}-{width}.png')
                await card.get_by_role('button',name='Установленные запчасти Расходы по заявкам',exact=True).click()
                warehouse=page.get_by_role('dialog',name='Установленные запчасти',exact=True)
                await expect(warehouse.get_by_text('Движений пока нет.',exact=True)).to_be_visible()
                await page.evaluate('history.back()')
                await expect(card).to_be_visible()
                await card.get_by_role('button',name='Документы Акты, паспорт и инструкции',exact=True).click()
                documents=page.get_by_role('dialog',name='Документы',exact=True)
                await documents.get_by_role('button',name='Паспорт и инструкции',exact=False).click()
                technical=page.get_by_role('dialog',name='Паспорт и инструкции',exact=True)
                await technical.locator('.doc-filename').filter(has_text='Схемы NAV').click()
                await technical.locator('.doc-filename').filter(has_text='Привод NAV').click()
                await expect(technical.locator('.doc-filename').filter(has_text='Схема NAV')).to_be_visible()
                await technical.locator('.doc-filename').filter(has_text='Схема NAV').click()
                pdf=page.get_by_role('dialog',name='Просмотр PDF',exact=True)
                await expect(pdf).to_be_visible()
                await expect(pdf.locator('iframe')).to_have_count(1)
                # System/browser Back returns to the exact folder.
                await page.evaluate('history.back()')
                await expect(pdf).to_have_count(0)
                await expect(technical.locator('.doc-filename').filter(has_text='Схема NAV')).to_be_visible()
                # Header Back consumes the folder entry before closing the section.
                await technical.get_by_role('button',name='Назад: Документы',exact=True).click()
                await expect(technical.locator('.doc-filename').filter(has_text='Привод NAV')).to_be_visible()
                await page.evaluate('history.back()')
                await expect(technical.locator('.doc-filename').filter(has_text='Схемы NAV')).to_be_visible()
                await page.evaluate('history.back()')
                await expect(documents).to_be_visible()
                await page.evaluate('history.back()')
                await expect(card).to_be_visible()
                await card.get_by_role('button',name='Фото и видео',exact=False).click()
                media=page.get_by_role('dialog',name='Фото и видео',exact=True)
                await media.locator('.media-card a:has(img)').first.click()
                photo=page.get_by_role('dialog',name='Просмотр фото',exact=True)
                await expect(photo.locator('.photo-stage img')).to_be_visible()
                await photo.get_by_role('button',name='Назад',exact=True).click()
                await expect(media).to_be_visible()
                await page.evaluate('history.back()')
                await expect(card).to_be_visible()
                # Nested ticket and its elevator preserve both parent screens.
                await card.get_by_role('button',name='Заявки',exact=False).click()
                tickets=page.get_by_role('dialog',name='Заявки',exact=True)
                ordinary=tickets.locator('.lift-ticket').filter(has_text='Проверка NAV')
                historical=tickets.locator('.lift-ticket').filter(has_text=f'#{entrapment} ·')
                await expect(ordinary.locator('.lift-ticket-description')).to_have_count(0)
                await expect(historical.locator('.lift-ticket-description')).to_be_visible()
                await expect(historical.locator('.lift-ticket-event')).to_have_text('Застревание')
                await expect(historical.locator('.lift-ticket-state .badge')).to_have_class(re.compile(r'\bDONE\b'))
                for row in (ordinary,historical):
                    await expect(row.locator('time')).to_be_visible()
                arrows=[await row.locator('.lift-ticket-arrow').bounding_box() for row in (ordinary,historical)]
                assert all(arrows) and abs(arrows[0]['x']-arrows[1]['x'])<=1, arrows
                for row,arrow in zip((ordinary,historical),arrows):
                    card_box=await row.bounding_box()
                    assert abs(arrow['y']+arrow['height']/2-card_box['y']-card_box['height']/2)<=1.5
                    assert await row.evaluate('(e) => e.scrollWidth <= e.clientWidth+1')
                if engine_name=='chromium' and width==390:
                    output=ROOT/'browser-test-output'
                    output.mkdir(exist_ok=True)
                    await tickets.screenshot(path=str(output/'phone-single-lift-ticket-list.png'),animations='disabled')
                await tickets.get_by_role('button',name=f'#{ticket} · Проверка NAV',exact=False).click()
                detail=page.get_by_role('dialog',name=f'Заявка #{ticket}',exact=True)
                await expect(detail.get_by_role('heading',name='Учебная улица, 10')).to_be_visible()
                await detail.get_by_role('button',name='Открыть карточку лифта',exact=True).click()
                await expect(card).to_be_visible()
                await page.evaluate('history.back()')
                await expect(detail).to_be_visible()
                await page.evaluate('history.back()')
                await expect(tickets).to_be_visible()
                await page.evaluate('history.back()')
                await expect(card).to_be_visible()
                # A canceled discard keeps the complete draft after native Back.
                await card.get_by_role('button',name='Новая заявка',exact=True).click()
                form=page.get_by_role('dialog',name='Новая заявка',exact=True)
                await form.get_by_label('Описание *',exact=True).fill('Несохранённый текст NAV')
                page.once('dialog',lambda dialog:dialog.dismiss())
                await page.evaluate('history.back()')
                await expect(form).to_be_visible()
                await expect(form.get_by_label('Описание *',exact=True)).to_have_value('Несохранённый текст NAV')
                page.once('dialog',lambda dialog:dialog.accept())
                await form.get_by_role('button',name='Назад: Назад',exact=True).click()
                await expect(card).to_be_visible()
                if width==390:
                    await card.get_by_role('button',name='Новая заявка',exact=True).click()
                    await form.get_by_label('Описание *',exact=True).fill('Сохранённая заявка NAV')
                    await form.get_by_role('button',name='Создать заявку',exact=True).click()
                    await expect(form).to_have_count(0)
                    await expect(card).to_be_visible()
                await page.evaluate('history.back()')
                await expect(card).to_have_count(0)
                await expect(page.get_by_label('Поиск лифтов',exact=True)).to_have_value('NAV-LIFT')
                assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth')
                if width==390:
                    await page.locator('.object-lift-name').first.click()
                    await expect(card).to_be_visible()
                    await page.goto(f'{ORIGIN}/?organization={company}#settings/organizations')
                    await expect(page.get_by_role('heading',name='Организации',exact=True)).to_be_visible()
                    await expect(card).to_have_count(0)
                    # A fragment change may overlap a pending document load.
                    # Keep the scroll assertion, retrying against the live DOM.
                    await expect(page.locator('body')).not_to_have_css('overflow','hidden')
                    await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#settings/organizations')
                assert not errors,errors
                print(f'PASS {engine_name} {width}: card, PDF/folder, photo, nested ticket/lift, dirty draft, preserved search',flush=True)
                await context.close()
            # Mechanic keeps read-only access and no admin actions in the card.
            context=await browser.new_context(viewport={'width':390,'height':920})
            await context.add_cookies([{'name':'sessionid','value':sessions[1],'url':ORIGIN,'httpOnly':True}])
            page=await context.new_page()
            await page.goto(f'{ORIGIN}/?organization={company}#objects')
            await page.locator('.object-lift-name').first.click()
            await page.get_by_role('button',name='Паспорт лифта',exact=False).click()
            await expect(page.get_by_role('dialog',name='Паспорт лифта',exact=True)).to_be_visible()
            assert await page.get_by_role('button',name='Удалить лифт',exact=True).count()==0
            assert await page.get_by_role('button',name='Изменить сведения',exact=False).count()==0
            await page.evaluate('history.back()')
            await page.get_by_role('dialog',name='Карточка лифта',exact=True).get_by_role('button',name='Закрыть',exact=True).click()
            await expect(page.get_by_role('dialog')).to_have_count(0)
            await page.goto(f'{ORIGIN}/?organization={company}#tasks')
            await page.get_by_role('button',name='Задание NAV '+engine_name,exact=False).click()
            await page.get_by_role('button',name='Принять задание',exact=True).click()
            await page.get_by_role('button',name='Завершить с отчётом',exact=True).click()
            await page.get_by_label('Что выполнено',exact=True).fill('Выполнено NAV')
            await page.get_by_role('button',name='Завершить',exact=True).click()
            await expect(page.locator('.task-action')).to_have_count(0)
            await expect(page.get_by_text('Выполнено NAV',exact=True).first).to_be_visible()
            await page.goto(f'{ORIGIN}/?organization={company}#settings/organizations')
            await expect(page.get_by_role('heading',name='Организации',exact=True)).to_be_visible()
            await expect(page.get_by_role('dialog')).to_have_count(0)
            await expect(page.locator('body')).not_to_have_css('overflow','hidden')
            await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#settings/organizations')
            await browser.close()


def main():
    with tempfile.TemporaryDirectory(prefix='liftcontrol-navigation-') as temp:
        os.environ.update(DJANGO_DEBUG='True',DB_ENGINE='sqlite',DJANGO_SQLITE_PATH=str(Path(temp)/'test.sqlite3'),
                          DJANGO_MEDIA_ROOT=str(Path(temp)/'media'),DJANGO_SETTINGS_MODULE='liftcontrol.settings',
                          DJANGO_ALLOWED_HOSTS='localhost,127.0.0.1')
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.files.base import ContentFile
        from django.core.management import call_command
        from django.test import Client
        from PIL import Image
        from reportlab.pdfgen.canvas import Canvas
        from core.models import Organization,Building,Elevator,Technician,Membership,Ticket,DocumentFolder,Document,MediaAsset,MediaLink,PersonalTask
        call_command('migrate',verbosity=0)
        company=Organization.objects.create(name='Навигация — тест',timezone='Asia/Chita')
        manager=get_user_model().objects.create_user('nav-manager')
        mechanic=get_user_model().objects.create_user('nav-worker')
        person=Technician.objects.create(organization=company,full_name='Тестовый механик',phone='+7 900 000-00-00')
        Membership.objects.create(user=manager,organization=company,role='ADMIN')
        Membership.objects.create(user=mechanic,organization=company,role='MECHANIC',technician=person)
        for engine in ['chromium','webkit']:
            PersonalTask.objects.create(organization=company,created_by=manager,assigned_to=person,title='Задание NAV '+engine)
        building=Building.objects.create(organization=company,address='Учебная улица, 10')
        lift=Elevator.objects.create(organization=company,building=building,entrance='2',inventory_number='NAV-LIFT',assigned_technician=person)
        ticket=Ticket.objects.create(organization=company,building=building,elevator=lift,title='Проверка NAV',description=' проверка  NAV ',assigned_to=person)
        entrapment=Ticket.objects.create(organization=company,building=building,elevator=lift,title='Застревание — длинная причина без сдвига стрелки',description='Подробности события с длинной строкой '+('Данные'*24),assigned_to=person,priority='ENTRAPMENT',status='DONE',repair='Пассажиры освобождены')
        root=DocumentFolder.objects.create(organization=company,name='Схемы NAV',elevator=lift)
        folder=DocumentFolder.objects.create(organization=company,name='Привод NAV',parent=root)
        stream=io.BytesIO();canvas=Canvas(stream);canvas.drawString(30,750,'NAV fixture');canvas.save()
        Document.objects.create(organization=company,folder=folder,title='Схема NAV',file=ContentFile(stream.getvalue(),name='nav.pdf'))
        stream=io.BytesIO();Image.new('RGB',(320,240),'#237651').save(stream,format='PNG');payload=stream.getvalue()
        asset=MediaAsset.objects.create(organization=company,uploaded_by=manager,original_name='NAV фото',content_type='image/png',size=len(payload),sha256=hashlib.sha256(payload).hexdigest(),file=ContentFile(payload,name='nav.png'))
        MediaLink.objects.create(asset=asset,elevator=lift,created_by=manager)
        sessions=[]
        for user in [manager,mechanic]:
            client=Client();client.force_login(user);sessions.append(client.cookies['sessionid'].value)
        with (Path(temp)/'server.log').open('w+') as log:
            process=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18091','--noreload'],cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(50):
                    if process.poll() is not None:raise RuntimeError('Server failed')
                    try:urlopen(ORIGIN+'/api/health/',timeout=1).close();break
                    except OSError:time.sleep(.2)
                else:raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,sessions,ticket.pk,entrapment.pk))
            except Exception:
                log.seek(0);print(log.read(),file=sys.stderr);raise
            finally:process.terminate();process.wait(timeout=10)

if __name__=='__main__':main()
