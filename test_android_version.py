import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

import server


class AndroidVersionTest(unittest.TestCase):
    def get(self, **values):
        with patch.dict(os.environ, values, clear=True), patch.object(server, 'PUBLIC_ORIGINS', ()):
            with ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
                worker = threading.Thread(target=http.serve_forever, args=(0.01,))
                worker.start()
                try:
                    with build_opener(ProxyHandler({})).open('http://127.0.0.1:%d/api/android/version' % http.server_port, timeout=3) as res:
                        self.assertEqual(res.status, 200)
                        self.assertEqual(res.headers.get_content_type(), 'application/json')
                        self.assertEqual(res.headers['Cache-Control'], 'no-store')
                        return json.load(res)
                finally:
                    http.shutdown()
                    worker.join()

    def test_public_metadata(self):
        url = 'https://tv.whovision.online/downloads/WhoVision-TV.apk'
        values = dict(ANDROID_LATEST_VERSION_CODE='3', ANDROID_LATEST_VERSION_NAME='1.2.0',
                      ANDROID_LATEST_APK_URL=url, ANDROID_LATEST_CHANGELOG='Correções')
        self.assertEqual(self.get(**values, ANDROID_UPDATE_MANDATORY='TRUE'),
                         dict(versionCode=3, versionName='1.2.0', apkUrl=url,
                              changelog='Correções', mandatory=True))
        self.assertIs(self.get(**values)['mandatory'], False)

    def test_unconfigured_or_invalid_never_blocks(self):
        disabled = dict(versionCode=0, versionName='', apkUrl='', changelog='', mandatory=False)
        self.assertEqual(self.get(), disabled)
        for code, url in [('bad','https://example.org/a'), ('2','http://example.org/a'),
                          ('2','https://user@example.org/a'), ('2','https://[bad'), ('2','')]:
            with self.subTest(code=code, url=url):
                self.assertEqual(self.get(ANDROID_LATEST_VERSION_CODE=code,
                    ANDROID_LATEST_VERSION_NAME='1.1', ANDROID_LATEST_APK_URL=url,
                    ANDROID_UPDATE_MANDATORY='1'), disabled)
