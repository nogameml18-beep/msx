"""HTTP contracts for device/profile/playlist-scoped movie favorites."""
import io
import json
import time
import unittest
from urllib.parse import urlencode

import server
import test_catalog_api as fixtures
import test_android_cloud_backend as android_fixture
from unittest.mock import patch


FAVORITES='/api/device/movie/favorites'
CATALOG=b'''#EXTM3U
#EXTINF:-1 tvg-logo="https://example.invalid/private/credential/id.jpg" group-title="Filmes",O filme
https://example.invalid/movie/fixture-user/fixture-pass/1.mkv
#EXTINF:-1 group-title="Adultos",Restrito
https://example.invalid/movie/fixture-user/fixture-pass/2.mkv
#EXTINF:-1 group-title="Canais",Canal
https://example.invalid/live/fixture-user/fixture-pass/3.ts
'''


class MovieFavoriteTests(unittest.TestCase):
    setUp=fixtures.ApiTests.setUp
    tearDown=fixtures.ApiTests.tearDown
    post=fixtures.ApiTests.post
    register=android_fixture.AndroidCloudBackendTests.register
    admin=android_fixture.AndroidCloudBackendTests.admin

    def license(self, device):
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))

    def setup_catalog(self, device):
        owner=device['code']
        server.CATALOG_V3.store.import_stream(owner,io.BytesIO(CATALOG))
        rev=server.CATALOG_V3.store.summary(owner)['version']
        rows={r['name']:r for r in server.CATALOG_V3.store.page(owner,version=rev)['items']}
        return rev,rows

    def command(self, device, version, *, profile='principal', action='list', expected=200, **extra):
        status,data,_=self.post(FAVORITES,{'token':device['token'],'version':version,'profile':profile,'action':action,**extra})
        self.assertEqual(status,expected,data)
        return data

    def test_m3u_favorites_tombstones_are_scoped_to_device_profile_and_revision(self):
        d,other=self.register(),self.register()
        self.license(d);self.license(other)
        ver,rows=self.setup_catalog(d)
        ver_other,_=self.setup_catalog(other)
        seq=rows['O filme']['seq']
        args={'action':'set','seq':seq,'favorite':True}
        saved=self.command(d,ver,**args)
        self.assertTrue(saved['favorite'])
        self.assertEqual(saved['item']['seq'],seq)
        self.assertEqual(saved['item']['name'],'O filme')
        self.assertEqual(saved['item']['version'],ver)
        self.assertEqual(self.command(d,ver,profile='paulo')['entries'],[])
        self.assertEqual(self.command(other,ver_other)['entries'],[])
        self.assertEqual(self.command(other,ver,expected=409)['error'],'Lista alterada; atualize o catálogo')
        self.assertEqual(self.command(d,ver)['entries'],[{'item':saved['item'],'favorite':True}])
        self.command(d,ver,action='set',seq=seq,favorite=False)
        self.assertEqual(self.command(d,ver)['entries'],[{'item':saved['item'],'favorite':False}])
        replacement,_=self.setup_catalog(d)
        self.command(d,ver,expected=409)
        self.assertEqual(self.command(d,replacement)['entries'],[])
        with server.connect() as db:
            raw=' '.join(db.iterdump())
        self.assertNotIn('fixture-pass',raw)
        self.assertNotIn('credential/id.jpg',raw)
        self.assertNotIn('url',saved['item'])

    def test_invalid_items_adult_and_revoked_access_do_not_expose_or_change_favorites(self):
        d=self.register();self.license(d)
        version,rows=self.setup_catalog(d)
        for profile in ('_', 'principal'):
            self.command(d,version,action='set',profile=profile,seq=rows['Restrito']['seq'],
                         favorite=True,parental_filter=False,expected=404)
        self.command(d,version,action='set',seq=rows['Canal']['seq'],favorite=True,expected=404)
        self.command(d,version,action='set',seq=rows['O filme']['seq'],favorite=True,url='https://forbidden.invalid/',expected=400)
        self.command(d,version,action='set',seq=True,favorite=True,expected=400)
        self.command(d,version,profile='a/b',expected=400)
        self.command(dict(token='x'*43),version,expected=401)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(d['code'],))
        self.command(d,version,expected=403)

    def test_legacy_and_direct_reference_use_server_metadata_not_playable_urls(self):
        legacy=self.register();self.license(legacy)
        payload=json.dumps([{'name':'Legado','group':'Filmes','url':'https://example.invalid/movie/fake/a.mp4'}])
        with server.connect() as db:
            db.execute('UPDATE devices SET playlist=? WHERE code=?',(payload,legacy['code']))
        ver=server.digest(payload)
        saved=self.command(legacy,ver,action='set',legacy_index=0,favorite=True)
        self.assertEqual(saved['item']['_wvLegacyIndex'],0)
        self.assertEqual(saved['item']['name'],'Legado')
        self.assertNotIn('https://',json.dumps(saved))
        self.command(legacy,ver,action='set',legacy_index=1,favorite=True,expected=404)
        direct=self.register()
        admin=self.admin()
        raw='https://example.invalid/get.php?'+urlencode({'username':'alice','password':'fixture-xtream-secret','output':'m3u8'})
        self.license(direct)
        status,job,_=self.post('/api/admin/catalog/import',{'code':direct['code'],'url':raw,'apply_on_device':True},admin)
        self.assertEqual(status,202,job)
        self.assertTrue(server.CATALOG_V3.process_one())
        source=server.CATALOG_V3.direct_source(direct['code'])
        self.assertIsNotNone(source)
        saved=self.command(direct,source[0],action='set',category='1',id='7',favorite=True)
        self.assertEqual(saved['item'],{'kind':'movie','name':'Item 7','version':source[0],'id':'7','category':'1','direct':True})
        self.command(direct,source[0],action='set',category='2',id='7',favorite=True,expected=404)
        self.assertEqual(self.command(direct,source[0])['entries'],[{'item':saved['item'],'favorite':True}])
        with patch.object(server.CATALOG_V3.direct,'categories',return_value=[{'id':'1','name':'Adultos'}]):
            self.assertEqual(self.command(direct,source[0])['entries'],[])

    def test_sync_cap_keeps_existing_entries_and_tombstones(self):
        from movie_favorites import _SCOPE_LIMIT
        d=self.register();self.license(d)
        payload=json.dumps([
            {'name':'Um','group':'Filmes','url':'https://example.invalid/movie/1.mp4'},
            {'name':'Dois','group':'Filmes','url':'https://example.invalid/movie/2.mp4'},
        ])
        with server.connect() as db:
            db.execute('UPDATE devices SET playlist=? WHERE code=?',(payload,d['code']))
        version=server.digest(payload)
        self.assertGreater(_SCOPE_LIMIT,1)
        with patch('movie_favorites._SCOPE_LIMIT',1):
            one=self.command(d,version,action='set',legacy_index=0,favorite=True)
            self.command(d,version,action='set',legacy_index=1,favorite=True,expected=409)
            self.command(d,version,action='set',legacy_index=0,favorite=False)
            self.assertEqual(self.command(d,version)['entries'],[{'item':one['item'],'favorite':False}])


if __name__=='__main__':
    unittest.main()
