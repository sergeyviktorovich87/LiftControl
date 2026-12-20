"""Daily home, old work, responsive blocks and admin-only organization settings."""
import asyncio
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


async def verify(company,sessions,accepted_time):
    from playwright.async_api import async_playwright,expect
    async with async_playwright() as p:
        engines=[('chromium',p.chromium,{'executable_path':os.environ['LIFTCONTROL_CHROMIUM_PATH']} if os.getenv('LIFTCONTROL_CHROMIUM_PATH') else {})]
        if os.getenv('LIFTCONTROL_TEST_WEBKIT')=='1':engines.append(('webkit',p.webkit,{}))
        for engine_name,engine,options in engines:
            browser=await engine.launch(headless=True,**options)
            for width in ([320,390,1440] if engine_name=='chromium' else [390]):
                # Service workers can bypass page.route even for same-origin API fetches.
                context=await browser.new_context(viewport={'width':width,'height':920},service_workers='block')
                await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
                page=await context.new_page();errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                if width==390:
                    # Model an app opened from its home-screen icon; keep API
                    # fixtures independent of actual OS PWA installation.
                    await page.add_init_script("""Object.defineProperty(navigator,'standalone',{value:true});
                        localStorage.setItem('liftcontrol-whats-new:0.13.113','1');""")
                    await page.goto(f'{ORIGIN}/?organization={company}#home')
                    changes=page.get_by_role('dialog',name='Что нового',exact=True)
                    await expect(changes).to_be_visible()
                    await expect(changes.locator('li').first).to_be_visible()
                    await expect(changes.get_by_text('В фоне обновляются данные открытого раздела',exact=False).first).to_be_visible()
                    second=await context.new_page()
                    await second.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
                    await second.goto(f'{ORIGIN}/?organization={company}#home')
                    await expect(second.get_by_role('heading',name='Заявки за сегодня',exact=True)).to_be_visible()
                    await expect(second.get_by_role('dialog',name='Что нового',exact=True)).to_have_count(0)
                    await second.close()
                    await page.bring_to_front()
                    await changes.get_by_role('button',name='Понятно',exact=True).click()
                    await expect(changes).to_have_count(0)
                    assert await page.evaluate("Object.keys(localStorage).some(key=>key.startsWith('liftcontrol-whats-new:'))")
                await page.goto(f'{ORIGIN}/?organization={company}#home')
                await expect(page.get_by_role('dialog',name='Что нового',exact=True)).to_have_count(0)
                await expect(page.get_by_role('heading',name='Заявки за сегодня',exact=True)).to_be_visible()
                await expect(page.locator('.daily-list-title p')).to_contain_text('Рабочий день организации с ')
                await expect(page.locator('.daily-list-title p')).to_contain_text('07:45')
                await expect(page.locator('.daily-ticket')).to_have_count(10)
                duty=page.get_by_role('button',name='Дежурный: Проверочный механик',exact=True)
                await expect(duty.locator('.topbar-duty-avatar')).to_have_text('ПМ')
                await expect(duty.locator('.duty-acceptance.accepted time')).to_have_text('Принята в '+accepted_time)
                if width<=760:
                    assert (await duty.bounding_box())['y'] > (await page.locator('.topbar-organization').bounding_box())['y']
                await expect(page.locator('.daily-interventions')).to_have_count(0)
                await expect(page.get_by_role('searchbox')).to_have_count(0)
                await expect(page.locator('.home-ticket-day h3 time')).to_have_count(1)
                first=page.locator('.daily-ticket').first
                await expect(first.locator('.home-ticket-day-number b')).to_have_text('12')
                await expect(first.locator('.home-ticket-id b')).to_contain_text('№')
                await expect(first.locator('.home-ticket-place')).to_have_text('Подъезд 2')
                await expect(first.locator('.badge')).to_have_text('Лифт в ремонте')
                await expect(page.get_by_role('button',name='Все',exact=True)).to_have_attribute('aria-pressed','true')
                if width==390:
                    # The background Home refresh must not download unrelated
                    # sections, replace an open draft or hide an incoming alarm.
                    inactive_paths=('/api/documents/','/api/parts/','/api/maintenance/')
                    inactive=[]
                    def unexpected_request(request):
                        if any(path in request.url for path in inactive_paths):inactive.append(request.url)
                    page.on('request',unexpected_request)
                    alarm=page.locator('.home-alarms')
                    counter=alarm.locator('strong')
                    await expect(counter).to_have_text(re.compile(r'^\s*[1-9][0-9]*\s*$'))
                    alarm_count=int(await counter.text_content())
                    await page.get_by_role('button',name='Новая заявка',exact=True).click()
                    draft=page.get_by_role('dialog',name='Новая заявка',exact=True)
                    description=draft.get_by_placeholder('Что произошло и что сообщил заявитель')
                    await description.fill('Черновик сохраняется при фоновом обновлении')
                    alarm_top=await alarm.evaluate('(el) => el.getBoundingClientRect().top + scrollY')
                    scroll_before=await page.evaluate('scrollY')
                    started=asyncio.Event()
                    release=asyncio.Event()
                    new_alarm=asyncio.Event()
                    async def delayed_alarm(route):
                        response=await route.fetch()
                        result=await response.json()
                        started.set()
                        await release.wait()
                        result['counts']['alarms']=alarm_count+1
                        await route.fulfill(response=response,json=result)
                        new_alarm.set()
                    feed=re.compile(r'/api/home/feed/\?')
                    await page.route(feed,delayed_alarm)
                    try:
                        await page.evaluate("window.dispatchEvent(new Event('focus'))")
                        await asyncio.wait_for(started.wait(),12)
                        await expect(description).to_have_value('Черновик сохраняется при фоновом обновлении')
                        assert await page.evaluate('scrollY')==scroll_before
                        assert await alarm.evaluate('(el) => el.getBoundingClientRect().top + scrollY')==alarm_top
                        release.set()
                        await asyncio.wait_for(new_alarm.wait(),12)
                        await expect(alarm.locator('strong')).to_have_text(str(alarm_count+1))
                        await expect(description).to_have_value('Черновик сохраняется при фоновом обновлении')
                        assert not inactive,inactive
                    finally:
                        release.set()
                        await page.unroute(feed,delayed_alarm)
                        page.remove_listener('request',unexpected_request)
                    page.once('dialog', lambda prompt:prompt.accept())
                    await draft.get_by_role('button',name='Закрыть',exact=True).click()
                    await expect(draft).to_have_count(0)
                    after_close_top=await alarm.evaluate('(el) => el.getBoundingClientRect().top + scrollY')
                    inactive.clear()
                    page.on('request',unexpected_request)
                    try:
                        async with page.expect_response(lambda r:'/api/home/feed/?' in r.url,timeout=12000):
                            await page.evaluate("window.dispatchEvent(new Event('focus'))")
                        await expect(counter).to_have_text(str(alarm_count))
                        assert not inactive,inactive
                        await expect(page.get_by_text('Не удалось обновить: Запчасти.',exact=True)).to_have_count(0)
                        await expect(page.get_by_role('button',name='Все',exact=True)).to_have_attribute('aria-pressed','true')
                        assert await alarm.evaluate('(el) => el.getBoundingClientRect().top + scrollY')==after_close_top
                    finally:
                        page.remove_listener('request',unexpected_request)
                    # Hold the filtered request while real cards and pagination
                    # stay matched. Supersede it with another filter and release
                    # it last: its response must not overwrite newer data.
                    slow_started=asyncio.Event()
                    release_slow=asyncio.Event()
                    slow_finished=asyncio.Event()
                    async def slow_open(route):
                        slow_started.set()
                        response=await route.fetch()
                        await release_slow.wait()
                        try:
                            await route.fulfill(response=response)
                        except Exception:
                            # The selected filter was superseded and aborted.
                            pass
                        finally:
                            slow_finished.set()
                    await page.route(re.compile(r'/api/home/feed/\?.*state=open'),slow_open)
                    try:
                        top=await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')
                        await page.get_by_role('button',name='Открытые',exact=True).click()
                        await asyncio.wait_for(slow_started.wait(),5)
                        await expect(page.get_by_text('Загрузка нового списка…')).to_be_visible()
                        await expect(page.locator('.daily-ticket')).to_have_count(10)
                        await expect(page.get_by_role('button',name='Все',exact=True)).to_have_attribute('aria-pressed','true')
                        assert await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')==top
                        await expect(page.locator('.home-alarms')).to_be_visible()
                        await page.get_by_role('button',name='Выполненные',exact=True).click()
                        await expect(page.locator('.daily-ticket')).to_have_count(1)
                        await expect(page.locator('.daily-ticket')).to_contain_text('Выполненная сегодня')
                        release_slow.set()
                        await asyncio.wait_for(slow_finished.wait(),5)
                        await expect(page.locator('.daily-ticket')).to_have_count(1)
                    finally:
                        release_slow.set()
                        await page.unroute(re.compile(r'/api/home/feed/\?.*state=open'),slow_open)
                    await page.get_by_role('button',name='Все',exact=True).click()
                    await expect(page.locator('.daily-ticket')).to_have_count(10)
                    empty_started=asyncio.Event()
                    release_empty=asyncio.Event()
                    empty_requests=0
                    report_error=False
                    async def empty_done(route):
                        nonlocal empty_requests
                        empty_requests+=1
                        response=await route.fetch()
                        result=await response.json()
                        result.update(count=0,results=[])
                        if report_error:
                            await route.fulfill(status=503,json={'detail':'Temporary failure'})
                            return
                        if empty_requests>1:
                            result['counts']['alarms']=7
                        if empty_requests>1:
                            empty_started.set()
                            await release_empty.wait()
                        try:
                            await route.fulfill(response=response,json=result)
                        except Exception:
                            pass
                    empty_pattern=re.compile(r'/api/home/feed/\?.*state=done')
                    await page.route(empty_pattern,empty_done)
                    try:
                        await page.get_by_role('button',name='Выполненные',exact=True).click()
                        empty=page.locator('.daily-list .home-empty')
                        await expect(empty).to_be_visible()
                        footer_top=await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')
                        await page.evaluate("window.dispatchEvent(new Event('focus'))")
                        await asyncio.wait_for(empty_started.wait(),5)
                        # A refresh of the current selection must stay quiet.
                        # Switching filters above still shows a loading state.
                        await expect(page.locator('.daily-list')).to_have_attribute('aria-busy','false')
                        await expect(page.get_by_text('Загрузка нового списка…')).to_have_count(0)
                        await expect(empty).to_be_visible()
                        assert await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')==footer_top
                        await expect(page.locator('.home-alarms')).to_be_visible()
                        release_empty.set()
                        await expect(page.locator('.daily-list')).to_have_attribute('aria-busy','false')
                        await expect(page.locator('.home-alarms strong')).to_have_text('7')
                        report_error=True
                        await page.evaluate("window.dispatchEvent(new Event('focus'))")
                        await expect(page.locator('.daily-feed-feedback [role=alert]')).to_be_visible()
                        await expect(empty).to_be_visible()
                        assert await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')==footer_top
                        report_error=False
                        await page.evaluate("window.dispatchEvent(new Event('focus'))")
                        await expect(page.locator('.daily-feed-feedback [role=alert]')).to_have_count(0)
                        await expect(empty).to_be_visible()
                        assert await page.locator('.home-list-footer').evaluate('(el) => el.getBoundingClientRect().top + scrollY')==footer_top
                    finally:
                        release_empty.set()
                        await page.unroute(empty_pattern,empty_done)
                    await page.get_by_role('button',name='Все',exact=True).click()
                    await expect(page.locator('.daily-ticket')).to_have_count(10)
                attention=page.get_by_role('region',name='Лифты с повторными заявками',exact=True)
                if width<=1050:await attention.locator('.daily-condition-heading').click()
                await attention.locator('.home-condition-row').first.click()
                history=page.get_by_role('dialog',name='Заявки по лифту за месяц',exact=True)
                await expect(history.get_by_text(re.compile(r'^Заявок: [0-9]+
                await page.get_by_role('button',name='Открытые',exact=True).click()
                await expect(page.locator('.daily-ticket').filter(has_text='Сегодня 10').locator('.badge')).to_have_text('Не принята')
                await expect(page.locator('.daily-ticket').filter(has_text='Выполненная сегодня')).to_have_count(0)
                await page.get_by_role('button',name='Выполненные',exact=True).click()
                await expect(page.locator('.daily-ticket')).to_have_count(1)
                await expect(page.locator('.daily-ticket')).to_contain_text('Выполненная сегодня')
                await page.get_by_role('button',name='Все',exact=True).click()
                await page.get_by_role('navigation',name='Страницы заявок').get_by_role('button',name='Далее').click()
                await expect(page.get_by_role('navigation',name='Страницы заявок')).to_contain_text('2 / 2')
                await page.get_by_role('button',name='Не закрыты с прошлых дней',exact=False).click()
                await expect(page.locator('.daily-ticket')).to_have_count(2)
                await expect(page.locator('.daily-ticket').filter(has_text='Ночное застревание')).to_be_visible()
                await expect(page.locator('.home-ticket-day h3 time')).to_have_count(2)
                repair=page.get_by_role('region',name='В ремонте',exact=True)
                if width<=1050:await repair.locator('.daily-condition-heading').click()
                await expect(repair).to_contain_text('Ждём плату')
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if width==1440:await page.get_by_role('button',name='Вернуться к заявкам за сегодня',exact=True).click()
                elif width==320:
                    await page.get_by_role('button',name='Открыть боковое меню',exact=True).click()
                    await page.locator('.sidebar nav').get_by_role('button',name='Главная',exact=True).click()
                else:await page.evaluate('history.back()')
                await expect(page.locator('.daily-ticket')).to_have_count(10)
                await page.evaluate('scrollTo(0,0)')
                await page.screenshot(path=f'/tmp/lift-home-daily-{engine_name}-{width}.png',full_page=True)
                assert not errors,errors
                await context.close()
            # Opening an alert must bypass What's New and recover from a
            # temporary failure even when the ticket is absent from the list.
            context=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
            await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
            page=await context.new_page()
            await page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
            attempts=0
            reload_started=False
            requests_after_reload=0
            refresh_during_lookup=asyncio.Event()
            lookup_in_flight=False
            async def ticket_list(route):
                if lookup_in_flight:refresh_during_lookup.set()
                await route.fulfill(json=[])
            async def fail_ticket_once(route):
                nonlocal attempts,lookup_in_flight,requests_after_reload
                if reload_started:
                    requests_after_reload+=1
                if 'ticket=1' not in route.request.frame.url:
                    # TicketWorkflow refreshes its detail immediately on mount.
                    await route.continue_()
                    return
                attempts+=1
                if attempts==1:
                    await route.fulfill(status=503,json={'detail':'Temporary failure'})
                elif attempts==2:
                    lookup_in_flight=True
                    try:
                        await asyncio.wait_for(refresh_during_lookup.wait(),13)
                        await asyncio.sleep(1)
                        await route.continue_()
                    finally:
                        lookup_in_flight=False
                else:
                    await route.continue_()
            await page.route('**/api/tickets/',ticket_list)
            await page.route('**/api/tickets/1/',fail_ticket_once)
            await page.goto(f'{ORIGIN}/?organization={company}&ticket=1#tickets')
            await expect(page.get_by_role('dialog',name='Заявка #1',exact=True)).to_be_visible(timeout=20000)
            await expect(page.get_by_role('dialog',name='Что нового',exact=True)).to_have_count(0)
            assert attempts>=2
            await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#tickets')
            ticket_dialog=page.get_by_role('dialog',name='Заявка #1',exact=True)
            await ticket_dialog.get_by_role('button',name='Закрыть',exact=True).click()
            await expect(ticket_dialog).to_have_count(0)
            reload_started=True
            await page.reload()
            await expect(page.get_by_role('heading',name='Заявки',exact=True)).to_be_visible()
            await expect(ticket_dialog).to_have_count(0)
            assert refresh_during_lookup.is_set()
            assert attempts==2 and requests_after_reload==0
            await page.get_by_role('button',name='Домой',exact=True).click()
            await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#home')
            await expect(page.get_by_role('button',name='Домой',exact=True)).to_have_count(0)
            await context.close()
            # Changing which endpoint loses access must work regardless of
            # arrival order, while a genuine transient 503 keeps the card.
            for denial_first in (False,True):
                revoked=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
                try:
                    await revoked.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
                    tab=await revoked.new_page()
                    await tab.goto(f'{ORIGIN}/?organization={company}#tickets')
                    row=tab.locator('.home-ticket').filter(has=tab.locator('.home-ticket-id b').filter(has_text=re.compile(r'^№1$'))).first
                    await expect(row).to_be_visible()
                    await row.click()
                    detail=tab.get_by_role('dialog',name='Заявка #1',exact=True)
                    await expect(detail).to_be_visible()
                    tested_denial=False
                    list_failure=503
                    transient_reply=asyncio.Event()
                    release_delayed=asyncio.Event()
                    delayed_request=asyncio.Event()
                    async def fail_card(route):
                        # Capture the mode before any synthetic wait.
                        denied=tested_denial
                        is_history=route.request.url.endswith('/history/')
                        if not denied:
                            await route.fulfill(status=503,json={'detail':'Temporary card failure'})
                        elif is_history==denial_first:
                            if denial_first:
                                delayed_request.set()
                                await asyncio.wait_for(release_delayed.wait(),18)
                            await route.fulfill(status=503,json={'detail':'Temporary card failure'})
                            transient_reply.set()
                        else:
                            if denial_first:
                                await asyncio.wait_for(delayed_request.wait(),5)
                            else:
                                await asyncio.wait_for(transient_reply.wait(),5)
                                # Deliver the transient failure before the authorization response.
                                await asyncio.sleep(.2)
                            await route.fulfill(status=403,json={'detail':'Card access revoked'})
                    async def fail_collection(route):
                        await route.fulfill(status=list_failure,json={'detail':'List refresh fixture'})
                    await tab.route('**/api/tickets/1/',fail_card)
                    await tab.route('**/api/tickets/1/history/',fail_card)
                    await tab.route('**/api/tickets/',fail_collection)
                    await tab.route(re.compile(r'/api/home/feed/\?.*\bview=history\b'),fail_collection)
                    await tab.wait_for_event('response',predicate=lambda r:r.url.endswith('/api/tickets/1/') and r.status==503,timeout=14000)
                    await expect(detail).to_be_visible()
                    await expect(row).to_have_count(1)
                    tested_denial=True
                    await tab.wait_for_event('response',predicate=lambda r:r.url.endswith('/api/tickets/1/' if denial_first else '/api/tickets/1/history/') and r.status==403,timeout=14000)
                    await expect(detail).to_have_count(0)
                    if denial_first:
                        await asyncio.wait_for(delayed_request.wait(),5)
                        assert not transient_reply.is_set(), 'Access denial must close without waiting for the history response'
                        release_delayed.set()
                    notice=tab.get_by_text('Не удалось обновить: Заявки.',exact=True)
                    await expect(notice).to_be_visible(timeout=12000)
                    await expect(row).to_be_visible()
                    list_failure=403
                    # This server advertises the paged history API. Its rows
                    # must react to that endpoint's refusal, not merely the
                    # independent legacy collection's refusal.
                    async with tab.expect_response(lambda r:r.url.endswith('/api/tickets/') and r.status==403,timeout=14000):
                        async with tab.expect_response(lambda r:'/api/home/feed/?' in r.url and 'view=history' in r.url and r.status==403,timeout=14000):
                            await tab.evaluate("window.dispatchEvent(new Event('liftcontrol-data-refreshed'));window.dispatchEvent(new Event('focus'))")
                    await expect(row).to_have_count(0)
                finally:
                    await revoked.close()
            changed=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
            await changed.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
            tab=await changed.new_page()
            await tab.goto(f'{ORIGIN}/?organization={company}#tickets')
            row=tab.locator('.home-ticket').first
            await expect(row).to_be_visible()
            await row.click()
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_be_visible()
            response_code=503
            async def profile_state(route):
                if response_code!=200:
                    await route.fulfill(status=response_code,json={'detail':'Profile fixture'})
                else:
                    response=await route.fetch()
                    profile=await response.json()
                    profile.update(role='ADJUSTER',commissioning_only=True,can_commissioning=False)
                    await route.fulfill(response=response,json=profile)
            await tab.route('**/api/me/',profile_state)
            async def focus_profile(code):
                async with tab.expect_response(lambda r:r.url.endswith('/api/me/') and r.status==code,timeout=20000):
                    await tab.evaluate("window.dispatchEvent(new Event('focus'))")
            await focus_profile(503)
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_be_visible()
            response_code=200
            await focus_profile(200)
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_have_count(0)
            await expect(row).to_have_count(0)
            response_code=401
            await focus_profile(401)
            await expect(tab.locator('.topbar')).to_have_count(0)
            await changed.close()
            for installed in (True,False):
                controls=await browser.new_context(viewport={'width':320,'height':920},service_workers='block',has_touch=True)
                await controls.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
                tab=await controls.new_page()
                if installed:await tab.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
                for width in (320,390):
                    await tab.set_viewport_size({'width':width,'height':920})
                    # A clean navigation avoids a same-document pop from a prior iteration.
                    section=f'{ORIGIN}/?organization={company}#technicians'
                    await tab.goto('about:blank')
                    await tab.goto(section)
                    home=tab.get_by_role('button',name='Домой',exact=True)
                    back=tab.get_by_role('button',name='Назад к предыдущему разделу',exact=True)
                    await expect(home).to_be_visible()
                    a,b,title,bar=await asyncio.gather(home.bounding_box(),back.bounding_box(),tab.locator('.topbar-organization').bounding_box(),tab.locator('.topbar').bounding_box())
                    assert a and b and title and bar
                    assert a['width']>=43 and a['height']>=43 and b['height']>=43 and b['width']>=43
                    assert a['x']+a['width']<=b['x'] and b['x']+b['width']<=title['x']
                    assert ('topbar-swipe' in (await tab.locator('.topbar').get_attribute('class'))) == installed
                    if installed:
                        assert abs(title['x']+title['width']/2-(bar['x']+bar['width']/2))<=1
                        for tool in await tab.locator('.topbar .quick-chat').all():
                            hit=await tool.bounding_box()
                            assert hit and title['x']+title['width']<=hit['x']
                    await back.click()
                    await expect(tab).to_have_url(f'{ORIGIN}/?organization={company}#home')
                    await tab.goto('about:blank')
                    await tab.goto(section)
                    await home.click()
                    await expect(tab).to_have_url(f'{ORIGIN}/?organization={company}#home')
                await controls.close()
            for index,role in enumerate(('ADMIN','MECHANIC','DIRECTOR')):
                context=await browser.new_context(viewport={'width':390,'height':920})
                await context.add_cookies([{'name':'sessionid','value':sessions[index],'url':ORIGIN}])
                page=await context.new_page();settings_events=[];settings_requests=[]
                page.on('request',lambda request:settings_requests.append(request.url))
                page.on('pageerror',lambda error:settings_events.append(('pageerror',str(error))))
                page.on('console',lambda message:settings_events.append(('console',message.type,message.text)) if message.type=='error' else None)
                page.on('requestfailed',lambda request:settings_events.append(('failed',request.url,request.failure)))
                async def settings_response(response):
                    if '/api/home/settings/' in response.url:
                        try:
                            settings_events.append(('headers',response.status))
                            settings_events.append(('response',response.status,await response.text()))
                        except Exception as error:settings_events.append(('response-error',str(error)))
                page.on('response',settings_response)
                await page.goto(f'{ORIGIN}/?organization={company}#settings')
                await expect(page.get_by_role('heading',name='Настройки',exact=True)).to_be_visible()
                # Opening the settings menu must not mount hidden forms or fetch
                # staff, notification preferences, or update catalogues.
                assert not any(any(endpoint in url for endpoint in ('/api/home/settings/','/api/notification-preferences/','/api/organizations/members/','/api/organizations/invites/','/api/updates/')) for url in settings_requests),settings_requests
                button=page.get_by_role('button',name='Главная страница',exact=False)
                if role=='ADMIN':
                    await button.click()
                    await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#settings/home')
                    try:await expect(page.locator('.home-preferences')).to_be_visible()
                    except Exception:
                        print(engine_name,role,'settings diagnostics',settings_events,flush=True)
                        try:await page.screenshot(path=f'/tmp/lift-home-daily-settings-failure-{engine_name}.png',full_page=True,timeout=3000)
                        except Exception:pass
                        raise
                    interval=page.get_by_role('spinbutton',name='Обновлять ленту каждые',exact=True)
                    await interval.fill('60')
                    await page.get_by_label('Количество заявок по одному лифту',exact=True).fill('10')
                    await page.get_by_label('За период, дней',exact=True).fill('2')
                    await page.get_by_role('button',name='Сохранить настройки',exact=True).click()
                    await expect(page.get_by_text('Настройки сохранены для всей организации.',exact=True)).to_be_visible()
                    await page.reload()
                    await expect(interval).to_have_value('60')
                    await expect(page.get_by_label('Количество заявок по одному лифту',exact=True)).to_have_value('10')
                    await page.screenshot(path=f'/tmp/lift-home-daily-settings-{engine_name}.png',full_page=True)
                else:
                    await expect(button).to_have_count(0)
                    response=await page.request.get(ORIGIN+'/api/home/settings/',headers={'X-Organization-ID':str(company)})
                    assert response.status==403
                    await page.goto(f'{ORIGIN}/?organization={company}#settings/home')
                    await expect(page.get_by_role('button',name='Сохранить настройки',exact=True)).to_have_count(0)
                await context.close()
            await browser.close()
            print(f'PASS {engine_name}: daily completed list, pagination, old entrapment/repair, 320–1440, persistent administrator-only preferences',flush=True)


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
        for index in range(12):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=lift,title='Выполненная сегодня' if index==0 else f'Сегодня {index}',status='DONE' if index==0 else 'IN_PROGRESS' if index==11 else 'NEW')
        TicketEvent.objects.create(organization=company,ticket=ticket,action='repair_requested')
        old_lift=Elevator.objects.create(organization=company,building=building,entrance='3',inventory_number='HOME-3')
        for days,(title,priority,status) in enumerate([('Ночное застревание','ENTRAPMENT','NEW'),('Старый ремонт','NORMAL','LONG_REPAIR')],start=2):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=old_lift if status=='LONG_REPAIR' else lift,title=title,priority=priority,status=status,long_repair_reason='Ждём плату' if status=='LONG_REPAIR' else '')
            Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now()-timedelta(days=days))
        sessions=[]
        for role in ('ADMIN','MECHANIC','DIRECTOR'):
            user=get_user_model().objects.create_user('home-'+role)
            Membership.objects.create(organization=company,user=user,role=role,technician=person if role=='MECHANIC' else None)
            client=Client();client.force_login(user);sessions.append(client.cookies['sessionid'].value)
        with (Path(folder)/'server.log').open('w+') as log:
            process=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18092','--noreload'],cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(50):
                    if process.poll() is not None:raise RuntimeError('Server failed')
                    try:urlopen(ORIGIN+'/api/health/',timeout=1).close();break
                    except OSError:time.sleep(.2)
                else:raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,sessions,accepted_time))
            except Exception:
                log.seek(0);print(log.read(),file=sys.stderr);raise
            finally:process.terminate();process.wait(timeout=10)


if __name__=='__main__':main()
))).to_be_visible()
                await expect(history.get_by_text(re.compile(r'без отменённых заявок'))).to_be_visible()
                await expect(history.locator('details > summary').first).to_be_visible()
                await history.locator('details > summary').first.click()
                await expect(history.locator('details[open] .badge').first).to_be_visible()
                await history.get_by_role('button',name='Понятно',exact=True).click()
                await page.get_by_role('button',name='Открытые',exact=True).click()
                await expect(page.locator('.daily-ticket').filter(has_text='Сегодня 10').locator('.badge')).to_have_text('Не принята')
                await expect(page.locator('.daily-ticket').filter(has_text='Выполненная сегодня')).to_have_count(0)
                await page.get_by_role('button',name='Выполненные',exact=True).click()
                await expect(page.locator('.daily-ticket')).to_have_count(1)
                await expect(page.locator('.daily-ticket')).to_contain_text('Выполненная сегодня')
                await page.get_by_role('button',name='Все',exact=True).click()
                await page.get_by_role('navigation',name='Страницы заявок').get_by_role('button',name='Далее').click()
                await expect(page.get_by_role('navigation',name='Страницы заявок')).to_contain_text('2 / 2')
                await page.get_by_role('button',name='Не закрыты с прошлых дней',exact=False).click()
                await expect(page.locator('.daily-ticket')).to_have_count(2)
                await expect(page.locator('.daily-ticket').filter(has_text='Ночное застревание')).to_be_visible()
                await expect(page.locator('.home-ticket-day h3 time')).to_have_count(2)
                repair=page.get_by_role('region',name='В ремонте',exact=True)
                if width<=1050:await repair.locator('.daily-condition-heading').click()
                await expect(repair).to_contain_text('Ждём плату')
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if width==1440:await page.get_by_role('button',name='Вернуться к заявкам за сегодня',exact=True).click()
                elif width==320:
                    await page.get_by_role('button',name='Открыть боковое меню',exact=True).click()
                    await page.locator('.sidebar nav').get_by_role('button',name='Главная',exact=True).click()
                else:await page.evaluate('history.back()')
                await expect(page.locator('.daily-ticket')).to_have_count(10)
                await page.evaluate('scrollTo(0,0)')
                await page.screenshot(path=f'/tmp/lift-home-daily-{engine_name}-{width}.png',full_page=True)
                assert not errors,errors
                await context.close()
            # Opening an alert must bypass What's New and recover from a
            # temporary failure even when the ticket is absent from the list.
            context=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
            await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
            page=await context.new_page()
            await page.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
            attempts=0
            reload_started=False
            requests_after_reload=0
            refresh_during_lookup=asyncio.Event()
            lookup_in_flight=False
            async def ticket_list(route):
                if lookup_in_flight:refresh_during_lookup.set()
                await route.fulfill(json=[])
            async def fail_ticket_once(route):
                nonlocal attempts,lookup_in_flight,requests_after_reload
                if reload_started:
                    requests_after_reload+=1
                if 'ticket=1' not in route.request.frame.url:
                    # TicketWorkflow refreshes its detail immediately on mount.
                    await route.continue_()
                    return
                attempts+=1
                if attempts==1:
                    await route.fulfill(status=503,json={'detail':'Temporary failure'})
                elif attempts==2:
                    lookup_in_flight=True
                    try:
                        await asyncio.wait_for(refresh_during_lookup.wait(),13)
                        await asyncio.sleep(1)
                        await route.continue_()
                    finally:
                        lookup_in_flight=False
                else:
                    await route.continue_()
            await page.route('**/api/tickets/',ticket_list)
            await page.route('**/api/tickets/1/',fail_ticket_once)
            await page.goto(f'{ORIGIN}/?organization={company}&ticket=1#tickets')
            await expect(page.get_by_role('dialog',name='Заявка #1',exact=True)).to_be_visible(timeout=20000)
            await expect(page.get_by_role('dialog',name='Что нового',exact=True)).to_have_count(0)
            assert attempts>=2
            await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#tickets')
            ticket_dialog=page.get_by_role('dialog',name='Заявка #1',exact=True)
            await ticket_dialog.get_by_role('button',name='Закрыть',exact=True).click()
            await expect(ticket_dialog).to_have_count(0)
            reload_started=True
            await page.reload()
            await expect(page.get_by_role('heading',name='Заявки',exact=True)).to_be_visible()
            await expect(ticket_dialog).to_have_count(0)
            assert refresh_during_lookup.is_set()
            assert attempts==2 and requests_after_reload==0
            await page.get_by_role('button',name='Домой',exact=True).click()
            await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#home')
            await expect(page.get_by_role('button',name='Домой',exact=True)).to_have_count(0)
            await context.close()
            # Changing which endpoint loses access must work regardless of
            # arrival order, while a genuine transient 503 keeps the card.
            for denial_first in (False,True):
                revoked=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
                try:
                    await revoked.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
                    tab=await revoked.new_page()
                    await tab.goto(f'{ORIGIN}/?organization={company}#tickets')
                    row=tab.locator('.home-ticket').filter(has=tab.locator('.home-ticket-id b').filter(has_text=re.compile(r'^№1$'))).first
                    await expect(row).to_be_visible()
                    await row.click()
                    detail=tab.get_by_role('dialog',name='Заявка #1',exact=True)
                    await expect(detail).to_be_visible()
                    tested_denial=False
                    list_failure=503
                    transient_reply=asyncio.Event()
                    release_delayed=asyncio.Event()
                    delayed_request=asyncio.Event()
                    async def fail_card(route):
                        # Capture the mode before any synthetic wait.
                        denied=tested_denial
                        is_history=route.request.url.endswith('/history/')
                        if not denied:
                            await route.fulfill(status=503,json={'detail':'Temporary card failure'})
                        elif is_history==denial_first:
                            if denial_first:
                                delayed_request.set()
                                await asyncio.wait_for(release_delayed.wait(),18)
                            await route.fulfill(status=503,json={'detail':'Temporary card failure'})
                            transient_reply.set()
                        else:
                            if denial_first:
                                await asyncio.wait_for(delayed_request.wait(),5)
                            else:
                                await asyncio.wait_for(transient_reply.wait(),5)
                                # Deliver the transient failure before the authorization response.
                                await asyncio.sleep(.2)
                            await route.fulfill(status=403,json={'detail':'Card access revoked'})
                    async def fail_collection(route):
                        await route.fulfill(status=list_failure,json={'detail':'List refresh fixture'})
                    await tab.route('**/api/tickets/1/',fail_card)
                    await tab.route('**/api/tickets/1/history/',fail_card)
                    await tab.route('**/api/tickets/',fail_collection)
                    await tab.route(re.compile(r'/api/home/feed/\?.*\bview=history\b'),fail_collection)
                    await tab.wait_for_event('response',predicate=lambda r:r.url.endswith('/api/tickets/1/') and r.status==503,timeout=14000)
                    await expect(detail).to_be_visible()
                    await expect(row).to_have_count(1)
                    tested_denial=True
                    await tab.wait_for_event('response',predicate=lambda r:r.url.endswith('/api/tickets/1/' if denial_first else '/api/tickets/1/history/') and r.status==403,timeout=14000)
                    await expect(detail).to_have_count(0)
                    if denial_first:
                        await asyncio.wait_for(delayed_request.wait(),5)
                        assert not transient_reply.is_set(), 'Access denial must close without waiting for the history response'
                        release_delayed.set()
                    notice=tab.get_by_text('Не удалось обновить: Заявки.',exact=True)
                    await expect(notice).to_be_visible(timeout=12000)
                    await expect(row).to_be_visible()
                    list_failure=403
                    # This server advertises the paged history API. Its rows
                    # must react to that endpoint's refusal, not merely the
                    # independent legacy collection's refusal.
                    async with tab.expect_response(lambda r:r.url.endswith('/api/tickets/') and r.status==403,timeout=14000):
                        async with tab.expect_response(lambda r:'/api/home/feed/?' in r.url and 'view=history' in r.url and r.status==403,timeout=14000):
                            await tab.evaluate("window.dispatchEvent(new Event('liftcontrol-data-refreshed'));window.dispatchEvent(new Event('focus'))")
                    await expect(row).to_have_count(0)
                finally:
                    await revoked.close()
            changed=await browser.new_context(viewport={'width':390,'height':920},service_workers='block')
            await changed.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
            tab=await changed.new_page()
            await tab.goto(f'{ORIGIN}/?organization={company}#tickets')
            row=tab.locator('.home-ticket').first
            await expect(row).to_be_visible()
            await row.click()
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_be_visible()
            response_code=503
            async def profile_state(route):
                if response_code!=200:
                    await route.fulfill(status=response_code,json={'detail':'Profile fixture'})
                else:
                    response=await route.fetch()
                    profile=await response.json()
                    profile.update(role='ADJUSTER',commissioning_only=True,can_commissioning=False)
                    await route.fulfill(response=response,json=profile)
            await tab.route('**/api/me/',profile_state)
            async def focus_profile(code):
                async with tab.expect_response(lambda r:r.url.endswith('/api/me/') and r.status==code,timeout=20000):
                    await tab.evaluate("window.dispatchEvent(new Event('focus'))")
            await focus_profile(503)
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_be_visible()
            response_code=200
            await focus_profile(200)
            await expect(tab.get_by_role('dialog',name=re.compile('^Заявка #'))).to_have_count(0)
            await expect(row).to_have_count(0)
            response_code=401
            await focus_profile(401)
            await expect(tab.locator('.topbar')).to_have_count(0)
            await changed.close()
            for installed in (True,False):
                controls=await browser.new_context(viewport={'width':320,'height':920},service_workers='block',has_touch=True)
                await controls.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN}])
                tab=await controls.new_page()
                if installed:await tab.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
                for width in (320,390):
                    await tab.set_viewport_size({'width':width,'height':920})
                    # A clean navigation avoids a same-document pop from a prior iteration.
                    section=f'{ORIGIN}/?organization={company}#technicians'
                    await tab.goto('about:blank')
                    await tab.goto(section)
                    home=tab.get_by_role('button',name='Домой',exact=True)
                    back=tab.get_by_role('button',name='Назад к предыдущему разделу',exact=True)
                    await expect(home).to_be_visible()
                    a,b,title,bar=await asyncio.gather(home.bounding_box(),back.bounding_box(),tab.locator('.topbar-organization').bounding_box(),tab.locator('.topbar').bounding_box())
                    assert a and b and title and bar
                    assert a['width']>=43 and a['height']>=43 and b['height']>=43 and b['width']>=43
                    assert a['x']+a['width']<=b['x'] and b['x']+b['width']<=title['x']
                    assert ('topbar-swipe' in (await tab.locator('.topbar').get_attribute('class'))) == installed
                    if installed:
                        assert abs(title['x']+title['width']/2-(bar['x']+bar['width']/2))<=1
                        for tool in await tab.locator('.topbar .quick-chat').all():
                            hit=await tool.bounding_box()
                            assert hit and title['x']+title['width']<=hit['x']
                    await back.click()
                    await expect(tab).to_have_url(f'{ORIGIN}/?organization={company}#home')
                    await tab.goto('about:blank')
                    await tab.goto(section)
                    await home.click()
                    await expect(tab).to_have_url(f'{ORIGIN}/?organization={company}#home')
                await controls.close()
            for index,role in enumerate(('ADMIN','MECHANIC','DIRECTOR')):
                context=await browser.new_context(viewport={'width':390,'height':920})
                await context.add_cookies([{'name':'sessionid','value':sessions[index],'url':ORIGIN}])
                page=await context.new_page();settings_events=[];settings_requests=[]
                page.on('request',lambda request:settings_requests.append(request.url))
                page.on('pageerror',lambda error:settings_events.append(('pageerror',str(error))))
                page.on('console',lambda message:settings_events.append(('console',message.type,message.text)) if message.type=='error' else None)
                page.on('requestfailed',lambda request:settings_events.append(('failed',request.url,request.failure)))
                async def settings_response(response):
                    if '/api/home/settings/' in response.url:
                        try:
                            settings_events.append(('headers',response.status))
                            settings_events.append(('response',response.status,await response.text()))
                        except Exception as error:settings_events.append(('response-error',str(error)))
                page.on('response',settings_response)
                await page.goto(f'{ORIGIN}/?organization={company}#settings')
                await expect(page.get_by_role('heading',name='Настройки',exact=True)).to_be_visible()
                # Opening the settings menu must not mount hidden forms or fetch
                # staff, notification preferences, or update catalogues.
                assert not any(any(endpoint in url for endpoint in ('/api/home/settings/','/api/notification-preferences/','/api/organizations/members/','/api/organizations/invites/','/api/updates/')) for url in settings_requests),settings_requests
                button=page.get_by_role('button',name='Главная страница',exact=False)
                if role=='ADMIN':
                    await button.click()
                    await expect(page).to_have_url(f'{ORIGIN}/?organization={company}#settings/home')
                    try:await expect(page.locator('.home-preferences')).to_be_visible()
                    except Exception:
                        print(engine_name,role,'settings diagnostics',settings_events,flush=True)
                        try:await page.screenshot(path=f'/tmp/lift-home-daily-settings-failure-{engine_name}.png',full_page=True,timeout=3000)
                        except Exception:pass
                        raise
                    interval=page.get_by_role('spinbutton',name='Обновлять ленту каждые',exact=True)
                    await interval.fill('60')
                    await page.get_by_label('Количество заявок по одному лифту',exact=True).fill('10')
                    await page.get_by_label('За период, дней',exact=True).fill('2')
                    await page.get_by_role('button',name='Сохранить настройки',exact=True).click()
                    await expect(page.get_by_text('Настройки сохранены для всей организации.',exact=True)).to_be_visible()
                    await page.reload()
                    await expect(interval).to_have_value('60')
                    await expect(page.get_by_label('Количество заявок по одному лифту',exact=True)).to_have_value('10')
                    await page.screenshot(path=f'/tmp/lift-home-daily-settings-{engine_name}.png',full_page=True)
                else:
                    await expect(button).to_have_count(0)
                    response=await page.request.get(ORIGIN+'/api/home/settings/',headers={'X-Organization-ID':str(company)})
                    assert response.status==403
                    await page.goto(f'{ORIGIN}/?organization={company}#settings/home')
                    await expect(page.get_by_role('button',name='Сохранить настройки',exact=True)).to_have_count(0)
                await context.close()
            await browser.close()
            print(f'PASS {engine_name}: daily completed list, pagination, old entrapment/repair, 320–1440, persistent administrator-only preferences',flush=True)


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
        for index in range(12):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=lift,title='Выполненная сегодня' if index==0 else f'Сегодня {index}',status='DONE' if index==0 else 'IN_PROGRESS' if index==11 else 'NEW')
        TicketEvent.objects.create(organization=company,ticket=ticket,action='repair_requested')
        old_lift=Elevator.objects.create(organization=company,building=building,entrance='3',inventory_number='HOME-3')
        for days,(title,priority,status) in enumerate([('Ночное застревание','ENTRAPMENT','NEW'),('Старый ремонт','NORMAL','LONG_REPAIR')],start=2):
            ticket=Ticket.objects.create(organization=company,building=building,elevator=old_lift if status=='LONG_REPAIR' else lift,title=title,priority=priority,status=status,long_repair_reason='Ждём плату' if status=='LONG_REPAIR' else '')
            Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now()-timedelta(days=days))
        sessions=[]
        for role in ('ADMIN','MECHANIC','DIRECTOR'):
            user=get_user_model().objects.create_user('home-'+role)
            Membership.objects.create(organization=company,user=user,role=role,technician=person if role=='MECHANIC' else None)
            client=Client();client.force_login(user);sessions.append(client.cookies['sessionid'].value)
        with (Path(folder)/'server.log').open('w+') as log:
            process=subprocess.Popen([sys.executable,'manage.py','runserver','127.0.0.1:18092','--noreload'],cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(50):
                    if process.poll() is not None:raise RuntimeError('Server failed')
                    try:urlopen(ORIGIN+'/api/health/',timeout=1).close();break
                    except OSError:time.sleep(.2)
                else:raise RuntimeError('Server timeout')
                asyncio.run(verify(company.pk,sessions,accepted_time))
            except Exception:
                log.seek(0);print(log.read(),file=sys.stderr);raise
            finally:process.terminate();process.wait(timeout=10)


if __name__=='__main__':main()
