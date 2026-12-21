"""Cloud profile hydration through the real startup picker and Home UI."""
import json
import time
import unittest

from playwright.sync_api import expect

import server
import profile_cloud
import test_tv_home_profile_cache as fixture


class ProfileCloudBrowserTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    auto_profile = False

    def test_blank_browser_hydrates_cloud_profiles_and_continue_without_write(self):
        for client, entry, token_key, viewport in (
            ('tizen', server.MSX_CINEMA_ENTRY, 'wv_native_token', (1280,720)),
            ('android', '/tv', 'wv_device_token', (390,844)),
        ):
            with self.subTest(client=client):
                ua = 'Linux SMART-TV Tizen MSX' if client == 'tizen' else 'Mozilla/5.0 (Linux; Android 14) Chrome/140.0 Mobile'
                page = self.open_page(user_agent=ua)
                page.set_viewport_size({'width': viewport[0], 'height': viewport[1]})
                page.add_init_script(f'localStorage.setItem({json.dumps(token_key)},{json.dumps(self.device["token"])});')
                methods = []
                item = dict(kind='movie', direct=True, id='1', category='1', version=self.revision,
                            name='Aurora (2025)', group='Lançamentos')
                def cloud(route):
                    methods.append(route.request.method)
                    self.assertEqual(route.request.headers.get('authorization'),'Bearer '+self.device['token'])
                    route.fulfill(json={'account':'stable-account','records':[
                        {'kind':'profile','profile':'clara','key':'','value':{'name':'Clara','avatar':2},'updated_at':1700000000010},
                        {'kind':'progress','profile':'clara','key':'safe-record','item':item,
                         'value':{'position':90,'duration':500,'completed':False},'updated_at':1700000000011},
                    ]})
                page.route('**/api/device/profile-cloud?*',cloud)
                page.goto(self.origin+entry)
                expect(page.get_by_role('button',name='Clara')).to_be_visible()
                page.get_by_role('button',name='Clara').click()
                card=page.locator('.continueSection .continueTile')
                expect(card.first).to_be_visible()
                expect(card.first).to_contain_text('Aurora')
                artwork=card.locator('.continueArt')
                expect(artwork.locator('img')).to_be_visible()
                self.assertTrue(artwork.locator('img').evaluate('img=>img.decode().then(()=>img.naturalWidth>0)'))
                bounds=artwork.bounding_box()
                self.assertGreater(bounds['width'],180)
                if client=='tizen':self.assertAlmostEqual(bounds['width']/bounds['height'],16/9,delta=.04)
                self.assertEqual(card.locator('.continueName').evaluate('n=>getComputedStyle(n).textOverflow'),'ellipsis')
                progress=card.get_by_role('progressbar')
                expect(progress).to_have_attribute('aria-valuenow','18')
                self.assertGreater(progress.bounding_box()['height'],3)
                self.assertAlmostEqual(progress.locator('.continueFill').bounding_box()['width']/progress.bounding_box()['width'],.18,delta=.02)
                self.assertTrue(methods and all(m=='GET' for m in methods), methods)
                page.close()

    def test_real_catalog_and_http_restore_after_empty_cache_on_second_device(self):
        page=self.open_page(user_agent='Linux SMART-TV Tizen MSX')
        def request(device, method='get', data=None):
            version,_=server.CATALOG_V3.direct_source(device['code'])
            url=self.origin+'/api/device/profile-cloud?version='+version
            headers={'Authorization':'Bearer '+device['token']}
            kwargs={'headers':headers}
            if data is not None:kwargs['data']=data
            r=getattr(page.request,method)(url,**kwargs)
            self.assertEqual(r.status,200,r.text())
            return r.json()

        account=request(self.device)['account']
        ref={'kind':'movie','category':'1','id':'1'}
        def change(kind,value,item=None):
            edit={'kind':kind,'profile':'familia','key':'','base_updated_at':None,'value':value}
            if item is not None:edit['item']=item
            return edit
        saved=request(self.device,'patch',{'version':self.revision,'account':account,'changes':[
            change('profile',{'name':'Família','avatar':2}),
            change('progress',{'position':85,'duration':500,'completed':False},ref),
            change('favorite',True,ref),
        ]})
        self.assertEqual({r['kind'] for r in saved['records']},{'profile','progress','favorite'})

        other=page.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,other['code']))
        server.CATALOG_V3.enqueue(other['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(server.CATALOG_V3.process_one())
        other_version,_=server.CATALOG_V3.direct_source(other['code'])
        self.assertNotEqual(other_version,self.revision)
        self.assertEqual(request(other)['records'],[])
        with server.connect() as db:
            profile_cloud.link(db,other['code'],self.device['code'])

        methods=[]
        page.on('request',lambda r:methods.append(r.method) if '/api/device/profile-cloud?' in r.url else None)
        page.add_init_script(f'localStorage.setItem("wv_native_token",{json.dumps(other["token"])});')
        page.goto(self.origin+server.MSX_CINEMA_ENTRY)
        expect(page.get_by_role('button',name='Família')).to_be_visible()
        page.get_by_role('button',name='Família').click()
        expect(page.locator('.continueSection .continueTile').first).to_contain_text('Aurora')
        value=page.evaluate("""code=>JSON.parse(localStorage.getItem('wv_resume_v1:'+code+':familia')||'{}')""",other['code'])
        self.assertEqual([record['position'] for record in value.values()],[85])
        self.assertTrue(methods and all(method=='GET' for method in methods),methods)
        restored=request(other)['records']
        self.assertEqual([(r['kind'],r['key'],r['value'],r['updated_at']) for r in restored],
                         [(r['kind'],r['key'],r['value'],r['updated_at']) for r in saved['records']])
        self.assertTrue(all(r['item']['version']==other_version for r in restored if 'item' in r))
        page.close()


if __name__ == '__main__':
    unittest.main()
