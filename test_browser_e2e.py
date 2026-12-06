"""End-to-end browser checks against the real WhoVision HTTP server.

Synthetic provider responses and a locally generated video are used so no
external credentials or licensed provider media enter the public CI logs.
"""
import os
import re
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright, expect
import server
from catalog_jobs import CatalogJobs
from test_catalog_api import fake_open

class BrowserTests(unittest.TestCase):
    def test_player_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            video=base/'sample.webm'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=purple:s=160x90:r=10','-t','45','-c:v','libvpx','-b:v','50k','-g','10','-y',str(video)],check=True)
            media=video.read_bytes()
            server.DB=base/'devices.sqlite3';server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False;server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            jobs=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            server.CATALOG_V3=jobs
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
                    context=browser.new_context(viewport={'width':1280,'height':720})
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    def stream(route):
                        headers={'Content-Type':'video/webm','Accept-Ranges':'bytes','Cache-Control':'no-store'}
                        match=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
                        if match:
                            start=int(match[1]);end=min(int(match[2]) if match[2] else len(media)-1,len(media)-1)
                            if start>end:
                                route.fulfill(status=416,headers={'Content-Range':'bytes */'+str(len(media))},body=b'');return
                            headers['Content-Range']=f'bytes {start}-{end}/{len(media)}'
                            route.fulfill(status=206,headers=headers,body=media[start:end+1])
                        else:route.fulfill(status=200,headers=headers,body=media)
                    context.route('http://example.invalid/movie/**',stream)
                    page.goto(url+'/tv')
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    mac=page.locator('#code').inner_text()
                    admin=context.new_page();admin.goto(url+'/admin')
                    admin.locator('#password').fill(server.PASSWORD)
                    admin.locator('#loginForm button').click()
                    expect(admin.locator('#app')).to_be_visible()
                    def api(path,payload):
                        response=context.request.post(url+path,data=payload)
                        self.assertTrue(response.ok,f'{path}: {response.status}')
                        return response.json()
                    api('/api/admin/update',{'action':'activate','code':mac,'name':'Browser fixture','days':365})
                    playlists={}
                    for name,source in [('Direct','http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'),('Local','https://example.invalid/catalog')]:
                        job=api('/api/admin/playlists',{'action':'add','code':mac,'name':name,'url':source})
                        self.assertTrue(jobs.process_one())
                        self.assertEqual(jobs.status(job['playlist'],job['id'])['state'],'ready')
                        playlists[name]=job['playlist']
                    device_token=page.evaluate("localStorage.getItem('wv_device_token')")
                    api('/api/device/playlists/select',{'token':device_token,'playlist':playlists['Direct']})
                    page.locator('#check').click()
                    expect(page.locator('#activation')).to_be_hidden()
                    expect(page.locator('#topNav')).to_be_visible()
                    expect(page.locator('.side')).to_be_hidden()
                    expect(page.locator('#content')).to_contain_text('Filmes em destaque')
                    page.locator('#topNav button').filter(has_text='Filmes').click()
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('button',name='Próxima página →').click()
                    expect(page.locator('.vodGrid .tile')).to_have_count(2)
                    page.locator('.vodGrid .tile').first.click()
                    expect(page.locator('#detail')).to_be_visible()
                    page.locator('#detailFav').click()
                    expect(page.locator('#detailFav')).to_contain_text('Remover')
                    page.locator('#detailPlay').click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                    page.evaluate("document.querySelector('#video').currentTime=18")
                    page.wait_for_function("document.querySelector('#video').currentTime>=18 && !document.querySelector('#video').seeking")
                    page.locator('#back').click()
                    page.locator('#topNav button').filter(has_text='Início').click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    page.locator('.continueTile').first.click()
                    page.wait_for_function("document.querySelector('#video').currentTime>=17 && !document.querySelector('#video').seeking",timeout=20000)
                    page.locator('#back').click()
                    page.locator('#profileShortcut').click()
                    page.get_by_role('button',name=re.compile('Adicionar perfil')).click()
                    page.locator('.profileForm input').fill('Segundo')
                    page.get_by_role('button',name='Salvar',exact=True).click()
                    page.locator('.profileChoice').filter(has_text='Segundo').click()
                    expect(page.locator('.continueSection')).to_have_count(0)
                    page.locator('#profileShortcut').click()
                    page.locator('.profileChoice').filter(has_text='Principal').click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    page.locator('#search').fill('62 item')
                    expect(page.locator('#content')).to_contain_text('Item 62')
                    page.locator('#topNav button').filter(has_text='Conta').click()
                    expect(page.locator('#content')).to_contain_text('Minhas listas')
                    page.locator('.emptyCard').filter(has_text='Local').get_by_role('button',name='Selecionar').click()
                    expect(page.locator('#content')).to_contain_text('Example film')
                    expect(page.locator('.continueSection')).to_have_count(0)
                    page.set_viewport_size({'width':375,'height':800})
                    expect(page.locator('#mobileNav')).to_be_visible()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'))
                    api('/api/admin/update',{'action':'block','code':mac})
                    page.locator('#refresh').click()
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#state')).to_contain_text('bloqueado')
                    self.assertEqual(errors,[])
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join();jobs.close();server.CATALOG_V3=None

if __name__=='__main__':unittest.main(verbosity=2)
