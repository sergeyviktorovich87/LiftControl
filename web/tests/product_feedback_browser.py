"""Real PWA and Django route checks for the feedback pilot."""
import asyncio
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
ORIGIN = 'http://127.0.0.1:18119'


async def verify(company, other_company, sessions):
    from PIL import Image
    from playwright.async_api import async_playwright, expect
    async with async_playwright() as playwright:
        options = {}
        if os.getenv('LIFTCONTROL_CHROMIUM_PATH'):
            options['executable_path'] = os.environ['LIFTCONTROL_CHROMIUM_PATH']
        browser = await playwright.chromium.launch(**options)
        async def open_actor(session):
            context = await browser.new_context(viewport={'width': 390, 'height': 850}, service_workers='block')
            await context.add_cookies([{'name': 'sessionid', 'value': session, 'url': ORIGIN}])
            page = await context.new_page()
            await page.goto(f'{ORIGIN}/?organization={company}#feedback')
            await expect(page.get_by_role('heading', name='Предложения и ошибки')).to_be_visible()
            return context, page

        context, page = await open_actor(sessions[0])
        description = 'Не меняется статус проверки'
        await page.get_by_label('Описание', exact=True).fill(description)
        photo = io.BytesIO()
        Image.new('RGB', (12, 12), 'red').save(photo, 'JPEG')
        await page.get_by_label('Фото (необязательно, до 3 МБ)').set_input_files({
            'name': 'private-original.jpg', 'mimeType': 'image/jpeg', 'buffer': photo.getvalue(),
        })
        keys = []
        statuses = []
        async def transport(route):
            if route.request.method != 'POST':
                await route.continue_()
                return
            keys.append(route.request.headers['idempotency-key'])
            assert b'private-original.jpg' not in route.request.post_data_buffer
            if len(keys) == 1:
                await route.fulfill(status=503, json={'detail': 'Temporary failure'})
            elif len(keys) == 2:
                response = await route.fetch()
                statuses.append(response.status)
                await route.abort()
            else:
                response = await route.fetch()
                statuses.append(response.status)
                await route.fulfill(response=response)

        await page.route('**/api/feedback/', transport)
        await page.get_by_role('button', name='Отправить обращение').click()
        await expect(page.get_by_role('alert')).to_contain_text('Отправка не подтверждена')
        await page.get_by_role('button', name='Повторить отправку').click()
        await expect(page.get_by_role('alert')).to_contain_text('Отправка не подтверждена')
        await page.get_by_role('button', name='Повторить отправку').click()
        await expect(page.get_by_text('Обращение принято.')).to_be_visible()
        assert len(keys) == 3 and len(set(keys)) == 1
        assert statuses == [201, 200], statuses
        await expect(page.get_by_text(description, exact=True)).to_have_count(1)
        link = await page.get_by_role('link', name='Открыть фото').get_attribute('href')
        assert (await page.request.get(ORIGIN+link)).status==200
        await page.unroute('**/api/feedback/', transport)
        old_keys = []
        async def fail_original(route):
            if route.request.method != 'POST':
                await route.continue_()
                return
            old_keys.append(route.request.headers['idempotency-key'])
            await route.fulfill(status=503, json={'detail': 'Unavailable'})
        await page.route('**/api/feedback/', fail_original)
        await page.get_by_label('Описание', exact=True).fill('Потерянный исходный снимок')
        await page.get_by_label('Фото (необязательно, до 3 МБ)').set_input_files({
            'name': 'old.jpg', 'mimeType': 'image/jpeg', 'buffer': photo.getvalue(),
        })
        await page.get_by_role('button', name='Отправить обращение').click()
        await expect(page.get_by_role('alert')).to_contain_text('Отправка не подтверждена')
        await page.reload()
        await expect(page.get_by_role('button', name='Повторить отправку')).to_be_visible()

        # Same tab, changed author and then changed organization.
        await context.add_cookies([{'name':'sessionid','value':sessions[1],'url':ORIGIN}])
        await page.reload()
        await expect(page.get_by_role('button', name='Отправить обращение')).to_be_visible()
        assert await page.locator('input[type=file]').evaluate('(input)=>input.files.length')==0
        await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
        await page.goto(f'{ORIGIN}/?organization={other_company}#feedback')
        await expect(page.get_by_role('button', name='Отправить обращение')).to_be_visible()
        assert await page.locator('input[type=file]').evaluate('(input)=>input.files.length')==0
        await page.goto(f'{ORIGIN}/?organization={company}#feedback')
        await expect(page.get_by_role('button', name='Повторить отправку')).to_be_visible()

        # The previous JPEG is unavailable after reload. A different file cannot
        # reuse the previous UUID; a deliberate reset after inspection can.
        different = io.BytesIO()
        Image.new('RGB',(16,16),'blue').save(different,'JPEG')
        attachment = {'name':'different.jpg','mimeType':'image/jpeg','buffer':different.getvalue()}
        await page.get_by_label('Описание', exact=True).fill('Потерянный исходный снимок')
        await page.locator('input[type=file]').set_input_files(attachment)
        await page.get_by_role('button', name='Повторить отправку').click()
        await expect(page.get_by_role('alert')).to_contain_text('Неясно, дошло ли')
        assert len(old_keys)==1
        await page.get_by_role('button', name='Проверить «Мои обращения»').click()
        await page.get_by_role('button', name='Понимаю, начать новое обращение').click()
        await expect(page.get_by_text('Можно заполнить новое обращение.')).to_be_visible()
        assert await page.locator('input[type=file]').evaluate('(input)=>input.files.length')==0
        await page.unroute('**/api/feedback/', fail_original)
        new_keys=[]
        async def record_new(route):
            if route.request.method=='POST':
                new_keys.append(route.request.headers['idempotency-key'])
            await route.continue_()
        await page.route('**/api/feedback/', record_new)
        await page.get_by_label('Описание', exact=True).fill('Новое с другим фото')
        await page.locator('input[type=file]').set_input_files(attachment)
        # Match the API response, then the persisted row inside the actual
        # list. An unconstrained text locator can match the editing textarea.
        async with page.expect_response(lambda response: response.url.endswith('/api/feedback/')
                                        and response.request.method=='POST') as submission:
            await page.get_by_role('button', name='Отправить обращение').click()
        response=await submission.value
        assert response.status==201, await response.text()
        persisted=await response.json()
        assert persisted['description']=='Новое с другим фото' and persisted['photo_url']
        own_list=page.get_by_role('region',name='Список моих обращений')
        await expect(own_list.get_by_text('Новое с другим фото',exact=True)).to_have_count(1)
        assert len(new_keys)==1 and new_keys[0]!=old_keys[0], (old_keys,new_keys)
        await context.close()

        other, outsider = await open_actor(sessions[1])
        await expect(outsider.get_by_text('Обращений нет.')).to_be_visible()
        await expect(outsider.get_by_role('button', name='Очередь организации')).to_have_count(0)
        assert (await outsider.request.get(ORIGIN+link)).status==404
        assert (await outsider.request.get(ORIGIN+f'/api/feedback/?scope=queue&organization={company}')).status==403
        await other.close()

        manager, admin = await open_actor(sessions[2])
        await admin.get_by_role('button', name='Очередь организации').click()
        await expect(admin.get_by_text(description, exact=True)).to_have_count(1)
        # The queue now has two successful reports. Pick the intended row
        # and verify that changing it leaves the other report untouched.
        original_row=admin.locator('article').filter(has_text=description)
        new_row=admin.locator('article').filter(has_text='Новое с другим фото')
        await original_row.get_by_role('button', name='В работе', exact=True).click()
        await expect(original_row.get_by_text('Ошибка · В работе',exact=True)).to_be_visible()
        await expect(new_row.get_by_text('Ошибка · Новое',exact=True)).to_be_visible()
        await expect(admin.get_by_text('Выпущено', exact=True)).to_have_count(0)
        assert (await admin.request.get(ORIGIN+link)).status==200
        await manager.close()
        await browser.close()


def main():
    with tempfile.TemporaryDirectory(prefix='liftcontrol-feedback-pwa-') as tmp:
        os.environ.update(DJANGO_DEBUG='True', DB_ENGINE='sqlite',
                          DJANGO_SQLITE_PATH=str(Path(tmp)/'test.sqlite3'),
                          DJANGO_MEDIA_ROOT=str(Path(tmp)/'media'),
                          DJANGO_SETTINGS_MODULE='liftcontrol.settings',
                          DJANGO_ALLOWED_HOSTS='localhost,127.0.0.1')
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client
        from core.models import Membership, Organization
        call_command('migrate', verbosity=0)
        company=Organization.objects.create(name='Обращения')
        other_company=Organization.objects.create(name='Другая организация')
        sessions=[]
        for name, role in [('reporter','DISPATCHER'), ('colleague','DIRECTOR'), ('administrator','ADMIN')]:
            user=get_user_model().objects.create_user(name)
            Membership.objects.create(organization=company,user=user,role=role)
            if name=='reporter':
                Membership.objects.create(organization=other_company,user=user,role=role)
            client=Client()
            client.force_login(user)
            sessions.append(client.cookies['sessionid'].value)
        with (Path(tmp)/'server.log').open('w+') as log:
            process=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18119','--noreload'],
                                     cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(60):
                    if process.poll() is not None:
                        raise RuntimeError('Server failed')
                    try:
                        urlopen(ORIGIN+'/api/health/',timeout=1).close()
                        break
                    except OSError:
                        time.sleep(.2)
                else:
                    raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,other_company.pk,sessions))
            except Exception:
                log.seek(0)
                print(log.read(),file=sys.stderr)
                raise
            finally:
                process.terminate()
                process.wait(timeout=10)


if __name__=='__main__':
    main()
