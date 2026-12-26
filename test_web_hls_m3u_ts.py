import pathlib, unittest
ROOT=pathlib.Path(__file__).parent
class WebHlsM3uTs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=(ROOT/'server.py').read_text()
        cls.classic=(ROOT/'msx_classic.html').read_text()
        cls.catalog=(ROOT/'catalog_store.py').read_text()
        cls.osd=(ROOT/'cinema_fullscreen_osd.py').read_text()
    def both(self,m):
        self.assertIn(m,self.server);self.assertIn(m,self.classic)
    def test_auto_ios_pede_m3u8_todos_caminhos(self):
        self.both('function liveRequestedOutput(override)')
        self.both('liveFormatArgs(args,override)')
        self.both('liveFormatArgs(args)')
        self.both("liveFormatArgs({seq:i.seq,relay_hls:true},override)")
        self.both("liveFormatArgs({token:deviceToken,version:revision,seq:item.seq,relay_hls:true})")
    def test_m3u_ts_so_deriva_padrao_xtream(self):
        self.assertIn(r"r'/live/[^/]+/[^/]+/[^/]+\.ts'",self.server)
        self.assertIn('Fonte M3U MPEG-TS sem variante HLS derivável',self.server)
        self.assertIn('M3U MPEG-TS → variante HLS derivada (.m3u8)',self.server)
    def test_deteccao_lista_canal_e_diagnostico(self):
        self.assertIn("'live_format':{'dominant':dominant",self.catalog)
        self.both('liveNoteDetectedFormat')
        self.both('Escolha do formato')
        self.both('Formato detectado')
        self.both('wv_live_format_detected')
    def test_rebuffer_antes_de_pixelizar(self):
        self.both('earlyTs')
        self.both('downloadStale>2500')
        self.both('ahead<5')
    def test_pos305_reserva_real_e_rebuffer_cedo(self):
        self.both('reserveTarget>=10?7000:reserveTarget>=5?6000:1800')
        self.both('ahead>=Math.min(reserveTarget,reserveTarget>=10?6:4)')
        self.both('end-v.currentTime>reserveTarget+6')
        self.both('ahead<1.2&&metric._wvLowBuffer>=2')
        self.both('Math.max(4,ahead+4)')
        self.both('metric.maxBufferAhead=Math.max(metric.maxBufferAhead||0,ahead)')
    def test_pos305_diagnostico_todas_superficies(self):
        self.both("'Formato detectado: '+(m.detectedFormat")
        self.both("'Escolha do formato: '+(m.formatChoice")
        self.both('detectedFormat:(typeof liveDetectedFormatText')
    def test_pos305_modal_e_osd(self):
        self.assertIn('min-height:120px!important',self.osd)
        self.assertIn('pos-305: Top10',self.osd)
        self.assertNotIn('contain:paint',self.osd)
    def test_osd_sem_sobreposicao(self):
        self.assertIn('pos-300 OSD',self.osd)
        self.assertIn('#wvLiveDiagnostics .wvLiveStats',self.osd)
        self.assertIn('scrollbar-width:none!important',self.osd)
if __name__=='__main__':unittest.main()
