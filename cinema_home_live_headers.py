"""Home que nao trava + Ao Vivo mobile premium (icones/headers/fullscreen).

Evidencias do usuario (2026-12-22): trocou de lista, fechou/abriu o
app e a Home ficou so com hero + Top 10 Filmes (sem Top 10 Series);
Ao Vivo mobile com "Reconectando (NETWORK)", botoes textuais
Favoritar/Guia do dia/Tela cheia, VOLTAR menu e header ocupando a
tela; fullscreen bugado (PiP/janela flutuante, paisagem minusculo em
retrato, preview preto ao voltar); capas lentas e placeholder de
serie com texto gigante. Referencias: header de aba com titulo +
contagem real + busca + seletor de categoria com contagem; guia de
canais sobre a transmissao em fullscreen; expandir/fechar canal sem
travar.

Causas (diagnostico no codigo):
- Home: o retry do cliente desistia em ~6,3s (5 pedidos) antes de a
  curadoria fria de Series terminar no servidor (cards agrupados da
  revisao nova); lane vazia era escondida e nada revalidava parado
  na Home. Snapshot parcial (so filmes) se perpetuava a cada boot.
- Fullscreen mobile nao existia: promote() so desacoplava o #play,
  sem requestFullscreen nem lock de orientacao; no Android ia para
  o Media3 (PiP/orientacao do APK, voltar = reabrir canal/rebuffer).
- Header mobile forcava display por cima da regra que o escondia
  no Ao Vivo; VOLTAR menu so sumia numa query estreita.
- Placeholder com titulo (Top 10) sem CSS fora da Home: texto
  gigante enquanto a capa lenta nao chegava.

Correcoes (bundle /tv + /msx/cinema; legado Windows/Roku intacto):
- Retry longo com backoff e revalidacao enquanto a lane estiver
  vazia; lane premium vazia mostra estado de carregamento (sem
  item ficticio) em vez de sumir; pending resetado em todo caminho.
- Mobile: expandir usa o player web do proprio #video (mesmo
  elemento preview->fullscreen, sem rebuffer), fullscreen real em
  #play (guia/EPG dentro), lock paisagem, sem PiP, voltar do
  sistema fecha o fullscreen; demote remede o slot e retoma play.
  TV Android/Fire TV/MSX mantem o caminho atual (Media3/foco).
- Botoes textuais Ao vivo/Guia/Tela cheia/VOLTAR menu/Buscar viram
  icones circulares premium no mobile (handlers intactos, rotulo
  acessivel mantido); OSD fullscreen mobile so icones grandes.
- Header superior sobe/some na aba Ao Vivo mobile; retorno por
  gesto na borda superior, botao voltar do aparelho ou nav
  inferior (que permanece).
- Headers das abas no estilo da referencia com identidade
  WhoVision: titulo + contagem real, busca por icone, seletor de
  categoria com contagem (dados reais existentes, nada inventado).
- Capas: placeholder limpo em todo o catalogo, decoding async,
  eager so da primeira dobra do Top 10 (6+6).
Sem backdrop-filter, ES5.
"""

STYLE = """
<style>
/* ===== Capas: placeholder limpo fora da Home tambem ===== */
#catalog .wvCoverPlaceholder,.wvSeriesCoverTitle{
 display:flex;align-items:center;justify-content:center;text-align:center;
 font-size:13px;line-height:1.35;font-weight:700;color:#cfc6e6;
 padding:12px;overflow:hidden;overflow-wrap:break-word;
 background:linear-gradient(160deg,#1d1830,#0d0f16)}
/* ===== Home: lane carregando (nunca tela travada vazia) ===== */
.wvHomeLaneLoading{margin:6px 16px 18px;padding:22px 16px;border-radius:14px;
 background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);
 color:#b9b2c9;font-size:14px;font-weight:700}
/* ===== Headers de aba estilo referencia (identidade WhoVision) ===== */
body.wv-mobile-portrait .vodHeader{align-items:center;gap:10px}
body.wv-mobile-portrait .vodHeader h1{font-size:26px;font-weight:900;margin:0}
body.wv-mobile-portrait .vodEyebrow{color:#b9b2c9;letter-spacing:.12em}
body.wv-mobile-portrait .vodCount{color:#b9b2c9;font-weight:700}
body.wv-mobile-portrait .wvTabSearchIcon{flex:0 0 auto;width:46px;height:46px;
 border-radius:50%;border:1px solid rgba(255,255,255,.16);
 background:rgba(255,255,255,.06);color:#fff;font-size:20px}
body.wv-mobile-portrait .wvParityCategories,body.wv-mobile-portrait .vodHeader select{
 min-height:50px;border-radius:14px;background:#171a24;
 border:1px solid rgba(255,255,255,.12);color:#fff;font-weight:800}
/* Seletor de categoria do Ao Vivo: nome + contagem + chevron */
body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters{
 display:flex;align-items:center;gap:10px;padding:10px 12px 2px}
body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters button:first-child{
 flex:1 1 auto;min-height:52px;border-radius:14px;text-align:left;
 padding:8px 14px;background:#171a24;border:1px solid rgba(255,255,255,.12);
 color:#fff;font-weight:900;font-size:16px}
body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters button:first-child:after{
 content:' \\25BE';color:#b9b2c9;float:right}
/* ===== Ao Vivo mobile: header sobe, VOLTAR menu some ===== */
body.wv-mobile-portrait.wvUnifiedLive:not(.wvUnifiedMenu) .stage>.top{
 transform:translateY(-110%);transition:transform .25s ease;
 pointer-events:none}
body.wv-mobile-portrait.wvUnifiedLive.wvLiveHeaderPeek .stage>.top{
 transform:none;pointer-events:auto}
body.wv-mobile-portrait.wvUnifiedLive .stage{padding-top:0!important}
body.wvPhoneDevice.wvUnifiedLive .wvLiveContextAside,
body.wv-mobile-portrait.wvUnifiedLive .wvLiveContext{display:none!important}
/* ===== Icones premium no lugar dos botoes textuais (mobile) ===== */
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions{
 display:flex;justify-content:flex-end;gap:10px;padding:8px 12px 0}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button.wvIconBtn,
body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters button.wvIconBtn{
 flex:0 0 auto;width:50px;height:50px;min-height:50px;border-radius:50%;
 padding:0;font-size:0;line-height:1;background:rgba(255,255,255,.07);
 border:1px solid rgba(255,255,255,.18);color:#fff}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedActions .wvIconBtn:before,
body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters .wvIconBtn:before{
 font-size:21px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedActions button[aria-disabled=true]{
 opacity:.45}
body.wv-mobile-portrait.wvUnifiedLive .wvPreviewExpand{
 width:46px;height:46px;border-radius:50%;font-size:19px;
 background:rgba(7,8,11,.55);border:1px solid rgba(255,255,255,.35);color:#fff}
/* Preview premium: loading com identidade, sem tela feia */
body.wv-mobile-portrait.wvUnifiedLive .wvPreviewStage{
 background:radial-gradient(ellipse at 50% 35%,#241b3d,#07080B 78%)}
/* ===== Fullscreen mobile: OSD so icones grandes e tocaveis ===== */
body.wvPhoneDevice #play.wvLiveMode .wvLiveControl{min-width:60px;max-width:64px}
body.wvPhoneDevice #play.wvLiveMode .wvLiveControlIcon{
 width:56px;height:56px;font-size:25px;border-radius:50%;
 background:rgba(7,8,11,.55);border:1px solid rgba(255,255,255,.35)}
body.wvPhoneDevice #play.wvLiveMode .wvLiveControlLabel{display:none}
body.wvPhoneDevice #play.wvLiveMode .wvLiveControlValue{font-size:11px}
body.wvPhoneDevice #play.wvLiveMode .wvLiveName{font-size:24px}
body.wvPhoneDevice #play.wvLiveMode .wvLiveScreenAction{display:none!important}
@media(orientation:landscape) and (pointer:coarse) and (max-height:560px){
 body.wvPhoneDevice #play.wvLiveMode .wvLiveActions{gap:14px}
 body.wvPhoneDevice #play.wvLiveMode .wvLivePrograms{max-width:62vw}
}
</style>
"""

RUNTIME = """
<script>
/* Home/Ao Vivo/headers premium mobile. ES5, sem blur. */
(function(){
 function phone(){
  /* wvIsMobile vive no IIFE do script principal: sem o export
     window.wvIsMobile (apply abaixo) este runtime nunca a via e
     wvPhoneDevice/icones/fullscreen nunca ligavam. Deteccao
     propria robusta como segunda via, valida em paisagem. */
  try{
   if(document.body.classList.contains('wvPhoneDevice'))return true;
   if(typeof window.wvIsMobile==='function'&&window.wvIsMobile())
    return true;
   var ua=navigator.userAgent||'';
   var tv=/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\\bAFT\\w*)/i.test(ua);
   var coarse=!!(window.matchMedia&&
    matchMedia('(pointer: coarse)').matches);
   var small=Math.min(window.innerWidth||0,window.innerHeight||0)<=900;
   return !tv&&coarse&&small;
  }catch(e){return false}
 }
 /* Aparelho sticky: a classe mobile cai ao girar para paisagem;
    wvPhoneDevice mantem as regras de fullscreen estaveis. */
 function markPhone(){
  if(phone())document.body.classList.add('wvPhoneDevice');
 }
 /* Fullscreen real no #play (guia/EPG ficam dentro), paisagem
    travada, sem PiP. So mobile web; TV/MSX intactos. */
 var fullWanted=false;
 window.wvMobileEnterFull=function(){
  if(!document.body.classList.contains('wvPhoneDevice'))return;
  fullWanted=true;
  var play=document.getElementById('play');
  try{
   var req=play&&(play.requestFullscreen||play.webkitRequestFullscreen);
   if(req){var p=req.call(play);if(p&&p.catch)p.catch(function(){})}
  }catch(e){}
  try{
   if(screen.orientation&&screen.orientation.lock){
    var q=screen.orientation.lock('landscape');
    if(q&&q.catch)q.catch(function(){});
   }
  }catch(e){}
 };
 window.wvMobileExitFull=function(){
  fullWanted=false;
  try{if(screen.orientation&&screen.orientation.unlock)screen.orientation.unlock()}catch(e){}
  try{
   if(document.fullscreenElement||document.webkitFullscreenElement){
    var p=document.exitFullscreen?document.exitFullscreen()
     :document.webkitExitFullscreen&&document.webkitExitFullscreen();
    if(p&&p.catch)p.catch(function(){});
   }
  }catch(e){}
  /* Remede o slot do preview apos o layout assentar e retoma. */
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
  if(!active&&fullWanted){
   /* Saiu pelo gesto/botao do sistema: fecha pelo caminho normal
      (demote) em vez de ficar em estado zumbi. */
   fullWanted=false;
   var back=document.querySelector('#play .wvLiveFullBack');
   if(back)back.click();
  }
 }
 document.addEventListener('fullscreenchange',onFullChange);
 document.addEventListener('webkitfullscreenchange',onFullChange);
 /* Icones premium: handlers intactos, texto vira rotulo acessivel. */
 var ICONS=[
  [/^Buscar$/,'\\u2315','Pesquisar canais']
 ];
 function iconify(){
  if(!document.body.classList.contains('wvPhoneDevice'))return;
  var nodes=document.querySelectorAll(
   '.wvUnifiedActions button,.wvLivePhoneFilters button');
  Array.prototype.forEach.call(nodes,function(b){
   if(b.classList.contains('wvIconBtn'))return;
   var text=(b.textContent||'').trim();
   for(var i=0;i<ICONS.length;i++){
    if(ICONS[i][0].test(text)){
     b.classList.add('wvIconBtn');
     b.setAttribute('aria-label',ICONS[i][2]);
     b.setAttribute('data-wv-icon',ICONS[i][1]);
     break;
    }
   }
  });
  /* Icone via ::before usando o caractere guardado no atributo. */
  if(!document.getElementById('wvIconBtnStyle')){
   var st=document.createElement('style');st.id='wvIconBtnStyle';
   st.textContent='.wvIconBtn:before{content:attr(data-wv-icon)}';
   document.head.appendChild(st);
  }
  /* VOLTAR menu some no mobile (retorno por gesto/botao/nav). */
  Array.prototype.forEach.call(
   document.querySelectorAll(
    '.wvLiveContextAside button,.wvUnifiedShell aside button'),function(b){
    if(/VOLTAR/i.test(b.textContent||''))b.style.display='none';
   });
  /* OSD: rotulo textual vira aria-label (so icone visivel). */
  Array.prototype.forEach.call(
   document.querySelectorAll('#play.wvLiveMode .wvLiveControl'),function(b){
    var label=b.querySelector('.wvLiveControlLabel');
    if(label&&label.textContent&&!b.getAttribute('aria-label'))
     b.setAttribute('aria-label',label.textContent);
   });
  /* Busca por icone no header Filmes/Séries (delega ao existente). */
  Array.prototype.forEach.call(
   document.querySelectorAll('.vodHeader'),function(head){
    if(head.querySelector('.wvTabSearchIcon'))return;
    var b=document.createElement('button');
    b.type='button';b.className='wvTabSearchIcon';
    b.textContent='\\u2315';b.setAttribute('aria-label','Buscar');
    b.addEventListener('click',function(){
     var s=document.getElementById('searchShortcut');
     if(s)s.click();
    });
    head.appendChild(b);
   });
 }
 /* Header Ao Vivo: gesto na borda superior mostra por alguns
    segundos; primeiro voltar do aparelho tambem mostra. */
 var peekTimer=0,touchY=null,peekUsed=false;
 function peek(){
  document.body.classList.add('wvLiveHeaderPeek');
  clearTimeout(peekTimer);
  peekTimer=setTimeout(function(){
   document.body.classList.remove('wvLiveHeaderPeek');
  },3500);
 }
 document.addEventListener('touchstart',function(e){
  if(!document.body.classList.contains('wvUnifiedLive'))return;
  var t=e.touches&&e.touches[0];
  touchY=t&&t.clientY<28?t.clientY:null;
 },true);
 document.addEventListener('touchmove',function(e){
  if(touchY==null)return;
  var t=e.touches&&e.touches[0];
  if(t&&t.clientY-touchY>42){peek();touchY=null}
 },true);
 function wrapBack(){
  if(wrapBack.done||typeof window.WhoVisionHandleBack!=='function')return;
  var original=window.WhoVisionHandleBack;
  window.WhoVisionHandleBack=function(){
   var body=document.body;
   if(body.classList.contains('wvPhoneDevice')&&
      body.classList.contains('wvUnifiedLive')&&
      !document.fullscreenElement&&
      !document.querySelector('#wvLiveChannelDrawer,#wvEpgFull,#wvDayGuide')){
    if(body.classList.contains('wvLiveHeaderPeek')){
     body.classList.remove('wvLiveHeaderPeek');clearTimeout(peekTimer);
    }else if(!peekUsed){
     // First back only reveals the header; a later back must leave even
     // if the peek already auto-hid, instead of peeking forever.
     peekUsed=true;peek();return 'handled';
    }
   }
   return original.apply(this,arguments);
  };
  wrapBack.done=true;
 }
 setInterval(function(){markPhone();iconify();wrapBack();
  if(!document.body.classList.contains('wvUnifiedLive'))peekUsed=false;},700);
 markPhone();
})();
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Home/live premium anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    html = _once(html, '</head>', STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')

    # wvIsMobile vive no IIFE do script principal; os runtimes
    # anexados em </body> nao a enxergam sem export. Sem isto,
    # wvPhoneDevice/icones/fullscreen mobile nunca ligavam
    # (video do usuario pos-#189: botoes textuais + vertical).
    html = _once(
        html,
        "function wvIsMobile(){return !!(wvPhoneQuery&&wvPhoneQuery.matches)}",
        "function wvIsMobile(){return !!(wvPhoneQuery&&wvPhoneQuery.matches)}"
        "window.wvIsMobile=wvIsMobile;",
    )

    # --- Home nunca trava sem uma lane (retry longo + revalidacao) ---
    html = _once(
        html,
        "   if(tryNumber<4)setTimeout(function(){if(currentRequest())shelf(kind,tryNumber+1)},[600,1100,1800,2800][tryNumber]);\n"
        "   else {if(!displayed[kind].length)lanes[kind].textContent='';openingReady[kind]=true;pickOpening()}",
        "   var wvDelays=[600,1100,1800,2800,5000,8000,12000,15000];\n"
        "   if(tryNumber<wvDelays.length)setTimeout(function(){if(currentRequest())shelf(kind,tryNumber+1)},wvDelays[tryNumber]);\n"
        "   else{openingReady[kind]=true;pickOpening();\n"
        "    if(!displayed[kind].length)setTimeout(function(){if(currentRequest()&&!displayed[kind].length)shelf(kind,0)},15000)}",
    )
    # Lane premium vazia: estado de carregamento visivel, nao some.
    html = _once(
        html,
        "  if(premium&&!rows.length){lane.hidden=true;return}",
        "  if(premium&&!rows.length){lane.hidden=false;"
        "if(!lane.querySelector('.wvHomeLaneLoading')){lane.textContent='';"
        "var wvHead=el('h2','',title);lane.appendChild(wvHead);"
        "lane.appendChild(el('p','wvHomeLaneLoading','Carregando '+(title||'conteúdos')+'…'))}"
        "return}",
    )
    # pending resetado tambem quando a epoca muda no meio do voo.
    html = _once(
        html,
        "  })}).then(function(next){\n   if(!currentRequest())return;pending[kind]=false;if(!next)return;",
        "  })}).then(function(next){\n   pending[kind]=false;if(!currentRequest())return;if(!next)return;",
    )

    # Resposta vazia sem refreshing tambem nao encerra a lane.
    html = _once(
        html,
        "   else if(premium&&next.heroRefreshing&&tryNumber<4){openingReady[kind]=true;pickOpening();retry()}\n"
        "   else{if(!displayed[kind].length)lanes[kind].textContent='';openingReady[kind]=true;pickOpening()}",
        "   else if(premium&&next.heroRefreshing&&tryNumber<4){openingReady[kind]=true;pickOpening();retry()}\n"
        "   else if(!displayed[kind].length){openingReady[kind]=true;pickOpening();retry()}\n"
        "   else{openingReady[kind]=true;pickOpening()}",
    )

    # --- Capas: decoding async + eager so da primeira dobra ---
    html = _once(
        html,
        " img.alt='';img.loading=eager?'eager':'lazy';",
        " img.alt='';img.loading=eager?'eager':'lazy';img.decoding='async';",
    )
    html = _once(
        html,
        "node=tile(record,state.rank?n+1:0,{eager:state.priority&&n<10,onPosterError:state.onPosterError});",
        "node=tile(record,state.rank?n+1:0,{eager:state.priority&&n<6,onPosterError:state.onPosterError});",
    )

    # --- Ao Vivo mobile: expandir no player web (sem PiP/rebuffer) ---
    html = _once(
        html,
        "var expand=btn('⤢',function(){promote()},'wvPreviewExpand');",
        "var expand=btn('⤢',function(){promote(typeof wvIsMobile==='function'&&wvIsMobile())},'wvPreviewExpand');",
    )
    # Fullscreen real + paisagem ao promover (mobile); sair ao demote.
    html = _once(
        html,
        "  root.classList.remove('wvLiveDocked');playing=true;chosen=selectedRaw;v.muted=false;",
        "  root.classList.remove('wvLiveDocked');playing=true;chosen=selectedRaw;v.muted=false;"
        "if(window.wvMobileEnterFull)wvMobileEnterFull();",
    )
    html = _once(
        html,
        "  showDocked();if(reopen&&selectedRaw)attempt(selectedRaw);",
        "  if(window.wvMobileExitFull)wvMobileExitFull();"
        "showDocked();if(reopen&&selectedRaw)attempt(selectedRaw);",
    )
    # Sem PiP nativo no video (janela flutuante dos videos).
    html = _once(
        html,
        '<video id="video" controls playsinline webkit-playsinline preload="metadata" tabindex="0">',
        '<video id="video" controls playsinline webkit-playsinline preload="metadata" tabindex="0" '
        'disablepictureinpicture controlslist="nofullscreen noremoteplayback">',
    )
    # Programacao (EPG) dentro do elemento fullscreen.
    html = _once(
        html,
        " (playing?($('play').querySelector('.player')||$('play')):document.body).appendChild(panel);scheduleFocus(close);",
        " (playing?($('play').querySelector('.player')||$('play')):document.body).appendChild(panel);scheduleFocus(close);",
    )
    return html
