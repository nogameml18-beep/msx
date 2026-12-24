"""The actual Home artwork API survives service cache reconstruction."""
import contextlib
import http.client
import io
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
import artwork_thumbs as thumbs
import server
import test_catalog_api as fixture

def photo(size=(1440,900)):
    out=io.BytesIO()
    Image.new('RGB',size,'#2468ab').save(out,'WEBP')
    return out.getvalue(),'image/webp'

class DurableArtwork(unittest.TestCase):
    def test_persistent_grant_jpeg_session_rotation_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cache.sqlite'
            state=['secret-session-a']
            args=dict(persistent_path=path,stamp=lambda scope:state[0],disk_bytes=8*1024*1024)
            src='https://covers.example.org/posters/frame.webp?sig=PRIVATE-QUERY'
            scope=('d','o','rev-1')
            fetch=Mock(return_value=photo())
            a=thumbs.ArtworkThumbs(fetch=fetch,**args)
            self.assertIsNotNone(a.disk)
            ref=a.issue(src,scope,backdrop=True)
            ticket=ref.removeprefix(thumbs.PREFIX)
            grant=a.grant(ticket)
            jpeg=a.render(grant)
            self.assertTrue(jpeg)
            with Image.open(io.BytesIO(jpeg)) as image:
                self.assertEqual(image.format,'JPEG')
                self.assertGreater(image.width,960)
                self.assertLessEqual(image.width,1280)
                self.assertLessEqual(image.height,720)
            b=thumbs.ArtworkThumbs(fetch=Mock(side_effect=AssertionError('cached bytes must survive restart')),**args)
            self.assertEqual(b.issue(src,scope,backdrop=True),ref)
            self.assertEqual(b.render(b.grant(ticket)),jpeg)
            self.assertEqual(b.source_status(thumbs.provider_url(src),scope,backdrop=True),200)
            self.assertNotIn(b'PRIVATE-QUERY',path.read_bytes())
            state[0]='secret-session-b'
            self.assertIsNone(b.grant(ticket))
            new=b.issue(src,scope,backdrop=True)
            self.assertNotEqual(new,ref)
            b.invalidate('o','rev-2')
            self.assertIsNone(b.grant(new.removeprefix(thumbs.PREFIX)))
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM artwork').fetchone()[0],0)

    def test_memory_fallback_grant_is_also_session_scoped(self):
        stamp=['session-a']
        cache=thumbs.ArtworkThumbs(stamp=lambda _:stamp[0])
        scope=('device','owner','rev')
        src='https://covers.example.org/posters/frame.jpg'
        first=cache.issue(src,scope)
        self.assertIsNotNone(cache.grant(first.removeprefix(thumbs.PREFIX)))
        stamp[0]='session-b'
        self.assertIsNone(cache.grant(first.removeprefix(thumbs.PREFIX)))
        self.assertNotEqual(cache.issue(src,scope),first)

    def test_noisy_hero_resizes_within_wire_cap_instead_of_missing(self):
        raw=io.BytesIO()
        Image.effect_noise((1920,1080),100).convert('RGB').save(raw,'PNG')
        with patch.object(thumbs,'MAX_RESULT',120*1024):
            result=thumbs.resize(raw.getvalue(),'image/png',thumbs.BACKDROP_SIZE)
            self.assertTrue(result)
            self.assertLessEqual(len(result),120*1024)
            with Image.open(io.BytesIO(result)) as output:
                self.assertEqual(output.format,'JPEG')
                self.assertLessEqual(output.width,1280)
                self.assertGreaterEqual(output.width,700)

    def test_direct_only_still_direct_and_svg_never_proxied(self):
        with tempfile.TemporaryDirectory() as d:
            cache=thumbs.ArtworkThumbs(persistent_path=Path(d)/'cache.sqlite',stamp=lambda _: 'stamp')
            scope=('d','o','r')
            with patch.dict('os.environ',{'WV_DIRECT_ARTWORK_ORIGINS':'https://art.example.org/posters','WV_ARTWORK_PROXY_FALLBACK':'true'}):
                result,_=thumbs.select_playlist_art(cache,['https://art.example.org/posters/movie.jpg'],scope)
                self.assertTrue(result.startswith(thumbs.PREFIX))
                result,_=thumbs.select_playlist_art(cache,['https://art.example.org/posters/vector.svg'],scope)
                self.assertEqual(result,'https://art.example.org/posters/vector.svg')
                with patch.dict('os.environ',{'WV_ARTWORK_PROXY_FALLBACK':'false'}):
                    result,_=thumbs.select_playlist_art(cache,['https://art.example.org/posters/movie.jpg'],scope)
                    self.assertEqual(result,'https://art.example.org/posters/movie.jpg')

class DurableArtworkAPI(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post
    def get(self,path,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=6)
        try:
            c.request('GET',path,headers=headers or {})
            r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def test_restart_revalidates_etag_and_never_serves_deleted_grant(self):
        status,device,_=self.post('/api/device/register',{})
        self.assertEqual(status,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        playlist=b'#EXTM3U\n#EXTINF:-1 group-title="Films" tvg-logo="http://images.example.org/posters/cover.webp?sig=never-show",Example\nhttps://catalog.example.org/movie/1.mp4\n'
        rev=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(playlist))['version']
        path=Path(self.tmp.name)/'art.sqlite'
        arg=dict(persistent_path=path,stamp=server.artwork_session_stamp)
        fetch=Mock(return_value=photo((960,1440)))
        a=thumbs.ArtworkThumbs(fetch=fetch,**arg)
        with patch.object(server,'ARTWORK_THUMBS',a):
            code,body,_=self.post('/api/device/catalog/page',dict(token=device['token'],version=rev,kind='movie',artwork_thumbs=True))
            self.assertEqual(code,200)
            ref=body['items'][0]['thumb']
            status,headers,jpeg=self.get(ref)
            self.assertEqual(status,200)
            self.assertIn('private',headers['Cache-Control'])
            self.assertIn('must-revalidate',headers['Cache-Control'])
            self.assertNotIn('never-show',str(body))
            self.assertTrue(jpeg)
        b=thumbs.ArtworkThumbs(fetch=Mock(side_effect=AssertionError('restart must not call origin')),**arg)
        server.CATALOG_V3.artwork_invalidate=b.invalidate
        with patch.object(server,'ARTWORK_THUMBS',b):
            code,body,_=self.post('/api/device/catalog/page',dict(token=device['token'],version=rev,kind='movie',artwork_thumbs=True))
            self.assertEqual(body['items'][0]['thumb'],ref)
            self.assertEqual(self.get(ref)[2],jpeg)
            self.assertEqual(self.get(ref,{'If-None-Match':headers['ETag']})[0],304)
            # A logout during a slow render must also invalidate the HTTP
            # response, even though the catalogue revision did not change.
            render=b.render_status
            def logout_during_render(grant,**kwargs):
                result=render(grant,**kwargs)
                with server.connect() as db:
                    db.execute('UPDATE devices SET force_logout_at=? WHERE code=?',(int(time.time()),device['code']))
                return result
            with patch.object(b,'render_status',side_effect=logout_during_render):
                self.assertEqual(self.get(ref,{'If-None-Match':headers['ETag']})[0],404)
            server.CATALOG_V3.remove_playlist(device['code'],device['code'])
            self.assertEqual(self.get(ref,{'If-None-Match':headers['ETag']})[0],404)
            self.assertIsNone(b.grant(ref.removeprefix(thumbs.PREFIX)))
