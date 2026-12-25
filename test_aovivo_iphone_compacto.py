"""Ao Vivo iPhone compacto + reprodução sem câmera lenta (pós-#288)."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).parent


class AoVivoIphoneCompactoTests(unittest.TestCase):
    def test_compacto_e_reproducao(self):
        sheet = (ROOT / "cinema_mobile_live_sheet.py").read_text()
        for marker in ("Ao Vivo iPhone compacto real", "height:54px!important",
                       "30dvh*16/9", "wvGradeRemaining{flex:0 0 auto!important;white-space:nowrap!important",
                       "min-height:42px!important"):
            self.assertIn(marker, sheet)
        for name in ("server.py", "msx_classic.html"):
            src = (ROOT / name).read_text()
            self.assertNotIn("v.playbackRate=.9", src, name)
            self.assertIn("stashInitialSize:2048*1024", src, name)
            self.assertIn("ahead>=Math.min(reserveTarget,2)", src, name)
            self.assertIn("droppedVideoFrames/q.totalVideoFrames>.08", src, name)
        classic = (ROOT / "msx_classic.html").read_text()
        self.assertIn("Ao Vivo iPhone compacto real", classic)


if __name__ == "__main__":
    unittest.main()
