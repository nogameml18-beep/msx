"""Authorized TV artwork and codec handoff regression tests."""
import http.client
import io
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import artwork_thumbs
import server
import test_artwork_thumbs as fixture_art
import test_catalog_api as fixture_api


class TvUniversalArtworkTests(unittest.TestCase):
    setUp = fixture_api.ApiTests.setUp
    tearDown = fixture_api.ApiTests.tearDown
    post = fixture_api.ApiTests.post
    legacy_playlist = fixture_api.ApiTests.legacy_playlist

    def test_lg_and_samsung_use_scoped_jpeg_for_registered_http_artwork(self):
        _, device, _ = self.post('/api/device/register', {})
        self.legacy_playlist(device)
        _, _, cookie = self.post('/api/admin/login', {
            'email': 'admin@example.invalid', 'password': server.PASSWORD})
        cookie = cookie.split(';')[0]
        self.assertEqual(self.post('/api/admin/update', {
            'action': 'activate', 'code': device['code'], 'name': 'Teste', 'days': 30},
            cookie)[0], 200)
        playlist = b'''#EXTM3U
#EXTINF:-1 group-title="Filmes" tvg-logo="http://covers.example.org/images/movie.png",Example movie
https://example.invalid/movie/1.mp4
#EXTINF:-1 group-title="TV" tvg-logo="http://covers.example.org/images/live.png",Example channel
https://example.invalid/live/2.m3u8
#EXTINF:-1 group-title="TV" tvg-logo="http://127.0.0.1/images/logo.png",Rejected channel
https://example.invalid/live/3.m3u8
'''
        version = server.CATALOG_V3.store.import_stream(device['code'], io.BytesIO(playlist))['version']
        fetch = Mock(return_value=(fixture_art.artwork(), 'image/png'))

        def check_get(path, agent, expected):
            conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
            try:
                conn.request('GET', path, headers={'User-Agent': agent})
                response = conn.getresponse()
                data = response.read()
                self.assertEqual(response.status, expected)
                if expected == 200:
                    self.assertEqual(response.getheader('Content-Type'), 'image/jpeg')
                    with Image.open(io.BytesIO(data)) as image:
                        self.assertEqual(image.format, 'JPEG')
            finally:
                conn.close()

        with patch.object(server, 'ARTWORK_THUMBS', artwork_thumbs.ArtworkThumbs(fetch=fetch)):
            args = {'token': device['token'], 'version': version, 'artwork_thumbs': True}
            status, page, _ = self.post('/api/device/catalog/page', {**args, 'kind': 'live'})
            self.assertEqual(status, 200)
            rows = {item['name']: item for item in page['items']}
            self.assertNotIn('thumb', rows['Rejected channel'])
            live = rows['Example channel']['thumb']
            status, page, _ = self.post('/api/device/catalog/vod-browse', {**args, 'kind': 'movie'})
            self.assertEqual(status, 200)
            movie, = page['items']
            self.assertNotIn('_relay_logo', movie)
            check_get(movie['thumb'], 'Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/53', 200)
            check_get(live, 'Mozilla/5.0 (SMART-TV; Linux; Tizen 4.0) Chrome/56', 200)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(self.post('/api/device/catalog/page', {
                **args, 'token': 'not-a-device-token', 'kind': 'live'})[0], 401)
            check_get(live + '?url=http://example.invalid', 'Tizen', 404)
            with server.connect() as db:
                db.execute('UPDATE devices SET blocked=1 WHERE code=?', (device['code'],))
            check_get(live, 'Web0S', 404)
            self.assertEqual(fetch.call_count, 2)


@unittest.skipUnless(shutil.which('node'), 'Node obrigatório para executar o trecho JavaScript')
class TvUniversalCodecTests(unittest.TestCase):
    def test_legacy_live_handoff_is_explicit_and_limited_to_current_principal_items(self):
        with open(server.__file__, encoding='utf-8') as f:
            source = f.read()
        script = source[source.index('function nativeSelectionRecord('):source.index('function returnSelectionToMsx(')]
        checks = r'''
const assert=require('node:assert/strict');
let msxCinema=true, active=true, wvMsxHost=true, wvMsxHtmlOnly=false, rev='catalog-v1', profileId='principal',
    profileDevice='device', licenseInfo={playlist_id:'list'}, v3={direct:true,version:rev};
let saved=[], registry=null, focused=0, elements={};
const $=id=>elements[id]||(elements[id]={focus(){focused++},querySelector(){return {}}});
const show=(id, visible)=>{$(id).visible=visible};
const localRead=()=>registry;
const localWrite=(key, value)=>{saved.push([key,value]);return true};
const mediaLoadingState=()=>{};
const video={_wvMetric:{failure:'FORMAT'},classList:{add(name){assert.equal(name,'hidden')}}};
const movie={direct:true,version:rev,kind:'live',id:'1',category:'2',url:'private',token:'secret'};
assert.equal(wvOfferNativeCodecFallback(video,movie),true);
assert.equal(focused,1);
assert.equal(saved.length,0);
assert.equal($('playNativeReturn').visible,true);
assert.equal(queueNativeSelection(movie), true);
assert.equal(Object.hasOwn(saved[0][1],'token'),false);
assert.equal(Object.hasOwn(saved[0][1],'url'),false);
video._wvMetric.failure='NETWORK';
assert.equal(wvOfferNativeCodecFallback(video,movie),false);
video._wvMetric.failure='DECODE';
assert.equal(wvOfferNativeCodecFallback(video,{...movie,version:'stale'}),false);
assert.equal(wvOfferNativeCodecFallback(video,{...movie,kind:'series'}),false);
assert.equal(wvOfferNativeCodecFallback(video,{...movie,kind:'movie'}),false);
profileId='child';
assert.equal(wvOfferNativeCodecFallback(video,movie),false);
profileId='principal'; wvMsxHtmlOnly=true;
assert.equal(wvOfferNativeCodecFallback(video,movie),false);
assert.equal(focused,1);   // no native fallback button opened on modern MSX.
wvMsxHtmlOnly=false; wvMsxHost=false;
assert.equal(wvOfferNativeCodecFallback(video,movie),false);
'''
        result = subprocess.run(['node', '-'], input=script + checks, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
