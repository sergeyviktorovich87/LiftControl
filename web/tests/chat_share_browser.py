"""Exercise native-style share POST and clipboard against the local PWA, never production."""
import os
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
fixture_main = runpy.run_path(str(HERE / 'work_focus_browser.py'))['main']
ORIGIN = fixture_main.__globals__['ORIGIN']


async def scenarios(company, sessions, *_):
    from playwright.async_api import async_playwright, expect
    async with async_playwright() as p:
        executable = os.getenv('LIFTCONTROL_CHROMIUM_PATH')
        browser = await p.chromium.launch(**({'executable_path': executable} if executable else {}))
        for width in (320, 390):
            context = await browser.new_context(viewport={'width':width,'height':844})
            await context.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
              configurable:true, value:{readText:() => window.blockPaste ? Promise.reject(new Error('denied')) :
                Promise.resolve('Из MAX: проверьте дверь на первом этаже')}
            });""")
            await context.add_cookies([{'name':'sessionid','value':sessions[0],'url':ORIGIN,'httpOnly':True}])
            page = await context.new_page()
            posts, errors = [], []
            page.on('request', lambda r: posts.append(r.url) if r.method=='POST' and '/api/chat/' in r.url else None)
            page.on('pageerror',lambda e:errors.append(str(e)))
            await page.goto(f'{ORIGIN}/?organization={company}#chat')
            await expect(page.get_by_role('heading',name='Чат',exact=True)).to_be_visible()
            await page.wait_for_function("navigator.serviceWorker.controller !== null")
            textbox=page.get_by_role('textbox',name='Сообщение',exact=True)
            await textbox.fill('Мой черновик')
            await page.get_by_role('button',name='Вставить текст',exact=True).click()
            await expect(textbox).to_have_value('Мой черновик\n\nИз MAX: проверьте дверь на первом этаже')
            await page.evaluate('window.blockPaste=true')
            await page.get_by_role('button',name='Вставить текст',exact=True).click()
            await expect(page.get_by_text('Удерживайте поле сообщения и выберите «Вставить».')).to_be_visible()
            assert not posts, posts

            # Emulate the navigation POST the Android Share Target performs.
            # Chrome desktop cannot show Android's system picker.
            async with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/share-to-chat/')) as transfer:
                await page.evaluate("""() => {
                  const form = document.createElement('form');
                  form.method = 'POST'; form.action = '/share-to-chat/';
                  const field = document.createElement('input');
                  field.name = 'text'; field.value = 'Из MAX: проверить дверь';
                  form.append(field); document.body.append(form); form.submit();
                }""")
            response=await transfer.value
            assert response.status==200 and response.from_service_worker
            await expect(textbox).to_have_value('Из MAX: проверить дверь')
            await expect(page.get_by_text('Текст в черновике. Чат:',exact=False)).to_be_visible()
            assert not posts and not errors, (posts, errors)
            assert await page.evaluate('location.hash==="#chat" && !location.search')
            assert await page.evaluate("sessionStorage.getItem('liftcontrol.chat-share.v1')===null")
            assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert await textbox.evaluate('(e) => e.clientHeight >= e.scrollHeight-2')
            if width==390 and os.getenv('CHAT_SHARE_SCREENSHOT'):
                await page.screenshot(path=os.environ['CHAT_SHARE_SCREENSHOT'],animations='disabled')
            async with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/chat/')) as sent:
                await page.get_by_role('button',name='Отправить',exact=True).click()
            assert (await sent.value).ok
            await expect(page.locator('.messenger-feed').get_by_text('Из MAX: проверить дверь')).to_be_visible()
            print(f'Chromium {width}: clipboard, share draft, no auto-send, explicit send verified.',flush=True)
            await context.close()
        await browser.close()


if __name__ == '__main__':
    fixture_main.__globals__['scenarios'] = scenarios
    fixture_main()
