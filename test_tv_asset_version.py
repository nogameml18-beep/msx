"""The two shared HTML entries revalidate markup and cache-key the media engines."""
import json
import re
import subprocess
import unittest
from urllib.request import urlopen

import test_catalog_api as fixture


class TvAssetVersionTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown

    def test_tv_revalidates_markup_and_versions_dynamic_engine_urls(self):
        root=f'http://127.0.0.1:{self.http.server_port}'
        for route in ('/tv','/tv?from=msx','/msx/cinema?from=msx&classic=1'):
            with self.subTest(route=route), urlopen(root+route) as response:
                values = response.headers.get_all('Cache-Control')
                self.assertEqual(len(values),1)
                self.assertIn('no-cache',values[0])
                self.assertIn('no-store',values[0])
                html=response.read().decode()
                marker=re.search(r'var wvMediaAssetVersion=(\{[^\n]+?\});',html)
                self.assertIsNotNone(marker)
                expected=json.loads(marker.group(1))
                self.assertEqual(set(expected),{'hls','mpegts'})
                match=re.search(r'^function loadMediaLibrary.*$',html,re.M)
                self.assertIsNotNone(match)
                js='const urls=[];var mediaLoads={};'+marker.group(0)+'''var document={head:{appendChild(s){urls.push(s.src);s.onload()}}};function el(){return {}};'''+match.group(0)+'''\nloadMediaLibrary('hls');loadMediaLibrary('mpegts');console.log(JSON.stringify(urls));'''
                actual=json.loads(subprocess.check_output(['node','-e',js],text=True))
                for name, url in zip(('hls','mpegts'),actual):
                    self.assertRegex(expected[name],r'^[0-9a-f]{12}$')
                    self.assertEqual(url,f'/media/{name}.min.js?v={expected[name]}')
                    with urlopen(root+url) as asset:
                        self.assertEqual(asset.status,200)
                        self.assertTrue(asset.headers['Content-Type'].startswith('application/javascript'))
                        self.assertGreater(len(asset.read()),10000)

    def test_native_json_and_plugin_never_cache_activation(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        # Plugin sem versão: no-store. Start: cache curto (60s).
        with urlopen(origin+'/msx/plugin.html') as response:
            self.assertEqual(response.headers.get_all('Cache-Control'),
                             ['no-store, no-cache, must-revalidate, max-age=0'])
            self.assertEqual(response.headers['Pragma'],'no-cache')
            self.assertEqual(response.headers['Expires'],'0')
            self.assertEqual(response.headers['Vary'],'Origin, User-Agent')
            self.assertNotIn('wvMediaAssetVersion',response.read().decode())
        with urlopen(origin+'/msx/start.json') as response:
            self.assertEqual(response.headers.get_all('Cache-Control'),
                             ['private, max-age=60, must-revalidate'])
            self.assertIsNone(response.headers['Pragma'])
            self.assertEqual(response.headers['Vary'],'Origin, User-Agent')
            self.assertNotIn('wvMediaAssetVersion',response.read().decode())
