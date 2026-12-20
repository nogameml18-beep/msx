import contextlib
import io
import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

import server
from playlist_expiry import PlaylistExpiryCache
import test_tv_home_profile_cache as home_fixture


class PlaylistExpiryTests(unittest.TestCase):
    setUp=home_fixture.HomeTvProfileCacheTests.setUp
    open_page=home_fixture.HomeTvProfileCacheTests.open_page
    home=home_fixture.HomeTvProfileCacheTests.home

    def test_status_cold_is_nonblocking_single_flight_and_revision_scoped(self):
        catalog=server.CATALOG_V3
        cache=PlaylistExpiryCache()
        provider_entered=threading.Event()
        release=threading.Event()
        expiry=int(time.time())+4*86400
        def account(source):
            self.assertEqual(source['auth']['password'],'fake')
            provider_entered.set()
            release.wait(5)
            return expiry
        path=self.origin+'/api/device/status'
        data={'token':self.device['token'],'playlist_expiry':True}
        with patch.object(server,'PLAYLIST_EXPIRY',cache),patch.object(catalog.direct,'account_expiry',side_effect=account) as fetch:
            try:
                start=time.monotonic()
                cold=self.page.request.post(path,data=data,timeout=2000).json()
                self.assertLess(time.monotonic()-start,1)
                self.assertTrue(provider_entered.wait(1))
                self.assertIsNone(cold['playlist_exp_date'])
                self.assertNotIn('playlist_exp_date',self.page.request.post(path,data={'token':data['token']}).json())
                for _ in range(3):
                    self.assertIsNone(self.page.request.post(path,data=data).json()['playlist_exp_date'])
                self.assertEqual(fetch.call_count,1)
            finally:
                release.set()
            for _ in range(40):
                warm=self.page.request.post(path,data=data).json()
                if warm.get('playlist_exp_date') is not None:break
                time.sleep(.025)
            self.assertEqual(warm['playlist_exp_date'],expiry)
            self.assertNotIn('fake',json.dumps(warm))
            self.assertIsNone(cache.lookup(catalog,self.device['code'],'next-revision'))
            self.assertIsNone(cache.lookup(catalog,'another-list',self.revision))

    def test_provider_accepts_only_real_exp_date_values(self):
        direct=server.CATALOG_V3.direct
        with patch.object(direct,'_request') as fetch:
            for raw, expected in ((None,None),('null',None),('0',None),(-1,None),
                                  (True,None),('2026-12-29',None),('1700000000000',None),
                                  ('1700000000',1700000000)):
                fetch.return_value=(b'',{'user_info':{'auth':1,'exp_date':raw},
                                       'server_info':{'exp_date':'1800000000'}})
                with self.subTest(raw=raw):
                    self.assertEqual(direct.account_expiry({}),expected)
            fetch.return_value=(b'',{'user_info':{'auth':0,'status':'Expired','exp_date':'1700000000'}})
            self.assertEqual(direct.account_expiry({}),1700000000)
            fetch.return_value=(b'',{'user_info':{'auth':0,'status':'Disabled','exp_date':'1700000000'}})
            self.assertIsNone(direct.account_expiry({}))

    def test_topbar_refresh_really_refreshes_provider_reapplies_expiry_and_locks(self):
        catalog=server.CATALOG_V3
        cache=PlaylistExpiryCache()
        base=home_fixture.public_art_provider
        started=threading.Event()
        release=threading.Event()
        updated=threading.Event()
        old_expiry=int(time.time())+7*86400
        new_expiry=int(time.time())+4*86400
        page=self.page
        requests=[]
        page.on('request',lambda request: requests.append(request.post_data_json)
                if request.url.endswith('/api/device/playlists/refresh') else None)
        @contextlib.contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            if action=='get_live_categories' and updated.is_set():
                started.set()
                release.wait(8)
            with base(url) as stream:
                body=stream.read()
            if action=='get_vod_streams' and updated.is_set():
                body=body.replace(b'Aurora',b'Alvorada')
            yield io.BytesIO(body)
        def account(_):return new_expiry if updated.is_set() else old_expiry
        with patch.object(server,'PLAYLIST_EXPIRY',cache),patch.object(catalog.direct,'opener',provider),patch.object(catalog.direct,'account_expiry',side_effect=account):
            page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
            page.goto(self.origin+'/tv?from=msx')
            self.home(page)
            self.assertEqual(page.request.post(self.origin+'/api/device/playlists/refresh',data={
                'token':'other-token','playlist':self.device['code'],'revision':self.revision}).status,401)
            toolbar=page.locator('#refresh')
            toolbar.focus()
            updated.set()
            try:
                page.keyboard.press('Enter')
                expect(toolbar).to_have_attribute('aria-busy','true')
                expect(page.locator('#wvPlaylistRefreshToast')).to_have_text('Atualizando lista...')
                self.assertTrue(started.wait(3),requests)
                page.keyboard.press('Enter')
                toolbar.click()
                self.assertEqual(len(requests),1)
                self.assertEqual((requests[0]['playlist'],requests[0]['revision']),(self.device['code'],self.revision))
                expect(toolbar).to_be_focused()
            finally:
                release.set()
            expect(page.locator('#wvPlaylistRefreshToast')).to_have_text('Lista atualizada com sucesso')
            expect(toolbar).to_be_focused()
            expect(page.locator('#expiryNotice')).to_have_text('Vence em 4 dias',timeout=7500)
            expect(page.locator('.homeHero h1')).to_have_text('Alvorada',timeout=10000)
            expect(page.locator('.homeRankings .tile').filter(has_text='Alvorada').first).to_be_visible()
            expect(page.locator('#profileShortcut')).to_have_attribute('aria-label','Trocar perfil: Principal')

    def test_real_header_expiry_status_and_exit_cancel_at_tv_resolutions(self):
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(size=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                last={'expiry':int(time.time())+7*86400}
                def status(route):
                    response=route.fetch()
                    payload=response.json()
                    payload['playlist_exp_date']=last['expiry']
                    route.fulfill(response=response,json=payload)
                page.route('**/api/device/status?*',status)
                # This badge matrix changes mock time/expiry six times; do not
                # consume the production provider-refresh quota in a visual test.
                page.route('**/api/device/playlists/refresh',lambda r:r.fulfill(status=200,json={'state':'ready','mode':'xtream'}))
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                badge=page.locator('#expiryNotice')
                expect(badge).to_have_text('Vence em 7 dias')
                expect(badge).to_have_attribute('data-expiry','soon')
                refresh=page.locator('#refresh')
                def reload_status():
                    refresh.click()
                    expect(refresh).not_to_have_attribute('aria-busy','true')
                for delta,label,level in ((47*3600,'Vence amanhã','urgent'),
                                          (23*3600,'Vence hoje','urgent'),
                                          (-60,'Lista vencida','expired'),
                                          (28*86400,'Vence em 28 dias','normal'),(None,'','')):
                    last['expiry']=int(time.time())+delta if delta is not None else None
                    reload_status()
                    expect(badge).to_have_text(label)
                    expect(badge).to_have_attribute('data-expiry',level)
                last['expiry']=int(time.time())+6*86400
                reload_status()
                expect(badge).to_be_visible()
                order=page.evaluate("""()=>['refresh','expiryNotice','topClock','searchShortcut','settingsShortcut','profileShortcut'].map(k=>{const n=document.getElementById(k);const r=n.getBoundingClientRect();return [r.left,r.right,n.tabIndex]})""")
                self.assertEqual(order[1][2],-1)
                self.assertTrue(all(a[1]<=b[0]+1 for a,b in zip(order,order[1:])),order)
                self.assertLess(order[-1][1],width)
                expect(page.locator('.top #exitMsx')).to_have_count(0)
                expect(page.locator('#entryExitMsx')).to_have_count(0)
                home=page.locator('#topNav [data-nav=home]')
                home.focus()
                page.keyboard.press('Escape')
                expect(page.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
                page.keyboard.press('Escape')
                expect(home).to_be_focused()
