"""Pixelacao/ghosting iPhone pos-#291 + diagnostico de rajadas."""
import pathlib, unittest
ROOT=pathlib.Path(__file__).parent
class PixelGhostTests(unittest.TestCase):
 def test_rajadas_stash_worker_rebuffer(self):
  for name in ("server.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   self.assertIn("stashInitialSize:2048*1024",src,name)
   self.assertIn("stashInitialSize:4096*1024",src,name)
   self.assertIn("enableWorker:typeof Worker==='function'",src,name)
   self.assertIn("lazyLoad:false,deferLoadAfterSourceOpen:false",src,name)
   self.assertIn("metric._wvRebuffer",src,name)
   self.assertIn("ahead>=2.5||Date.now()-metric._wvRebuffer>6000",src,name)
   self.assertIn("ahead<.35&&metric._wvLowBuffer>=2",src,name)
   tick=src[src.find("function liveBufferReserveTick()"):src.find("function liveBufferReserveTick()")+2600]
   self.assertNotIn("playbackRate=0.9",tick,name)
 def test_epg_sem_piscar(self):
  for name in ("server.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   self.assertIn("epgSettled=false",src,name)
   self.assertIn("unavailable.hidden=!epgSettled||!!(current||next.length)",src,name)
   self.assertIn("nowCard.hidden=true;upcoming.hidden=true;unavailable.hidden=true;",src,name)
 def test_overlays_opacos_e_toast(self):
  for name in ("cinema_mobile_live_sheet.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   self.assertIn(".wvHomePreload,.wvCatalogSync{background:#07080b!important;transition:none!important",src,name)
   self.assertIn("#play #wvLiveOpenTime{top:auto!important;bottom:calc(10px",src,name)
  self.assertIn("bottom:calc(10px + env(safe-area-inset-bottom,0px));left:10px",(ROOT/"tv_parity_player.py").read_text())
 def test_relay_captura_rajada(self):
  src=(ROOT/"tv_media_relay.py").read_text()
  self.assertIn("CHUNK=64*1024",src)
  self.assertIn("socket.SO_RCVBUF,socket.SO_SNDBUF",src)
  self.assertIn("512*1024",src)
if __name__=="__main__": unittest.main()
