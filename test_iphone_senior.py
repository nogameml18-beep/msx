"""Correcao senior iPhone pos-#289: reserva curta, categoria, ghosting."""
import pathlib, unittest
ROOT=pathlib.Path(__file__).parent
class SeniorTests(unittest.TestCase):
 def test_reserva_e_stall(self):
  for name in ("server.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   self.assertIn("reserveTarget>=5?2600:1800",src,name)
   self.assertNotIn("reserveTarget>=5?8000:6000",src,name)
   self.assertIn("mediaLoadingState(v,'ready');msg('Criando reserva",src,name)
   self.assertIn("stallChecks<4",src,name)
   self.assertIn("_wvLowBuffer>=2",src,name)
   self.assertIn("wvLiveCategoryStatus",src,name)
 def test_sheet_sem_ghosting(self):
  for name in ("cinema_mobile_live_sheet.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   for marker in ("Correcao senior iPhone","background:#05030b!important",
                  "contain:layout paint!important","wvLiveCategoryStatus[hidden]",
                  "env(safe-area-inset-top,0px)"):
    self.assertIn(marker,src,(name,marker))
 def test_diagnostico_buffer_real(self):
  for name in ("tv_parity_player.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   self.assertIn("metric.maxBufferAhead",src,name)
   self.assertIn("r.start(n)<=t+.35",src,name)
if __name__=="__main__": unittest.main()
