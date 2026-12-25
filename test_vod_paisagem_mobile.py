"""Filmes/series abrem na horizontal no celular (igual Ao Vivo).

Causa: play() do VOD nunca chamava wvMobileEnterFull -- so o
promote do Ao Vivo girava. Filme/serie ficava vertical
letterbox no iPhone. O watcher do runtime de fullscreen gira
assim que #play abre fora do Ao Vivo/preview e desfaz ao
fechar, voltando ao retrato.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

import cinema_fullscreen_osd
import server


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.classic = Path('msx_classic.html').read_text(
            encoding='utf-8')

    def test_vod_landscape_in_bundles_and_classic(self):
        for html in (self.tv, self.cinema, self.classic):
            self.assertIn('wvVodFull', html)
            self.assertIn('function vodWatch()', html)
            self.assertIn('function vodPlayback()', html)
        style = cinema_fullscreen_osd.STYLE
        self.assertIn('#play.wvVodFull .premiumTransport', style)
        self.assertIn('#play.wvVodFull.wvFsLandscape .playerbar',
                      style)
        self.assertIn('safe-area-inset', style)
        self.assertNotIn('backdrop-filter', style)


HARNESS = r"""
const order=[];const handlers={};
function classList(){const s=new Set();return{
 add:(...cs)=>cs.forEach(c=>s.add(c)),
 remove:(...cs)=>cs.forEach(c=>s.delete(c)),
 contains:c=>s.has(c)}}
const play={id:'play',tagName:'SECTION',classList:classList(),
 style:{setProperty(){}},contains:n=>n===video,
 requestFullscreen:function(){order.push('fs');
  document.fullscreenElement=play;return Promise.resolve()}};
const video={id:'video',tagName:'VIDEO',parentNode:play,paused:false,
 error:null,readyState:4,play:()=>Promise.resolve()};
play.classList.add('hidden');
global.window=globalThis;
global.innerWidth=400;global.innerHeight=800;
global.Event=function(type){this.type=type};
global.dispatchEvent=()=>true;
global.addEventListener=(t,f)=>{handlers[t]=f};
global.screen={orientation:{
 lock:m=>{order.push('lock:'+m);return Promise.resolve()},
 unlock:()=>{order.push('unlock')}}};
global.document={body:{classList:classList()},hidden:false,
 fullscreenElement:null,webkitFullscreenElement:null,
 getElementById:id=>({play:play,video:video}[id]||null),
 querySelector:()=>null,
 querySelectorAll:()=>[],
 addEventListener:(t,f)=>{handlers[t]=f},
 exitFullscreen:()=>{order.push('exitfs');
  document.fullscreenElement=null;return Promise.resolve()}};
document.body.classList.add('wvPhoneDevice');
global.location={pathname:'/tv',search:'',
 replace:u=>order.push('replace:'+u)};
global.sessionStorage={getItem:()=>null,setItem(){},removeItem(){}};
global.XMLHttpRequest=function(){};
XMLHttpRequest.prototype.open=function(){};
XMLHttpRequest.prototype.setRequestHeader=function(){};
XMLHttpRequest.prototype.send=function(){
 this.readyState=4;this.status=200;
 this.responseText=JSON.stringify({tv:'0123456789',cinema:'0123456789'});
 this.onreadystatechange()};
__RUNTIME__
function assert(cond,msg){if(!cond){console.error('FAIL '+msg);process.exit(1)}}
const tick=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 /* Catalogo: #play escondido, nada gira. */
 await tick(400);
 assert(!play.classList.contains('wvFsLandscape'),'catalogo nao gira');
 /* Assistir filme: #play abre fora do Ao Vivo -> horizontal. */
 play.classList.remove('hidden');
 await tick(400);
 assert(play.classList.contains('wvVodFull'),'VOD marcado');
 assert(play.classList.contains('wvFsLandscape'),
  'filme abre girado em retrato');
 assert(play.classList.contains('wvFsFill'),'fundo 100% video');
 assert(document.body.classList.contains('wvFsActive'),
  'UI de fundo escondida');
 assert(order.includes('lock:landscape'),'lock paisagem tentado');
 assert(!document.fullscreenElement,
  'overlay girado fora do :fullscreen nativo');
 /* Aparelho girou de verdade: rotacao CSS sai, nativo entra. */
 global.innerWidth=800;global.innerHeight=400;
 handlers.resize();
 await tick(60);
 assert(!play.classList.contains('wvFsLandscape'),
  'paisagem real sem rotacao CSS');
 assert(order.includes('fs'),'fullscreen nativo na paisagem real');
 /* Gesto do sistema sai do fullscreen: fica retrato, sem brigar. */
 document.fullscreenElement=null;
 handlers.fullscreenchange();
 await tick(400);
 assert(!play.classList.contains('wvVodFull'),'gesto sai do VOD full');
 assert(!play.classList.contains('wvFsLandscape'),'sem regirar sozinho');
 assert(order.includes('unlock'),'orientacao liberada');
 /* Voltar fecha o player; proximo filme gira de novo. */
 play.classList.add('hidden');
 await tick(400);
 global.innerWidth=400;global.innerHeight=800;
 play.classList.remove('hidden');
 await tick(400);
 assert(play.classList.contains('wvFsLandscape'),
  'proximo filme gira de novo');
 /* Voltar (stop esconde #play): desfaz e libera orientacao. */
 play.classList.add('hidden');
 await tick(400);
 assert(!play.classList.contains('wvFsLandscape'),'voltar desfaz giro');
 assert(!play.classList.contains('wvVodFull'),'voltar limpa VOD full');
 assert(!document.body.classList.contains('wvFsActive'),
  'voltar restaura UI');
 /* Preview Ao Vivo docked nao gira pelo watcher. */
 play.classList.remove('hidden');
 play.classList.add('wvLiveMode','wvLiveDocked');
 await tick(400);
 assert(!play.classList.contains('wvFsLandscape'),
  'preview docked nao gira');
 console.log('OK '+order.join(','));
 process.exit(0);
})();
"""


class RuntimeNodeTests(unittest.TestCase):
    def test_runtime_behavior(self):
        script = cinema_fullscreen_osd.RUNTIME
        script = script.split('<script>', 1)[1].rsplit('</script>', 1)[0]
        script = script.replace('WV_BUILD_HASH', '0123456789')
        harness = HARNESS.replace('__RUNTIME__', script)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'harness.cjs'
            path.write_text(harness, encoding='utf-8')
            result = subprocess.run(
                ['node', '--check', str(path)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run(
                ['node', str(path)], capture_output=True, text=True,
                timeout=30)
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
            self.assertIn('OK ', result.stdout)


if __name__ == '__main__':
    unittest.main()
