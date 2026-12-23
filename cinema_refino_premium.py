"""Refino premium: Ao Vivo/player/EPG + detalhes Filmes/Series.

Videos do usuario (2026-12-22, mobile):
1. Fullscreen live: EPG "Programacao indisponivel", botoes pequenos e
   demais (Canal anterior/Zoom/Diagnostico empurram Qualidade para fora
   da tela no paisagem), sem troca de categoria direta.
2. Aba Ao Vivo: preview preto ao trocar de canal, nomes truncados
   ("Ca.../Pro...") pelo selo de qualidade + estrela, EPG indisponivel.
3. Detalhes: filme com topo preto sem backdrop e prateleiras cortadas
   a esquerda; serie em modal roxo diferente do filme, "Mais em" com
   placeholders e cards desalinhados, elenco em chips.

Correcoes aqui (bundle /tv + /msx/cinema; legado Windows/Roku intacto):
- OSD fullscreen enxuto e funcional: Guia, Favoritar, Programacao,
  Qualidade, Aspecto, Recarregar (remove Canal anterior/Zoom/
  Diagnostico do OSD; zapping e guia cobrem o anterior, Aspecto cobre
  o zoom). Acoes com wrap e tamanho tocavel no paisagem.
- Guia curto em fullscreen: botao "Categorias" abre a lista de
  categorias reais com contagem e troca categoria+canal sem sair do
  fullscreen (reusa load/tune existentes).
- Lista mobile: selo de qualidade sai da linha (fica no preview),
  nome do canal legivel, logo proporcional.
- Filme: backdrop cai para a capa real do proprio item quando nao ha
  backdrop (nunca arte ficticia); hero mobile sem bloco preto alto;
  prateleiras com scroll-padding e cards proporcionais.
- Serie: mesma linguagem do filme (fundo cinema, arte como banner com
  vinheta, titulo/meta/sinopse legiveis, acoes em linha, "Mais em" em
  trilho horizontal alinhado, elenco legivel).
EPG backend (xmltv_guide.py): id exato vazio nao suprime nome, id
case-insensitive, variantes "HD 1/Fonte 1/24H/H.265", stamps
-03:00/12 digitos. Sem backdrop-filter, ES5.
"""

STYLE = """
<style>
/* ===== OSD fullscreen enxuto: so botoes importantes, tocaveis ===== */
#play.wvLiveMode .wvLiveActions{flex-wrap:wrap;row-gap:10px;max-width:100%}
#play.wvLiveMode .wvLiveControl{min-width:84px;max-width:96px}
#play.wvLiveMode .wvLiveControlIcon{width:52px;height:52px;font-size:24px}
#play.wvLiveMode #wvQualityButton .wvLiveControlIcon{font-size:15px}
#play.wvLiveMode .wvLivePrograms{max-width:100%}
#play.wvLiveMode .wvLiveProgram{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-height:500px) and (orientation:landscape){
 #play.wvLiveMode .wvLiveControl{min-width:72px;max-width:84px}
 #play.wvLiveMode .wvLiveControlIcon{width:44px;height:44px;font-size:20px}
 #play.wvLiveMode .wvLiveControlLabel{font-size:12px}
 #play.wvLiveMode .wvLiveName{font-size:26px}
 #play.wvLiveMode .wvLiveProgram{font-size:16px}
 #play.wvLiveMode .wvLiveHints{display:none}
}
/* ===== Guia curto: categorias em fullscreen ===== */
#wvLiveChannelDrawer .wvGuideCats{display:none;max-height:38vh;overflow:auto;
 margin:8px 0;padding:6px;border:1px solid rgba(255,255,255,.14);border-radius:12px;
 background:rgba(7,8,11,.92)}
#wvLiveChannelDrawer.wvGuideCatsOpen .wvGuideCats{display:block}
#wvLiveChannelDrawer .wvGuideCat{display:flex;align-items:center;justify-content:space-between;
 width:100%;min-height:46px;margin:0 0 4px;padding:8px 12px;border:0;border-radius:9px;
 background:transparent;color:#fff;text-align:left;font-size:15px;font-weight:700}
#wvLiveChannelDrawer .wvGuideCat small{color:#b9b2c9;font-weight:600;margin-left:10px}
#wvLiveChannelDrawer .wvGuideCat[aria-pressed=true]{background:#fff;color:#07080B}
#wvLiveChannelDrawer .wvGuideCat[aria-pressed=true] small{color:#444}
#wvLiveChannelDrawer .wvGuideCat:focus,#wvLiveChannelDrawer .wvGuideCatsBtn:focus{
 outline:4px solid #fff;outline-offset:-4px}
#wvLiveChannelDrawer .wvGuideCatsBtn{min-height:42px;padding:6px 14px;border-radius:999px;
 border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.08);color:#fff;
 font-weight:800;white-space:nowrap}
#wvLiveChannelDrawer .wvQuickChannel{min-height:56px}
#wvLiveChannelDrawer .wvQuickRows{scroll-padding:8px}
@media(max-width:900px){
 #wvLiveChannelDrawer{width:min(430px,94vw);max-width:94vw}
 #wvLiveChannelDrawer .wvLiveDrawerName strong{white-space:normal;
  display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
}
/* Preview docked: loading visivel ao trocar de canal (nao preto). */
body.wvUnifiedLive #play.wvLiveDocked .wvFullLoading:not([hidden]){display:flex}
/* Tela inteira/PiP nativos escondem os overlays do OSD: fora. */
#play.wvLiveMode .wvLiveScreenAction{display:none}
/* ===== Aba Ao Vivo mobile: nome legivel, preview proporcional ===== */
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvChannelQuality{display:none}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelArt{width:54px;height:40px;flex:0 0 54px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelName{font-size:16px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvChannelProgram{font-size:13px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvChannelStar{width:40px;height:44px;margin-left:2px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvPreviewStage{
 aspect-ratio:16/9;min-height:0;background:radial-gradient(ellipse at 50% 35%,#1d1830,#07080B 75%)}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button{min-height:46px}
/* ===== Detalhes de filme: sem topo preto, prateleiras sem corte ===== */
.wvmd .wvmdTop{background:linear-gradient(180deg,rgba(7,8,11,.92),rgba(7,8,11,0));border-bottom:0}
.wvmd .wvmdRailViewport{scroll-padding:16px}
@media(max-width:900px) and (orientation:portrait){
 .wvmd.wvmdTouch .wvmdHero{padding:6vh 16px 14px}
 .wvmd.wvmdTouch .wvmdBackdrop{height:52vh}
 .wvmd.wvmdTouch .wvmdBackdrop:after{
  background:linear-gradient(180deg,rgba(7,8,11,.25),transparent 30%,rgba(7,8,11,.72) 72%,#07080B 100%)}
 .wvmd.wvmdTouch .wvmdRelated{width:31vw;max-width:124px}
 .wvmd.wvmdTouch .wvmdPoster{height:auto;aspect-ratio:2/3}
 .wvmd.wvmdTouch .wvmdBelow{padding-left:16px;padding-right:0}
 .wvmd.wvmdTouch .wvmdRailViewport{padding-right:16px}
 .wvmd.wvmdTouch .wvmdAbout{margin-right:16px}
 .wvmd.wvmdTouch .wvmdActions{gap:8px}
 .wvmd.wvmdTouch .wvmdAction{padding:0 14px}
}
/* ===== Detalhes de serie: mesma linguagem premium do filme ===== */
#detail.wvSeriesDetail:not(.wv-movie-mode){background:#07080B;color:#fff}
#detail.wvSeriesDetail:not(.wv-movie-mode)>.detailCinema{
 width:100%!important;max-width:none!important;height:100%;max-height:none!important;
 background:#07080B;border:0;border-radius:0}
#detail.wvSeriesDetail .wvSeriesDetailTop{background:linear-gradient(180deg,rgba(7,8,11,.95),rgba(7,8,11,.75));
 border-bottom:0;padding:8px 16px}
#detail.wvSeriesDetail .wvSeriesDetailTop button{border-radius:999px;
 background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.28);color:#fff;font-weight:800}
#detail.wvSeriesDetail .wvSeriesDetailPort .detailArt{
 background-color:#14161f;background-size:cover;background-position:center 22%;
 box-shadow:inset 0 -90px 70px -30px #07080B,inset 0 40px 50px -30px rgba(7,8,11,.8)}
#detail.wvSeriesDetail .detailBody{padding:18px 20px 30px;align-self:start}
#detail.wvSeriesDetail #detailGroup{color:#c9b8e8;font-weight:800;letter-spacing:.08em;text-transform:uppercase}
#detail.wvSeriesDetail #detailTitle{font-size:34px;line-height:1.05;font-weight:900;margin:6px 0}
#detail.wvSeriesDetail #detailType{color:#b9b2c9;font-weight:700}
#detail.wvSeriesDetail .detailSynopsis{color:#f5f1f8;font-size:16px;line-height:1.55;max-height:none}
#detail.wvSeriesDetail .heroActions{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
#detail.wvSeriesDetail .heroActions button{min-height:48px;padding:0 20px;border-radius:999px;
 border:1px solid rgba(255,255,255,.32);background:rgba(255,255,255,.08);color:#fff;font-weight:800}
#detail.wvSeriesDetail #detailPlay{background:#e50914;border-color:#e50914;color:#fff;min-width:150px}
#detail.wvSeriesDetail .heroActions button:focus{outline:4px solid #fff;outline-offset:2px}
#detail.wvSeriesDetail .detailFacts{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
#detail.wvSeriesDetail .wvParitySeriesRail{flex-wrap:nowrap;overflow-x:auto;overflow-y:hidden;
 scroll-padding:16px;padding:6px 16px 12px 2px;scrollbar-width:none}
#detail.wvSeriesDetail .wvParitySeriesRail::-webkit-scrollbar{display:none}
#detail.wvSeriesDetail .wvParitySeriesPick{flex:0 0 124px;width:124px}
#detail.wvSeriesDetail .wvParitySeriesPoster{width:124px;height:186px}
#detail.wvSeriesDetail .wvParitySeriesPick strong{max-width:124px}
#detail.wvSeriesDetail .wvParitySeriesCast ul{flex-wrap:wrap}
#detail.wvSeriesDetail .wvParitySeriesCast li{background:rgba(255,255,255,.07);
 border:1px solid rgba(255,255,255,.12);border-radius:999px;padding:8px 14px}
@media(max-width:900px) and (orientation:portrait){
 #detail.wvSeriesDetail .wvSeriesDetailPort .detailArt{height:36vh;max-height:300px}
 #detail.wvSeriesDetail #detailTitle{font-size:28px}
 #detail.wvSeriesDetail .detailBody{padding:14px 16px 34px}
 #detail.wvSeriesDetail .heroActions button{flex:1 1 auto;padding:0 12px}
 #detail.wvSeriesDetail #detailPlay{flex:1 1 100%}
}
@media(min-width:901px){
 #detail.wvSeriesDetail .wvParitySeriesPick{flex-basis:154px;width:154px}
 #detail.wvSeriesDetail .wvParitySeriesPoster{width:154px;height:231px}
 #detail.wvSeriesDetail .wvParitySeriesPick strong{max-width:154px}
}
</style>
"""

RUNTIME = """
<script>
/* Refino premium: OSD enxuto + guia curto com categorias. ES5. */
(function(){
 var REMOVE=['wvLivePrevious','wvLiveZoomButton','wvLiveDiagButton'];
 var ORDER=['wvLiveChannels','wvLiveFavorite','wvLiveSchedule',
            'wvLivePrevious','wvLiveZoomButton','wvQualityButton',
            'wvLiveAspect','wvLiveReload','wvLiveDiagButton'];
 function phone(){
  /* Layout-alvo do celular mantem Canal anterior/Zoom/Diagnostico
     na fileira (todos funcionais por toque); TV/MSX segue enxuto.
     Deteccao propria: a classe wvPhoneDevice pode chegar depois. */
  try{
   if(document.body.classList.contains('wvPhoneDevice'))return true;
   var ua=navigator.userAgent||'';
   var tv=/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\\bAFT\\w*)/i.test(ua);
   var coarse=!!(window.matchMedia&&
    matchMedia('(pointer: coarse)').matches);
   return !tv&&coarse&&
    Math.min(window.innerWidth||0,window.innerHeight||0)<=900;
  }catch(e){return false}
 }
 function tidyOsd(){
  var actions=document.querySelector('#play.wvLiveMode .wvLiveActions');
  if(!actions)return;
  if(!phone())REMOVE.forEach(function(id){
   var node=document.getElementById(id);
   if(node&&node.parentNode)node.parentNode.removeChild(node);
  });
  var guide=document.getElementById('wvLiveChannels');
  if(guide){
   var label=guide.querySelector('.wvLiveControlLabel');
   if(label&&label.textContent!=='Guia')label.textContent='Guia';
   guide.setAttribute('aria-label','Guia de canais e categorias');
  }
  ORDER.forEach(function(id){
   var node=document.getElementById(id);
   if(node&&node.parentNode===actions)actions.appendChild(node);
  });
 }
 function decorateDrawer(){
  var drawer=document.getElementById('wvLiveChannelDrawer');
  if(!drawer||drawer.querySelector('.wvGuideCatsBtn'))return;
  if(typeof drawer._wvCategories!=='function')return;
  var head=drawer.querySelector('.wvLiveDrawerHead');
  if(!head)return;
  var button=document.createElement('button');
  button.type='button';button.className='wvGuideCatsBtn';
  button.textContent='Categorias';
  button.setAttribute('aria-haspopup','true');
  button.setAttribute('aria-expanded','false');
  var panel=document.createElement('div');
  panel.className='wvGuideCats';panel.setAttribute('role','group');
  panel.setAttribute('aria-label','Categorias ao vivo');
  function draw(){
   panel.textContent='';
   var current=drawer._wvSelectedCategory?drawer._wvSelectedCategory():null;
   (drawer._wvCategories()||[]).forEach(function(cat){
    if(!cat||cat.id==null)return;
    var row=document.createElement('button');
    row.type='button';row.className='wvGuideCat';
    row.setAttribute('aria-pressed',String(String(cat.id)===String(current)));
    var name=document.createElement('span');
    name.textContent=String(cat.name||cat.id);
    row.appendChild(name);
    if(cat.total!=null||cat.count!=null){
     var count=document.createElement('small');
     count.textContent=String(cat.total!=null?cat.total:cat.count);
     row.appendChild(count);
    }
    row.addEventListener('click',function(){
     drawer.classList.remove('wvGuideCatsOpen');
     button.setAttribute('aria-expanded','false');
     if(drawer._wvLoadCategory)drawer._wvLoadCategory(cat);
    });
    panel.appendChild(row);
   });
   if(!panel.children.length){
    var empty=document.createElement('p');
    empty.textContent='Nenhuma categoria disponível.';
    panel.appendChild(empty);
   }
  }
  button.addEventListener('click',function(){
   var open=drawer.classList.toggle('wvGuideCatsOpen');
   button.setAttribute('aria-expanded',String(open));
   if(open){draw();var first=panel.querySelector('.wvGuideCat');if(first)first.focus();}
  });
  head.appendChild(button);
  head.parentNode.insertBefore(panel,head.nextSibling);
 }
 /* Toque no video abre/fecha o OSD (antes so controle remoto). */
 document.addEventListener('click',function(e){
  if(typeof wvMsxHost!=='undefined'&&wvMsxHost)return;
  var play=document.getElementById('play');
  if(!play||!play.classList.contains('wvLiveMode'))return;
  if(e.target.closest&&e.target.closest('button,#wvLiveChannelDrawer,#wvQualityDialog,#wvEpgFull,#wvLiveZoom,#wvLiveDiagnostics,#wvDayGuide,.wvUnifiedDialog'))return;
  if(document.getElementById('wvLiveChannelDrawer')||document.getElementById('wvQualityDialog')||document.getElementById('wvEpgFull')||document.getElementById('wvLiveZoom')||document.getElementById('wvLiveDiagnostics')||document.getElementById('wvDayGuide'))return;
  if(!e.target.closest||!e.target.closest('#play .player'))return;
  if(typeof liveControlMode!=='function')return;
  if(liveControlMode()){if(typeof leaveLiveControls==='function')leaveLiveControls();}
  else if(typeof enterLiveControls==='function'){enterLiveControls();
   if(typeof wakeCinema==='function')wakeCinema();}
 },true);
 setInterval(function(){tidyOsd();decorateDrawer();},700);
})();
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Refino premium anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    html = _once(html, '</head>', STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')

    # Filme: backdrop cai para a capa real do item (lista primeiro).
    html = _once(
        html,
        "image(backdrop,[text(details.backdrop),text(item.backdrop),text(details.tmdb_backdrop)]",
        "image(backdrop,[text(details.backdrop),text(item.backdrop),text(details.tmdb_backdrop),"
        "text(item.logo),text(details.poster),text(item.cover)]",
    )

    # Tela cheia tocada enquanto o canal ainda autoriza: feedback
    # visivel em vez de botao aparentemente morto/preview preto.
    html = _once(
        html,
        "if(!webOnly&&!selectedRaw.url&&androidPlayerAvailable()){pendingNativeChannel=selected.key;return true}",
        "if(!webOnly&&!selectedRaw.url&&androidPlayerAvailable()){pendingNativeChannel=selected.key;"
        "healthText='Preparando canal…';renderHealth();return true}",
    )

    # Voltar Android/mobile fecha painel aberto antes de sair do
    # fullscreen (mesma ordem do caminho TV/MSX).
    html = _once(
        html,
        " if(playing){wvBackToast(true);$('back').click();return 'handled'}\n"
        " if(!$('settingsModal').classList.contains('hidden')){wvBackToast(true);closeSettings();return 'handled'}\n"
        " if(wvMovieScreen()){wvBackToast(true);wvMovieBack();return 'handled'}\n"
        " if(!$('detail').classList.contains('hidden')){wvBackToast(true);$('detailClose').click();return 'handled'}\n"
        " if(closeLiveEpg(true)||closeLiveQuality(true)||closeLiveGuide(true)||\n"
        "    closeLiveOsdCard('wvLiveZoom',true)||closeLiveOsdCard('wvLiveDiagnostics',true)){\n"
        "  wvBackToast(true);return 'handled'\n"
        " }",
        " if(closeLiveEpg(true)||closeLiveQuality(true)||closeLiveGuide(true)||\n"
        "    closeLiveOsdCard('wvLiveZoom',true)||closeLiveOsdCard('wvLiveDiagnostics',true)){\n"
        "  wvBackToast(true);return 'handled'\n"
        " }\n"
        " if(playing){wvBackToast(true);$('back').click();return 'handled'}\n"
        " if(!$('settingsModal').classList.contains('hidden')){wvBackToast(true);closeSettings();return 'handled'}\n"
        " if(wvMovieScreen()){wvBackToast(true);wvMovieBack();return 'handled'}\n"
        " if(!$('detail').classList.contains('hidden')){wvBackToast(true);$('detailClose').click();return 'handled'}",
    )

    # EPG: guia de 7 dias vazio nao suprime o now/next curto, e a
    # variante selecionada sem EPG tenta as variantes irmas do mesmo
    # canal agrupado (EPG continua 100% da lista do usuario).
    html = _once(
        html,
        "liveExtendedSchedule(item).then(function(result){return result?liveExtendedPrograms(result):gradeRequest(key,item,true)}).then(function(rows){",
        "liveExtendedSchedule(item).then(function(result){var rows=result?liveExtendedPrograms(result):[];"
        "return rows.length?rows:gradeRequest(key,item,true)}).then(function(rows){"
        "if(rows&&rows.length)return rows;"
        "var variants=selected&&selected.key===key?variantOrder(selected)"
        ".filter(function(c){return itemKey(c)!==itemKey(item)}).slice(0,3):[];"
        "var chain=Promise.resolve([]);"
        "variants.forEach(function(candidate){chain=chain.then(function(found){"
        "return found&&found.length?found:liveExtendedSchedule(candidate)"
        ".then(function(result){var r=result?liveExtendedPrograms(result):[];"
        "return r.length?r:gradeRequest(key,candidate,true)})})});"
        "return chain}).then(function(rows){",
    )
    html = _once(
        html,
        "shortGuide:function(i){return liveExtendedSchedule(i).then(function(result){return result?liveExtendedPrograms(result):gradeRequest(liveUnifiedGroupKey(i),i,true)})}",
        "shortGuide:function(i){return liveExtendedSchedule(i).then(function(result){"
        "var rows=result?liveExtendedPrograms(result):[];"
        "return rows.length?rows:gradeRequest(liveUnifiedGroupKey(i),i,true)})}",
    )

    # Guia curto: expor categorias reais + carga por categoria para o
    # botao "Categorias" do runtime, reusando o mesmo caminho das setas.
    html = _once(
        html,
        " p._wvCategory=function(delta){\n"
        "  var categories=available.categories||[],n=categories.findIndex(function(cat){return String(cat.id)===String(selectedCat)});\n"
        "  if(!categories.length||!available.load)return;\n"
        "  var target=categories[(Math.max(0,n)+delta+categories.length)%categories.length];\n"
        "  var run=++serial;selectedCat=target.id;title.textContent=target.name||'Ao vivo';msg.textContent='Carregando canais…';\n"
        "  currentData=null;list.textContent='';back.focus();\n"
        "  available.load(target.id).then(function(data){if(p.isConnected&&run===serial&&data)render(data)}).catch(function(){if(p.isConnected&&run===serial){title.textContent=target.name||'Ao vivo';msg.textContent='Não foi possível carregar canais.'}})\n"
        " };",
        " p._wvCategories=function(){return available.categories||[]};\n"
        " p._wvSelectedCategory=function(){return selectedCat};\n"
        " p._wvLoadCategory=function(target){\n"
        "  if(!target||!available.load)return;\n"
        "  var run=++serial;selectedCat=target.id;title.textContent=target.name||'Ao vivo';msg.textContent='Carregando canais…';\n"
        "  currentData=null;list.textContent='';back.focus();\n"
        "  available.load(target.id).then(function(data){if(p.isConnected&&run===serial&&data)render(data)}).catch(function(){if(p.isConnected&&run===serial){title.textContent=target.name||'Ao vivo';msg.textContent='Não foi possível carregar canais.'}})\n"
        " };\n"
        " p._wvCategory=function(delta){\n"
        "  var categories=available.categories||[],n=categories.findIndex(function(cat){return String(cat.id)===String(selectedCat)});\n"
        "  if(!categories.length||!available.load)return;\n"
        "  p._wvLoadCategory(categories[(Math.max(0,n)+delta+categories.length)%categories.length])\n"
        " };",
    )
    return html
