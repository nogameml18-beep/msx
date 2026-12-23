"""Ao Vivo premium recriado + correcao de reproducao no Android.

Contexto (videos do usuario, 2026-12-22): na TV via Media Station X o
Ao Vivo funciona; no aplicativo Android os canais nao tocam — o preview
fica no placeholder com "Reconectando (3/3)..." e a tela cheia fica
preta. Diagnostico comparando os caminhos:

1. Preview Android: o WebView declara suporte nativo a HLS/TS
   (canPlayType) e o codigo escolhia o motor nativo do WebView, que nao
   decodifica o relay; o recover() repetia o mesmo motor/formato em
   falhas NETWORK (so forcava biblioteca em DECODE/FORMAT/START/
   TIMEOUT e a troca de formato era avaliada antes de forcar).
   Correcao: no Android (bridge WhoVisionNative ou UA Android/Fire TV,
   nunca MSX) o live usa a biblioteca MSE (hls.js/mpegts.js) desde a
   abertura, o aquecimento do motor acompanha, e qualquer falha do
   motor nativo (incl. NETWORK/HTTP/ENGINE) forca biblioteca + troca
   de formato na reconexao seguinte.
2. Autoplay: o primeiro canal abre sem gesto e v.play() apos a
   autorizacao assincrona cai em NotAllowedError no WebView.
   Correcao: preview live tenta muted uma vez (padrao de preview);
   ao promover para tela cheia web o som volta (v.muted=false).
3. Handoff preview -> Media3 reaproveitava a URL/grant ja consumido
   pelo preview (sessao relay com start_by/limite/Range), gerando
   tela preta sem watchdog. Correcao: promote() no Android autoriza
   um grant novo para o player nativo, mantendo o preview ate o
   nativo abrir; se autorizacao/nativo falhar, cai para fullscreen
   web no mesmo #video em vez de tela preta.
4. A razao da falha era engolida ("Reconectando (n/3)..."). Agora o
   codigo da falha aparece junto, para diagnostico no aparelho.

UI premium (referencia dos videos 2/3 do usuario): preview tocando com
selo AO VIVO, info do canal/programa com progresso e "A seguir",
seletor de categoria com contagem + busca, categorias com check na
ativa, linhas de canal numero/logo/nome/programa/qualidade/estrela de
favorito funcional, fullscreen com botoes Ao vivo/Favoritar/
Programacao/Zoom/Recarregar/Diagnostico (existentes) + Aspecto
(Inteira/Preencher/Esticar, novo, persistido). TV mantem 3 colunas e
foco branco; MSX nao e regredido (regras Android nao rodam no MSX e o
CSS novo e escopado). EPG 100% da lista, zero dados ficticios.
Sem backdrop-filter.
"""

STYLE = """
<style>
/* ===== Ao Vivo premium: estrela por canal + check de categoria ===== */
body.wvUnifiedLive .wvUnifiedShell .wvChannelStar{flex:0 0 auto;margin-left:10px;
 width:40px;height:40px;border-radius:50%;display:flex;align-items:center;
 justify-content:center;font-size:20px;color:#9d95b3;cursor:pointer}
body.wvUnifiedLive .wvUnifiedShell .wvChannelStar.on{color:#ffc53d}
body.wvUnifiedLive .wvUnifiedShell .channelButton:focus .wvChannelStar,
body.wvUnifiedLive .wvUnifiedShell .channelButton.tv-focused .wvChannelStar{color:#9d95b3}
body.wvUnifiedLive .wvUnifiedShell .channelButton:focus .wvChannelStar.on,
body.wvUnifiedLive .wvUnifiedShell .channelButton.tv-focused .wvChannelStar.on{color:#b8860b}
body.wvUnifiedLive .wvUnifiedShell .categoryButton.selected .wvCategoryText:after{
 content:' \\2713';color:#ff4d5e;font-weight:900}
body.wvUnifiedLive .wvUnifiedDialog button[aria-pressed=true]:after{
 content:' \\2713';color:#ff4d5e;font-weight:900;float:right}
/* ===== Mobile retrato premium (referencia video 2) ===== */
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell{background:#07080B}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvPreviewStage{
 border-radius:14px;outline:1px solid rgba(255,255,255,.16)}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvGradeGuide{
 background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);
 border-radius:14px;padding:12px 14px;margin:10px 12px 4px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions{
 padding:0 12px;margin-top:10px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button{
 flex:1 1 0;margin-right:8px;padding:12px 6px;font-size:13px;white-space:nowrap}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button:last-child{margin-right:0}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelButton{
 background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.06);
 border-radius:12px;margin:0 0 8px;min-height:68px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelButton.selected{
 background:rgba(255,77,94,.10);border-color:rgba(255,77,94,.45)}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelArt{
 width:64px;height:44px;border-radius:8px;background:#fff}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .wvChannelStar{
 width:44px;height:44px;font-size:22px}
/* ===== Fullscreen premium (referencia video 3) ===== */
#play.wvLiveMode .wvLiveFullHead{background:linear-gradient(180deg,rgba(7,8,11,.88),transparent)}
#play.wvLiveMode .wvLiveName{font-weight:900;letter-spacing:-.01em}
#play .wvLiveControl:focus .wvLiveControlIcon,
body.wv-tv-focus #play .wvLiveControl.tv-focused .wvLiveControlIcon{
 background:#fff;color:#07080B;border-color:#fff;outline:4px solid #fff;outline-offset:2px}
#wvLiveChannelDrawer .wvLiveDrawerWatching,#wvLiveChannelDrawer .wvWatchingBadge{
 background:#ff4d5e;color:#fff;border-radius:4px;padding:2px 7px;
 font-size:11px;font-weight:900;letter-spacing:.06em}
</style>
"""

RUNTIME = """
<script>
/* Ao Vivo premium: botao Aspecto (Inteira/Preencher/Esticar) no OSD.
   Decoracao em runtime para nao tocar nas ancoras de construcao do
   OSD/drawer que o modulo MSX exige intactas. ES5, sem blur. */
(function(){
 /* Celular: so Inteira/Preencher (Esticar deformava grotesco em
    retrato/paisagem forcada). TV/MSX mantem os tres modos. */
 var phone=false;
 try{
  var ua=navigator.userAgent||'';
  var tv=/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\\bAFT\\w*)/i.test(ua);
  var coarse=!!(window.matchMedia&&matchMedia('(pointer: coarse)').matches);
  phone=!tv&&coarse&&Math.min(window.innerWidth||0,window.innerHeight||0)<=900;
 }catch(e){}
 var modes=phone?[['Inteira','contain'],['Preencher','cover']]
  :[['Inteira','contain'],['Preencher','cover'],['Esticar','fill']];
 var index=0;
 try{var saved=localStorage.getItem('wv_live_aspect');
  for(var i=0;i<modes.length;i++)if(modes[i][0]===saved)index=i;}catch(e){}
 function apply(){
  var v=document.getElementById('video');
  if(v)v.style.objectFit=modes[index][1];
 }
 function ensure(){
  var actions=document.querySelector('#play.wvLiveMode .wvLiveActions');
  if(!actions||document.getElementById('wvLiveAspect'))return;
  var b=document.createElement('button');
  b.type='button';b.id='wvLiveAspect';b.className='wvLiveControl';
  b.setAttribute('aria-label','Aspecto da tela');
  var icon=document.createElement('span');icon.className='wvLiveControlIcon';
  icon.textContent='\\u26F6';
  var label=document.createElement('span');label.className='wvLiveControlLabel';
  label.textContent='Aspecto';
  var value=document.createElement('span');value.className='wvLiveControlValue';
  value.textContent=modes[index][0];
  b.appendChild(icon);b.appendChild(label);b.appendChild(value);
  b.addEventListener('click',function(){
   index=(index+1)%modes.length;value.textContent=modes[index][0];apply();
   try{localStorage.setItem('wv_live_aspect',modes[index][0])}catch(e){}
  });
  actions.appendChild(b);apply();
 }
 setInterval(ensure,800);
})();
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Ao Vivo premium anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


ANDROID_LIVE = (
    "!wvMsxHost&&(window.WhoVisionNative||"
    "/Android|Fire\\s?TV|\\bAFT[A-Z0-9]+\\b/i.test(navigator.userAgent||''))"
)


def apply(html):
    html = _once(html, '</head>', STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')

    # 1) Aquecimento do motor: Android aquece a biblioteca MSE.
    html = _once(
        html,
        "function warmLiveMediaEngine(item,override,forceLibrary){\n"
        " if(!item||item.kind!=='live')return;",
        "function warmLiveMediaEngine(item,override,forceLibrary){\n"
        " if(!item||item.kind!=='live')return;\n"
        " if(" + ANDROID_LIVE + ")forceLibrary=true;",
    )

    # 2) Preview/fullscreen web Android: biblioteca MSE, nao motor
    #    nativo do WebView (que declara HLS/TS mas nao decodifica).
    html = _once(
        html,
        "var parsed;try{parsed=new URL(url);if(!/^https?:$/.test(parsed.protocol))throw Error()}"
        "catch(e){fail('Endereço de mídia inválido.',false,'ADDRESS');return}"
        "var path=parsed.pathname.toLowerCase(),hls=/\\.m3u8$/.test(path),ts=/\\.ts$/.test(path);\n"
        "if(location.protocol==='https:'&&parsed.protocol==='http:')"
        "{fail(cinemaOnly?'Não foi possível preparar o transporte seguro desta transmissão.'",
        "if(isLive&&typeof MediaSource!=='undefined'&&" + ANDROID_LIVE + ")forceLibrary=true;\n"
        "var parsed;try{parsed=new URL(url);if(!/^https?:$/.test(parsed.protocol))throw Error()}"
        "catch(e){fail('Endereço de mídia inválido.',false,'ADDRESS');return}"
        "var path=parsed.pathname.toLowerCase(),hls=/\\.m3u8$/.test(path),ts=/\\.ts$/.test(path);\n"
        "if(location.protocol==='https:'&&parsed.protocol==='http:')"
        "{fail(cinemaOnly?'Não foi possível preparar o transporte seguro desta transmissão.'",
    )

    # 3) Autoplay do preview live: tenta muted uma vez antes de
    #    desistir com AUTOPLAY.
    html = _once(
        html,
        "if(e.name==='NotAllowedError'){clearTimeout(v._wvStartupTimer);"
        "v._wvStartupTimer=null;metric.failure='AUTOPLAY';"
        "mediaLoadingState(v,'ready');msg('Pressione reproduzir para iniciar.')}",
        "if(e.name==='NotAllowedError'){"
        "if(isLive&&!v.muted){v.muted=true;v.setAttribute('muted','');"
        "var wvRetry=v.play();if(wvRetry&&wvRetry.catch)wvRetry.catch(function(){"
        "clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;"
        "metric.failure='AUTOPLAY';mediaLoadingState(v,'ready');"
        "msg('Toque para reproduzir.')})}"
        "else{clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;"
        "metric.failure='AUTOPLAY';mediaLoadingState(v,'ready');"
        "msg('Pressione reproduzir para iniciar.')}}",
    )

    # Som de volta ao promover para tela cheia web.
    html = _once(
        html,
        "root.classList.remove('wvLiveDocked');playing=true;chosen=selectedRaw;",
        "root.classList.remove('wvLiveDocked');playing=true;chosen=selectedRaw;v.muted=false;",
    )

    # 4) Recover: falha de motor nativo (incl. NETWORK/HTTP/ENGINE)
    #    forca biblioteca e troca de formato na reconexao seguinte.
    html = _once(
        html,
        "  if(raw.direct&&!formatOverride&&requested!=='m3u8'&&\n"
        "     (requested==='ts'?['DECODE','FORMAT','START','TIMEOUT','NETWORK','ENGINE','TS_TRANSPORT']"
        ":['FORMAT','ENGINE']).indexOf(reason)>=0&&\n"
        "     (!native||forceAttempt[key]||requested==='ts')){\n"
        "   formatOverride=/HLS/.test(mediaFormat)&&requested!=='ts'?'ts':'m3u8';\n"
        "  }\n"
        "  if(native&&['DECODE','FORMAT','START','TIMEOUT'].indexOf(reason)>=0)forceAttempt[key]=true;",
        "  if(native&&['DECODE','FORMAT','START','TIMEOUT','NETWORK','HTTP','ENGINE','TS_TRANSPORT']"
        ".indexOf(reason)>=0)forceAttempt[key]=true;\n"
        "  if(raw.direct&&!formatOverride&&requested!=='m3u8'&&\n"
        "     (requested==='ts'?['DECODE','FORMAT','START','TIMEOUT','NETWORK','ENGINE','TS_TRANSPORT']"
        ":['FORMAT','ENGINE','NETWORK','HTTP','TIMEOUT','DECODE']).indexOf(reason)>=0&&\n"
        "     (!native||forceAttempt[key]||requested==='ts')){\n"
        "   formatOverride=/HLS/.test(mediaFormat)&&requested!=='ts'?'ts':'m3u8';\n"
        "  }",
    )

    # Razão da falha visivel na reconexao (diagnostico no aparelho).
    old = "'Reconectando ('+failureCount+'/3)…'"
    if html.count(old) < 1:
        raise ValueError('Ao Vivo premium anchor changed: ' + old[:90])
    html = html.replace(old, "'Reconectando ('+failureCount+'/3)… ('+reason+')'")

    # 5) Promote Android: grant novo para o Media3, preview mantido
    #    ate o nativo abrir; falha cai para fullscreen web.
    html = _once(
        html,
        "  if(!webOnly&&selectedRaw.url&&nativeTvPlayback(selectedRaw.url,selectedRaw.name,selectedRaw)){",
        "  if(!webOnly&&selectedRaw.url&&androidPlayerAvailable()){\n"
        "   var rawForNative=selectedRaw,keyForNative=selected.key;\n"
        "   liveUnifiedAuthorize(rawForNative,function(){"
        "return valid()&&selected&&selected.key===keyForNative&&selectedRaw===rawForNative})"
        ".then(function(d){\n"
        "    if(!valid()||!selected||selected.key!==keyForNative||selectedRaw!==rawForNative)return;\n"
        "    var fresh=d&&d.url?Object.assign({},rawForNative,{url:d.url,"
        "headers:d.headers||rawForNative.headers,relayTicket:d.relay_ticket,"
        "viewTicket:d.view_ticket}):rawForNative;\n"
        "    if(nativeTvPlayback(fresh.url,fresh.name,fresh)){\n"
        "     clearLiveReconnect();resetAttempt(false);detachMedia(v,fresh.url);\n"
        "     v._wvTvRelay=null;managed=false;externalPending=false;\n"
        "     selected=null;selectedRaw=null;\n"
        "     if(activeRow){activeRow.classList.remove('selected');"
        "activeRow.setAttribute('aria-pressed','false')}\n"
        "     closeDayGuide(false);healthText='';renderHealth();show('play',false);\n"
        "     if(activeRow)liveGridFocus(activeRow,channels);\n"
        "    }else promote(true);\n"
        "   }).catch(function(){"
        "if(valid()&&selected&&selected.key===keyForNative)promote(true)});\n"
        "   return true\n"
        "  }\n"
        "  if(false&&nativeTvPlayback(selectedRaw.url,selectedRaw.name,selectedRaw)){",
    )

    # 6) Estrela de favorito funcional por linha de canal.
    html = _once(
        html,
        "b._wvNumber=el('small','wvChannelCountIndex');b._wvLogo=el('span','channelArt');"
        "b._wvName=el('span','channelName');b._wvQuality=el('small','wvChannelQuality');"
        "b._wvProgram=el('small','wvChannelProgram');var labels=el('span','wvChannelText');"
        "labels.appendChild(b._wvName);labels.appendChild(b._wvProgram);\n"
        "    b.appendChild(b._wvNumber);b.appendChild(b._wvLogo);"
        "b.appendChild(labels);b.appendChild(b._wvQuality);",
        "b._wvNumber=el('small','wvChannelCountIndex');b._wvLogo=el('span','channelArt');"
        "b._wvName=el('span','channelName');b._wvQuality=el('small','wvChannelQuality');"
        "b._wvProgram=el('small','wvChannelProgram');var labels=el('span','wvChannelText');"
        "labels.appendChild(b._wvName);labels.appendChild(b._wvProgram);\n"
        "    b._wvStar=el('span','wvChannelStar','☆');"
        "b._wvStar.setAttribute('role','button');"
        "b._wvStar.setAttribute('aria-label','Favoritar canal');\n"
        "    b._wvStar.addEventListener('click',function(ev){"
        "ev.stopPropagation();ev.preventDefault();"
        "if(!b._wvGroup)return;toggleFav(b._wvGroup.selected);"
        "var on=favorite(b._wvGroup.selected);"
        "b._wvStar.textContent=on?'★':'☆';"
        "b._wvStar.classList.toggle('on',on)});\n"
        "    b.appendChild(b._wvNumber);b.appendChild(b._wvLogo);"
        "b.appendChild(labels);b.appendChild(b._wvQuality);b.appendChild(b._wvStar);",
    )
    html = _once(
        html,
        "   b._wvQuality.textContent=currentKey===g.key&&selectedRaw?"
        "liveUnifiedMeta(selectedRaw.name,selectedRaw.group||selectedRaw.category).label||g.quality"
        ":g.quality||'';",
        "   b._wvQuality.textContent=currentKey===g.key&&selectedRaw?"
        "liveUnifiedMeta(selectedRaw.name,selectedRaw.group||selectedRaw.category).label||g.quality"
        ":g.quality||'';\n"
        "   if(b._wvStar){var wvFav=favorite(g.selected);"
        "b._wvStar.textContent=wvFav?'★':'☆';b._wvStar.classList.toggle('on',wvFav)}",
    )
    return html
