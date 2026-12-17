"""Private chat entry points against disposable local SQLite and two browser profiles."""
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))


def browser_context(browser, base, cookie):
    context = browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,
                                  color_scheme='dark',accept_downloads=True)
    context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
    return context


def exercise(browser, base, company, accounts):
    with browser_context(browser, base, accounts[0]) as a, browser_context(browser, base, accounts[1]) as b:
        sent = a.new_page()
        received = b.new_page()
        sent.goto(f'{base}/?organization={company}#chat')
        expect(sent.get_by_role('heading', name='Чат', exact=True)).to_be_visible()
        sent.evaluate("document.documentElement.dataset.theme='dark'")
        sent.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        people = sent.get_by_role('dialog',name='Сотрудники с доступом')
        expect(people.get_by_text('Тестовый диспетчер с очень длинным именем')).to_be_visible()
        expect(people.get_by_text('Приглашённый наладчик')).to_have_count(0)
        expect(people.get_by_role('button',name='Добавить')).to_have_count(0)
        expect(people.get_by_text('Системные администраторы без членства здесь не показаны.',exact=False)).to_be_visible()
        people.get_by_role('button',name='Закрыть').click()
        sent.get_by_role('button',name='Личные',exact=True).click()
        expect(sent.get_by_role('heading',name='Личные чаты')).to_be_visible()
        sent.get_by_role('button',name='Написать').click()
        people = sent.get_by_role('dialog',name='Новый личный диалог')
        people.get_by_role('textbox',name='Найти сотрудника').fill('диспетчер')
        people.get_by_role('button',name=re.compile('Тестовый диспетчер')).click()
        expect(sent.get_by_role('heading',name=re.compile('Тестовый диспетчер'))).to_be_visible()
        expect(sent.get_by_role('button',name='Участники личного диалога')).to_contain_text('Эксплуатация')
        assert not sent.evaluate('document.documentElement.scrollWidth > innerWidth')
        assert sent.get_by_role('button',name='Поиск по личному диалогу').bounding_box()['x']<390
        sent.get_by_role('button',name='Участники личного диалога').click()
        people = sent.get_by_role('dialog',name='Участники личного диалога')
        expect(people.locator('.private-person')).to_have_count(2)
        people.get_by_role('button',name='Закрыть').click()
        sent.get_by_role('textbox',name='Личное сообщение').fill('Проверка вложения')
        sent.get_by_label('Прикрепить файлы',exact=True).set_input_files({
            'name':'proof.txt','mimeType':'text/plain','buffer':b'isolated synthetic attachment',
        })
        sent.get_by_role('button',name='Отправить личное сообщение').click()
        expect(sent.get_by_text('Проверка вложения',exact=True)).to_be_visible()
        expect(sent.get_by_text('Отправлено',exact=True)).to_be_visible()
        assert not sent.evaluate('document.documentElement.scrollWidth > innerWidth')
        received.goto(f'{base}/?organization={company}#chat')
        received.get_by_role('button',name=re.compile('^Личные')).click()
        received.get_by_role('button',name=re.compile('Первый сотрудник')).click()
        expect(received.get_by_text('Проверка вложения',exact=True)).to_be_visible()
        with received.expect_download() as downloaded:
            received.get_by_role('link',name='proof.txt').click()
        assert downloaded.value.path().read_bytes()==b'isolated synthetic attachment'
        sent.bring_to_front()
        expect(sent.get_by_text('Прочитано',exact=True)).to_be_visible(timeout=16000)
        sent.get_by_role('button',name='Поиск по личному диалогу').click()
        sent.get_by_role('textbox',name='Текст для поиска').fill('вложения')
        expect(sent.get_by_text('Проверка вложения',exact=True)).to_be_visible()
        sent.get_by_role('textbox',name='Текст для поиска').fill('не совпадает')
        expect(sent.get_by_text('Сообщения не найдены',exact=True)).to_be_visible()
        sent.get_by_role('button',name='К личным чатам').click()
        sent.get_by_role('button',name='В общий чат').click()
        expect(sent.get_by_role('heading',name='Чат',exact=True)).to_be_visible()
        expect(sent.get_by_text('Проверка вложения',exact=True)).to_have_count(0)
        sent.goto(f'{base}/?organization={company}#commissioning-chat')
        expect(sent.get_by_role('heading',name='Чат наладчиков',exact=True)).to_be_visible()
        sent.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        people=sent.get_by_role('dialog',name='Сотрудники с доступом')
        expect(people.get_by_text('Приглашённый наладчик',exact=True)).to_be_visible()
        people.get_by_role('button',name='Закрыть').click()
        sent.get_by_role('button',name='Личные',exact=True).click()
        expect(sent.get_by_text('Личных диалогов пока нет',exact=True)).to_be_visible()
        assert not sent.evaluate('document.documentElement.scrollWidth > innerWidth')
        print('390px: operations and commissioning, two participants, send/search/media and per-message read passed')


def main():
    with tempfile.TemporaryDirectory(prefix='lc-private-chat-browser-') as name:
        temp = Path(name)
        os.environ.update({'DJANGO_DEBUG':'True','DB_ENGINE':'sqlite','DJANGO_SQLITE_PATH':str(temp/'test.sqlite3'),
                           'DJANGO_MEDIA_ROOT':str(temp/'media'),'DJANGO_SETTINGS_MODULE':'liftcontrol.settings'})
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client
        from core.models import Membership, Organization

        call_command('migrate',verbosity=0)
        company = Organization.objects.create(name='ООО с очень длинным названием для проверки интерфейса')
        cookies = []
        for i,name in enumerate(('Первый сотрудник','Тестовый диспетчер с очень длинным именем','Приглашённый наладчик')):
            user = get_user_model().objects.create_user(f'private-browser-{i}',first_name=name)
            Membership.objects.create(user=user,organization=company,role='ADJUSTER' if i==2 else 'DISPATCHER',can_commissioning=True)
            client = Client()
            client.force_login(user)
            cookies.append(client.cookies['sessionid'].value)
        with socket.socket() as available:
            available.bind(('127.0.0.1',0))
            port=available.getsockname()[1]
        address = f'127.0.0.1:{port}'
        base = f'http://{address}'
        with (temp/'server.log').open('w+') as log:
            server = subprocess.Popen([sys.executable,'manage.py','runserver',address,'--noreload'],
                                      cwd=ROOT/'backend',env=os.environ,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(60):
                    try:
                        with urlopen(f'{base}/login/',timeout=0.25):
                            break
                    except OSError:
                        if server.poll() is not None:
                            raise RuntimeError('Django server stopped')
                        time.sleep(0.25)
                else:
                    raise RuntimeError('Django startup timed out')
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=os.getenv('LIFTCONTROL_CHROMIUM_PATH'))
                    try:
                        exercise(browser,base,company.pk,cookies)
                    finally:
                        browser.close()
            except Exception:
                log.seek(0)
                print(log.read()[-5000:])
                raise
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == '__main__':
    main()
