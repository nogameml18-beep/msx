"""Fullscreen mobile horizontal + OSD tocavel + anti-cache (v3).

Evidencia fresca do usuario (video 2026-12-22 22:53, pos-merge e
deploy do PR #190 confirmados, bundle novo no aparelho: icones
premium, OSD tocavel, qualidade e guia funcionando): expandir
continua VERTICAL retrato, video 16:9 letterbox no meio com faixas
pretas enormes, titulo/OSD em geometria retrato, EPG indisponivel
em Band/SBT/Record, guia estreito com titulo cortado e dicas de
controle remoto, OSD quebrando em duas linhas.

Causa exata de a paisagem forcada do #190 nao girar: ele girava o
proprio #play por CSS e em seguida mandava esse mesmo elemento
para o fullscreen nativo. A UA stylesheet do Fullscreen API impoe
no elemento :fullscreen `transform:none !important;
width:100% !important; height:100% !important;
position:fixed !important; inset:0 !important` -- UA !important
vence qualquer regra do autor, entao elemento em fullscreen
nativo retrato NUNCA gira por CSS. O lock de orientacao nao gira
a activity retrato do APK e nada saia do fullscreen nativo:
reproduzido em harness executavel com os scripts do bundle juntos
(order=fs,lock:landscape com o elemento girado em :fullscreen).

Correcoes (bundle /tv + /msx/cinema; legado Windows/Roku intacto):
- Expandir no celular em retrato = overlay paisagem girado FORA
  do fullscreen nativo (video preenchendo a largura paisagem,
  OSD/titulo/guia em geometria paisagem, fundo preto sem UI
  vazando). Bridge/lock tentados; se o aparelho girar de verdade,
  a rotacao CSS sai e o fullscreen nativo paisagem entra com
  lock. Se algum caminho colocar o elemento em fullscreen nativo
  retrato, saimos dele na hora mantendo o overlay girado. Sair
  restaura retrato/preview/orientacao sem rebuffer forcado.
- Guia em paisagem: drawer proporcional, cabecalho com wrap
  (titulo da categoria e botao Categorias inteiros), sem dicas
  de controle remoto no toque, nomes em ate duas linhas.
- OSD em uma linha: agora/a seguir lado a lado com ellipsis,
  sem sobreposicao Consultando/Programacao indisponivel.
- EPG cliente: cache vazio (snapshot/grade) revalida em ~20s em
  vez de segurar 'indisponivel' por 60s; servidor casa afiliadas
  de rede aberta e revalida fonte legada vazia (xmltv_guide.py,
  catalog_jobs.py, xtream_direct.py). Zero programacao inventada.
- Deteccao de celular robusta e sticky, OSD por toque, icones
  premium no preview e auto-update do bundle (v2) mantidos.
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
   paddings de retrato (titulo gigante, EPG cortado) nao valem.
   vh/vw aqui sao do retrato: usar % do elemento girado. */
body.wvPhoneDevice #play.wvFsLandscape .player{height:100%}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead{
 padding:10px 24px 26px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead .wvLiveName{
 font-size:24px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveCategory{font-size:12px}
body.wvPhoneDevice #play.wvFsLandscape .premiumTransport{
 padding:8px 24px 6px}
/* OSD em uma linha: agora/a seguir lado a lado, ellipsis limpo,
   sem 'Consultando...' sobrepondo 'Programacao indis...'. */
body.wvPhoneDevice #play.wvFsLandscape .wvLivePrograms{
 display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);
 grid-gap:24px;max-width:none;align-items:start}
body.wvPhoneDevice #play.wvFsLandscape .wvLivePrograms>div{min-width:0}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveProgram{
 display:block;font-size:16px;white-space:nowrap;overflow:hidden;
 text-overflow:ellipsis}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveActions{
 flex-wrap:nowrap;margin-top:8px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveControl{
 min-width:56px;max-width:60px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveControlIcon{
 width:50px;height:50px;font-size:22px}
/* Guia em paisagem: drawer proporcional, titulo inteiro. */
body.wvPhoneDevice #play.wvFsLandscape #wvLiveChannelDrawer{
 width:min(400px,48%);max-width:48%;padding:14px 16px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveDrawerHead{
 flex-wrap:wrap;row-gap:8px}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveDrawerHead h2{
 flex:1 1 130px;min-width:130px;font-size:22px}
body.wvPhoneDevice #play.wvFsLandscape .wvGuideCatsBtn{flex:0 0 auto}
body.wvPhoneDevice #play.wvFsLandscape .wvGuideCats{max-height:52%}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveDrawerName strong{
 white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;
 -webkit-line-clamp:2;font-size:16px}
body.wvPhoneDevice #play.wvFsLandscape .wvQuickChannel{min-height:52px}
body.wvPhoneDevice #play.wvFsLandscape .wvLivePop{
 right:24px;bottom:150px;width:360px;max-width:46%}
/* Toque nao usa controle remoto: dicas somem no celular. */
body.wvPhoneDevice #wvLiveChannelDrawer .caption,
body.wvPhoneDevice #play.wvLiveMode .wvLiveHints{display:none}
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
 /* ===== Fullscreen horizontal =====
    Regra de ouro (causa do bug pos-#190): elemento em :fullscreen
    nativo tem transform:none !important da UA stylesheet, entao
    NUNCA girar por CSS o elemento que esta em fullscreen nativo.
    Em retrato o fullscreen e overlay girado fora do nativo; o
    nativo so entra em paisagem real (ai nao precisa girar). */
 var fullWanted=false,nativeLandscape=false,suppressExit=false,
     nativeTried=false;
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
 function nativeFs(){
  return document.fullscreenElement||document.webkitFullscreenElement;
 }
 function exitNative(){
  try{
   if(nativeFs()){
    var exit=document.exitFullscreen||document.webkitExitFullscreen||
     document.mozCancelFullScreen||document.msExitFullscreen;
    if(exit){var p=exit.call(document);if(p&&p.catch)p.catch(function(){})}
   }
  }catch(e){}
 }
 function enterNativeLandscape(){
  var root=play();
  if(!root||portrait()||nativeFs()||nativeTried)return;
  nativeTried=true;
  var req=root.requestFullscreen||root.webkitRequestFullscreen||
   root.mozRequestFullScreen||root.msRequestFullscreen;
  if(!req){lockLandscape();return}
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
 }
 /* Maquina de estados: retrato = overlay girado sem nativo;
    paisagem real = sem rotacao CSS + nativo com lock. */
 function settleLandscape(){
  var root=play();
  if(!root||!fullWanted)return;
  if(portrait()){
   nativeTried=false;nativeLandscape=false;
   root.classList.add('wvFsLandscape');
   if(nativeFs()){suppressExit=true;exitNative()}
  }else{
   root.classList.remove('wvFsLandscape');
   enterNativeLandscape();
  }
 }
 window.wvMobileEnterFull=function(){
  if(!phone())return;
  fullWanted=true;nativeLandscape=false;suppressExit=false;
  nativeTried=false;
  var root=play();
  document.body.classList.add('wvFsActive');
  if(root)root.classList.add('wvFsFill');
  showOsd();
  /* Bridge/lock podem girar a activity; se girar, o resize cai
     na paisagem real. Em retrato NAO chama requestFullscreen:
     era isso que anulava a rotacao CSS (UA !important). */
  lockLandscape();
  settleLandscape();
  setTimeout(settleLandscape,400);
  setTimeout(settleLandscape,1100);
 };
 window.wvMobileExitFull=function(){
  fullWanted=false;nativeLandscape=false;suppressExit=false;
  nativeTried=false;
  clearTimeout(osdTimer);hideOsd();
  var root=play();
  if(root)root.classList.remove('wvFsLandscape','wvFsFill');
  document.body.classList.remove('wvFsActive');
  unlockOrientation();
  exitNative();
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
  if(!fullWanted)return;
  if(nativeFs()){
   if(portrait()){
    /* Outro caminho colocou o elemento girado em fullscreen
       nativo retrato: sai do nativo e mantem o overlay. */
    suppressExit=true;exitNative();settleLandscape();
   }else{
    nativeLandscape=true;lockLandscape();
   }
  }else if(suppressExit){
   suppressExit=false;settleLandscape();
  }else if(nativeLandscape&&!portrait()){
   /* Gesto/botao do sistema saiu do fullscreen paisagem:
      fecha pelo caminho normal (demote/preview). */
   fullWanted=false;nativeLandscape=false;nativeTried=false;
   var root=play();
   if(root)root.classList.remove('wvFsLandscape','wvFsFill');
   document.body.classList.remove('wvFsActive');
   unlockOrientation();
   var back=document.querySelector('#play .wvLiveFullBack');
   if(back)back.click();
  }else{
   nativeLandscape=false;settleLandscape();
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


def _counted(html, old, new, count):
    if html.count(old) != count:
        raise ValueError('Fullscreen/OSD anchor changed: ' + old[:90])
    return html.replace(old, new)


def apply(html):
    html = _once(
        html, '</head>',
        '<meta name="wv-build" content="WV_BUILD_HASH">' + STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')

    # EPG: snapshot vazio nao segura 'Programacao indisponivel' por
    # 60s -- revalida ja (a fonte pode ter aquecido); com programa
    # real o snapshot continua instantaneo.
    html = _once(
        html,
        "if(liveInfoSnapshot&&sameLiveInfoScope(liveInfoSnapshot.scope,i)"
        "&&Date.now()-liveInfoSnapshot.at<60000)"
        "{liveInfoRows=liveInfoSnapshot.rows;waiting=false;"
        "lastRequest=liveInfoSnapshot.at}",
        "if(liveInfoSnapshot&&sameLiveInfoScope(liveInfoSnapshot.scope,i)"
        "&&liveInfoSnapshot.rows.length"
        "&&Date.now()-liveInfoSnapshot.at<60000)"
        "{liveInfoRows=liveInfoSnapshot.rows;waiting=false;"
        "lastRequest=liveInfoSnapshot.at}",
    )
    # Refetch do OSD: vazio revalida em 20s, com guia mantem 60s.
    html = _once(
        html,
        "if(liveGuideReference(i)&&Date.now()-lastRequest>=60000"
        "&&!liveInfoRows.some(function(row){return row.end>Date.now()/1000}))"
        "fetchGuide()",
        "if(liveGuideReference(i)"
        "&&Date.now()-lastRequest>=(liveInfoRows.length?60000:20000)"
        "&&!liveInfoRows.some(function(row){return row.end>Date.now()/1000}))"
        "fetchGuide()",
    )
    # Grade/lista: entrada vazia expira em 20s (nao perpetua o
    # vazio legado); entrada com programa mantem 60s.
    html = _counted(
        html,
        "entry&&(entry.promise||t-entry.at<60000)",
        "entry&&(entry.promise||t-entry.at<(entry.rows.length?60000:20000))",
        1,
    )
    html = _counted(
        html,
        "entry&&(entry.promise||clock-entry.at<60000)",
        "entry&&(entry.promise||clock-entry.at<"
        "(entry.rows.length?60000:20000))",
        1,
    )
    return html
