"""Correção geral iPhone após validação real falhar (25/12).

Abertura sem logo duplicada/toque engolido, Assistir sem layout shift,
VOD com fallback compatível e mensagem única, buffer com reserva real,
safe-area final e preview sem corte.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class IphoneGeralTests(unittest.TestCase):
    def test_opening_tap_never_swallowed_and_no_duplicate_logo(self):
        src = read("opening_animation.py")
        self.assertIn("wvOpeningHasPoster", src)
        self.assertIn("if(!playing){startWithSound();return}", src)
        # Rede lenta vira splash de toque, nunca some em silêncio.
        self.assertIn("if(!finished&&!playing&&!tapMode)enterTapMode();", src)
        self.assertNotIn("video.readyState<3)finish()", src)

    def test_splash_sizes_new_iphones(self):
        src = read("brand_assets.py")
        for size in ("(1320, 2868, 3)", "(1260, 2736, 3)", "(1206, 2622, 3)"):
            self.assertIn(size, src)

    def test_details_backdrop_reserved_no_layout_shift(self):
        src = read("cinema_premium_details.py")
        self.assertIn(".wvmdBackdrop{position:relative;display:block", src)
        self.assertNotIn(".wvmdBackdrop{position:relative;display:none", src)

    def test_nav_no_content_visibility_shift(self):
        self.assertNotIn("content-visibility:auto", read("nav_iphone.py"))

    def test_vod_compat_fallback_and_single_message(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("s.compatTried=true;return wvWebVodLaunch(item,true,offset,'compat')", src, name)
            self.assertIn("mediaLoadingState(v,'opening',preparation);$('playMsg').textContent='';", src, name)
            self.assertNotIn("$('playMsg').textContent=preparation", src, name)

    def test_buffer_reserve_and_unified_settings(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("liveBufferReserveTick", src, name)
            self.assertNotIn("v.playbackRate=.9", src, name)
            self.assertIn("liveBufferSettings));", src, name)
            self.assertNotIn("cycle('buffer'", src, name)

    def test_safe_area_final_and_preview(self):
        src = read("cinema_fullscreen_osd.py")
        self.assertIn("safe-area final", src)
        self.assertIn("env(safe-area-inset-top,0px))!important", src)
        self.assertIn("wvVodLoading #playMsg{display:none!important}", src)
        self.assertIn(".playBlocked{", src)


if __name__ == "__main__":
    unittest.main()
