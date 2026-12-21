"""Browser-to-backend checks for storage recovery on the real entry routes."""
import io
import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from playwright.sync_api import expect

import server
import test_android_cloud_ui as android
import test_catalog_api as fixtures
import test_tv_home_profile_cache as msx


@contextmanager
def large_source(url):
    if not url.endswith('/quota-large.m3u'):
        with fixtures.fake_open(url) as response:
            yield response
        return
    rows = ['#EXTM3U']
    for index in range(12000):
        rows.extend((f'#EXTINF:-1 group-title="Novo lote",Canal {index}',
                     f'https://example.invalid/live/{index}.ts'))
    yield io.BytesIO(('\n'.join(rows)+'\n').encode())


def fail_large_import(test, owner):
    catalog = server.CATALOG_V3
    active = catalog.store.summary(owner)
    test.assertTrue(active['version'])
    test.assertGreater(active['count'], 0)
    catalog.opener = large_source
    job = catalog.enqueue(owner, 'https://example.invalid/quota-large.m3u')
    checks = 0

    def capacity():
        nonlocal checks
        checks += 1
        if checks > 1:
            raise ValueError('Espaço de armazenamento insuficiente para importar')

    with patch.object(catalog, 'check_space', side_effect=capacity):
        test.assertTrue(catalog.process_one())
    test.assertGreater(checks, 1, 'must fail while indexing, not only at connection')
    test.assertEqual(catalog.store.summary(owner), active)
    test.assertEqual(catalog.status(owner, job['id'], progress_detail=True)['error_code'], 'storage')
    return active


class SyncQuotaMsxJourneyTests(unittest.TestCase):
    setUp=msx.HomeTvProfileCacheTests.setUp
    open_page=msx.HomeTvProfileCacheTests.open_page

    def test_msx_back_uses_real_published_index_without_swapping_catalogue(self):
        catalog=server.CATALOG_V3
        owner=self.device['code']
        catalog.opener=fixtures.fake_open
        catalog.enqueue(owner,'https://example.invalid/established.m3u')
        self.assertTrue(catalog.process_one())
        old=fail_large_import(self,owner)
        page=self.open_page()
        seed={'wv_native_token':self.device['token'],
              'wv_profiles_v1:'+owner:json.dumps({'selected':'principal','profiles':[
                  {'id':'principal','name':'Perfil antigo','avatar':0}]})}
        page.add_init_script('Object.entries('+json.dumps(seed)+
                             ').forEach(function(p){localStorage.setItem(p[0],p[1])})')
        page.goto(self.origin+'/msx/cinema')
        response=page.request.post(self.origin+'/api/sync/status',data={'token':self.device['token']})
        self.assertEqual(response.status,200)
        failure=response.json()
        self.assertEqual(failure['fallback_revision'],old['version'])
        self.assertEqual(failure['fallback_counts']['live'],1)
        self.assertEqual(failure['fallback_counts']['movies'],1)
        self.assertGreater(failure['retry_after_seconds'],0)
        overlay=page.get_by_role('dialog',name='Sincronizando lista')
        expect(overlay.get_by_role('status')).to_contain_text('A lista anterior continua disponível')
        overlay.get_by_role('button',name='Voltar').press('Enter')
        expect(page.locator('#catalog')).to_be_visible(timeout=12000)
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#topNav [data-nav=home]')).to_be_visible()
        self.assertIn('Perfil antigo',page.evaluate('(key)=>localStorage.getItem(key)','wv_profiles_v1:'+owner))
        self.assertEqual(catalog.store.summary(owner),old)
        page.close()


class SyncQuotaAndroidJourneyTests(unittest.TestCase):
    setUp=android.AndroidCloudUiTests.setUp
    tearDown=android.AndroidCloudUiTests.tearDown
    post=android.AndroidCloudUiTests.post
    https=android.AndroidCloudUiTests.https
    admin=android.AndroidCloudUiTests.admin
    page=android.AndroidCloudUiTests.page
    home=android.AndroidCloudUiTests.home
    activate_fixed_mac=android.AndroidCloudUiTests.activate_fixed_mac

    def test_fixed_mac_reopen_keeps_auth_and_hydrates_old_catalogue_during_quota_failure(self):
        self.https()
        self.activate_fixed_mac(self.admin())
        page,url=self.page(native_mac=android.FIXED_MAC)
        calls=[]
        page.on('request',lambda request:calls.append(request.url))
        # Client-side write quota does not affect reads of an existing cache or
        # the authenticated recovery path. Do not mock auth or catalogue APIs.
        page.add_init_script('''(function(){
          var save=Storage.prototype.setItem;
          Storage.prototype.setItem=function(k,v){
            if(/^wv_home_snapshot_v1:/.test(String(k)))
              throw new DOMException('fixture quota','QuotaExceededError');
            return save.apply(this,arguments)
          }
        })();''')
        with page.expect_response(lambda r:'/api/android/device/session' in r.url and
           r.request.post_data_json.get('action')=='open') as first:
            page.goto(url)
        self.assertEqual(first.value.status,200)
        owner=first.value.json()['code']
        self.home(page)
        old=fail_large_import(self,owner)
        cloud_url=self.origin+'/api/device/profile-cloud?version='+old['version']
        headers={'Authorization':'Bearer '+first.value.json()['token']}
        state=page.request.get(cloud_url,headers=headers)
        self.assertEqual(state.status,200)
        change={'kind':'profile','profile':'quota_family','key':'',
                'value':{'name':'Cinema da família','avatar':2},'base_updated_at':None}
        saved=page.request.patch(cloud_url,headers=headers,data={
            'version':old['version'],'account':state.json()['account'],'changes':[change]})
        self.assertEqual(saved.status,200)
        self.assertTrue(any(record.get('value')==change['value'] for record in saved.json()['records']))
        page.context.clear_cookies()
        page.evaluate('localStorage.clear();sessionStorage.clear()')
        with page.expect_response(lambda r:'/api/android/device/session' in r.url and
           r.request.post_data_json.get('action')=='open') as resumed:
            page.reload()
        self.assertEqual(resumed.value.status,200)
        self.assertEqual(resumed.value.json()['mac'],android.FIXED_MAC)
        self.assertEqual(resumed.value.json()['code'],owner)
        expect(page.locator('#activation')).to_be_hidden()
        overlay=page.get_by_role('dialog',name='Sincronizando lista')
        expect(overlay.get_by_role('status')).to_contain_text('A lista anterior continua disponível',timeout=12000)
        overlay.get_by_role('button',name='Voltar').click()
        self.home(page)
        page.wait_for_function("""key=>{
            var profiles=JSON.parse(localStorage.getItem(key)||'{}').profiles||[];
            return profiles.some(p=>p.id==='quota_family'&&p.name==='Cinema da família')
        }""", arg='wv_profiles_v1:'+owner,timeout=10000)
        self.assertFalse(any('/api/device/provider/connect' in url for url in calls))
        self.assertEqual(server.CATALOG_V3.store.summary(owner),old)
        page.close()


if __name__=='__main__':
    unittest.main()
