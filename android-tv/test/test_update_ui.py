"""Run with python test_update_ui.py /path/to/rendered-tv.html (Playwright + Chromium)."""
from pathlib import Path
import os
import sys
from playwright.sync_api import sync_playwright, expect

ASSET = Path(__file__).resolve().parents[1] / 'android/app/src/main/assets/android-update.js'
URL = 'https://tv.whovision.online/tv'


def exercise(browser, html, width, height, mode):
    page = browser.new_page(viewport=dict(width=width, height=height), has_touch=width < height)
    page.set_default_timeout(3000)
    requests = []
    release = dict(versionCode=3, versionName='1.2.0', mandatory=mode == 'required',
                   apkUrl='https://tv.whovision.online/downloads/a.apk', changelog='<b>Melhorias</b>')

    def route(r):
        if r.request.url.startswith(URL):
            r.fulfill(content_type='text/html; charset=utf-8', body=html)
        elif r.request.url.endswith('/api/android/version?versionCode=2'):
            requests.append(True)
            r.fulfill(json=release)
        else:
            r.abort()

    page.route('**/*', route)
    if mode != 'web':
        page.add_init_script("""
            window.wvUpdate = {postMessage(url){window.download = url}};
            window.WhoVisionNative = {getAppVersion(){return {
                versionCode:2, versionName:'1.1.0', selfUpdateEnabled:%s
            }}};
        """ % ('false' if mode == 'disabled' else 'true'))
    if mode == 'server-ui':
        page.add_init_script('window.WhoVisionServerUpdateUi=true')
    page.add_init_script(path=ASSET)
    page.goto(URL + ('?from=msx' if mode == 'msx' else ''))
    modal = page.locator('#wvUpdateDialog')
    if mode in ('web','disabled','msx','server-ui'):
        page.wait_for_timeout(150)
        assert not requests and not modal.count() and not page.locator('#wvAppUpdate').count()
        page.close()
        return
    now = modal.get_by_text('Atualizar agora')
    later = modal.get_by_text('Mais tarde')
    expect(now).to_be_focused()
    expect(modal).to_contain_text('<b>Melhorias</b>')
    assert not modal.locator('b').count()
    if mode == 'required':
        expect(later).to_have_count(0)
        page.keyboard.press('Escape')
        expect(modal).to_be_visible()
        now.tap()
    else:
        page.keyboard.press('ArrowRight')
        expect(later).to_be_focused()
        page.keyboard.press('Enter')
        expect(modal).to_have_count(0)
        page.evaluate('window.openTestSettings()')
        manual = page.locator('#wvAppUpdate button')
        expect(manual).to_contain_text('1.1.0')
        release['versionCode'] = 2
        manual.tap() if width < height else manual.click()
        expect(page.locator('#wvAppUpdate')).to_contain_text('Seu aplicativo já está na versão mais recente')
        release['versionCode'] = 3
        manual.tap() if width < height else manual.click()
        expect(now).to_be_focused()
        page.keyboard.press('Enter')
    assert page.evaluate('window.download') == release['apkUrl']
    for detail in [dict(percent=47),dict(percent=100,status='permission'),dict(percent=0,status='denied')]:
        page.evaluate("detail => dispatchEvent(new CustomEvent('whovision-update-progress',{detail}))", detail)
        expect(modal).to_contain_text({47:'47%',100:'Autorize',0:'Permita'}[detail['percent']])
    expect(now).to_be_enabled()
    assert len(requests) == (3 if mode == 'optional' else 1)
    page.close()


if __name__ == '__main__':
    # Expose the real settings renderer without login, network or device registration.
    html = Path(sys.argv[1]).read_text()
    assert 'function settingsScreen()' in html
    html = html.replace('function settingsScreen()', '''
        window.openTestSettings = () => {active=true; show('activation',false); show('catalog',true); current="provider"; settingsScreen()};
        function settingsScreen()''', 1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'), args=['--no-sandbox'])
        for mode in ('web', 'disabled', 'msx', 'server-ui', 'optional', 'required', 'mobile'):
            width, height = (390,844) if mode in ('required','mobile') else (1280,720)
            exercise(browser, html, width, height, 'optional' if mode == 'mobile' else mode)
            print(mode, 'OK')
        browser.close()
