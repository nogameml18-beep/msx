"""Filmes VOD no iPhone (web/PWA sem from=msx) usam o caminho compatível."""
import unittest
from pathlib import Path

BASE = Path(__file__).parent


class VodIphoneTests(unittest.TestCase):
    def shells(self):
        return {
            'msx-tv': (BASE / 'server.py').read_text(encoding='utf-8'),
            'classic': (BASE / 'msx_classic.html').read_text(encoding='utf-8'),
        }

    def test_web_vod_not_gated_on_msx_launch(self):
        for name, html in self.shells().items():
            with self.subTest(shell=name):
                self.assertIn(
                    "function wvWebVodEligible(){\n return !window.WhoVisionNative&&", html)
                self.assertIn(
                    "return !!(!window.WhoVisionNative&&item&&", html)
                # Android native bridge keeps its own player; MSX dispatch
                # remains MSX-only.
                self.assertIn("if(!wvMsxHost)return false;", html)

    def test_direct_failure_falls_back_to_compatible(self):
        for name, html in self.shells().items():
            with self.subTest(shell=name):
                self.assertIn(
                    "wvWebVodLaunch(chosen,true,null,true))return;", html)

    def test_error_layout_and_dark_first_paint(self):
        for name, html in self.shells().items():
            with self.subTest(shell=name):
                self.assertIn("html{background:#09080e}", html)
                self.assertIn(".cinemaMode #playMsg{bottom:162px", html)
                self.assertIn(".cinemaMode #playRetry{bottom:222px}", html)


if __name__ == '__main__':
    unittest.main()
