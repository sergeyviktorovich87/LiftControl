"""Private chat entry points against disposable local SQLite and two browser profiles."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from urllib.parse import urlparse, parse_qs
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))


def browser_context(browser, base, cookie, *, service_workers='allow'):
    context = browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,
                                  color_scheme='dark',accept_downloads=True,service_workers=service_workers)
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


def exercise_catch_up(browser, base, company, accounts):
    from django.contrib.auth import get_user_model
    from django.db import connections
    from core.models import PrivateChatDialog, PrivateChatMessage

    def seed():
        try:
            chat=PrivateChatDialog.objects.get(organization_id=company,scope='commissioning')
            author=get_user_model().objects.get(username='private-browser-0')
            items=PrivateChatMessage.objects.bulk_create([
                PrivateChatMessage(dialog=chat,author=author,client_id=uuid4(),payload_hash='1'*64,body=f'Пакет сообщение {i:02d}')
                for i in range(1,63)
            ])
            return chat.pk,items[49].pk,items[-1].pk
        finally:
            connections.close_all()

    def marked(chat_id):
        try:
            return PrivateChatMessage.objects.filter(dialog_id=chat_id,read_at__isnull=False).count()
        finally:
            connections.close_all()

    with browser_context(browser, base, accounts[1]) as recipient, ThreadPoolExecutor(max_workers=1) as db:
        page = recipient.new_page()
        page.goto(f'{base}/?organization={company}#commissioning-chat')
        page.get_by_role('button',name='Личные',exact=True).click()
        page.get_by_role('button',name='Написать').click()
        picker=page.get_by_role('dialog',name='Новый личный диалог')
        picker.get_by_role('button',name=re.compile('Первый сотрудник')).click()
        expect(page.get_by_text('Начните личный диалог',exact=True)).to_be_visible()
        chat_id,boundary,last=db.submit(seed).result()
        pending_reads=[]
        after_attempts=[]
        state={'failed':False,'held':None}

        def capture(req):
            if req.method=='POST' and urlparse(req.url).path.endswith(f'/{chat_id}/read/'):
                pending_reads.extend(req.post_data_json['ids'])

        page.on('request',capture)
        def retry_second(route):
            after=int(parse_qs(urlparse(route.request.url).query)['after'][0]);after_attempts.append(after)
            if after==boundary and not state['failed']:
                state['failed']=True
                route.fulfill(status=503,content_type='application/json',body='{"detail":"Тестовый сбой второй страницы"}')
            elif after==boundary and state['held'] is None:
                state['held']=route
            else:
                route.continue_()

        page.route(re.compile(f'/commissioning/chat-private/{chat_id}/messages/\\?after=\\d+$'),retry_second)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.get_by_role('alert')).to_contain_text('Тестовый сбой второй страницы')
        assert after_attempts[:2]==[0,boundary]
        assert not pending_reads
        with page.expect_request(lambda req: req.url.endswith(f'/messages/?after={boundary}'),timeout=15000):
            page.evaluate("window.dispatchEvent(new Event('online'))")
        page.wait_for_timeout(150)
        assert state['held'] is not None
        assert after_attempts[:4]==[0,boundary,0,boundary]
        assert not pending_reads
        with page.expect_response(lambda res: res.url.endswith(f'/{chat_id}/read/') and res.ok,timeout=14000):
            state['held'].continue_()
        assert last in pending_reads and 0 < len(set(pending_reads)) < 62
        expect(page.get_by_text('Пакет сообщение 01',exact=True)).to_have_count(1)
        expect(page.get_by_text('Пакет сообщение 62',exact=True)).to_have_count(1)
        assert 0 < db.submit(marked,chat_id).result() < 62
        print('PWA: opened empty dialog, 62 arrivals, recoverable HTTP 503 on page two, no skipped batch or marking unseen messages')


def exercise_nonblocking_receipts(browser, base, company, accounts):
    from django.contrib.auth import get_user_model
    from django.db import connections
    from core.models import PrivateChatDialog, PrivateChatMessage

    def append(label):
        try:
            chat=PrivateChatDialog.objects.get(organization_id=company,scope='commissioning')
            author=get_user_model().objects.get(username='private-browser-0')
            return PrivateChatMessage.objects.create(dialog=chat,author=author,client_id=uuid4(),
                    payload_hash='1'*64,body=label).pk
        finally:
            connections.close_all()

    with browser_context(browser, base, accounts[1]) as recipient, ThreadPoolExecutor(max_workers=1) as db:
        page=recipient.new_page()
        page.goto(f'{base}/?organization={company}#commissioning-chat')
        page.get_by_role('button',name='Личные',exact=True).click()
        page.locator('.private-dialog-row').first.click()
        expect(page.get_by_text('Пакет сообщение 62',exact=True)).to_be_visible()
        page.locator('.private-chat textarea').fill('Непрочитанное исходящее')
        page.get_by_role('button',name='Отправить личное сообщение',exact=True).click()
        expect(page.get_by_text('Непрочитанное исходящее',exact=True)).to_be_visible()
        with page.expect_response(lambda res: '/messages/?after=' in res.url and res.ok,timeout=14000) as completed:
            page.evaluate("window.dispatchEvent(new Event('online'))")
        own=max(m['id'] for m in completed.value.json()['messages'])
        held=[]
        def hold(route):
            held.append(route)
        page.route(re.compile(f'/commissioning/chat-private/\\d+/messages/\\?after={own-1}(browser, base, company, accounts):
    from django.db import connections
    from core.models import Membership

    def change_peer_access(active):
        try:
            assert Membership.objects.filter(
                organization_id=company, user__username='private-browser-1',
            ).update(active=active) == 1
        finally:
            connections.close_all()

    with browser_context(browser, base, accounts[0], service_workers='block') as context, \
         ThreadPoolExecutor(max_workers=1) as db:
        page = context.new_page()
        page.goto(f'{base}/?organization={company}#chat')
        page.get_by_role('button',name=re.compile('^Личные')).click()
        page.get_by_role('button',name=re.compile('Тестовый диспетчер')).click()
        chat = page.locator('.private-chat')
        history = chat.get_by_text('Проверка вложения',exact=True)
        expect(history).to_be_visible()
        opened_url = page.url
        endpoint = re.compile(r'/api/chat-private/\d+/$')
        def dialog_response(response):
            return response.request.method == 'GET' and bool(endpoint.search(response.url))
        try:
            db.submit(change_peer_access,False).result()
            with page.expect_response(lambda response: dialog_response(response) and response.status == 404,
                                      timeout=12000):
                page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(history).to_have_count(0)
            expect(chat.get_by_role('textbox',name='Личное сообщение')).to_have_count(0)
            db.submit(change_peer_access,True).result()
            with page.expect_response(lambda response: dialog_response(response) and response.ok,
                                      timeout=12000):
                page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(history).to_have_count(1)
            expect(chat.get_by_role('textbox',name='Личное сообщение')).to_be_visible()
            assert page.url == opened_url
        finally:
            db.submit(change_peer_access,True).result()
        print('PWA: active peer membership restored, private history reloads without leaving the dialog')


def exercise_delayed_search_denial(browser, base, company, accounts):
    with browser_context(browser, base, accounts[0], service_workers='block') as context:
        page = context.new_page()
        page.goto(f'{base}/?organization={company}#chat')
        page.get_by_role('button',name=re.compile('^Личные')).click()
        page.get_by_role('button',name=re.compile('Тестовый диспетчер')).click()
        chat = page.locator('.private-chat')
        composer = chat.get_by_role('textbox',name='Личное сообщение')
        expect(composer).to_be_visible()
        held = []
        meta = []
        hold_meta = False

        def search_route(route):
            if route.request.post_data_json.get('before'):
                held.append(route)
                return
            route.fulfill(json={'messages':[], 'next_before':42})

        def meta_route(route):
            if hold_meta:
                meta.append(route)
            else:
                route.continue_()

        page.route(re.compile(r'/api/chat-private/\d+/search/$'),search_route)
        page.route(re.compile(r'/api/chat-private/\d+/$'),meta_route)
        chat.get_by_role('button',name='Поиск по личному диалогу').click()
        query = chat.get_by_role('textbox',name='Текст для поиска')
        query.fill('Исходный поиск')
        older = chat.get_by_role('button',name='Предыдущие результаты')
        expect(older).to_be_enabled()
        with page.expect_request(lambda request: request.method == 'POST' and
                                 request.url.endswith('/search/') and
                                 request.post_data_json.get('before') == 42):
            older.click()
        expect(older).to_be_disabled()
        hold_meta = True
        try:
            with page.expect_response(lambda response: response.request.method == 'POST' and
                                      response.url.endswith('/search/') and
                                      response.request.post_data_json.get('query') == 'Другой поиск'):
                query.fill('Другой поиск')
            assert len(held) == 1
            held.pop().fulfill(status=403,json={'detail':'Тестовый отказ запоздалой страницы поиска'})
            expect(chat.get_by_role('alert')).to_contain_text('Тестовый отказ запоздалой страницы поиска')
            expect(composer).to_have_count(0)
            expect(query).to_have_count(0)
        finally:
            hold_meta = False
            for route in [*held,*meta]:
                route.continue_()
        print('PWA: denial from held search page clears dialog after query changes')


def exercise_home_navigation(browser, base, company, accounts):
    for width in (320, 390):
        with browser_context(browser, base, accounts[0]) as context:
            page = context.new_page()
            page.set_viewport_size({'width':width, 'height':844})
            def controls(back_name):
                home = page.get_by_role('button', name='Домой', exact=True)
                back = page.get_by_role('button', name=back_name, exact=True)
                expect(home).to_be_visible()
                expect(back).to_be_visible()
                h, b = home.bounding_box(), back.bounding_box()
                assert b['x'] + b['width'] <= h['x'] or h['x'] + h['width'] <= b['x']
                assert h['x'] >= 0 and h['x'] + h['width'] <= width
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                return home
            for section in ('chat', 'commissioning-chat'):
                url = f'{base}/?organization={company}#{section}'
                page.goto(url)
                expect(page.get_by_role('button', name='Домой', exact=True)).to_be_visible()
                page.get_by_role('button', name=re.compile('^Личные')).click()
                list_url = page.url
                controls('В общий чат').click()
                expect(page.locator('.home-workspace')).to_be_visible()
                page.goto(list_url)
                page.get_by_role('button',name='Написать').click()
                page.get_by_role('dialog',name='Новый личный диалог').get_by_role(
                    'button',name=re.compile('Тестовый диспетчер')).click()
                expect(page.get_by_role('textbox',name='Личное сообщение')).to_be_visible()
                direct = page.url
                page.goto(direct)  # Same deep-link entry as a private-chat push.
                controls('К личным чатам')
                page.get_by_role('button',name='К личным чатам',exact=True).click()
                expect(page.get_by_role('heading',name='Личные чаты',exact=True)).to_be_visible()
                page.goto(direct)
                home = controls('К личным чатам')
                composer = page.get_by_role('textbox',name='Личное сообщение')
                composer.fill('Несохранённый черновик')
                page.once('dialog', lambda dialog: dialog.dismiss())
                home.click()
                expect(composer).to_have_value('Несохранённый черновик')
                composer.clear()
                home.click()
                expect(page.locator('.home-workspace')).to_be_visible()


def exercise_presence(browser, base, company, accounts):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    from django.contrib.auth import get_user_model
    from django.db import connections
    from django.utils import timezone
    from core.models import MemberPresence, Membership

    def db_fixture(operation):
        # Playwright's sync API owns a running event loop on this thread.
        def run():
            try:
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(run).result()

    # A worker can take ownership of fetches and bypass page routing. This
    # fixture controls HTTP ordering; the other chat tests leave SW enabled.
    with browser_context(browser, base, accounts[0], service_workers='block') as a, \
         browser_context(browser, base, accounts[1], service_workers='block') as b:
        watcher=a.new_page(); colleague=b.new_page()
        for client in (watcher,colleague):
            client.add_init_script("""window.__presenceHidden=false;
                Object.defineProperty(document,'visibilityState',{get:()=>window.__presenceHidden?'hidden':'visible'});
                window.__presenceClockOffset=0;
                const actualPerformanceNow=performance.now.bind(performance);
                Object.defineProperty(performance,'now',{value:()=>actualPerformanceNow()+window.__presenceClockOffset});""")
        def pulse(response):
            return response.url.endswith('/api/presence/') and response.request.method=='POST'
        with colleague.expect_response(pulse) as first:
            colleague.goto(f'{base}/?organization={company}#home')
        assert first.value.ok
        with watcher.expect_response(pulse) as directory:
            watcher.goto(f'{base}/?organization={company}#chat')
        assert directory.value.ok
        watcher.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        people=watcher.get_by_role('dialog',name='Сотрудники с доступом')
        label=people.get_by_text('Тестовый диспетчер с очень длинным именем').locator('..').locator('.presence-mark')
        expect(label).to_have_text('● В сети')
        people.get_by_role('button',name='Закрыть',exact=True).click()
        expect(people).to_have_count(0)
        def request_for(scope):
            return lambda req: (req.url.endswith('/api/presence/') and req.method=='POST'
                                and req.post_data_json.get('scope')==scope)
        with watcher.expect_response(lambda res: request_for('self')(res.request)) as home_pulse:
            watcher.evaluate("location.hash='#home'")
        assert home_pulse.value.ok
        expect(watcher.get_by_role('heading',name='Заявки за сегодня',exact=True)).to_be_visible()
        held=[]
        def hold_revalidation(route):
            if request_for('operations')(route.request):held.append(route)
            else:route.continue_()
        watcher.route('**/api/presence/',hold_revalidation)
        with watcher.expect_request(request_for('operations'),timeout=5000) as chat_request:
            watcher.evaluate("location.hash='#chat'")
        # Request and route callbacks are independent browser protocol events.
        for _ in range(20):
            if held:break
            watcher.wait_for_timeout(25)
        assert len(held)==1 and held[0].request.url==chat_request.value.url, 'The returning chat request must be held before sampling the UI'
        watcher.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        expect(people).to_be_visible()
        expect(label).to_have_count(0)
        with watcher.expect_response(pulse) as failed:
            held[0].fulfill(status=503,json={'detail':'Temporary synthetic failure'})
        assert failed.value.status==503
        expect(label).to_have_count(0)
        watcher.unroute('**/api/presence/',hold_revalidation)
        with watcher.expect_response(pulse) as revalidated:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert revalidated.value.ok
        expect(label).to_have_text('● В сети')
        local_requests=[]
        watcher.on('request',lambda r: local_requests.append(r.url) if r.url.endswith('/api/presence/') else None)
        watcher.evaluate("window.__presenceClockOffset=125000")
        expect(label).to_have_text('Был 2 мин назад',timeout=12000)
        assert not local_requests,local_requests
        watcher.evaluate("window.__presenceClockOffset=0")
        received=[]
        colleague.on('request',lambda r: received.append(r.url) if r.url.endswith('/api/presence/') else None)
        colleague.evaluate("""window.__presenceHidden=true;
            document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('online'));""")
        colleague.wait_for_timeout(350)
        assert not received
        updated=db_fixture(lambda: MemberPresence.objects.filter(member__user__username='private-browser-1').update(
            last_seen=timezone.now()-timedelta(seconds=125)))
        assert updated==1
        with watcher.expect_response(pulse) as aged:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert aged.value.ok
        expect(label).to_have_text('Был 2 мин назад')
        with colleague.expect_response(pulse) as returned:
            colleague.evaluate("window.__presenceHidden=false;document.dispatchEvent(new Event('visibilitychange'));")
        assert returned.value.ok
        with watcher.expect_response(pulse) as fresh:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert fresh.value.ok
        expect(label).to_have_text('● В сети')
        def create_unseen_staff():
            never=get_user_model().objects.create_user('never-present-'+uuid4().hex,first_name='Сотрудник без сигнала')
            Membership.objects.create(user=never,organization_id=company,role='DISPATCHER')
            return never.pk
        never_id=db_fixture(create_unseen_staff)
        try:
            with watcher.expect_response(pulse) as staff:
                watcher.goto(f'{base}/?organization={company}#technicians')
            assert staff.value.ok
            row=watcher.locator('.mech-person').filter(has_text='Сотрудник без сигнала')
            expect(row.locator('.presence-mark')).to_have_text('Нет данных')
        finally:
            db_fixture(lambda: get_user_model().objects.filter(pk=never_id).delete())
        print('PWA presence: two sessions, real respondent, no background heartbeat, expired, restored and unknown staff')


def exercise_owner_migration_ui(browser, base, company, owner_cookie, staff_cookie):
    from pathlib import Path
    installed=(ROOT/'deploy/offline/release-version.txt').read_text().strip()
    major, minor, patch_version=map(int,installed.split('.'))
    target=f'{major}.{minor}.{patch_version+1}'
    token='a'*64
    calls=[]
    mode={'state':'migration_approval','challenge':'','post':'network-error','request_id':1,'observed':None}

    def state(route):
        if route.request.method=='GET':
            return route.fulfill(json={'installed':installed,'pending':None,'request_state':mode['observed'],'host':{
                'target':target,'state':mode['state'],'reachable':True,'request_id':mode['request_id'],
                'migration_challenge':mode['challenge'],'auto_enabled':False
            }})
        calls.append(route.request.post_data_json)
        if mode['post']=='network-error':
            return route.abort('failed')
        if mode['post']!='queued':mode.update(state='installing',challenge='',request_id=2)
        return route.fulfill(status=202,json={'request_id':2})

    path=f'{base}/?organization={company}#settings/application'
    with browser_context(browser,base,staff_cookie,service_workers='block') as context:
        page=context.new_page()
        page.route(re.compile(r'/api/updates/system/(?:\?.*)?$'),state)
        page.goto(path)
        expect(page.get_by_text('Обновлением всей системы управляет владелец сервера.',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='Подтвердить изменение базы',exact=True)).to_have_count(0)
    with browser_context(browser,base,owner_cookie,service_workers='block') as context:
        page=context.new_page()
        page.route(re.compile(r'/api/updates/system/(?:\?.*)?$'),state)
        page.goto(path)
        button=page.get_by_role('button',name='Подтвердить изменение базы',exact=True)
        expect(page.get_by_text('Изменение базы: требуется подтверждение через терминал',exact=True)).to_be_visible()
        expect(button).to_have_count(0)
        mode['challenge']=token
        page.reload()
        expect(button).to_be_enabled()
        prompts=[]
        def cancel(dialog):
            prompts.append(dialog.message)
            dialog.dismiss()
        page.once('dialog',cancel)
        button.click()
        assert len(prompts)==1 and target in prompts[0] and 'базы' in prompts[0]
        assert not calls
        page.once('dialog',lambda dialog:dialog.accept())
        with page.expect_event('requestfailed',lambda req:req.method=='POST' and req.url.endswith('/api/updates/system/')):
            button.click()
        alert=page.locator('.update-layout [role=alert]')
        expect(alert).to_be_visible()
        with page.expect_response(lambda res:res.request.method=='GET' and '/api/updates/system/' in res.url,timeout=8000):
            pass  # the real five-second successful status poll must not clear POST error
        expect(alert).to_be_visible()
        expect(button).to_be_enabled()
        assert calls==[{'action':'confirm_migration','target':target,'challenge':token}]
        mode['post']='confirmed'
        page.once('dialog',lambda dialog:dialog.accept())
        with page.expect_response(lambda res:res.request.method=='POST' and res.url.endswith('/api/updates/system/')) as posted:
            button.click()
        assert posted.value.status==202
        expect(page.get_by_role('button',name='Проверить обновления',exact=True)).to_be_disabled()
        expect(button).to_have_count(0)
        assert calls==[{'action':'confirm_migration','target':target,'challenge':token}]*2
        mode.update(state='migration_approval',challenge=token,post='queued',request_id=1,observed='pending')
        page.reload()
        expect(button).to_be_enabled()
        page.once('dialog',lambda dialog:dialog.accept())
        button.click()
        check=page.get_by_role('button',name='Проверить обновления',exact=True)
        expect(check).to_be_disabled()
        expect(page.get_by_text('Запрос отправлен',exact=True)).to_be_visible()
        mode.update(state='deferred',challenge='',observed='expired')
        expect(page.get_by_text('Служба не приняла запрос в срок. Проверьте обновления заново.',exact=True)).to_be_visible(timeout=9000)
        expect(check).to_be_enabled()
        assert len(calls)==3  # timed-out request did not retry automatically
    print('Owner migration settings PWA: legacy fallback, owner only, cancel, network error and in-progress')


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
        owner = get_user_model().objects.create_superuser('synthetic-update-owner', password='synthetic-only')
        Membership.objects.create(user=owner,organization=company,role='ADMIN')
        owner_client=Client();owner_client.force_login(owner)
        owner_cookie=owner_client.cookies['sessionid'].value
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
                        exercise_access_restoration(browser,base,company.pk,cookies)
                        exercise_delayed_search_denial(browser,base,company.pk,cookies)
                        exercise_catch_up(browser,base,company.pk,cookies)
                        exercise_nonblocking_receipts(browser,base,company.pk,cookies)
                        exercise_home_navigation(browser,base,company.pk,cookies)
                        exercise_presence(browser,base,company.pk,cookies)
                        exercise_owner_migration_ui(browser,base,company.pk,owner_cookie,cookies[0])
                    finally:
                        browser.close()
                    browser = playwright.webkit.launch()
                    try:
                        exercise_access_restoration(browser,base,company.pk,cookies)
                        exercise_delayed_search_denial(browser,base,company.pk,cookies)
                        exercise_home_navigation(browser,base,company.pk,cookies)
                        exercise_presence(browser,base,company.pk,cookies)
                        exercise_owner_migration_ui(browser,base,company.pk,owner_cookie,cookies[0])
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
),hold)
        viewport=page.locator('.private-chat .messenger-scroll')
        viewport.evaluate("(el)=>{el.scrollTop=0;el.dispatchEvent(new Event('scroll'));}")
        top=viewport.evaluate('(el)=>el.scrollTop')
        db.submit(append,'Свежий входящий при старой квитанции').result()
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.get_by_text('Свежий входящий при старой квитанции',exact=True)).to_have_count(1)
        assert len(held)==1
        db.submit(append,'Второй входящий до ответа квитанции').result()
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.get_by_text('Второй входящий до ответа квитанции',exact=True)).to_have_count(1)
        assert len(held)==1
        assert viewport.evaluate('(el)=>el.scrollTop')==top
        held[0].continue_()
        print('PWA: inflight read receipt does not block arrivals or scroll the older history')


def exercise_access_restoration(browser, base, company, accounts):
    from django.db import connections
    from core.models import Membership

    def change_peer_access(active):
        try:
            assert Membership.objects.filter(
                organization_id=company, user__username='private-browser-1',
            ).update(active=active) == 1
        finally:
            connections.close_all()

    with browser_context(browser, base, accounts[0], service_workers='block') as context, \
         ThreadPoolExecutor(max_workers=1) as db:
        page = context.new_page()
        page.goto(f'{base}/?organization={company}#chat')
        page.get_by_role('button',name=re.compile('^Личные')).click()
        page.get_by_role('button',name=re.compile('Тестовый диспетчер')).click()
        chat = page.locator('.private-chat')
        history = chat.get_by_text('Проверка вложения',exact=True)
        expect(history).to_be_visible()
        opened_url = page.url
        endpoint = re.compile(r'/api/chat-private/\d+/$')
        def dialog_response(response):
            return response.request.method == 'GET' and bool(endpoint.search(response.url))
        try:
            db.submit(change_peer_access,False).result()
            with page.expect_response(lambda response: dialog_response(response) and response.status == 404,
                                      timeout=12000):
                page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(history).to_have_count(0)
            expect(chat.get_by_role('textbox',name='Личное сообщение')).to_have_count(0)
            db.submit(change_peer_access,True).result()
            with page.expect_response(lambda response: dialog_response(response) and response.ok,
                                      timeout=12000):
                page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(history).to_have_count(1)
            expect(chat.get_by_role('textbox',name='Личное сообщение')).to_be_visible()
            assert page.url == opened_url
        finally:
            db.submit(change_peer_access,True).result()
        print('PWA: active peer membership restored, private history reloads without leaving the dialog')


def exercise_delayed_search_denial(browser, base, company, accounts):
    with browser_context(browser, base, accounts[0], service_workers='block') as context:
        page = context.new_page()
        page.goto(f'{base}/?organization={company}#chat')
        page.get_by_role('button',name=re.compile('^Личные')).click()
        page.get_by_role('button',name=re.compile('Тестовый диспетчер')).click()
        chat = page.locator('.private-chat')
        composer = chat.get_by_role('textbox',name='Личное сообщение')
        expect(composer).to_be_visible()
        held = []
        meta = []
        hold_meta = False

        def search_route(route):
            if route.request.post_data_json.get('before'):
                held.append(route)
                return
            route.fulfill(json={'messages':[], 'next_before':42})

        def meta_route(route):
            if hold_meta:
                meta.append(route)
            else:
                route.continue_()

        page.route(re.compile(r'/api/chat-private/\d+/search/$'),search_route)
        page.route(re.compile(r'/api/chat-private/\d+/$'),meta_route)
        chat.get_by_role('button',name='Поиск по личному диалогу').click()
        query = chat.get_by_role('textbox',name='Текст для поиска')
        query.fill('Исходный поиск')
        older = chat.get_by_role('button',name='Предыдущие результаты')
        expect(older).to_be_enabled()
        with page.expect_request(lambda request: request.method == 'POST' and
                                 request.url.endswith('/search/') and
                                 request.post_data_json.get('before') == 42):
            older.click()
        expect(older).to_be_disabled()
        hold_meta = True
        try:
            with page.expect_response(lambda response: response.request.method == 'POST' and
                                      response.url.endswith('/search/') and
                                      response.request.post_data_json.get('query') == 'Другой поиск'):
                query.fill('Другой поиск')
            assert len(held) == 1
            held.pop().fulfill(status=403,json={'detail':'Тестовый отказ запоздалой страницы поиска'})
            expect(chat.get_by_role('alert')).to_contain_text('Тестовый отказ запоздалой страницы поиска')
            expect(composer).to_have_count(0)
            expect(query).to_have_count(0)
        finally:
            hold_meta = False
            for route in [*held,*meta]:
                route.continue_()
        print('PWA: denial from held search page clears dialog after query changes')


def exercise_home_navigation(browser, base, company, accounts):
    for width in (320, 390):
        with browser_context(browser, base, accounts[0]) as context:
            page = context.new_page()
            page.set_viewport_size({'width':width, 'height':844})
            def controls(back_name):
                home = page.get_by_role('button', name='Домой', exact=True)
                back = page.get_by_role('button', name=back_name, exact=True)
                expect(home).to_be_visible()
                expect(back).to_be_visible()
                h, b = home.bounding_box(), back.bounding_box()
                assert b['x'] + b['width'] <= h['x'] or h['x'] + h['width'] <= b['x']
                assert h['x'] >= 0 and h['x'] + h['width'] <= width
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                return home
            for section in ('chat', 'commissioning-chat'):
                url = f'{base}/?organization={company}#{section}'
                page.goto(url)
                expect(page.get_by_role('button', name='Домой', exact=True)).to_be_visible()
                page.get_by_role('button', name=re.compile('^Личные')).click()
                list_url = page.url
                controls('В общий чат').click()
                expect(page.locator('.home-workspace')).to_be_visible()
                page.goto(list_url)
                page.get_by_role('button',name='Написать').click()
                page.get_by_role('dialog',name='Новый личный диалог').get_by_role(
                    'button',name=re.compile('Тестовый диспетчер')).click()
                expect(page.get_by_role('textbox',name='Личное сообщение')).to_be_visible()
                direct = page.url
                page.goto(direct)  # Same deep-link entry as a private-chat push.
                controls('К личным чатам')
                page.get_by_role('button',name='К личным чатам',exact=True).click()
                expect(page.get_by_role('heading',name='Личные чаты',exact=True)).to_be_visible()
                page.goto(direct)
                home = controls('К личным чатам')
                composer = page.get_by_role('textbox',name='Личное сообщение')
                composer.fill('Несохранённый черновик')
                page.once('dialog', lambda dialog: dialog.dismiss())
                home.click()
                expect(composer).to_have_value('Несохранённый черновик')
                composer.clear()
                home.click()
                expect(page.locator('.home-workspace')).to_be_visible()


def exercise_presence(browser, base, company, accounts):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    from django.contrib.auth import get_user_model
    from django.db import connections
    from django.utils import timezone
    from core.models import MemberPresence, Membership

    def db_fixture(operation):
        # Playwright's sync API owns a running event loop on this thread.
        def run():
            try:
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(run).result()

    # A worker can take ownership of fetches and bypass page routing. This
    # fixture controls HTTP ordering; the other chat tests leave SW enabled.
    with browser_context(browser, base, accounts[0], service_workers='block') as a, \
         browser_context(browser, base, accounts[1], service_workers='block') as b:
        watcher=a.new_page(); colleague=b.new_page()
        for client in (watcher,colleague):
            client.add_init_script("""window.__presenceHidden=false;
                Object.defineProperty(document,'visibilityState',{get:()=>window.__presenceHidden?'hidden':'visible'});
                window.__presenceClockOffset=0;
                const actualPerformanceNow=performance.now.bind(performance);
                Object.defineProperty(performance,'now',{value:()=>actualPerformanceNow()+window.__presenceClockOffset});""")
        def pulse(response):
            return response.url.endswith('/api/presence/') and response.request.method=='POST'
        with colleague.expect_response(pulse) as first:
            colleague.goto(f'{base}/?organization={company}#home')
        assert first.value.ok
        with watcher.expect_response(pulse) as directory:
            watcher.goto(f'{base}/?organization={company}#chat')
        assert directory.value.ok
        watcher.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        people=watcher.get_by_role('dialog',name='Сотрудники с доступом')
        label=people.get_by_text('Тестовый диспетчер с очень длинным именем').locator('..').locator('.presence-mark')
        expect(label).to_have_text('● В сети')
        people.get_by_role('button',name='Закрыть',exact=True).click()
        expect(people).to_have_count(0)
        def request_for(scope):
            return lambda req: (req.url.endswith('/api/presence/') and req.method=='POST'
                                and req.post_data_json.get('scope')==scope)
        with watcher.expect_response(lambda res: request_for('self')(res.request)) as home_pulse:
            watcher.evaluate("location.hash='#home'")
        assert home_pulse.value.ok
        expect(watcher.get_by_role('heading',name='Заявки за сегодня',exact=True)).to_be_visible()
        held=[]
        def hold_revalidation(route):
            if request_for('operations')(route.request):held.append(route)
            else:route.continue_()
        watcher.route('**/api/presence/',hold_revalidation)
        with watcher.expect_request(request_for('operations'),timeout=5000) as chat_request:
            watcher.evaluate("location.hash='#chat'")
        # Request and route callbacks are independent browser protocol events.
        for _ in range(20):
            if held:break
            watcher.wait_for_timeout(25)
        assert len(held)==1 and held[0].request.url==chat_request.value.url, 'The returning chat request must be held before sampling the UI'
        watcher.get_by_role('button',name='Сотрудники с доступом к общему чату').click()
        expect(people).to_be_visible()
        expect(label).to_have_count(0)
        with watcher.expect_response(pulse) as failed:
            held[0].fulfill(status=503,json={'detail':'Temporary synthetic failure'})
        assert failed.value.status==503
        expect(label).to_have_count(0)
        watcher.unroute('**/api/presence/',hold_revalidation)
        with watcher.expect_response(pulse) as revalidated:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert revalidated.value.ok
        expect(label).to_have_text('● В сети')
        local_requests=[]
        watcher.on('request',lambda r: local_requests.append(r.url) if r.url.endswith('/api/presence/') else None)
        watcher.evaluate("window.__presenceClockOffset=125000")
        expect(label).to_have_text('Был 2 мин назад',timeout=12000)
        assert not local_requests,local_requests
        watcher.evaluate("window.__presenceClockOffset=0")
        received=[]
        colleague.on('request',lambda r: received.append(r.url) if r.url.endswith('/api/presence/') else None)
        colleague.evaluate("""window.__presenceHidden=true;
            document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('online'));""")
        colleague.wait_for_timeout(350)
        assert not received
        updated=db_fixture(lambda: MemberPresence.objects.filter(member__user__username='private-browser-1').update(
            last_seen=timezone.now()-timedelta(seconds=125)))
        assert updated==1
        with watcher.expect_response(pulse) as aged:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert aged.value.ok
        expect(label).to_have_text('Был 2 мин назад')
        with colleague.expect_response(pulse) as returned:
            colleague.evaluate("window.__presenceHidden=false;document.dispatchEvent(new Event('visibilitychange'));")
        assert returned.value.ok
        with watcher.expect_response(pulse) as fresh:
            watcher.evaluate("window.dispatchEvent(new Event('online'))")
        assert fresh.value.ok
        expect(label).to_have_text('● В сети')
        def create_unseen_staff():
            never=get_user_model().objects.create_user('never-present-'+uuid4().hex,first_name='Сотрудник без сигнала')
            Membership.objects.create(user=never,organization_id=company,role='DISPATCHER')
            return never.pk
        never_id=db_fixture(create_unseen_staff)
        try:
            with watcher.expect_response(pulse) as staff:
                watcher.goto(f'{base}/?organization={company}#technicians')
            assert staff.value.ok
            row=watcher.locator('.mech-person').filter(has_text='Сотрудник без сигнала')
            expect(row.locator('.presence-mark')).to_have_text('Нет данных')
        finally:
            db_fixture(lambda: get_user_model().objects.filter(pk=never_id).delete())
        print('PWA presence: two sessions, real respondent, no background heartbeat, expired, restored and unknown staff')


def exercise_owner_migration_ui(browser, base, company, owner_cookie, staff_cookie):
    from pathlib import Path
    installed=(ROOT/'deploy/offline/release-version.txt').read_text().strip()
    major, minor, patch_version=map(int,installed.split('.'))
    target=f'{major}.{minor}.{patch_version+1}'
    token='a'*64
    calls=[]
    mode={'state':'migration_approval','challenge':'','post':'network-error','request_id':1,'observed':None}

    def state(route):
        if route.request.method=='GET':
            return route.fulfill(json={'installed':installed,'pending':None,'request_state':mode['observed'],'host':{
                'target':target,'state':mode['state'],'reachable':True,'request_id':mode['request_id'],
                'migration_challenge':mode['challenge'],'auto_enabled':False
            }})
        calls.append(route.request.post_data_json)
        if mode['post']=='network-error':
            return route.abort('failed')
        if mode['post']!='queued':mode.update(state='installing',challenge='',request_id=2)
        return route.fulfill(status=202,json={'request_id':2})

    path=f'{base}/?organization={company}#settings/application'
    with browser_context(browser,base,staff_cookie,service_workers='block') as context:
        page=context.new_page()
        page.route(re.compile(r'/api/updates/system/(?:\?.*)?$'),state)
        page.goto(path)
        expect(page.get_by_text('Обновлением всей системы управляет владелец сервера.',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='Подтвердить изменение базы',exact=True)).to_have_count(0)
    with browser_context(browser,base,owner_cookie,service_workers='block') as context:
        page=context.new_page()
        page.route(re.compile(r'/api/updates/system/(?:\?.*)?$'),state)
        page.goto(path)
        button=page.get_by_role('button',name='Подтвердить изменение базы',exact=True)
        expect(page.get_by_text('Изменение базы: требуется подтверждение через терминал',exact=True)).to_be_visible()
        expect(button).to_have_count(0)
        mode['challenge']=token
        page.reload()
        expect(button).to_be_enabled()
        prompts=[]
        def cancel(dialog):
            prompts.append(dialog.message)
            dialog.dismiss()
        page.once('dialog',cancel)
        button.click()
        assert len(prompts)==1 and target in prompts[0] and 'базы' in prompts[0]
        assert not calls
        page.once('dialog',lambda dialog:dialog.accept())
        with page.expect_event('requestfailed',lambda req:req.method=='POST' and req.url.endswith('/api/updates/system/')):
            button.click()
        alert=page.locator('.update-layout [role=alert]')
        expect(alert).to_be_visible()
        with page.expect_response(lambda res:res.request.method=='GET' and '/api/updates/system/' in res.url,timeout=8000):
            pass  # the real five-second successful status poll must not clear POST error
        expect(alert).to_be_visible()
        expect(button).to_be_enabled()
        assert calls==[{'action':'confirm_migration','target':target,'challenge':token}]
        mode['post']='confirmed'
        page.once('dialog',lambda dialog:dialog.accept())
        with page.expect_response(lambda res:res.request.method=='POST' and res.url.endswith('/api/updates/system/')) as posted:
            button.click()
        assert posted.value.status==202
        expect(page.get_by_role('button',name='Проверить обновления',exact=True)).to_be_disabled()
        expect(button).to_have_count(0)
        assert calls==[{'action':'confirm_migration','target':target,'challenge':token}]*2
        mode.update(state='migration_approval',challenge=token,post='queued',request_id=1,observed='pending')
        page.reload()
        expect(button).to_be_enabled()
        page.once('dialog',lambda dialog:dialog.accept())
        button.click()
        check=page.get_by_role('button',name='Проверить обновления',exact=True)
        expect(check).to_be_disabled()
        expect(page.get_by_text('Запрос отправлен',exact=True)).to_be_visible()
        mode.update(state='deferred',challenge='',observed='expired')
        expect(page.get_by_text('Служба не приняла запрос в срок. Проверьте обновления заново.',exact=True)).to_be_visible(timeout=9000)
        expect(check).to_be_enabled()
        assert len(calls)==3  # timed-out request did not retry automatically
    print('Owner migration settings PWA: legacy fallback, owner only, cancel, network error and in-progress')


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
        owner = get_user_model().objects.create_superuser('synthetic-update-owner', password='synthetic-only')
        Membership.objects.create(user=owner,organization=company,role='ADMIN')
        owner_client=Client();owner_client.force_login(owner)
        owner_cookie=owner_client.cookies['sessionid'].value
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
                        exercise_access_restoration(browser,base,company.pk,cookies)
                        exercise_delayed_search_denial(browser,base,company.pk,cookies)
                        exercise_catch_up(browser,base,company.pk,cookies)
                        exercise_home_navigation(browser,base,company.pk,cookies)
                        exercise_presence(browser,base,company.pk,cookies)
                        exercise_owner_migration_ui(browser,base,company.pk,owner_cookie,cookies[0])
                    finally:
                        browser.close()
                    browser = playwright.webkit.launch()
                    try:
                        exercise_access_restoration(browser,base,company.pk,cookies)
                        exercise_delayed_search_denial(browser,base,company.pk,cookies)
                        exercise_home_navigation(browser,base,company.pk,cookies)
                        exercise_presence(browser,base,company.pk,cookies)
                        exercise_owner_migration_ui(browser,base,company.pk,owner_cookie,cookies[0])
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
