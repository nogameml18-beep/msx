"""Fullscreen mobile horizontal + OSD tocavel + anti-cache (v2).

Evidencia fresca do usuario (video 2026-12-22 22:24, pos-deploy do
PR #189 confirmado em /api/build): Ao Vivo mobile Band SP ainda com
botoes textuais Favoritar/Guia do dia/Tela cheia e VOLTAR menu;
expandir continua VERTICAL em retrato, video letterbox no meio,
titulo gigante, 'Programacao ind...' cortado, dica de controle
remoto, sem icones tocaveis; EPG indisponivel em Band/SBT.

Diagnostico:
- Versao no aparelho: o documento vivo era anterior ao #187/#189.
  O auto-update do #189 so existe DENTRO do bundle novo: documento
  antigo aberto antes do deploy nao tem checkBuild nenhum e o
  WebView do APK o mantem vivo ao fechar/abrir sem novo GET.
  Nenhum codigo novo alcanca esse documento; ele so sai com
  recarregamento real. Por isso esta versao (a) checa muito mais
  cedo e com mais gatilhos para as proximas atualizacoes, (b) nao
  deixa a guarda anti-loop bloquear para sempre e (c) torna o
  comportamento correto mesmo se o bundle novo rodar num aparelho
  onde as heuristicas antigas falhavam.
- Heuristicas frageis do caminho novo: wvIsMobile() so e verdade
  em retrato (max-width 900 + portrait + coarse); icones/headers
  dependiam de body.wv-mobile-portrait + wvUnifiedLive +
  wvPhoneDevice ao mesmo tempo. Se qualquer classe faltasse, os
  botoes textuais voltavam e o fullscreen nao girava.
- Fullscreen esperava o lock rejeitar (ou 500/1300ms) para girar
  por CSS; se o lock 'resolve' sem girar (activity retrato do
  APK) ou o requestFullscreen e no-op sem evento, a tela ficava
  vertical com a UI de fundo e fontes de retrato.

Correcoes (bundle /tv + /msx/cinema; legado Windows/Roku intacto):
- Deteccao de celular robusta e sticky (coarse + menor dimensao
  <= 900 + UA nao-TV), valida tambem em paisagem.
- Expandir: paisagem forcada por CSS IMEDIATA em retrato (video
  preenchendo, guia/EPG/OSD dentro, geometria de paisagem nas
  fontes/paddings), fundo 100% preto sem lista/nav/header
  vazando; fullscreen nativo + lock tentados em seguida e a
  rotacao sai sozinha se o aparelho girar de verdade. Sair
  restaura retrato, preview e orientacao.
- OSD por toque: icones visiveis ao entrar, toque mostra/esconde,
  auto-oculta em 4,5s, handlers reais existentes.
- Botoes textuais do preview viram icones premium aqui tambem
  (idempotente, seletores amplos, escopo so celular): Favoritar,
  Guia do dia, Tela cheia, Buscar; VOLTAR menu some no celular.
- Auto-update: primeira checagem em ~1,2s, throttle curto,
  gatilhos de navegacao/toque, retry apos adiar por fullscreen,
  guarda anti-loop com validade (nao bloqueia a sessao inteira)
  e limpa quando a versao confere. Nunca apaga caches locais.
Sem backdrop-filter, ES5.
"""

STYLE = """
<style>
/* ===== Fullscreen: fundo so video, sem UI de fundo vazando ===== */
body.wvPhoneDevice.wvFsActive{overflow:hidden}
body.wvPhoneDevice.wvFsActive .stage>.top,
body.wvPhoneDevice.wvFsActive .mobileNav,
body.wvPhoneDevice.wvFsActive .side{display:none!important}
body.wvPhoneDevice #play.wvFsFill{
 position:fixed;top:0;left:0;right:0;bottom:0;z-index:1001;
 width:100%;height:100%;margin:0;background:#000;overflow:hidden}
body.wvPhoneDevice #play:fullscreen,body.wvPhoneDevice #play:-webkit-full-screen{
 width:100%;height:100%;background:#000}
body.wvPhoneDevice #play.wvLiveMode .player{height:100%}
body.wvPhoneDevice #play.wvLiveMode:not(.wvLiveDocked) #video{
 width:100%;height:100%;max-height:none;object-fit:contain;background:#000}
/* ===== Paisagem forcada (sem lock/fullscreen real) =====
   Gira na hora: largura = altura do retrato, altura = largura. */
body.wvPhoneDevice #play.wvFsLandscape{
 position:fixed;top:50%;left:50%;right:auto;bottom:auto;z-index:1001;
 width:100vh;height:100vw;background:#000;overflow:hidden;
 transform:translate(-50%,-50%) rotate(90deg);transform-origin:center}
/* Geometria de paisagem dentro do elemento girado: fontes e
   paddings de retrato (titulo gigante, EPG cortado) nao valem. */
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead{
 padding:12px 28px 30px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead .wvLiveName{
 font-size:26px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveCategory{font-size:13px}
body.wvPhoneDevice #play.wvFsLandscape .premiumTransport{
 padding:10px 28px 8px}
body.wvPhoneDevice #play.wvFsLandscape .wvLivePrograms{
 max-width:none;grid-gap:22px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveProgram{font-size:17px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveActions{margin-top:10px}
body.wvPhoneDevice #play.wvFsLandscape #wvLiveChannelDrawer{
 width:380px;max-width:55%}
body.wvPhoneDevice #play.wvFsLandscape .wvLivePop{right:28px;bottom:170px}
/* ===== OSD mobile: icones visiveis e tocaveis ===== */
body.wvPhoneDevice #play.wvLiveMode.wvOsdTouch .wvLiveActions{
 display:flex;flex-wrap:nowrap;overflow-x:auto;overflow-y:hidden;
 align-items:flex-start;justify-content:flex-start;margin-top:12px;
 padding-bottom:4px;-webkit-overflow-scrolling:touch}
body.wvPhoneDevice #play.wvLiveMode.wvOsdTouch .wvLiveControl{
 flex:0 0 auto;pointer-events:auto}
body.wvPhoneDevice #play.cinemaIdle.wvOsdTouch .wvLiveFullHead,
body.wvPhoneDevice #play.cinemaIdle.wvOsdTouch .premiumTransport{
 visibility:visible!important;pointer-events:auto}
body.wvPhoneDevice #play.cinemaIdle.wvOsdTouch .wvLiveFullBack{
 pointer-events:auto}
body.wvPhoneDevice #play.wvLiveMode .wvLiveHints{display:none}
/* ===== Preview mobile: so icones, sem botao textual ===== */
body.wvPhoneDevice .wvUnifiedActions button.wvIconBtn,
body.wvPhoneDevice .wvLivePhoneFilters button.wvIconBtn{
 flex:0 0 auto;width:50px;height:50px;min-height:50px;border-radius:50%;
 padding:0;font-size:0!important;line-height:1;
 background:rgba(255,255,255,.07);
 border:1px solid rgba(255,255,255,.18);color:#fff}
body.wvPhoneDevice .wvIconBtn:before{
 content:attr(data-wv-icon);font-size:21px}
</style>
"""

RUNTIME = """
<script>
/* Fullscreen horizontal + OSD tocavel + icones + auto-update.
   ES5, sem blur. Substitui wvMobileEnterFull/ExitFull anteriores
   (mesmo nome, lookup global no promote/demote). */
(function(){
 var BUILD='WV_BUILD_HASH';
 var phoneCache=null;
 function phone(){
  if(phoneCache!==null)return phoneCache;
  var ok=false;
  try{
   if(document.body&&document.body.classList.contains('wvPhoneDevice'))
    ok=true;
   else if(typeof window.wvIsMobile==='function'&&window.wvIsMobile())
    ok=true;
  }catch(e){}
  if(!ok){
   try{
    var ua=navigator.userAgent||'';
    var tv=/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\\bAFT\\w*)/i.test(ua);
    var coarse=false;
    try{coarse=!!(window.matchMedia&&
     matchMedia('(pointer: coarse)').matches)}catch(e2){}
    var small=Math.min(window.innerWidth||0,window.innerHeight||0)<=900;
    ok=!tv&&coarse&&small;
   }catch(e3){}
  }
  if(ok){
   phoneCache=true;
   try{document.body.classList.add('wvPhoneDevice')}catch(e4){}
  }
  return ok;
 }
 function play(){return document.getElementById('play')}
 function portrait(){return window.innerHeight>window.innerWidth}
 function bridge(names,arg){
  var b=window.WhoVisionNative;
  if(!b)return false;
  for(var i=0;i<names.length;i++){
   try{
    if(typeof b[names[i]]==='function'){b[names[i]](arg);return true}
   }catch(e){}
  }
  return false;
 }
 /* ===== Icones premium no preview (idempotente) ===== */
 var ICONS=[
  [/Favoritar|Favoritado/,'\\u2605','Favoritar canal'],
  [/Guia do dia/,'\\u25A4','Guia do dia'],
  [/Tela cheia/,'\\u2922','Tela cheia'],
  [/^Buscar$/,'\\u2315','Pesquisar canais']
 ];
 function iconify(){
  if(!phone())return;
  var nodes=document.querySelectorAll(
   '.wvUnifiedActions button,.wvLivePhoneFilters button');
  Array.prototype.forEach.call(nodes,function(b){
   if(b.classList.contains('wvIconBtn'))return;
   var text=(b.textContent||'').replace(/\\s+/g,' ').trim();
   for(var i=0;i<ICONS.length;i++){
    if(ICONS[i][0].test(text)){
     b.classList.add('wvIconBtn');
     b.setAttribute('aria-label',ICONS[i][2]);
     b.setAttribute('data-wv-icon',ICONS[i][1]);
     break;
    }
   }
  });
  Array.prototype.forEach.call(
   document.querySelectorAll('aside button,.wvUnifiedShell button'),
   function(b){
    if(/VOLTAR\\s*menu/i.test(b.textContent||''))
     b.style.display='none';
   });
 }
 /* ===== OSD tocavel ===== */
 var osdTimer=0;
 function showOsd(){
  var root=play();if(!root)return;
  root.classList.add('wvOsdTouch');root.classList.remove('cinemaIdle');
  var group=document.getElementById('wvLiveOptions');
  if(group)group.removeAttribute('aria-hidden');
  clearTimeout(osdTimer);
  osdTimer=setTimeout(hideOsd,4500);
 }
 function hideOsd(){
  var root=play();if(!root)return;
  root.classList.remove('wvOsdTouch');
  var group=document.getElementById('wvLiveOptions');
  if(group&&!root.classList.contains('wvLiveControlMode'))
   group.setAttribute('aria-hidden','true');
 }
 function interactive(node,root){
  while(node&&node!==root){
   var tag=(node.tagName||'').toUpperCase();
   if(tag==='BUTTON'||tag==='INPUT'||tag==='SELECT'||tag==='A')return true;
   var id=node.id||'';
   if(id==='wvLiveChannelDrawer'||id==='wvEpgFull'||id==='wvDayGuide'||
      id==='wvQualityDialog'||id==='wvLiveZoom'||id==='wvLiveDiagnostics')
    return true;
   node=node.parentNode;
  }
  return false;
 }
 document.addEventListener('click',function(e){
  checkBuild();
  if(!phone())return;
  var root=play();
  if(!root||!root.classList.contains('wvLiveMode')||
     root.classList.contains('wvLiveDocked')||
     !root.contains(e.target))return;
  if(interactive(e.target,root)){showOsd();return}
  if(root.classList.contains('wvOsdTouch')){clearTimeout(osdTimer);hideOsd()}
  else showOsd();
 },true);
 /* ===== Fullscreen horizontal ===== */
 var fullWanted=false,sawNative=false;
 function lockLandscape(){
  bridge(['setOrientation','requestOrientation','lockOrientation',
          'setScreenOrientation'],'landscape');
  try{
   if(screen.orientation&&screen.orientation.lock){
    var q=screen.orientation.lock('landscape');
    if(q&&q.catch)q.catch(function(){});
   }
  }catch(e){}
 }
 function unlockOrientation(){
  bridge(['unlockOrientation','setOrientation','requestOrientation',
          'lockOrientation','setScreenOrientation'],'unspecified');
  try{
   if(screen.orientation&&screen.orientation.unlock)
    screen.orientation.unlock();
  }catch(e){}
 }
 /* Paisagem forcada ja na entrada em retrato; sai sozinha se o
    aparelho girar de verdade (lock nativo funcionou). */
 function settleLandscape(){
  var root=play();
  if(!root)return;
  if(fullWanted&&portrait())root.classList.add('wvFsLandscape');
  else root.classList.remove('wvFsLandscape');
 }
 window.wvMobileEnterFull=function(){
  if(!phone())return;
  fullWanted=true;sawNative=false;
  var root=play();
  document.body.classList.add('wvFsActive');
  if(root)root.classList.add('wvFsFill');
  settleLandscape();
  showOsd();
  var req=root&&(root.requestFullscreen||
   root.webkitRequestFullscreen||root.mozRequestFullScreen||
   root.msRequestFullscreen);
  if(req){
   try{
    var p=req.call(root,{navigationUI:'hide'});
    if(p&&p.then)p.then(lockLandscape,function(){lockLandscape()});
    else setTimeout(lockLandscape,300);
   }catch(e){
    try{
     var p2=req.call(root);
     if(p2&&p2.then)p2.then(lockLandscape,function(){lockLandscape()});
     else setTimeout(lockLandscape,300);
    }catch(e2){lockLandscape()}
   }
  }else lockLandscape();
  setTimeout(settleLandscape,400);
  setTimeout(settleLandscape,1100);
 };
 window.wvMobileExitFull=function(){
  fullWanted=false;sawNative=false;
  clearTimeout(osdTimer);hideOsd();
  var root=play();
  if(root)root.classList.remove('wvFsLandscape','wvFsFill');
  document.body.classList.remove('wvFsActive');
  unlockOrientation();
  try{
   if(document.fullscreenElement||document.webkitFullscreenElement){
    var exit=document.exitFullscreen||document.webkitExitFullscreen||
     document.mozCancelFullScreen||document.msExitFullscreen;
    if(exit){var p=exit.call(document);if(p&&p.catch)p.catch(function(){})}
   }
  }catch(e){}
  setTimeout(function(){lastCheck=0;checkBuild()},300);
  [60,250,600].forEach(function(delay){
   setTimeout(function(){
    window.dispatchEvent(new Event('resize'));
    var v=document.getElementById('video');
    if(v&&v.paused&&!v.error&&v.readyState>1){
     var p=v.play();if(p&&p.catch)p.catch(function(){});
    }
   },delay);
  });
 };
 function onFullChange(){
  var active=document.fullscreenElement||document.webkitFullscreenElement;
  if(active&&fullWanted){
   sawNative=true;lockLandscape();setTimeout(settleLandscape,350);
  }else if(!active&&fullWanted&&sawNative){
   /* Saiu pelo gesto/botao do sistema: fecha pelo caminho normal. */
   fullWanted=false;sawNative=false;
   var root=play();
   if(root)root.classList.remove('wvFsLandscape','wvFsFill');
   document.body.classList.remove('wvFsActive');
   unlockOrientation();
   var back=document.querySelector('#play .wvLiveFullBack');
   if(back)back.click();
  }
 }
 document.addEventListener('fullscreenchange',onFullChange);
 document.addEventListener('webkitfullscreenchange',onFullChange);
 window.addEventListener('resize',settleLandscape);
 window.addEventListener('orientationchange',function(){
  setTimeout(settleLandscape,200);
 });
 /* ===== Auto-update do bundle =====
    Documento antigo (pre-#189) nao tem este codigo: ele so sai
    com recarregamento real. Daqui para frente a checagem e cedo,
    frequente nos gatilhos naturais e a guarda anti-loop expira.
    Nao apaga localStorage nem caches de capas/categorias. */
 var lastCheck=0,checking=false,retryTimer=0;
 function inFullscreenPlayback(){
  var root=play();
  return !!(fullWanted||(root&&root.classList.contains('cinemaMode')&&
   !root.classList.contains('wvLiveDocked')&&
   !root.classList.contains('hidden')));
 }
 function checkBuild(){
  if(!/^[a-f0-9]{10}$/.test(BUILD)||checking)return;
  var now=Date.now();
  if(now-lastCheck<20000)return;
  lastCheck=now;checking=true;
  var x=new XMLHttpRequest();
  x.open('GET','/api/build?_='+now,true);
  try{x.setRequestHeader('Cache-Control','no-cache')}catch(e){}
  x.onreadystatechange=function(){
   if(x.readyState!==4)return;
   checking=false;
   if(x.status!==200)return;
   var data=null;
   try{data=JSON.parse(x.responseText)}catch(e){return}
   var cinema=location.pathname.indexOf('/msx/cinema')===0;
   var fresh=data&&(cinema?data.cinema:data.tv);
   if(!fresh||!/^[a-f0-9]{10}$/.test(fresh))return;
   if(fresh===BUILD){
    try{sessionStorage.removeItem('wv_build_reload')}catch(e){}
    return;
   }
   if(inFullscreenPlayback()){
    clearTimeout(retryTimer);
    retryTimer=setTimeout(function(){lastCheck=0;checkBuild()},4000);
    return;
   }
   try{
    var guard=sessionStorage.getItem('wv_build_reload')||'';
    var parts=guard.split('@');
    if(parts[0]===fresh&&now-(+parts[1]||0)<300000)return;
    sessionStorage.setItem('wv_build_reload',fresh+'@'+now);
   }catch(e){}
   var params=[];
   location.search.replace(/^\\?/,'').split('&').forEach(function(pair){
    if(pair&&pair.split('=')[0]!=='v')params.push(pair);
   });
   params.unshift('v='+fresh);
   location.replace(location.pathname+'?'+params.join('&'));
  };
  try{x.send()}catch(e){checking=false}
 }
 setTimeout(checkBuild,1200);
 setInterval(checkBuild,120000);
 setInterval(iconify,700);
 document.addEventListener('visibilitychange',function(){
  if(!document.hidden){checkBuild();iconify()}
 });
 window.addEventListener('pageshow',function(){checkBuild();iconify()});
 window.addEventListener('focus',checkBuild);
 phone();iconify();
})();
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Fullscreen/OSD anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    html = _once(
        html, '</head>',
        '<meta name="wv-build" content="WV_BUILD_HASH">' + STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')
    return html
