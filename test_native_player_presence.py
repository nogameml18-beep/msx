"""Contrato da fonte nativa NativePlayerPresence (sem gerar APK).

O fonte vive em android-native/ (branch do app nativo); nesta base ele é
entregue para o próximo build. O APK já instalado não muda até lá.
"""
import os
import unittest

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    'android-native', 'app', 'src')
MAIN = os.path.join(BASE, 'main', 'java', 'online', 'whovision', 'tv',
                    'nativeapp', 'NativePlayerPresence.java')
TEST = os.path.join(BASE, 'test', 'java', 'online', 'whovision', 'tv',
                    'nativeapp', 'NativePlayerPresenceTest.java')


class NativePlayerPresenceSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(MAIN, encoding='utf-8') as handle:
            cls.source = handle.read()

    def test_heartbeat_endpoint_and_interval(self):
        self.assertIn('"/api/device/player-presence"', self.source)
        self.assertIn('HEARTBEAT_SECONDS = 15L', self.source)
        self.assertIn('"Authorization"', self.source)
        self.assertIn('"Bearer "', self.source)

    def test_surfaces_preview_fullscreen_vod(self):
        for wire in ('PREVIEW("preview")', 'FULLSCREEN("fullscreen")',
                     'VOD("vod")'):
            self.assertIn(wire, self.source)
        self.assertIn('setSurface', self.source)
        self.assertIn('void stop()', self.source)

    def test_payload_never_carries_url_or_credentials(self):
        payload = self.source[self.source.index('static String payload'):]
        payload = payload[:payload.index('private static void field')]
        for forbidden in ('"url"', '"password"', '"username"', '"token"',
                          'stream_url', 'video_url'):
            self.assertNotIn(forbidden, payload)
        for field in ('"session"', '"surface"', 'content',
                      '"app_version"', '"platform"', '"profile"'):
            self.assertIn(field, payload)

    def test_unit_test_source_present(self):
        with open(TEST, encoding='utf-8') as handle:
            test = handle.read()
        self.assertIn('NativePlayerPresenceTest', test)
        self.assertIn('surface', test)


if __name__ == '__main__':
    unittest.main()
