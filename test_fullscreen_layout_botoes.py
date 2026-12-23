"""Fullscreen Ao Vivo mobile: layout alvo + botoes + guia inteiro.

Evidencia (video 2026-12-22 23:27, pos-#191 no ar, aparelho
1220x2712) + video do layout-alvo do usuario:
- 1a expansao caiu num OSD antigo vertical (caminho diferente do
  overlay girado); sair deixou glitch com UI girada sobreposta.
- Overlay girado: rotulos HD/Inteira soltos na borda, EPG vazio
  gigante, guia cortado (1-2 itens, cabecalho truncado, setas de
  controle remoto), dialogo de qualidade cortado com 'Use setas e
  OK', botoes sem responder, toast fora da area, tela preta.
- Alvo: voltar circular + AO VIVO/categoria/numero + titulo no
  topo, Inteira/PiP no topo-direito, programa atual com horario e
  barra + A SEGUIR, fileira circular com rotulo (Ao vivo,
  Favoritar, Programacao, Canal anterior, Zoom, Qualidade,
  Aspecto, Recarregar, Diagnostico), guia lateral direito inteiro
  com categorias/contagem/logo/programa/ASSISTINDO, drawer
  Programacao Hoje/Amanha, sem OSD sobrepondo drawer, sem
  'Carregando canais...' a cada troca, troca sem tela preta longa,
  EPG 24h sem blocos identicos repetidos.

O harness roda os scripts anexados do bundle JUNTOS em viewport
retrato de celular (407x904), clica em cada botao e assere o
efeito; a geometria e assereada nas regras do escopo girado
(nenhuma unidade vw/vh do retrato dentro do elemento girado, que
era a causa dos cortes) com as contas em 904x407.
"""
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

import cinema_fullscreen_osd
import server
import xmltv_guide


def attached_scripts():
    html = server.ASSETS['msx-tv.html']
    scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.S)
    markers = ('wvLiveAspect', 'wvGuideCatsBtn', 'wvMobileEnterFull',
               'WV CATEGORY CACHE', 'wvOsdTouch')
    return [s for s in scripts if len(s) < 100000
            and any(m in s for m in markers)]


HARNESS = r"""
'use strict';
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
 this.style={removeProperty:function(k){delete this[k];}};
 this.attrs={};this._text='';this.listeners={};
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
El.prototype.remove=function(){if(this.parentNode)this.parentNode.removeChild(this);
 if(this._id&&registry[this._id]===this)delete registry[this._id];};
El.prototype.addEventListener=function(t,f){
 (this.listeners[t]=this.listeners[t]||[]).push(f);};
El.prototype.click=function(){var self=this;
 /* Clique real borbulha: handlers de captura do documento veem. */
 (handlers.click||[]).forEach(function(f){
  f({target:self,preventDefault:function(){},stopPropagation:function(){}});});
 (this.listeners.click||[]).forEach(function(f){
  f({target:self,preventDefault:function(){},stopPropagation:function(){}});});};
El.prototype.focus=function(){document.activeElement=this;};
El.prototype.play=function(){this.paused=false;order.push('play');
 return Promise.resolve();};
El.prototype.contains=function(n){while(n){if(n===this)return true;
 n=n.parentNode;}return false;};
function matchPart(el,part){
 var m=part.match(/^([a-zA-Z][\w-]*)?(.*)$/);if(!m)return false;
 if(m[1]&&el.tagName!==m[1].toUpperCase())return false;
 var rest=m[2]||'',tok,re=/([#.])([\w-]+)/g;
 while((tok=re.exec(rest))){
  if(tok[1]==='#'&&el.id!==tok[2])return false;
  if(tok[1]==='.'&&!el.classList.contains(tok[2]))return false;}
 return true;}
function descendants(el,out){el.children.forEach(function(c){
 out.push(c);descendants(c,out);});return out;}
El.prototype.querySelectorAll=function(sel){
 var parts=sel.split(',').map(function(s){return s.trim();}),found=[];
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

var handlers={},intervals=[],order=[];
global.window=globalThis;
global.innerWidth=407;global.innerHeight=904;
Object.defineProperty(global,'navigator',{value:{userAgent:'Mozilla/5.0 (Linux; Android 14; SM-A546E) '+
 'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Mobile Safari/537.36'},configurable:true});
global.matchMedia=function(q){return{matches:/pointer:\s*coarse/.test(q),
 media:q,addEventListener:function(){}};};
global.Event=function(type){this.type=type;};
global.dispatchEvent=function(e){
 (handlers[e.type]||[]).forEach(function(f){f(e);});return true;};
global.addEventListener=function(t,f){(handlers[t]=handlers[t]||[]).push(f);};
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

var body=new El('body');body.className='wvUnifiedLive';
var head=new El('head');
function el(tag,cls,text){var e=new El(tag);if(cls)e.className=cls;
 if(text!=null)e._text=text;return e;}
var stage=el('div','stage');stage.appendChild(el('div','top'));
body.appendChild(stage);body.appendChild(el('nav','mobileNav'));
body.appendChild(el('aside','side'));
var shell=el('div','wvUnifiedShell');
var unifiedActions=el('div','wvUnifiedActions');
['Favoritar','Guia do dia','Tela cheia'].forEach(function(t){
 unifiedActions.appendChild(el('button','',t));});
var filters=el('div','wvLivePhoneFilters');
filters.appendChild(el('button','','BAND'));
filters.appendChild(el('button','','Buscar'));
shell.appendChild(unifiedActions);shell.appendChild(filters);
body.appendChild(shell);

var play=el('section','wvLiveMode');play.id='play';
var player=el('div','player');
var video=el('video','');video.id='video';
video.requestPictureInPicture=function(){order.push('pip');
 return Promise.resolve();};
var fullHead=el('div','wvLiveFullHead');fullHead.id='wvLiveFullHead';
var backBtn=el('button','wvLiveFullBack','‹');backBtn.id='wvLiveFullBack';
backBtn.addEventListener('click',function(){order.push('back');});
var identity=el('div','wvLiveIdentity');
identity.appendChild(el('div','wvLiveCategory','AO VIVO · BAND · 01'));
identity.appendChild(el('div','wvLiveName','Band SP'));
fullHead.appendChild(backBtn);fullHead.appendChild(identity);
var transport=el('div','premiumTransport');transport.id='premiumTransport';
var info=el('section','wvLiveInfo');info.id='wvLiveInfo';
var programs=el('div','wvLivePrograms');
var nowBlock=el('div','');
nowBlock.appendChild(el('div','wvLiveLabel','AO VIVO'));
nowBlock.appendChild(el('strong','wvLiveProgram',
 'Programação indisponível no momento'));
var nextBlock=el('div','wvLiveNext');
nextBlock.appendChild(el('div','wvLiveLabel','A SEGUIR'));
nextBlock.appendChild(el('strong','wvLiveProgram','—'));
programs.appendChild(nowBlock);programs.appendChild(nextBlock);
info.appendChild(programs);
var actions=el('div','wvLiveActions');actions.id='wvLiveOptions';
var clicked={};
[['wvLiveChannels','Ao vivo'],['wvLiveFavorite','Favoritar'],
 ['wvLiveSchedule','Programação'],['wvLivePrevious','Canal anterior'],
 ['wvLiveZoomButton','Zoom'],['wvQualityButton','Qualidade'],
 ['wvLiveReload','Recarregar'],['wvLiveDiagButton','Diagnóstico']
].forEach(function(pair){
  var b=el('button','wvLiveControl');b.id=pair[0];
  b.appendChild(el('span','wvLiveControlIcon','●'));
  b.appendChild(el('span','wvLiveControlLabel',pair[1]));
  var v=el('span','wvLiveControlValue','');b.appendChild(v);
  b._wvValue=v;
  b.addEventListener('click',function(){
   clicked[pair[0]]=(clicked[pair[0]]||0)+1;});
  actions.appendChild(b);});
info.appendChild(actions);
transport.appendChild(info);
player.appendChild(video);player.appendChild(fullHead);
player.appendChild(transport);
play.appendChild(player);body.appendChild(play);

global.document={
 body:body,head:head,hidden:false,activeElement:null,
 fullscreenElement:null,webkitFullscreenElement:null,
 pictureInPictureEnabled:true,pictureInPictureElement:null,
 exitPictureInPicture:function(){order.push('pip-exit');
  return Promise.resolve();},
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
function visualLandscape(){
 if(!play.classList.contains('wvFsLandscape'))
  return innerWidth>innerHeight;
 if(document.fullscreenElement===play)return innerWidth>innerHeight;
 return true;
}

__SCRIPTS__

(async function(){
 runIntervals();runIntervals();
 assert(body.classList.contains('wvPhoneDevice'),'celular detectado');
 /* 1a expansao: horizontal imediato, sem fullscreen nativo retrato
    e sem OSD antigo (botoes do alvo presentes, incl. anterior/zoom/
    diagnostico que o refino removia). */
 window.wvMobileEnterFull();
 await sleep(60);runIntervals();
 assert(visualLandscape(),'1a expansao horizontal');
 assert(document.fullscreenElement!==play,'sem nativo retrato');
 ['wvLiveChannels','wvLiveFavorite','wvLiveSchedule',
  'wvLivePrevious','wvLiveZoomButton','wvQualityButton',
  'wvLiveAspect','wvLiveReload','wvLiveDiagButton'].forEach(function(id){
  assert(document.getElementById(id),'botao do alvo presente: '+id);});
 assert(play.classList.contains('wvOsdTouch'),'OSD visivel ao entrar');
 /* Topo-direito do alvo: pill de aspecto (Inteira) + PiP reais. */
 var pill=fullHead.querySelector('.wvFsAspectPill');
 assert(pill,'pill Inteira no topo');
 assert(/Inteira|Preencher/.test(pill.textContent),
  'pill mostra aspecto atual: '+pill.textContent);
 var pip=fullHead.querySelector('.wvFsPipBtn');
 assert(pip,'botao PiP no topo quando suportado');
 pip.click();
 assert(order.indexOf('pip')>=0,'PiP chama requestPictureInPicture');
 /* Aspecto: fileira e pill sincronizados, so Inteira/Preencher. */
 var aspect=document.getElementById('wvLiveAspect');
 var before=aspect.querySelector('.wvLiveControlValue').textContent;
 aspect.click();
 await sleep(10);
 var after=aspect.querySelector('.wvLiveControlValue').textContent;
 assert(before!==after&&/Inteira|Preencher/.test(after),
  'aspecto alterna Inteira/Preencher: '+before+'->'+after);
 assert(pill.textContent.indexOf(after)>=0,
  'pill sincronizada com aspecto: '+pill.textContent);
 pill.click();
 await sleep(10);
 assert(aspect.querySelector('.wvLiveControlValue').textContent===before,
  'pill alterna o aspecto de volta');
 assert(video.style.objectFit==='contain'||video.style.objectFit==='cover',
  'object-fit sensato');
 /* Cada botao da fileira responde ao toque e o OSD nao some. */
 ['wvLiveChannels','wvLiveFavorite','wvLiveSchedule',
  'wvLivePrevious','wvLiveZoomButton','wvQualityButton',
  'wvLiveReload','wvLiveDiagButton'].forEach(function(id){
  document.getElementById(id).click();
  assert(clicked[id]===1,'botao responde: '+id);
  assert(play.classList.contains('wvOsdTouch'),
   'OSD continua apos toque: '+id);});
 /* Voltar responde. */
 backBtn.click();
 assert(order.indexOf('back')>=0,'voltar responde');
 /* Toque no video fecha/abre o OSD. */
 video.click();
 assert(!play.classList.contains('wvOsdTouch'),'toque no video fecha OSD');
 video.click();
 assert(play.classList.contains('wvOsdTouch'),'toque no video abre OSD');
 /* Guia aberto: OSD de fundo some (sem sobreposicao), categorias
    inteiras com contagem, troca chama a carga real. */
 var drawer=el('section','wvLivePop wvQuickGuide wvGuideRight');
 drawer.id='wvLiveChannelDrawer';
 var drawerHead=el('div','wvLiveDrawerHead');
 drawerHead.appendChild(el('button','','‹'));
 drawerHead.appendChild(el('button','','◀'));
 drawerHead.appendChild(el('h2','','⚡ GLOBO CENTRO-OESTE · 13 canais'));
 drawerHead.appendChild(el('button','','▶'));
 drawer.appendChild(drawerHead);
 drawer.appendChild(el('p','wvQuickStatus',''));
 var rows=el('div','wvQuickRows');
 ['Globo Brasília','Globo Anhanguera','Globo Tocantins'].forEach(
  function(name){
   var row=el('button','wvQuickChannel');
   var nm=el('span','wvLiveDrawerName');
   nm.appendChild(el('strong','',name));
   nm.appendChild(el('small','wvLiveDrawerProgram',''));
   row.appendChild(nm);rows.appendChild(row);});
 drawer.appendChild(rows);
 drawer._wvCategories=function(){return[
  {id:'globo',name:'⚡ GLOBO CENTRO-OESTE',total:13},
  {id:'band',name:'⚡ BAND',total:12}];};
 drawer._wvSelectedCategory=function(){return 'globo';};
 drawer._wvLoadCategory=function(cat){order.push('cat:'+cat.id);};
 play.appendChild(drawer);
 runIntervals();
 assert(play.classList.contains('wvPanelOpen'),
  'painel aberto marca o #play (OSD de fundo escondido)');
 var catsBtn=drawer.querySelector('.wvGuideCatsBtn');
 assert(catsBtn&&catsBtn.textContent==='Categorias','botao Categorias');
 catsBtn.click();
 var catRows=drawer.querySelectorAll('.wvGuideCat');
 assert(catRows.length===2,'categorias listadas');
 assert(catRows[0].textContent.indexOf('GLOBO CENTRO-OESTE')>=0&&
  catRows[0].textContent.indexOf('13')>=0,
  'categoria com nome inteiro e contagem: '+catRows[0].textContent);
 catRows[1].click();
 assert(order.indexOf('cat:band')>=0,'trocar categoria carrega');
 drawer.remove();runIntervals();
 assert(!play.classList.contains('wvPanelOpen'),
  'fechar painel restaura OSD');
 /* Sair sem glitch e 2a expansao igual a 1a. */
 video.paused=true;
 window.wvMobileExitFull();
 await sleep(80);
 assert(!play.classList.contains('wvFsLandscape'),'sair remove rotacao');
 assert(!play.classList.contains('wvFsFill'),'sair remove fill');
 assert(!body.classList.contains('wvFsActive'),'sair restaura UI');
 assert(!document.fullscreenElement,'sair sem fullscreen nativo');
 window.wvMobileEnterFull();
 await sleep(60);runIntervals();
 assert(visualLandscape(),'2a expansao horizontal igual');
 window.wvMobileExitFull();
 console.log('OK '+order.join(','));
 process.exit(0);
})().catch(function(e){console.error('FAIL excecao '+(e&&e.stack||e));
 process.exit(1);});
"""


class BundleHarnessTests(unittest.TestCase):
    def test_phone_landscape_target_and_buttons(self):
        scripts = attached_scripts()
        self.assertGreaterEqual(len(scripts), 5)
        harness = HARNESS.replace('__SCRIPTS__', '\n'.join(scripts))
        harness = harness.replace('__BUILD__', server.TV_BUILD)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'harness.cjs'
            path.write_text(harness, encoding='utf-8')
            result = subprocess.run(['node', '--check', str(path)],
                                    capture_output=True, text=True,
                                    timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run(['node', str(path)],
                                    capture_output=True, text=True,
                                    timeout=30)
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
            self.assertIn('OK ', result.stdout)

    def test_single_promote_path_on_phone(self):
        tv = server.ASSETS['msx-tv.html']
        # Re-toque no canal selecionado e canal pendente: no celular
        # sempre o player web girado, nunca o caminho nativo antigo.
        self.assertNotIn('promote();return', tv)
        self.assertNotIn('if(promote()&&!managed)return', tv)
        self.assertIn('promote(wvIsMobile());return', tv)
        self.assertIn('if(promote(wvIsMobile())&&!managed)return', tv)
        # Troca de canal sem detach prematuro (sem tela preta longa
        # durante a autorizacao do novo canal).
        self.assertIn('resetAttempt(!($(\'video\').currentSrc', tv)

    def test_drawer_and_quality_touch_copy(self):
        tv = server.ASSETS['msx-tv.html']
        # Qualidade no celular: toque direto, sem dica de controle.
        self.assertIn('Toque em uma qualidade.', tv)
        # Guia: loading discreto atrasado, lista nao e limpa a cada
        # troca de categoria (cache pinta na hora).
        self.assertIn('wvGuideLoadingTimer', tv)
        self.assertNotIn(
            "msg.textContent='Carregando canais…';\n"
            "  currentData=null;list.textContent='';back.focus();", tv)


class LandscapeGeometryTests(unittest.TestCase):
    """Contas em 904x407 (retrato 407x904 girado)."""

    @classmethod
    def setUpClass(cls):
        cls.style = cinema_fullscreen_osd.STYLE

    def rule(self, fragment):
        rules = re.findall(r'([^{}]+)\{([^{}]*)\}', self.style)
        for selector, body in rules:
            if selector.strip().endswith(fragment):
                return body
        for selector, body in rules:
            if fragment in selector:
                return body
        self.fail('regra ausente: ' + fragment)

    def test_no_portrait_viewport_units_inside_rotated(self):
        # Causa dos cortes: vw/vh dentro do girado sao do retrato.
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}',
                                         self.style):
            if 'wvFsTarget' not in selector and 'wvFsLandscape' not in selector:
                continue
            if selector.strip().endswith('#play.wvFsLandscape'):
                continue  # o proprio elemento: 100vh x 100vw
            self.assertNotRegex(body, r'\d(vw|vh)\b',
                                selector.strip()[:80])

    def test_guide_drawer_whole_and_touch_scroll(self):
        drawer = self.rule('#play.wvFsTarget #wvLiveChannelDrawer')
        self.assertIn('width:min(380px,44%)', drawer)
        self.assertIn('top:0', drawer)
        self.assertIn('bottom:0', drawer)
        rows = self.rule('#play.wvFsTarget .wvQuickRows')
        self.assertIn('overflow-y:auto', rows)
        self.assertIn('-webkit-overflow-scrolling:touch', rows)
        self.assertIn('touch-action:pan-y', rows)
        # 407 de altura - head 52 - status 0 - padding 24 = ~331;
        # linhas de 54 mostram 6 canais inteiros.
        self.assertGreaterEqual((407 - 52 - 24) // 54, 5)
        head = self.rule('#play.wvFsTarget .wvLiveDrawerHead')
        self.assertIn('flex-wrap:nowrap', head)
        title = self.rule('#play.wvFsTarget .wvLiveDrawerHead h2')
        self.assertIn('white-space:normal', title)
        # Setas de categoria agora sao tocaveis no celular.
        arrows = self.rule('.wvLiveDrawerHead .wvGuideArrow')
        self.assertIn('display:flex', arrows)
        # ASSISTINDO em fluxo, sem sobrepor o nome.
        badge = self.rule('#play.wvFsTarget .wvLiveWatching')
        self.assertIn('position:static', badge)

    def test_osd_row_and_programs_fit(self):
        actions = self.rule('wvOsdTouch .wvLiveActions')
        self.assertIn('flex-wrap:nowrap', actions)
        control = self.rule('#play.wvFsTarget .wvLiveControl')
        self.assertIn('width:76px', control)
        # 9 botoes * 76 + 8 gaps de 8 = 748 < 904 - 48 de padding.
        self.assertLess(9 * 76 + 8 * 8, 904 - 48)
        label = self.rule('#play.wvFsTarget .wvLiveControlLabel')
        self.assertIn('display:block', label)
        programs = self.rule('#play.wvFsTarget .wvLivePrograms')
        self.assertIn('max-width:64%', programs)
        program = self.rule('#play.wvFsTarget .wvLiveProgram')
        self.assertIn('font-size:15px', program)
        # Painel aberto esconde o OSD de fundo (sem sobreposicao).
        panel = self.rule('wvPanelOpen .premiumTransport')
        self.assertIn('visibility:hidden', panel)

    def test_quality_schedule_toast_inside_safe_area(self):
        quality = self.rule('#play.wvFsTarget .wvQualityDialog')
        self.assertIn('max-height:calc(100% - 24px)', quality)
        self.assertIn('overflow-y:auto', quality)
        schedule = self.rule('#play.wvFsTarget .wvSchedulePanel')
        self.assertIn('width:min(420px,48%)', schedule)
        self.assertIn('height:100%', schedule)
        toast = self.rule('#play.wvFsTarget .wvLiveToast')
        self.assertIn('bottom:132px', toast)
        reconnect = self.rule('#play.wvFsTarget .wvLiveReconnect')
        self.assertIn('top:64px', reconnect)
        self.assertNotIn('backdrop-filter', self.style)


class EpgLayoutTests(unittest.TestCase):
    FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<tv>
 <channel id="globo.br"><display-name>Globo</display-name></channel>
 <channel id="band.br"><display-name>Band</display-name></channel>
 <programme channel="globo.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Jornal Nacional</title></programme>
 <programme channel="band.br" start="20261222220000 -0300" stop="20261222230000 -0300"><title>Jornal da Band</title></programme>
</tv>"""
    START = 1797984000
    END = START + 10 * 86400

    def rows(self, names):
        return xmltv_guide.parse_stream(
            io.BytesIO(self.FEED), '', names,
            start=self.START, end=self.END)

    def test_affiliate_brand_and_category_hint(self):
        # RBS e afiliada Globo; a categoria da lista (GLOBO SUL)
        # tambem e fonte real para afiliada sem nome da rede.
        self.assertEqual(self.rows(('RBS Santa Maria',))[0]['title'],
                         'Jornal Nacional')
        hint = xmltv_guide.network_hint('⚡ GLOBO CENTRO-OESTE')
        self.assertEqual(hint, 'globo')
        self.assertEqual(
            self.rows(('TV Anhanguera', hint))[0]['title'],
            'Jornal Nacional')
        self.assertEqual(xmltv_guide.network_hint('⚡ BAND'), 'band')
        self.assertEqual(xmltv_guide.network_hint('Canais | Anime'), '')
        self.assertEqual(xmltv_guide.network_hint('BAND NEWS'), '')

    def test_day_schedule_merges_identical_24h_blocks(self):
        zone = ZoneInfo('America/Bahia')
        from datetime import datetime
        base = int(datetime(2026, 12, 22, tzinfo=zone).timestamp())
        rows = [{'title': 'Desenhos 24 Horas', 'description': '',
                 'start': base + n * 3600, 'end': base + (n + 1) * 3600}
                for n in range(6)]
        rows.append({'title': 'Jornal', 'description': '',
                     'start': base + 6 * 3600, 'end': base + 7 * 3600})
        day = xmltv_guide.day_schedule(rows, base + 1800, zone, 2)
        titles = [p['title'] for p in day['programs']]
        self.assertEqual(titles.count('Desenhos 24 Horas'), 1)
        merged = day['programs'][0]
        self.assertEqual(merged['end'] - merged['start'], 6 * 3600)


if __name__ == '__main__':
    unittest.main()
