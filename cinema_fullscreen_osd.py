"""Fullscreen mobile horizontal de verdade + OSD tocavel + anti-cache.

Evidencia do usuario (video 2026-12-22, pos-PR #187): Ao Vivo mobile
ainda com botoes textuais pre-#187 (VOLTAR menu/Favoritar/Guia do
dia/Tela cheia) e tela cheia VERTICAL em retrato, video letterbox,
sem botoes de navegacao, so o texto de dicas de controle remoto.

Diagnostico:
- O HTML de /tv e /msx/cinema ja sai com Cache-Control no-store
  (Handler.send, private_entry), mas isso nao basta: o WebView do
  APK mantem o documento vivo ao fechar/abrir o app (sem novo GET)
  e nada no cliente comparava a versao do bundle carregado com a
  do servidor. Bundle antigo ficava rodando indefinidamente.
- wvMobileEnterFull (#187) chamava screen.orientation.lock logo
  apos requestFullscreen, sem esperar o fullscreen ativar: no
  Chrome/WebView Android o lock fora de fullscreen rejeita
  (erro engolido) e a tela ficava em retrato. Se o APK nao
  implementar onShowCustomView, requestFullscreen e no-op e nao
  havia fallback nenhum: letterbox vertical.
- Os icones do OSD (.wvLiveActions) so aparecem com
  wvLiveControlMode, aberto pela tecla Enter/OK do controle
  remoto. No toque nao havia caminho: os botoes "sumiam" e so
  restava o texto de dicas.

Correcoes (bundle /tv + /msx/cinema; legado Windows/Roku intacto):
- Fullscreen: bridge WhoVisionNative (se expuser orientacao),
  requestFullscreen com prefixos e lock paisagem DEPOIS do
  fullscreen ativar (promise/fullscreenchange); se continuar em
  retrato, fallback CSS paisagem forcada (rotacao do #play,
  video preenchendo, guia/EPG dentro). Sair restaura
  retrato/unlock e remove a rotacao.
- OSD mobile: icones visiveis ao entrar, toque na tela
  mostra/esconde, auto-oculta apos alguns segundos, toque num
  icone mantem visivel. Handlers reais existentes (guia/
  categorias, favoritar, programacao/EPG, qualidade, aspecto,
  zoom, recarregar, voltar). Dicas de controle remoto somem no
  celular. TV/MSX sem mudanca (tudo escopado em wvPhoneDevice).
- Cache-busting: meta wv-build com o hash do bundle, endpoint
  /api/build (server.py) e auto-checagem no cliente (boot tardio,
  visibilitychange, pageshow, foco, intervalo leve). Versao nova
  recarrega para /tv?v=<hash> (ou /msx/cinema?v=<hash>) sem
  apagar localStorage/caches de capas e categorias; durante a
  reproducao em tela cheia a troca e adiada. ETag/304 do HTML
  fica no server.py.
Sem backdrop-filter, ES5.
"""

STYLE = """
<style>
/* ===== Fullscreen real: elemento preenche, video sem letterbox vertical ===== */
body.wvPhoneDevice #play:fullscreen,body.wvPhoneDevice #play:-webkit-full-screen{
 width:100%;height:100%;background:#000}
body.wvPhoneDevice #play.wvLiveMode .player{height:100%}
body.wvPhoneDevice #play.wvLiveMode:not(.wvLiveDocked) #video{
 width:100%;height:100%;max-height:none}
/* ===== Fallback paisagem forcada (lock/fullscreen indisponivel) ===== */
body.wvPhoneDevice #play.wvFsLandscape{
 position:fixed;top:50%;left:50%;right:auto;bottom:auto;z-index:1001;
 width:100vh;height:100vw;background:#000;overflow:hidden;
 transform:translate(-50%,-50%) rotate(90deg);transform-origin:center}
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
</style>
"""

RUNTIME = """
<script>
/* Fullscreen horizontal + OSD tocavel + auto-atualizacao do bundle.
   ES5, sem blur. Substitui wvMobileEnterFull/ExitFull do modulo
   anterior (mesmo nome, lookup global no promote/demote). */
(function(){
 var BUILD='WV_BUILD_HASH';
 function phone(){
  try{
   if(typeof wvIsMobile==='function'&&wvIsMobile()){
    document.body.classList.add('wvPhoneDevice');return true;
   }
  }catch(e){}
  return document.body.classList.contains('wvPhoneDevice');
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
 function lockLandscape(){
  bridge(['setOrientation','requestOrientation','lockOrientation',
          'setScreenOrientation'],'landscape');
  try{
   if(screen.orientation&&screen.orientation.lock){
    var q=screen.orientation.lock('landscape');
    if(q&&q.catch)q.catch(function(){forceLandscape()});
   }else forceLandscape();
  }catch(e){forceLandscape()}
 }
 function unlockOrientation(){
  bridge(['unlockOrientation','setOrientation','requestOrientation',
          'lockOrientation','setScreenOrientation'],'unspecified');
  try{
   if(screen.orientation&&screen.orientation.unlock)
    screen.orientation.unlock();
  }catch(e){}
 }
 /* Sem lock real e ainda em retrato: gira o #play (guia/EPG/OSD
    giram juntos, video preenche a paisagem). */
 function forceLandscape(){
  var root=play();
  if(fullWanted&&root&&portrait())root.classList.add('wvFsLandscape');
 }
 function settleLandscape(){
  var root=play();
  if(!root)return;
  if(!fullWanted||!portrait())root.classList.remove('wvFsLandscape');
  else forceLandscape();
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
 var fullWanted=false;
 window.wvMobileEnterFull=function(){
  if(!phone())return;
  fullWanted=true;
  showOsd();
  var root=play(),req=root&&(root.requestFullscreen||
   root.webkitRequestFullscreen||root.mozRequestFullScreen||
   root.msRequestFullscreen);
  var requested=false;
  if(req){
   try{
    var p=req.call(root,{navigationUI:'hide'});
    requested=true;
    if(p&&p.then)p.then(lockLandscape,function(){lockLandscape()});
    else setTimeout(lockLandscape,350);
   }catch(e){
    try{var p2=req.call(root);requested=true;
     if(p2&&p2.then)p2.then(lockLandscape,function(){lockLandscape()});
     else setTimeout(lockLandscape,350);
    }catch(e2){}
   }
  }
  if(!requested)lockLandscape();
  /* WebView sem fullscreen/lock: paisagem forcada por CSS. */
  setTimeout(settleLandscape,500);
  setTimeout(settleLandscape,1300);
 };
 window.wvMobileExitFull=function(){
  fullWanted=false;
  clearTimeout(osdTimer);hideOsd();
  var root=play();
  if(root)root.classList.remove('wvFsLandscape');
  unlockOrientation();
  try{
   if(document.fullscreenElement||document.webkitFullscreenElement){
    var exit=document.exitFullscreen||document.webkitExitFullscreen||
     document.mozCancelFullScreen||document.msExitFullscreen;
    if(exit){var p=exit.call(document);if(p&&p.catch)p.catch(function(){})}
   }
  }catch(e){}
  setTimeout(checkBuild,1500);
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
  if(active&&fullWanted){lockLandscape();setTimeout(settleLandscape,350)}
  else if(!active&&fullWanted){
   /* Saiu pelo gesto/botao do sistema: fecha pelo caminho normal. */
   fullWanted=false;
   var root=play();
   if(root)root.classList.remove('wvFsLandscape');
   unlockOrientation();
   var back=document.querySelector('#play .wvLiveFullBack');
   if(back)back.click();
  }
 }
 document.addEventListener('fullscreenchange',onFullChange);
 document.addEventListener('webkitfullscreenchange',onFullChange);
 window.addEventListener('resize',settleLandscape);
 window.addEventListener('orientationchange',function(){
  setTimeout(settleLandscape,250);
 });
 /* ===== Cache-busting: bundle novo invalida o documento antigo =====
    Nao apaga localStorage nem caches: capas/categorias sobrevivem. */
 var lastCheck=0,checking=false;
 function inFullscreenPlayback(){
  var root=play();
  return !!(root&&root.classList.contains('cinemaMode')&&
   !root.classList.contains('wvLiveDocked')&&
   !root.classList.contains('hidden'));
 }
 function checkBuild(){
  if(!/^[a-f0-9]{10}$/.test(BUILD)||checking)return;
  var now=Date.now();
  if(now-lastCheck<60000)return;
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
   if(!fresh||fresh===BUILD||!/^[a-f0-9]{10}$/.test(fresh))return;
   if(inFullscreenPlayback()){lastCheck=0;return}
   try{
    if(sessionStorage.getItem('wv_build_reload')===fresh)return;
    sessionStorage.setItem('wv_build_reload',fresh);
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
 setTimeout(checkBuild,8000);
 setInterval(checkBuild,300000);
 document.addEventListener('visibilitychange',function(){
  if(!document.hidden)checkBuild();
 });
 window.addEventListener('pageshow',function(e){
  if(e.persisted)checkBuild();
 });
 window.addEventListener('focus',checkBuild);
 phone();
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
