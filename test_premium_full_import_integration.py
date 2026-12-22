"""Live worker + real HTTP server + shared mobile/MSX HTML entry contract."""
import contextlib
import io
import json
import os
import threading
import time
import unittest

from playwright.sync_api import expect, sync_playwright

import server
import test_catalog_api as api_fixture
from tv_browser_test_setup import select_startup_profile


FIRST = b'#EXTM3U\n#EXTINF:-1 group-title="Cinema",Filme completo\nhttps://example.invalid/movie/fixture/1.mp4\n'
REST = b'#EXTINF:-1 group-title="TV",Canal permitido\nhttps://example.invalid/live/fixture/2.ts\n'


class PremiumFullImportIntegration(unittest.TestCase):
    def test_authorized_status_distinguishes_background_refresh_from_explicit_selection(self):
        harness=api_fixture.ApiTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        _,device,_=harness.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        catalog=server.CATALOG_V3
        catalog.enqueue(device['code'],'https://example.invalid/current.m3u')
        self.assertTrue(catalog.process_one())
        def status():
            code,body,_=harness.post('/api/device/status',{'token':device['token'],
                    'supports_v3':True,'supports_xtream':True,'entry_diagnostics':True,'catalog_gate':True})
            self.assertEqual(code,200,body)
            self.assertNotIn('bootstrap_snapshot',body)
            return body
        ready=status()
        self.assertTrue(ready['catalog_v3'])
        self.assertEqual(ready['bootstrap_ready_revision'],ready['revision'])
        self.assertFalse(ready.get('bootstrap_pending_selection',False))
        # An ordinary refresh of the same published revision must remain usable.
        warm=catalog.enqueue(device['code'],'https://example.invalid/current-refresh.m3u')
        unchanged=status()
        self.assertEqual(unchanged['revision'],ready['revision'])
        self.assertFalse(unchanged.get('bootstrap_pending_selection',False))
        self.assertEqual(unchanged['bootstrap_ready_revision'],ready['revision'])
        # An explicit new list is different: wait until it is fully published.
        new=catalog.add_playlist(device['code'],'Nova lista','https://example.invalid/new.m3u',apply=True)
        pending=status()
        self.assertTrue(pending.get('bootstrap_pending_selection'))
        self.assertEqual(pending['revision'],ready['revision'])
        self.assertTrue(catalog.process_one())
        self.assertTrue(catalog.process_one())
        published=status()
        self.assertFalse(published.get('bootstrap_pending_selection',False))
        self.assertNotEqual(published['revision'],ready['revision'])
        self.assertEqual(published['bootstrap_ready_revision'],published['revision'])

    def test_actual_worker_never_enters_home_before_full_publication(self):
        harness=api_fixture.ApiTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        origin='http://127.0.0.1:'+str(harness.http.server_port)
        catalog=server.CATALOG_V3
        with sync_playwright() as play, play.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None) as browser:
            for name, path, width, height, ua, touch in (
                    ('android','/tv',360,800,'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36',True),
                    ('msx','/msx/cinema',1280,720,'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) MSX AppleWebKit/537.36 Chrome/59.0',False)):
                with self.subTest(surface=name):
                    code,device,_=harness.post('/api/device/register',{})
                    self.assertEqual(code,200)
                    with server.connect() as db:
                        db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
                    held=threading.Event();release=threading.Event()
                    class SlowStream(io.BytesIO):
                        def readline(self,*args):
                            if self.tell()==len(FIRST):
                                held.set()
                                if not release.wait(26):raise TimeoutError('held fixture expired')
                            return super().readline(*args)
                    @contextlib.contextmanager
                    def opened(_):yield SlowStream(FIRST+REST)
                    catalog.opener=opened
                    job=catalog.enqueue(device['code'],'https://example.invalid/'+name+'.m3u')
                    done=[]
                    worker=threading.Thread(target=lambda:done.append(catalog.process_one()),daemon=True)
                    worker.start()
                    context=browser.new_context(viewport={'width':width,'height':height},user_agent=ua,has_touch=touch)
                    page=context.new_page()
                    select_startup_profile(page)
                    token=json.dumps(device['token'])
                    page.add_init_script(f"localStorage.setItem('wv_native_token',{token});localStorage.setItem('wv_device_token',{token});")
                    try:
                        self.assertTrue(held.wait(5))
                        self.assertFalse(catalog.status(device['code'],job['id'],progress_detail=True)['ready'])
                        page.goto(origin+path,wait_until='domcontentloaded')
                        gate=page.locator('.wvPremiumGate')
                        expect(gate).to_be_visible(timeout=4000)
                        expect(page.locator('#catalog')).to_be_hidden()
                        expect(page.locator('#wvEntryPreview')).to_have_count(0)
                        # Simulate a genuinely slow real provider beyond the old 7s UI ceiling.
                        page.wait_for_timeout(7500)
                        expect(gate).to_be_visible()
                        expect(page.locator('#catalog')).to_be_hidden()
                        expect(page.locator('#activation')).to_be_hidden()
                        self.assertFalse(catalog.status(device['code'],job['id'],progress_detail=True)['ready'])
                        release.set();worker.join(8)
                        self.assertEqual(done,[True])
                        self.assertTrue(catalog.status(device['code'],job['id'],progress_detail=True)['ready'])
                        self.assertEqual(catalog.store.summary(device['code'])['count'],2)
                        # No manual reload: the normal authenticated status+summary path promotes the list.
                        expect(gate).to_have_count(0,timeout=10000)
                        expect(page.locator('#catalog')).to_be_visible(timeout=10000)
                        expect(page.locator('#activation')).to_be_hidden()
                        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
                    finally:
                        release.set();worker.join(8);context.close()
