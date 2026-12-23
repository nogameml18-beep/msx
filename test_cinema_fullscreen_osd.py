"""Fullscreen mobile horizontal + OSD tocavel + cache-busting.

Prova: lock paisagem depois do fullscreen ativar, fallback CSS
paisagem quando lock/fullscreen nao gira, OSD de icones por toque
com auto-ocultar, sair restaura, e bundle novo invalida o
documento antigo (meta wv-build + /api/build + ETag/304) sem
apagar caches locais.
"""
import json
import subprocess
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

import cinema_fullscreen_osd
import server
import test_catalog_api as fixture


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema(self):
        for marker in ('wvFsLandscape', 'wvOsdTouch', 'name="wv-build"'):
            self.assertIn(marker, self.tv)
            self.assertIn(marker, self.cinema)
            self.assertNotIn(marker, self.legacy)
        self.assertNotIn('backdrop-filter', cinema_fullscreen_osd.STYLE)

    def test_mobile_detection_exported_to_attached_runtimes(self):
        # Causa raiz pos-#189: wvIsMobile vive no IIFE principal e
        # os runtimes em </body> nunca a viam; wvPhoneDevice,
        # icones e fullscreen mobile nunca ligavam no aparelho.
        self.assertIn('window.wvIsMobile=wvIsMobile', self.tv)
        self.assertIn('window.wvIsMobile=wvIsMobile', self.cinema)
        self.assertNotIn('window.wvIsMobile', self.legacy)
        self.assertIn('.wvLiveContextAside button', self.tv)

    def test_build_hash_embedded(self):
        self.assertIn('content="%s"' % server.TV_BUILD, self.tv)
        self.assertIn('content="%s"' % server.MSX_CINEMA_BUILD, self.cinema)
        self.assertNotIn('WV_BUILD_HASH', self.tv)
        self.assertNotIn('WV_BUILD_HASH', self.cinema)

    def test_fullscreen_lock_and_fallback(self):
        runtime = cinema_fullscreen_osd.RUNTIME
        # Prefixos de fullscreen e saida.
        for name in ('requestFullscreen', 'webkitRequestFullscreen',
                     'mozRequestFullScreen', 'msRequestFullscreen',
                     'exitFullscreen', 'webkitExitFullscreen'):
            self.assertIn(name, runtime)
        # Lock depois do fullscreen (promise/fullscreenchange),
        # bridge nativa tentada e fallback CSS em retrato.
        self.assertIn('p.then(lockLandscape', runtime)
        self.assertIn("screen.orientation.lock('landscape')", runtime)
        self.assertIn('setOrientation', runtime)
        self.assertIn('wvFsLandscape', cinema_fullscreen_osd.STYLE)
        self.assertIn('rotate(90deg)', cinema_fullscreen_osd.STYLE)
        # Geometria de paisagem no elemento girado + fundo sem
        # lista/nav/header vazando (video 22:24: titulo gigante,
        # EPG cortado, letterbox vertical).
        style = cinema_fullscreen_osd.STYLE
        self.assertIn('#play.wvFsLandscape .wvLiveFullHead .wvLiveName',
                      style)
        self.assertIn('font-size:24px', style)
        self.assertIn('body.wvPhoneDevice.wvFsActive .mobileNav', style)
        self.assertIn('#play.wvFsFill', style)
        self.assertIn('width:100vh;height:100vw', style)
        self.assertIn('screen.orientation.unlock()', runtime)
        # Nosso runtime roda depois do anterior e substitui as funcoes.
        self.assertGreater(self.tv.rindex('wvMobileEnterFull=function'),
                           self.tv.index('wvMobileEnterFull=function'))

    def test_osd_touch_icons(self):
        runtime = cinema_fullscreen_osd.RUNTIME
        self.assertIn('wvOsdTouch', runtime)
        self.assertIn("addEventListener('click'", runtime)
        self.assertIn('setTimeout(hideOsd,4500)', runtime)
        style = cinema_fullscreen_osd.STYLE
        self.assertIn('#play.wvLiveMode.wvOsdTouch .wvLiveActions', style)
        # Dicas de controle remoto somem no celular.
        self.assertIn('.wvLiveHints{display:none}', style)
        # Icones reais do OSD continuam no bundle com handlers.
        for control in ('wvLiveChannels', 'wvLiveFavorite',
                        'wvLiveSchedule', 'wvQualityButton',
                        'wvLiveAspect', 'wvLiveReload', 'wvLiveFullBack'):
            self.assertIn(control, self.tv)

    def test_cache_busting_client(self):
        runtime = cinema_fullscreen_osd.RUNTIME
        self.assertIn('/api/build', runtime)
        self.assertIn('visibilitychange', runtime)
        self.assertIn('pageshow', runtime)
        self.assertIn("params.unshift('v='+fresh)", runtime)
        # Nunca apaga cache de capas/categorias.
        self.assertNotIn('localStorage.clear', runtime)
        self.assertNotIn('caches.delete', runtime)
        self.assertNotIn('localStorage.removeItem', runtime)


class HttpTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown

    def get(self, path, headers=None):
        conn = HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        try:
            conn.request('GET', path, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def test_build_endpoint(self):
        status, headers, body = self.get('/api/build')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body),
                         {'tv': server.TV_BUILD,
                          'cinema': server.MSX_CINEMA_BUILD})
        self.assertIn('no-store', headers['Cache-Control'])

    def test_tv_html_etag_revalidation(self):
        status, headers, body = self.get('/tv')
        self.assertEqual(status, 200)
        self.assertEqual(headers['ETag'], '"%s"' % server.TV_BUILD)
        self.assertIn('no-cache', headers['Cache-Control'])
        self.assertIn('must-revalidate', headers['Cache-Control'])
        self.assertIn('no-store', headers['Cache-Control'])
        self.assertIn(b'wvFsLandscape', body)
        status, headers, body = self.get(
            '/tv', {'If-None-Match': '"%s"' % server.TV_BUILD})
        self.assertEqual((status, body), (304, b''))
        # ETag velho recebe o bundle novo inteiro.
        status, _, body = self.get('/tv?v=velho',
                                   {'If-None-Match': '"0000000000"'})
        self.assertEqual(status, 200)
        self.assertIn(server.TV_BUILD.encode(), body)

    def test_plugin_keeps_independent_native_response(self):
        status, headers, body = self.get('/msx/plugin.html',
            {'If-None-Match': '"%s"' % server.TV_BUILD})
        self.assertEqual(status, 200)
        self.assertEqual(body, server.ASSETS['plugin.html'].encode())
        self.assertNotEqual(headers.get('ETag'), '"%s"' % server.TV_BUILD)

    def test_cinema_html_etag_revalidation(self):
        status, headers, _ = self.get(server.MSX_CINEMA_ENTRY)
        self.assertEqual(status, 200)
        self.assertEqual(headers['ETag'], '"%s"' % server.MSX_CINEMA_BUILD)
        status, _, body = self.get(
            server.MSX_CINEMA_ENTRY,
            {'If-None-Match': '"%s"' % server.MSX_CINEMA_BUILD})
        self.assertEqual((status, body), (304, b''))


HARNESS = r"""
const order=[];const handlers={};
function classList(){const s=new Set();return{
 add:(...cs)=>cs.forEach(c=>s.add(c)),
 remove:(...cs)=>cs.forEach(c=>s.delete(c)),
 contains:c=>s.has(c)}}
const play={id:'play',tagName:'SECTION',classList:classList(),
 contains:n=>n===video||n===button||n===play,
 requestFullscreen:function(){order.push('fs');
  document.fullscreenElement=play;return Promise.resolve()}};
const video={id:'video',tagName:'VIDEO',parentNode:play,paused:false,
 error:null,readyState:4,play:()=>Promise.resolve()};
const button={id:'wvLiveFavorite',tagName:'BUTTON',parentNode:play};
function textBtn(text){return{tagName:'BUTTON',textContent:text,
 classList:classList(),attrs:{},style:{},
 setAttribute(k,v){this.attrs[k]=v}}}
const previewBtns=[textBtn('☆ Favoritar'),textBtn('Guia do dia'),
 textBtn('Tela cheia'),textBtn('Buscar')];
const voltarBtn=textBtn('VOLTAR menu');
const options={id:'wvLiveOptions',attrs:{},
 removeAttribute(k){delete this.attrs[k]},
 setAttribute(k,v){this.attrs[k]=v}};
play.classList.add('wvLiveMode');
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
 getElementById:id=>({play:play,video:video,wvLiveOptions:options}[id]||null),
 querySelector:()=>button,
 querySelectorAll:sel=>sel.indexOf('wvUnifiedActions')>=0
  ?previewBtns:[voltarBtn],
 addEventListener:(t,f)=>{handlers[t]=f},
 exitFullscreen:()=>{order.push('exitfs');
  document.fullscreenElement=null;return Promise.resolve()}};
document.body.classList.add('wvPhoneDevice');
global.location={pathname:'/tv',search:'?from=msx',
 replace:u=>order.push('replace:'+u)};
const store={};
global.sessionStorage={getItem:k=>store[k]||null,
 setItem:(k,v)=>{store[k]=v},removeItem:k=>{delete store[k]}};
global.XMLHttpRequest=function(){};
XMLHttpRequest.prototype.open=function(m,u){this.url=u};
XMLHttpRequest.prototype.setRequestHeader=function(){};
XMLHttpRequest.prototype.send=function(){
 this.readyState=4;this.status=200;
 this.responseText=JSON.stringify({tv:'abcdef0123',cinema:'0123abcdef'});
 this.onreadystatechange()};
__RUNTIME__
function assert(cond,msg){if(!cond){console.error('FAIL '+msg);process.exit(1)}}
(async()=>{
 /* Icones do preview + VOLTAR menu fora, sem depender de
    wv-mobile-portrait/wvUnifiedLive. */
 assert(previewBtns.every(b=>b.classList.contains('wvIconBtn')),
  'botoes textuais viram icones');
 assert(previewBtns[2].attrs['aria-label']==='Tela cheia',
  'rotulo acessivel mantido');
 assert(voltarBtn.style.display==='none','VOLTAR menu some no celular');
 window.wvMobileEnterFull();
 /* Paisagem forcada IMEDIATA em retrato (400x800), sem esperar
    lock rejeitar nem timeout: nada de letterbox vertical. */
 assert(play.classList.contains('wvFsLandscape'),
  'paisagem imediata em retrato');
 assert(play.classList.contains('wvFsFill'),'fundo 100% video');
 assert(document.body.classList.contains('wvFsActive'),
  'UI de fundo escondida');
 await new Promise(r=>setTimeout(r,50));
 /* Retrato: overlay girado FORA do fullscreen nativo (a UA
    stylesheet impoe transform:none !important em :fullscreen,
    era a causa do vertical pos-#190); lock tentado sem fs. */
 assert(order[0]==='lock:landscape'&&!order.includes('fs'),
  'sem fullscreen nativo em retrato: '+order.join(','));
 assert(!document.fullscreenElement,'elemento girado fora do :fullscreen');
 assert(play.classList.contains('wvOsdTouch'),'OSD visivel ao entrar');
 /* Aparelho girou de verdade: rotacao CSS sai sozinha. */
 global.innerWidth=800;global.innerHeight=400;
 handlers.resize();
 assert(!play.classList.contains('wvFsLandscape'),
  'rotacao sai quando paisagem real');
 await new Promise(r=>setTimeout(r,50));
 assert(order.includes('fs'),'fullscreen nativo entra na paisagem real');
 global.innerWidth=400;global.innerHeight=800;
 handlers.resize();
 assert(play.classList.contains('wvFsLandscape'),
  'retrato de novo volta a girar');
 handlers.click({target:video});
 assert(!play.classList.contains('wvOsdTouch'),'toque esconde OSD');
 handlers.click({target:video});
 assert(play.classList.contains('wvOsdTouch'),'toque mostra OSD');
 handlers.click({target:button});
 assert(play.classList.contains('wvOsdTouch'),'icone mantem OSD');
 window.wvMobileExitFull();
 assert(!play.classList.contains('wvFsLandscape'),'sair remove rotacao');
 assert(!play.classList.contains('wvFsFill'),'sair restaura preview');
 assert(!document.body.classList.contains('wvFsActive'),
  'sair restaura UI');
 assert(order.includes('unlock'),
  'sair restaura orientacao: '+order.join(','));
 await new Promise(r=>setTimeout(r,450));
 assert(order.includes('replace:/tv?v=abcdef0123&from=msx'),
  'bundle novo recarrega versionado: '+order.join(','));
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
