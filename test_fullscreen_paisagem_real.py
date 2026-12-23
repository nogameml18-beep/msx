"""Terceira rodada fullscreen Ao Vivo: paisagem de verdade no celular.

Evidencia (video 2026-12-22 22:53, pos-merge/deploy do PR #190):
expandir continua VERTICAL retrato com letterbox, EPG indisponivel
em Band/SBT/Record, guia estreito com titulo cortado e dicas de
controle remoto, OSD quebrando.

Causa da rotacao nao aplicar: o #190 girava o proprio #play por CSS
e em seguida mandava esse mesmo elemento para o fullscreen nativo.
A UA stylesheet do Fullscreen API impoe no elemento :fullscreen
`transform:none !important; width:100% !important;
height:100% !important; position:fixed !important; inset:0
!important` -- UA !important vence qualquer regra do autor, entao o
elemento em fullscreen nativo retrato nunca gira por CSS. O lock de
orientacao rejeita/sem efeito na activity retrato do APK e nada
saia do fullscreen nativo: resultado e o retrato perfeito do video.

O harness abaixo roda os scripts anexados do bundle /tv JUNTOS
(aspecto + refino/guia + headers + cache + fullscreen/OSD, na ordem
do documento) sobre um DOM minimo executavel, em viewport retrato,
com requestFullscreen resolvendo mantendo retrato, lock rejeitando
e sem bridge nativa. A geometria efetiva modela a regra UA acima:
elemento girado dentro de :fullscreen = retrato (falha no codigo do
#190); elemento girado fora do fullscreen nativo = paisagem visual.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import cinema_fullscreen_osd
import server
import xmltv_guide


def attached_scripts():
    """Scripts dos modulos anexados em </body>, na ordem do bundle."""
    html = server.ASSETS['msx-tv.html']
    scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.S)
    markers = ('wvLiveAspect', 'wvGuideCatsBtn', 'wvMobileEnterFull',
               'WV CATEGORY CACHE', 'wvOsdTouch')
    picked = [s for s in scripts if len(s) < 100000
              and any(m in s for m in markers)]
    return picked


HARNESS = r"""
'use strict';
/* ===== DOM minimo executavel ===== */
function ClassList(el){this.el=el;this.set=new Set();}
ClassList.prototype.add=function(){for(var i=0;i<arguments.length;i++)
 this.set.add(arguments[i]);this.sync();};
ClassList.prototype.remove=function(){for(var i=0;i<arguments.length;i++)
 this.set.delete(arguments[i]);this.sync();};
ClassList.prototype.contains=function(c){return this.set.has(c);};
ClassList.prototype.toggle=function(c,force){
 var on=force===undefined?!this.set.has(c):!!force;
 if(on)this.set.add(c);else this.set.delete(c);this.sync();return on;};
ClassList.prototype.sync=function(){this.el._className=[...this.set].join(' ');};

var registry={};
function El(tag){
 this.tagName=String(tag).toUpperCase();this.children=[];this.parentNode=null;
 this.classList=new ClassList(this);this._className='';this._id='';
 this.style={};this.attrs={};this._text='';this.listeners={};
 this.hidden=false;this.paused=false;this.error=null;this.readyState=4;
}
Object.defineProperty(El.prototype,'id',{
 get:function(){return this._id;},
 set:function(v){this._id=v;if(v)registry[v]=this;}});
Object.defineProperty(El.prototype,'className',{
 get:function(){return this._className;},
 set:function(v){this._className=v;this.classList.set=new Set(
  String(v).split(/\s+/).filter(Boolean));}});
Object.defineProperty(El.prototype,'textContent',{
 get:function(){return this._text+this.children.map(
  function(c){return c.textContent;}).join('');},
 set:function(v){this._text=String(v);this.children=[];}});
Object.defineProperty(El.prototype,'isConnected',{
 get:function(){var n=this;while(n.parentNode)n=n.parentNode;
  return n===document.body;}});
El.prototype.setAttribute=function(k,v){this.attrs[k]=String(v);
 if(k==='id')this.id=v;};
El.prototype.getAttribute=function(k){return k in this.attrs?this.attrs[k]:null;};
El.prototype.removeAttribute=function(k){delete this.attrs[k];};
El.prototype.appendChild=function(c){if(c.parentNode)c.parentNode.removeChild(c);
 c.parentNode=this;this.children.push(c);return c;};
El.prototype.insertBefore=function(c,ref){if(c.parentNode)c.parentNode.removeChild(c);
 var i=ref?this.children.indexOf(ref):-1;c.parentNode=this;
 if(i<0)this.children.push(c);else this.children.splice(i,0,c);return c;};
El.prototype.removeChild=function(c){var i=this.children.indexOf(c);
 if(i>=0)this.children.splice(i,1);c.parentNode=null;return c;};
El.prototype.remove=function(){if(this.parentNode)this.parentNode.removeChild(this);};
El.prototype.addEventListener=function(t,f){
 (this.listeners[t]=this.listeners[t]||[]).push(f);};
El.prototype.click=function(){var self=this;
 (this.listeners.click||[]).forEach(function(f){
  f({target:self,preventDefault:function(){},stopPropagation:function(){}});});};
El.prototype.focus=function(){document.activeElement=this;};
El.prototype.play=function(){this.paused=false;return Promise.resolve();};
El.prototype.contains=function(n){while(n){if(n===this)return true;
 n=n.parentNode;}return false;};
function matchPart(el,part){
 var m=part.match(/^([a-zA-Z][\w-]*)?(.*)$/);if(!m)return false;
 if(m[1]&&el.tagName!==m[1].toUpperCase())return false;
 var rest=m[2]||'',tok;
 var re=/([#.])([\w-]+)/g;
 while((tok=re.exec(rest))){
  if(tok[1]==='#'&&el.id!==tok[2])return false;
  if(tok[1]==='.'&&!el.classList.contains(tok[2]))return false;}
 return true;}
function descendants(el,out){el.children.forEach(function(c){
 out.push(c);descendants(c,out);});return out;}
El.prototype.querySelectorAll=function(sel){
 var parts=sel.split(',').map(function(s){return s.trim();});
 var found=[];
 parts.forEach(function(part){
  var steps=part.split(/\s+/),current=[this];
  steps.forEach(function(step){
   var next=[];
   current.forEach(function(root){
    descendants(root,[]).forEach(function(el){
     if(matchPart(el,step)&&next.indexOf(el)<0)next.push(el);});});
   current=next;});
  current.forEach(function(el){if(found.indexOf(el)<0)found.push(el);});
 },this);
 return found;};
El.prototype.querySelector=function(sel){
 return this.querySelectorAll(sel)[0]||null;};
El.prototype.closest=function(sel){var n=this;
 while(n&&n!==document.body){if(matchPart(n,sel))return n;n=n.parentNode;}
 return null;};

var handlers={};
var intervals=[];
global.window=globalThis;
global.innerWidth=__W__;global.innerHeight=__H__;
Object.defineProperty(global,'navigator',{value:{userAgent:'Mozilla/5.0 (Linux; Android 14; SM-A546E) '+
 'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Mobile Safari/537.36'},configurable:true});
global.matchMedia=function(q){return{matches:/pointer:\s*coarse/.test(q),
 media:q,addEventListener:function(){}};};
global.Event=function(type){this.type=type;};
global.dispatchEvent=function(e){
 (handlers[e.type]||[]).forEach(function(f){f(e);});return true;};
global.addEventListener=function(t,f){(handlers[t]=handlers[t]||[]).push(f);};
var realSetInterval=setInterval;
global.setInterval=function(f,ms){intervals.push(f);return intervals.length;};
function runIntervals(){intervals.slice().forEach(function(f){
 try{f();}catch(e){console.error('interval error',e);}});}
var store={};
global.localStorage={getItem:function(k){return k in store?store[k]:null;},
 setItem:function(k,v){store[k]=String(v);},
 removeItem:function(k){delete store[k];}};
global.sessionStorage=global.localStorage;
global.location={pathname:'/tv',search:'',
 replace:function(u){order.push('replace:'+u);}};
global.XMLHttpRequest=function(){};
XMLHttpRequest.prototype.open=function(m,u){this.url=u;};
XMLHttpRequest.prototype.setRequestHeader=function(){};
XMLHttpRequest.prototype.send=function(){this.readyState=4;this.status=200;
 this.responseText=JSON.stringify({tv:'__BUILD__',cinema:'__BUILD__'});
 if(this.onreadystatechange)this.onreadystatechange();};

/* ===== Arvore: preview + #play fullscreen + guia ===== */
var order=[];
var body=new El('body');body.className='wvUnifiedLive';
var head=new El('head');
function el(tag,cls,text){var e=new El(tag);if(cls)e.className=cls;
 if(text!=null)e._text=text;return e;}
var stage=el('div','stage');var top=el('div','top');stage.appendChild(top);
var mobileNav=el('nav','mobileNav');var side=el('aside','side');
body.appendChild(stage);body.appendChild(mobileNav);body.appendChild(side);
var shell=el('div','wvUnifiedShell');
var unifiedActions=el('div','wvUnifiedActions');
['Favoritar','Guia do dia','Tela cheia'].forEach(function(t){
 unifiedActions.appendChild(el('button','',t));});
var filters=el('div','wvLivePhoneFilters');
filters.appendChild(el('button','','BAND'));
filters.appendChild(el('button','','Buscar'));
var voltar=el('button','','VOLTAR menu');
var shellAside=el('aside','');shellAside.appendChild(voltar);
shell.appendChild(unifiedActions);shell.appendChild(filters);
shell.appendChild(shellAside);body.appendChild(shell);

var play=el('section','wvLiveMode');play.id='play';
var player=el('div','player');
var video=el('video','');video.id='video';
var fullHead=el('div','wvLiveFullHead');fullHead.id='wvLiveFullHead';
var backBtn=el('button','wvLiveFullBack','‹');backBtn.id='wvLiveFullBack';
var identity=el('div','wvLiveIdentity');
identity.appendChild(el('div','wvLiveCategory','AO VIVO · BAND · 10'));
identity.appendChild(el('div','wvLiveName','Band RN'));
fullHead.appendChild(backBtn);fullHead.appendChild(identity);
var transport=el('div','premiumTransport');transport.id='premiumTransport';
var info=el('section','wvLiveInfo');info.id='wvLiveInfo';
var programs=el('div','wvLivePrograms');
var nowBlock=el('div','');
nowBlock.appendChild(el('div','wvLiveLabel','AO VIVO'));
var nowTitle=el('strong','wvLiveProgram','Programação indisponível no momento');
nowBlock.appendChild(nowTitle);
var nextBlock=el('div','wvLiveNext');
nextBlock.appendChild(el('div','wvLiveLabel','A SEGUIR'));
nextBlock.appendChild(el('strong','wvLiveProgram','—'));
programs.appendChild(nowBlock);programs.appendChild(nextBlock);
info.appendChild(programs);
var actions=el('div','wvLiveActions');actions.id='wvLiveOptions';
['wvLiveChannels','wvLiveFavorite','wvLiveSchedule','wvQualityButton',
 'wvLiveReload'].forEach(function(id){
  var b=el('button','wvLiveControl');b.id=id;
  b.appendChild(el('span','wvLiveControlIcon','●'));
  b.appendChild(el('span','wvLiveControlLabel',id));
  var v=el('span','wvLiveControlValue','');b.appendChild(v);
  b._wvValue=v;actions.appendChild(b);});
info.appendChild(actions);
var hints=el('div','wvLiveHints');hints.id='wvLiveHints';
hints.appendChild(el('span','','◀ ▶ escolhe'));
info.appendChild(hints);
transport.appendChild(info);
player.appendChild(video);player.appendChild(fullHead);
player.appendChild(transport);
play.appendChild(player);body.appendChild(play);

/* Guia curto (drawer) como o script principal constroi. */
var drawer=el('section','wvLivePop');drawer.id='wvLiveChannelDrawer';
var drawerHead=el('div','wvLiveDrawerHead');
var drawerBack=el('button','','‹');
var drawerPrev=el('button','','◀');
var drawerTitle=el('h2','','BAND');
var drawerNext=el('button','','▶');
drawerHead.appendChild(drawerBack);drawerHead.appendChild(drawerPrev);
drawerHead.appendChild(drawerTitle);drawerHead.appendChild(drawerNext);
drawer.appendChild(drawerHead);
var drawerMsg=el('p','wvQuickStatus','');drawer.appendChild(drawerMsg);
var drawerList=el('div','wvQuickRows');
['Band SP','Band RN','Band Tribuna'].forEach(function(name){
 var row=el('button','wvQuickChannel');
 var nm=el('span','wvLiveDrawerName');
 nm.appendChild(el('strong','',name));
 nm.appendChild(el('small','wvLiveDrawerProgram',''));
 row.appendChild(nm);drawerList.appendChild(row);});
drawer.appendChild(drawerList);
var drawerFooter=el('p','caption',
 '▲ ▼ canais · ◀ ▶ categorias · OK assistir · Voltar fecha');
drawer.appendChild(drawerFooter);
drawer._wvCategories=function(){return[{id:'band',name:'BAND',total:12},
 {id:'sbt',name:'SBT',total:2}];};
drawer._wvSelectedCategory=function(){return 'band';};
drawer._wvLoadCategory=function(cat){order.push('cat:'+cat.id);};
play.appendChild(drawer);

global.document={
 body:body,head:head,hidden:false,activeElement:null,
 fullscreenElement:null,webkitFullscreenElement:null,
 getElementById:function(id){return registry[id]||null;},
 createElement:function(tag){return new El(tag);},
 querySelector:function(sel){return body.querySelector(sel);},
 querySelectorAll:function(sel){return body.querySelectorAll(sel);},
 addEventListener:function(t,f){(handlers[t]=handlers[t]||[]).push(f);},
 exitFullscreen:function(){order.push('exitfs');
  document.fullscreenElement=null;
  (handlers.fullscreenchange||[]).forEach(function(f){f({});});
  return Promise.resolve();}
};
document.documentElement=el('html');
/* Fullscreen nativo resolve MANTENDO retrato (activity do APK);
   lock rejeita; sem bridge nativa. */
play.requestFullscreen=function(){order.push('fs');
 document.fullscreenElement=play;
 (handlers.fullscreenchange||[]).forEach(function(f){f({});});
 return Promise.resolve();};
global.screen={orientation:{
 lock:function(m){order.push('lock:'+m);
  return Promise.reject(new Error('orientation lock rejected'));},
 unlock:function(){order.push('unlock');}}};
delete global.WhoVisionNative;

function assert(cond,msg){if(!cond){console.error('FAIL '+msg+
 ' | order='+order.join(','));process.exit(1);}}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
/* Geometria visual efetiva: a UA stylesheet do Fullscreen API
   impoe transform:none !important no elemento :fullscreen, entao
   girar o proprio elemento fullscreen nao gira nada. */
function visualLandscape(){
 if(!play.classList.contains('wvFsLandscape'))
  return innerWidth>innerHeight;
 if(document.fullscreenElement===play)return innerWidth>innerHeight;
 return true; /* girado fora do fullscreen nativo: 904x407 visual */
}

__SCRIPTS__

(async function(){
 runIntervals();runIntervals();
 assert(body.classList.contains('wvPhoneDevice'),'celular detectado');
 assert(typeof window.wvMobileEnterFull==='function','enterFull existe');
 /* Expandir em retrato 407x904, lock rejeita, sem bridge. */
 window.wvMobileEnterFull();
 await sleep(60);
 runIntervals();
 assert(play.classList.contains('wvFsLandscape'),
  'classe de paisagem aplicada');
 assert(visualLandscape(),
  'PAISAGEM VISUAL: elemento girado nao pode estar em :fullscreen '+
  'nativo retrato (UA transform:none !important anula a rotacao)');
 assert(document.fullscreenElement!==play||innerWidth>innerHeight,
  'sem fullscreen nativo retrato segurando a rotacao');
 await sleep(1250); /* settle 400/1100 nao pode desfazer */
 assert(visualLandscape(),'paisagem estavel apos settle');
 /* OSD/guia dentro do elemento girado. */
 assert(play.contains(drawer)&&play.contains(actions),
  'guia e OSD dentro do fullscreen girado');
 assert(play.classList.contains('wvOsdTouch'),'OSD visivel ao entrar');
 /* Aspecto no celular: so Inteira/Preencher, sem Esticar. */
 var aspect=document.getElementById('wvLiveAspect');
 assert(aspect,'botao aspecto existe');
 var seen=[];
 for(var i=0;i<3;i++){aspect.click();
  seen.push(aspect.querySelector('.wvLiveControlValue').textContent);}
 assert(seen.indexOf('Esticar')<0,
  'Esticar fora do ciclo mobile: '+seen.join('/'));
 assert(video.style.objectFit==='contain'||video.style.objectFit==='cover',
  'object-fit sensato: '+video.style.objectFit);
 /* Guia: botao Categorias inteiro no head. */
 var catsBtn=drawer.querySelector('.wvGuideCatsBtn');
 assert(catsBtn&&catsBtn.textContent==='Categorias',
  'botao Categorias no guia');
 /* Aparelho gira de verdade: rotacao CSS sai, fullscreen nativo
    paisagem pode entrar. */
 global.innerWidth=__H__;global.innerHeight=__W__;
 dispatchEvent(new Event('resize'));
 await sleep(60);
 assert(!play.classList.contains('wvFsLandscape'),
  'rotacao CSS sai na paisagem real');
 assert(visualLandscape(),'paisagem real mantida');
 /* Volta retrato ainda em fullscreen: gira de novo sem travar. */
 global.innerWidth=__W__;global.innerHeight=__H__;
 dispatchEvent(new Event('resize'));
 await sleep(60);
 assert(visualLandscape(),'retrato de novo volta a paisagem visual');
 /* Sair restaura retrato/preview sem rebuffer forcado. */
 window.wvMobileExitFull();
 await sleep(60);
 assert(!play.classList.contains('wvFsLandscape'),'sair remove rotacao');
 assert(!play.classList.contains('wvFsFill'),'sair remove fill');
 assert(!body.classList.contains('wvFsActive'),'sair restaura UI');
 assert(!document.fullscreenElement,'sair encerra fullscreen nativo');
 assert(order.indexOf('unlock')>=0,'sair destrava orientacao');
 console.log('OK '+order.join(','));
 process.exit(0);
})().catch(function(e){console.error('FAIL excecao '+(e&&e.stack||e));
 process.exit(1);});
"""


class BundleHarnessTests(unittest.TestCase):
    def test_portrait_expand_becomes_visual_landscape(self):
        scripts = attached_scripts()
        self.assertGreaterEqual(len(scripts), 5)
        for width, height in ((407, 904), (400, 800)):
            harness = HARNESS.replace('__SCRIPTS__', '\n'.join(scripts))
            harness = harness.replace('__BUILD__', server.TV_BUILD)
            harness = harness.replace('__W__', str(width))
            harness = harness.replace('__H__', str(height))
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
                self.assertEqual(
                    result.returncode, 0,
                    '%sx%s: %s%s' % (width, height, result.stdout,
                                     result.stderr))
                self.assertIn('OK ', result.stdout)

    def test_landscape_css_geometry(self):
        style = cinema_fullscreen_osd.STYLE
        # Drawer proporcional na paisagem girada, titulo inteiro,
        # sem dicas de controle remoto no toque, OSD em uma linha.
        self.assertIn('#play.wvFsTarget #wvLiveChannelDrawer', style)
        self.assertIn('.wvLiveDrawerHead', style)
        # Cabecalho do guia em uma linha (wrap cortava a lista).
        self.assertIn('flex-wrap:nowrap', style)
        self.assertIn('#wvLiveChannelDrawer .caption', style)
        self.assertIn('.wvLivePrograms', style)
        self.assertNotIn('backdrop-filter', style)


class EpgStationFixturesTests(unittest.TestCase):
    """Fixtures realistas das categorias por emissora da lista dele."""

    FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<tv>
 <channel id="band.br"><display-name>Band</display-name></channel>
 <channel id="bandsp.br"><display-name>Band SP</display-name></channel>
 <channel id="sbt.br"><display-name>SBT</display-name></channel>
 <channel id="record.br"><display-name>Record TV</display-name></channel>
 <channel id="globo.br"><display-name>Globo</display-name></channel>
 <channel id="bandnews.br"><display-name>Band News</display-name></channel>
 <programme channel="band.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Jornal da Band</title></programme>
 <programme channel="bandsp.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Band SP Local</title></programme>
 <programme channel="sbt.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Programa do Ratinho</title></programme>
 <programme channel="record.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Cidade Alerta</title></programme>
 <programme channel="globo.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Jornal Nacional</title></programme>
 <programme channel="bandnews.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Band News 24h</title></programme>
</tv>"""
    START = 1797984000
    END = START + 10 * 86400

    def rows(self, tvg_id, name):
        import io
        return xmltv_guide.parse_stream(
            io.BytesIO(self.FEED), tvg_id, (name,),
            start=self.START, end=self.END)

    def test_affiliate_names_match_network_feed(self):
        # Afiliadas com nome proprio/cidade nao-capital da categoria
        # BAND dele: a programacao de rede do feed e a fonte real.
        for name in ('Band Tribuna', 'Band Arapuan', 'Band Taroba',
                     'Band RBATV', 'Band Campinas', 'Band Goiania',
                     'Band Minas', 'Band Bahia'):
            rows = self.rows('', name)
            self.assertTrue(rows, name)
            self.assertEqual(rows[0]['title'], 'Jornal da Band', name)

    def test_regional_guard_and_subbrands(self):
        # Regional explicito casa o regional; divergente nao rouba o
        # de outra praca; sub-marca nao colapsa na rede aberta.
        self.assertEqual(self.rows('', 'Band SP')[0]['title'],
                         'Band SP Local')
        self.assertEqual(self.rows('', 'Band RN')[0]['title'],
                         'Jornal da Band')
        self.assertEqual(self.rows('', 'SBT RJ')[0]['title'],
                         'Programa do Ratinho')
        self.assertEqual(self.rows('', 'Record RJ')[0]['title'],
                         'Cidade Alerta')
        self.assertEqual(self.rows('', 'Globo Brasilia')[0]['title'],
                         'Jornal Nacional')
        self.assertEqual(self.rows('', 'Band News')[0]['title'],
                         'Band News 24h')


class EpgCacheRevalidationTests(unittest.TestCase):
    def test_legacy_empty_sources_revalidate_header(self):
        import contextlib
        import io
        import json
        import tempfile
        import time
        from pathlib import Path
        from catalog_jobs import CatalogJobs
        now = int(time.time())
        start = time.strftime('%Y%m%d%H%M%S +0000',
                              time.gmtime(now - 600))
        stop = time.strftime('%Y%m%d%H%M%S +0000',
                             time.gmtime(now + 3600))
        xml = ('<?xml version="1.0"?><tv>'
               '<channel id="band"><display-name>Band</display-name>'
               '</channel><programme channel="band" start="%s" '
               'stop="%s"><title>Jornal da Band</title></programme>'
               '</tv>' % (start, stop)).encode()
        m3u = (b'#EXTM3U url-tvg="https://guia.example/epg.xml"\n'
               b'#EXTINF:-1 tvg-id="band" group-title="BAND",Band Tribuna\n'
               b'https://provedor.example/live/1.ts\n')
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(xml if 'epg.xml' in url else m3u)

        source = 'https://provedor.example/lista.m3u'
        with tempfile.TemporaryDirectory() as temp:
            jobs = CatalogJobs(Path(temp) / 'catalog.db', opener=opener)
            try:
                rev = jobs.store.import_stream(
                    'device', io.BytesIO(m3u))['version']
                with jobs.store.connect() as db:
                    storage = jobs.store._active(db, 'device')['storage_id']
                    db.execute(
                        'INSERT OR REPLACE INTO catalog_epg_sources '
                        'VALUES (?,?)',
                        (storage, jobs.vault.seal(
                            json.dumps([]), 'epg:device:' + rev)))
                    db.execute(
                        'INSERT INTO m3u_refresh_sources VALUES (?,?,?)',
                        ('device', rev, jobs.vault.seal(
                            source, 'm3u:device:' + rev)))
                rows = jobs.m3u_epg('device', rev, 1, now=now)
                self.assertEqual([r['title'] for r in rows],
                                 ['Jornal da Band'])
                # Releu so o header uma vez e baixou o guia real.
                self.assertEqual(calls.count(source), 1)
                self.assertEqual(
                    calls.count('https://guia.example/epg.xml'), 1)
            finally:
                jobs.close()

    def test_xtream_empty_short_epg_expires_fast(self):
        import time
        from xtream_direct import XtreamDirect
        direct = XtreamDirect(lambda url: None)
        fetches = []

        def fake_request(source, action=None, **params):
            fetches.append(action)
            return b'{"epg_listings":[]}', {'epg_listings': []}

        direct._request = fake_request
        source = {'base': 'https://provedor.example',
                  'auth': {'username': 'u', 'password': 'p'}}
        direct._cached('device', 'rev', source, 'get_short_epg',
                       stream_id=1, limit=8)
        direct._cached('device', 'rev', source, 'get_short_epg',
                       stream_id=1, limit=8)
        self.assertEqual(len(fetches), 1)
        # Envelhece 50s: vazio ja expirou (45s), nao espera 720s.
        with direct.lock:
            for key, (stamp, raw) in list(direct.cache.items()):
                direct.cache[key] = (stamp - 50, raw)
        direct._cached('device', 'rev', source, 'get_short_epg',
                       stream_id=1, limit=8)
        self.assertEqual(len(fetches), 2)
        self.assertLess(time.monotonic(), time.monotonic() + 1)


if __name__ == '__main__':
    unittest.main()
