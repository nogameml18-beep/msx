"""Navegação iPhone: toque imediato, sem tela branca ao arrastar."""
import unittest
from pathlib import Path

import nav_iphone

BASE = Path(__file__).parent
SHELL = ("<!doctype html><html><head><title>WhoVision</title></head>"
         "<body><div class='rail'></div></body></html>")


class NavIphoneTests(unittest.TestCase):
    def test_dark_canvas_no_side_pan(self):
        html = nav_iphone.apply(SHELL)
        self.assertIn("wv-nav-iphone", html)
        self.assertIn("html{background:#07060c!important", html)
        self.assertIn("overscroll-behavior:none", html)
        self.assertIn("overflow-x:clip", html)
        self.assertIn('name="theme-color" content="#07060c"', html)
        self.assertIn("touch-action:pan-y pinch-zoom", html)
        self.assertIn("overscroll-behavior-x:contain", html)

    def test_immediate_tap_feedback_and_progressive_render(self):
        html = nav_iphone.apply(SHELL)
        self.assertIn("pointerdown", html)
        self.assertIn("wv-nav-pending", html)
        self.assertNotIn("content-visibility:auto", html)  # deslocava toques no iOS
        self.assertIn("backdrop-filter:none!important", html)
        self.assertIn("decoding='async'", html)
        self.assertIn("requestAnimationFrame(flush)", html)

    def test_idempotent_and_wired_in_both_shells(self):
        once = nav_iphone.apply(SHELL)
        self.assertEqual(once, nav_iphone.apply(once))
        server = (BASE / "server.py").read_text(encoding="utf-8")
        self.assertIn("import nav_iphone", server)
        self.assertIn("nav_iphone.apply(login_layout.apply(", server)
        self.assertIn("_classic_template=nav_iphone.apply(", server)
        docker = (BASE / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("nav_iphone.py", docker)


if __name__ == "__main__":
    unittest.main()
