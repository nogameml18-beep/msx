"""Layout/reprodução iPhone pós-#284.

Vídeo 25/12 15:23: layout cortado/desproporcional, primeira imagem
8,6s, troca de canal com Buffer 0,0s, imagem deformada.
Causas: diagnóstico amostrado na borda (não a reserva criada) e com
tempo total incluindo a pausa de reserva; deadline de reserva longo;
cover/zoom deformando o preview; cards/nav sem compactação iPhone.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class LayoutReproducaoIphoneTests(unittest.TestCase):
    def test_reserve_releases_early_and_first_frame_real(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("ahead>=Math.min(reserveTarget,2)", src, name)
            self.assertIn("reserveTarget>=5?2600:1800", src, name)
            self.assertIn(
                "if(metric.firstFrameMs==null)"
                "metric.firstFrameMs=Date.now()-started", src, name)

    def test_diagnostic_uses_reserve_not_edge_sample(self):
        for name in ("tv_parity_player.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("Number(metric.reserveAhead)||0", src, name)
            self.assertIn("metric.firstFrameMs!=null?metric.firstFrameMs",
                          src, name)

    def test_iphone_compact_layout_video_contain(self):
        for name in ("cinema_fullscreen_osd.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("Layout iPhone proporcional pos-#284", src, name)
            self.assertIn("object-fit:contain!important", src, name)
            self.assertIn("env(safe-area-inset-bottom,0px)", src, name)
            self.assertIn("min-height:54px!important", src, name)


if __name__ == "__main__":
    unittest.main()
