"""Exercise the QR scanner and stock workflow against a disposable migrated backend."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def verify_stock_summary(browser, base, cookie, org, *, mechanic, on_duty=False):
    with browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True) as context:
        context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
        page = context.new_page()
        me = page.request.get(f'{base}/api/me/?organization={org}').json()
        assert (me['role']=='MECHANIC') == mechanic
        assert me['on_duty'] == on_duty
        page.goto(f'{base}/?organization={org}#parts')
        expect(page.get_by_role('button',name='Остатки',exact=True)).to_have_attribute('aria-current','page')
        part = page.get_by_role('button',name=re.compile('Фотозавеса BLT'))
        expect(part).to_be_visible()
        expect(part.get_by_text('На складе',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='Сканировать QR')).to_be_visible()
        summary = page.locator('.warehouse-summary')
        if mechanic:
            expect(summary).to_have_count(0)
        else:
            expect(summary).to_be_visible()
            for label in ('На складе','У механиков','Требуют пополнения'):
                expect(summary.get_by_text(label,exact=True)).to_be_visible()
        search = page.get_by_role('searchbox',name='Поиск по складу')
        search.fill('неизвестный артикул')
        expect(part).to_have_count(0)
        search.fill('BLT-1')
        expect(part).to_be_visible()


def download_label(browser, base, cookie, org, destination):
    with browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True) as context:
        context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
        page = context.new_page()
        page.goto(f'{base}/?organization={org}#parts')
        page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
        page.get_by_role('button',name='Создать QR',exact=True).click()
        label = page.get_by_role('dialog',name='Печать этикетки')
        label.get_by_role('button',name='Ещё',exact=True).click()
        label.get_by_label('Формат печати').select_option('a4')
        print_button = label.get_by_role('button',name='Печать',exact=True)
        expect(print_button).to_be_enabled()
        frame = label.locator('iframe[title="Этикетка для печати"]')
        frame.evaluate("frame => { frame.contentWindow.print = () => { frame.dataset.printed = 'yes'; }; }")
        print_button.click()
        expect(frame).to_have_attribute('data-printed','yes')
        assert len(context.pages) == 1
        # Apply print media to the exact isolated label document, without the app's tall layout.
        document = frame.evaluate("frame => '<!doctype html>' + frame.contentDocument.documentElement.outerHTML")
        paper = context.new_page()
        paper.goto(base+'/api/health/')
        paper.set_content(document)
        expect(paper.locator('img')).to_have_js_property('complete',True)
        paper.wait_for_function("() => document.querySelector('img')?.naturalWidth > 0")
        for margin in ('0mm','5mm','12mm'):
            pdf = paper.pdf(format='A4',prefer_css_page_size=True,
                            margin={side:margin for side in ('top','right','bottom','left')})
            assert len(re.findall(rb'/Type\s*/Page\b',pdf)) == 1
        paper.close()
        print('QR label: isolated native print and one A4 page',flush=True)
        with page.expect_download() as downloaded:
            label.get_by_role('link',name='Скачать PNG').click()
        downloaded.value.save_as(destination)
        with Image.open(destination) as image:
            pixels = image.convert('RGB')
            assert pixels.getpixel((4,20)) == (0,0,0)
            assert pixels.getpixel((0,20)) == (255,255,255)
        label.get_by_role('button',name='Закрыть',exact=True).click()
        card = page.get_by_role('dialog',name='Карточка запчасти')
        await_qr = card.get_by_role('button',name='Посмотреть QR',exact=True)
        expect(await_qr).to_be_visible()
        expect(card.get_by_role('button',name='Удалить карточку')).to_be_disabled()
        page.reload()
        page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
        await_qr.click()
        label.get_by_role('button',name='Ещё',exact=True).click()
        label.get_by_label('Формат печати').select_option('a4')
        expect(label.get_by_role('button',name='Печать',exact=True)).to_be_enabled()
        with page.expect_download() as repeated:
            label.get_by_role('link',name='Скачать PNG').click()
        assert repeated.value.path().read_bytes() == destination.read_bytes()
        label.get_by_role('button',name='Закрыть',exact=True).click()
        card.get_by_label('Фото запчасти',exact=True).set_input_files({
            'name':'part.png', 'mimeType':'image/png', 'buffer':destination.read_bytes(),
        })
        expect(card.get_by_role('img',name='Фотозавеса BLT')).to_be_visible()
        card.get_by_role('button',name='Закрыть',exact=True).click()
        thumbnail = page.locator('.warehouse-row .warehouse-icon img')
        expect(thumbnail).to_be_visible()
        page.wait_for_function("() => document.querySelector('.warehouse-row .warehouse-icon img')?.naturalWidth > 0")
        empty_row = page.get_by_role('button',name=re.compile('Пустая карточка'))
        empty_row.click()
        card.get_by_role('button',name='Удалить карточку',exact=True).click()
        deletion = page.get_by_role('dialog',name='Удалить карточку',exact=True)
        deletion.get_by_role('button',name='Отмена',exact=True).click()
        expect(card).to_be_visible()
        card.get_by_role('button',name='Удалить карточку',exact=True).click()
        deletion.get_by_role('button',name='Удалить карточку',exact=True).click()
        expect(empty_row).to_have_count(0)
        expect(card).to_have_count(0)
        print('Admin: persisted QR, read-only print, archive confirmation and thumbnail passed',flush=True)


def print_thermal_labels(browser, base, cookie, org):
    windows_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/149.0.0.0 Safari/537.36'
    with browser.new_context(viewport={'width':1366,'height':900},user_agent=windows_agent) as context:
        context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
        page = context.new_page()
        jobs = []
        finder_calls = []

        def qz_connect(socket):
            def receive(message):
                if message == 'ping':
                    return
                request = json.loads(message)
                result = None
                if request.get('call') == 'getVersion':
                    result = '2.3.0'
                if request.get('call') == 'printers.find':
                    finder_calls.append(request)
                    result = ['Brother DCP'] if len(finder_calls)==1 else ['Brother DCP', 'Xprinter XP-365B']
                if request.get('call') == 'print':
                    jobs.append(request['params'])
                socket.send(json.dumps({'uid':request['uid'], 'result':result}))
            socket.on_message(receive)

        page.route_web_socket('wss://localhost:8181/**',qz_connect)
        page.goto(f'{base}/?organization={org}#parts')
        page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
        page.get_by_role('button',name='Посмотреть QR',exact=True).click()
        label = page.get_by_role('dialog',name='Печать этикетки')
        expect(label.get_by_text('58 × 40 мм',exact=True)).to_be_visible()
        expect(label.get_by_label('Формат печати')).to_have_count(0)
        expect(label.get_by_role('link',name='Скачать PDF')).to_have_count(0)
        label.get_by_role('button',name='Найти принтер',exact=True).click()
        expect(label.get_by_role('link',name='Параметры принтеров Windows')).to_have_attribute('href','ms-settings:printers')
        label.get_by_role('button',name='Найти заново').click()
        expect(label.get_by_label('Принтер',exact=True)).to_have_value('Xprinter XP-365B')
        expect(label.get_by_role('option',name='Brother DCP')).to_have_count(0)
        expect(label.get_by_role('link',name='Параметры принтеров Windows')).to_have_count(0)
        print_button = label.get_by_role('button',name='Печать этикетки',exact=True)
        label.get_by_label('Копий',exact=True).fill('101')
        expect(print_button).to_be_disabled()
        label.get_by_label('Копий',exact=True).fill('2')
        label.get_by_role('button',name='Увеличить количество копий',exact=True).click()
        expect(label.get_by_label('Копий',exact=True)).to_have_value('3')
        print_button.click()
        expect(label.get_by_text('Задание отправлено в очередь Xprinter.')).to_be_visible()
        assert len(context.pages) == 1
        assert len(jobs) == 1 and jobs[0]['printer']['name'] == 'Xprinter XP-365B'
        data, = jobs[0]['data']
        assert (data['type'],data['format'],data['flavor']) == ('raw','command','base64')
        job = base64.b64decode(data['data'],validate=True)
        assert job.startswith(b'SIZE 58 mm,40 mm\r\nGAP 2 mm,0 mm\r\n')
        assert job.endswith(b'\r\nPRINT 1,3\r\n')
        header = re.search(rb'BITMAP (\d+),(\d+),(\d+),(\d+),0,',job)
        x,y,stride,rows = map(int,header.groups())
        assert (x,y,stride*8,rows) == (0,0,58*8,40*8)
        bitmap = job[header.end():-len(b'\r\nPRINT 1,3\r\n')]
        assert len(bitmap) == stride*rows
        pixels = Image.frombytes('1',(stride*8,rows),bitmap)
        histogram = pixels.histogram()
        assert 0 < histogram[0] < histogram[255]
        label.get_by_role('button',name='Ещё',exact=True).click()
        open_pdf = label.get_by_role('link',name='Открыть PDF',exact=True)
        expect(open_pdf).to_have_attribute('target','_blank')
        expect(label.locator('iframe')).to_have_count(0)
        with page.expect_download() as image:
            label.get_by_role('link',name='Скачать PNG').click()
        with Image.open(image.value.path()) as png:
            assert png.size == (58*8,40*8)
            assert png.convert('RGB').getpixel((0,0)) == (255,255,255)
            assert png.convert('RGB').getpixel((463,319)) == (255,255,255)
            thresholded = png.convert('L').point(lambda value:255 if value>=128 else 0,'1')
            assert thresholded.tobytes() == bitmap
        download_pdf = label.get_by_role('link',name='Скачать PDF')
        expect(download_pdf).to_have_attribute('href', open_pdf.get_attribute('href'))
        with page.expect_download() as downloaded:
            download_pdf.click()
        assert downloaded.value.suggested_filename == 'QR-BLT-1-58x40.pdf'
        pdf = downloaded.value.path().read_bytes()
        assert pdf.startswith(b'%PDF-')
        assert b'/PrintScaling /None' in pdf
        assert len(re.findall(rb'/Type\s*/Page\b',pdf)) == 3
        sizes = re.findall(rb'/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)\s*\]',pdf)
        assert len(sizes) == 3
        for width, height in sizes:
            assert abs(float(width)*25.4/72-58) < 0.01
            assert abs(float(height)*25.4/72-40) < 0.01
        assert len(re.findall(rb'/Subtype\s*/Image\b',pdf)) == 1
        page.reload()
        page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
        page.get_by_role('button',name='Посмотреть QR',exact=True).click()
        expect(label.get_by_label('Принтер',exact=True)).to_have_value('Xprinter XP-365B')
        expect(label.get_by_label('Копий',exact=True)).to_have_value('1')
        label.get_by_role('button',name='Ещё',exact=True).click()
        expect(label.get_by_label('Формат печати')).to_have_value('thermal')
        expect(label.get_by_label('Ширина, мм')).to_have_value('58')
        expect(label.get_by_label('Высота, мм')).to_have_value('40')
        print('Xprinter: compact dialog, retained printer, identical PNG and printer pixels, three exact PDF pages',flush=True)


def share_item(browser, base, cookie, org):
    with browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True) as context:
        context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
        context.add_init_script('''
          Object.defineProperty(navigator, 'share', {value: async data => { window.sharedPart = data; }});
          Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async text => { window.copiedPart = text; },
          }});
        ''')
        page = context.new_page()
        page.goto(f'{base}/?organization={org}#parts')
        page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
        card = page.get_by_role('dialog',name='Карточка запчасти')
        card.get_by_role('button',name='Поделиться',exact=True).click()
        choices = page.get_by_role('dialog',name='Поделиться позицией')
        choices.get_by_role('button',name=re.compile('В другое приложение')).click()
        external = page.get_by_role('dialog',name='В другое приложение')
        text = 'Фотозавеса BLT\nАртикул: BLT-1'
        expect(external.get_by_label('Текст сообщения')).to_have_value(text)
        external.get_by_role('button',name='Выбрать приложение').click()
        assert page.evaluate('window.sharedPart') == {'text':text}
        external.get_by_role('button',name='Скопировать текст').click()
        assert page.evaluate('window.copiedPart') == text
        external.get_by_role('button',name='Закрыть',exact=True).click()
        card.get_by_role('button',name='Поделиться',exact=True).click()
        choices.get_by_role('button',name=re.compile('В чат организации')).click()
        chat = page.get_by_role('region',name='Чат')
        expect(chat.get_by_role('button',name='Убрать карточку')).to_be_visible()
        expect(chat.get_by_role('button',name=re.compile('Открыть на складе'))).to_have_count(0)
        chat.get_by_role('textbox',name='Сообщение',exact=True).fill('Проверь фотозавесу')
        with page.expect_response(lambda response: response.url.endswith('/api/chat/') and response.request.method=='POST') as sent:
            chat.get_by_role('button',name='Отправить',exact=True).click()
        assert sent.value.ok, sent.value.text()
        attachment = chat.get_by_role('button',name=re.compile('Открыть на складе'))
        expect(attachment).to_contain_text('8 шт. к выдаче на момент отправки')
        attachment.click()
        expect(card.get_by_role('heading',name='Фотозавеса BLT')).to_be_visible()
        print('Warehouse sharing: external text and clipboard, chat draft, message and stock card passed',flush=True)


def exercise(browser, base, cookie, org, qr, ticket, lift, recipient, width):
    image_url = 'data:image/png;base64,' + base64.b64encode(qr.read_bytes()).decode('ascii')
    with browser.new_context(viewport={'width':width,'height':844}) as context:
        context.add_cookies([{'name':'sessionid','value':cookie,'url':base}])
        if width < 500:
            context.add_init_script(f'''
              if (location.origin === {base!r}) {{
                navigator.mediaDevices.getUserMedia = async () => {{
                  const image = new Image();
                  image.src = {image_url!r};
                  await image.decode();
                  const canvas = document.createElement('canvas');
                  canvas.width = canvas.height = 640;
                  const ctx = canvas.getContext('2d');
                  const draw = () => {{
                    ctx.fillStyle = 'white';
                    ctx.fillRect(0,0,640,640);
                    ctx.drawImage(image,100,100,440,440);
                  }};
                  draw();
                  const stream = canvas.captureStream(10);
                  const track = stream.getVideoTracks()[0];
                  const timer = setInterval(draw,100);
                  const stop = track.stop.bind(track);
                  track.stop = () => {{ clearInterval(timer); stop(); }};
                  return stream;
                }};
              }}
            ''')
        page = context.new_page()
        page.goto(f'{base}/?organization={org}#parts')
        expect(page.get_by_role('heading',name='Склад',exact=True)).to_be_visible()
        page.get_by_role('button',name='Сканировать QR').click()
        scanner = page.get_by_role('dialog',name='Сканировать QR')
        if width >= 500:
            scanner.get_by_label('Выбрать фото QR',exact=True).set_input_files(qr)
        card = page.get_by_role('dialog',name='Карточка запчасти')
        expect(card.get_by_role('heading',name='Фотозавеса BLT')).to_be_visible()
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
        card.get_by_role('button',name='Взять',exact=True).click()
        take = page.get_by_role('dialog',name='Взять',exact=True)
        take.get_by_role('spinbutton',name='Количество, шт.').fill('3')
        with page.expect_response(lambda response: response.url.endswith('/operations/') and response.ok) as taken:
            take.get_by_role('button',name='Взять',exact=True).click()
        assert taken.value.json()['item']['mine'] == 3
        expect(take).to_have_count(0)
        expect(card.get_by_role('button',name='Посмотреть QR')).to_have_count(0)
        expect(card.get_by_role('button',name='Удалить карточку')).to_have_count(0)
        card.get_by_role('button',name='Передать',exact=True).click()
        transfer = page.get_by_role('dialog',name='Передать механику',exact=True)
        transfer.get_by_role('combobox',name='Кому передать').select_option(str(recipient))
        with page.expect_response(lambda response: response.url.endswith('/operations/') and response.ok) as sent:
            transfer.get_by_role('button',name='Передать механику',exact=True).click()
        assert sent.value.json()['item']['mine'] == 2
        expect(transfer).to_have_count(0)
        card.get_by_role('button',name='Вернуть',exact=True).click()
        returned = page.get_by_role('dialog',name='Вернуть',exact=True)
        with page.expect_response(lambda response: response.url.endswith('/operations/') and response.ok) as result:
            returned.get_by_role('button',name='Вернуть',exact=True).click()
        assert result.value.json()['item']['mine'] == 1
        expect(returned).to_have_count(0)
        card.get_by_role('button',name='Закрыть',exact=True).click()
        expect(card).to_have_count(0)
        page.get_by_role('button',name='У меня',exact=True).click()
        expect(page.get_by_role('button',name='Фотозавеса BLT',exact=False)).to_be_visible()
        page.goto(f'{base}/?organization={org}#tickets')
        page.get_by_role('button',name=re.compile('Обрыв фотозавесы')).click()
        page.get_by_role('button',name='Установить запчасть',exact=True).click()
        page.get_by_role('dialog',name='Запчасти у меня',exact=True).get_by_role('button',name='Фотозавеса BLT').click()
        install = page.get_by_role('dialog',name='Подтвердить установку',exact=True)
        install.get_by_role('combobox',name='Лифт',exact=True).select_option(str(lift))
        install.get_by_role('button',name='Подтвердить установку',exact=True).click()
        expect(page.get_by_text('Установка сохранена в истории лифта.')).to_be_visible()
        history = page.request.get(f'{base}/api/warehouse/movements/?ticket={ticket}&organization={org}')
        assert history.ok and history.json()['results'][0]['elevator'] == lift
        print(f'{width}px: QR, self-issue, transfer, return and multi-lift ticket passed')


def verify_receiver_permission(browser,base,mechanic_session,admin_session,org):
    with browser.new_context(viewport={'width':390,'height':844}) as worker, browser.new_context(viewport={'width':390,'height':844}) as owner:
        worker.add_cookies([{'name':'sessionid','value':mechanic_session,'url':base}])
        owner.add_cookies([{'name':'sessionid','value':admin_session,'url':base}])
        page=worker.new_page()
        admin=owner.new_page()
        def card(granted=False):
            url=f'{base}/?organization={org}#parts'
            # Rights in the catalog are a snapshot. Repeating goto on the
            # same fragment URL does not reliably load a new document.
            with page.expect_response(lambda response: response.url.endswith('/api/warehouse/')
                                      and response.request.method=='GET') as catalog:
                if page.url==url:
                    page.reload()
                else:
                    page.goto(url)
            assert catalog.value.ok,catalog.value.text()
            assert catalog.value.json()['can_receive']==granted
            page.get_by_role('button',name=re.compile('Фотозавеса BLT')).click()
            return page.get_by_role('dialog',name='Карточка запчасти')
        def change_permission(grant):
            admin.get_by_role('button',name='Изменить доступ: warehouse-browser-mechanic').click()
            access=admin.get_by_role('dialog',name='Доступ сотрудника')
            checkbox=access.get_by_label('Кладовщик (только приход на склад)',exact=True)
            checkbox.set_checked(grant)
            with admin.expect_response(lambda response:'/api/organizations/members/' in response.url and response.request.method=='PATCH') as response:
                access.get_by_role('button',name='Сохранить',exact=True).click()
            assert response.value.ok,response.value.text()
            assert response.value.json()['can_warehouse_receive']==grant
            assert response.value.json()['role']=='MECHANIC'
            expect(access).to_have_count(0)
        expect(card().get_by_role('button',name='Приход',exact=True)).to_have_count(0)
        admin.goto(f'{base}/?organization={org}#settings/team')
        change_permission(True)
        opened=card(granted=True)
        for forbidden in ('Сверить остаток','Изменить карточку','Выдать','Резерв'):
            expect(opened.get_by_role('button',name=forbidden,exact=True)).to_have_count(0)
        opened.get_by_role('button',name='Приход',exact=True).click()
        receive=page.get_by_role('dialog',name='Принять на склад')
        receive.get_by_label('Количество, шт.',exact=True).fill('3')
        with page.expect_response(lambda response:response.url.endswith('/operations/') and response.request.method=='POST') as added:
            receive.get_by_role('button',name='Принять на склад',exact=True).click()
        assert added.value.ok,added.value.text()
        movement=added.value.json()['movement']
        assert movement['quantity']==3 and movement['kind']=='receive' and movement['created_at']
        assert movement['actor']=='warehouse-browser-mechanic'
        expect(receive).to_have_count(0)
        opened.get_by_role('button',name='Приход',exact=True).click()
        change_permission(False)
        with page.expect_response(lambda response:response.url.endswith('/operations/') and response.request.method=='POST') as refused:
            receive.get_by_role('button',name='Принять на склад',exact=True).click()
        assert refused.value.status==403
        assert page.request.get(f'{base}/api/warehouse/movements/?organization={org}').json()['results'][0]['id']==movement['id']
        expect(card().get_by_role('button',name='Приход',exact=True)).to_have_count(0)


def main():
    with tempfile.TemporaryDirectory(prefix='lc-stock-browser-') as name:
        temp = Path(name)
        os.environ.update({
            'DJANGO_DEBUG':'True','DJANGO_SQLITE_PATH':str(temp/'test.sqlite3'),
            'DJANGO_MEDIA_ROOT':str(temp/'media'),'DJANGO_SETTINGS_MODULE':'liftcontrol.settings',
        })
        # Production-like concurrency on a newly provisioned, CI-only database.
        # Local standalone runs retain the disposable SQLite fixture.
        if os.getenv('LIFTCONTROL_WAREHOUSE_BROWSER_POSTGRES') == '1':
            if (os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('DB_HOST') != '127.0.0.1'
                    or os.getenv('DB_NAME') != 'liftcontrol_warehouse_browser'):
                raise RuntimeError('Warehouse browser PostgreSQL requires its isolated CI database')
            os.environ['DB_ENGINE'] = 'postgresql'
        else:
            os.environ['DB_ENGINE'] = 'sqlite'
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client
        from core.models import Building, DutyShift, Elevator, Membership, Organization, Technician, Ticket, WarehouseItem

        call_command('migrate',verbosity=0)
        org = Organization.objects.create(name='Мегаполис')
        user = get_user_model().objects.create_user('warehouse-browser-mechanic')
        tech = Technician.objects.create(organization=org,full_name='Механик')
        Membership.objects.create(user=user,organization=org,technician=tech,role='MECHANIC')
        other_user = get_user_model().objects.create_user('warehouse-browser-recipient')
        recipient = Technician.objects.create(organization=org,full_name='Коллега механика')
        Membership.objects.create(user=other_user,organization=org,technician=recipient,role='MECHANIC')
        building = Building.objects.create(organization=org,name='Дом',address='Амурская, 1')
        first = Elevator.objects.create(organization=org,building=building,entrance='1 левый',factory_number='851')
        second = Elevator.objects.create(organization=org,building=building,entrance='1 правый',factory_number='852')
        ticket = Ticket.objects.create(organization=org,elevator=first,second_elevator=second,assigned_to=tech,
                                       title='Обрыв фотозавесы',status='IN_PROGRESS')
        WarehouseItem.objects.create(organization=org,name='Фотозавеса BLT',article='BLT-1',on_hand=8)
        WarehouseItem.objects.create(organization=org,name='Пустая карточка',article='EMPTY-1')
        from datetime import timedelta
        from django.utils import timezone

        now = timezone.now()
        DutyShift.objects.create(
            organization=org,technician=recipient,start=now-timedelta(hours=1),
            end=now+timedelta(hours=1),acknowledged_at=now,acknowledged_by=other_user)
        client = Client()
        client.force_login(user)
        qr = temp/'label.png'
        owner = get_user_model().objects.create_user('warehouse-browser-owner')
        Membership.objects.create(user=owner,organization=org,role='ADMIN')
        admin = Client()
        admin.force_login(owner)
        duty = Client()
        duty.force_login(other_user)
        address = '127.0.0.1:18087'
        with (temp/'server.log').open('w+') as log:
            server = subprocess.Popen([sys.executable,'manage.py','runserver',address,'--noreload'],
                                      cwd=ROOT/'backend',env=os.environ,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(60):
                    try:
                        with urlopen(f'http://{address}/login/',timeout=0.25):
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
                        verify_stock_summary(browser,f'http://{address}',client.cookies['sessionid'].value,
                                             org.pk,mechanic=True)
                        verify_stock_summary(browser,f'http://{address}',duty.cookies['sessionid'].value,
                                             org.pk,mechanic=True,on_duty=True)
                        verify_stock_summary(browser,f'http://{address}',admin.cookies['sessionid'].value,
                                             org.pk,mechanic=False)
                        print('Stock summary: mechanic, on-duty mechanic and admin passed',flush=True)
                        download_label(browser,f'http://{address}',admin.cookies['sessionid'].value,org.pk,qr)
                        print_thermal_labels(browser,f'http://{address}',admin.cookies['sessionid'].value,org.pk)
                        share_item(browser,f'http://{address}',client.cookies['sessionid'].value,org.pk)
                        for width in (390,1366):
                            exercise(browser,f'http://{address}',client.cookies['sessionid'].value,
                                     org.pk,qr,ticket.pk,second.pk,recipient.pk,width)
                        verify_receiver_permission(browser,f'http://{address}',client.cookies['sessionid'].value,
                                                   admin.cookies['sessionid'].value,org.pk)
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
