"""Fullscreen mobile horizontal + OSD tocavel + anti-cache (v4).

Rodada layout/botoes (video 2026-12-22 23:27, pos-#191 no ar +
video do layout-alvo do usuario): 1a expansao caia num OSD antigo
vertical, guia/qualidade cortados no girado, rotulos soltos,
botoes sem responder, EPG vazio gigante. Causas: re-toque no canal
selecionado chamava promote() sem webOnly (player nativo retrato)
enquanto o icone expandir girava; dentro do elemento girado as
regras base usavam vw/vh do retrato (eixos trocados) e cortavam
drawer/dialogos/toast; cabecalho do guia quebrava e comia a lista;
troca de canal desanexava o stream antes da autorizacao (preto).
Correcoes: um caminho so no celular (promote web sempre), layout-
alvo em %/px do paisagem (topo voltar/categoria/titulo +
Inteira/PiP, programa+A SEGUIR, fileira circular com rotulo incl.
Canal anterior/Zoom/Qualidade/Aspecto/Recarregar/Diagnostico),
guia direito inteiro rolavel por toque com categorias/contagem e
loading discreto, painel aberto esconde o OSD de fundo, qualidade
por toque, EPG vazio discreto, troca sem detach prematuro.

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
body.wvPhoneDevice.wvFsActive{overflow:hidden;background:#000;
 overscroll-behavior:none}
html:has(>body.wvFsActive){background:#000}
body.wvPhoneDevice.wvFsActive .stage>.top,
body.wvPhoneDevice.wvFsActive .mobileNav,
body.wvPhoneDevice.wvFsActive .side{display:none!important}
body.wvPhoneDevice #play.wvFsFill{
 position:fixed;top:0;left:0;right:0;bottom:0;z-index:1001;
 width:100%;height:100%;height:100dvh;margin:0;background:#000;
 overflow:hidden;touch-action:manipulation}
body.wvPhoneDevice #play:fullscreen,body.wvPhoneDevice #play:-webkit-full-screen{
 width:100%;height:100%;background:#000}
body.wvPhoneDevice #play.wvLiveMode .player{height:100%}
body.wvPhoneDevice #play.wvLiveMode:not(.wvLiveDocked) #video{
 width:100%;height:100%;max-height:none;object-fit:contain;background:#000}
/* ===== Paisagem forcada (sem lock/fullscreen real) =====
   Gira na hora: largura = altura do retrato, altura = largura. */
body.wvPhoneDevice #play.wvFsLandscape{
 position:fixed;top:50%;left:50%;right:auto;bottom:auto;z-index:1001;
 width:100vh;height:100vw;
 /* iOS: 100vh inclui a area sob a barra de status e estoura a
    tela visivel (faixa preta/OSD cortado). dvh e a medida real
    do visualViewport (vars do runtime) vencem o fallback. */
 width:var(--wvFsW,100dvh);height:var(--wvFsH,100dvw);
 background:#000;overflow:hidden;
 transform:translate(-50%,-50%) rotate(90deg);transform-origin:center}
/* Safe-area do OSD: paisagem real usa os insets fisicos; no
   overlay girado (rotate 90deg) os eixos locais trocam -- esquerda
   local = topo fisico (status/notch), direita local = rodape
   fisico (home indicator). Fundo preto continuo sob a barra,
   controles fora da area do sistema. */
body.wvPhoneDevice #play.wvFsTarget .wvLiveFullHead{
 padding-top:calc(12px + env(safe-area-inset-top,0px));
 padding-left:calc(20px + env(safe-area-inset-left,0px));
 padding-right:calc(20px + env(safe-area-inset-right,0px))}
body.wvPhoneDevice #play.wvFsTarget .premiumTransport{
 padding-left:calc(20px + env(safe-area-inset-left,0px));
 padding-right:calc(20px + env(safe-area-inset-right,0px));
 padding-bottom:calc(10px + env(safe-area-inset-bottom,0px))}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead{
 padding-top:calc(12px + env(safe-area-inset-right,0px));
 padding-left:calc(20px + env(safe-area-inset-top,0px));
 padding-right:calc(20px + env(safe-area-inset-bottom,0px))}
body.wvPhoneDevice #play.wvFsLandscape .premiumTransport{
 padding-left:calc(20px + env(safe-area-inset-top,0px));
 padding-right:calc(20px + env(safe-area-inset-bottom,0px));
 padding-bottom:calc(10px + env(safe-area-inset-left,0px))}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer{
 padding-top:calc(10px + env(safe-area-inset-top,0px));
 padding-bottom:calc(10px + env(safe-area-inset-bottom,0px));
 padding-right:calc(12px + env(safe-area-inset-right,0px))}
body.wvPhoneDevice #play.wvFsLandscape #wvLiveChannelDrawer{
 padding-top:calc(10px + env(safe-area-inset-right,0px));
 padding-bottom:calc(10px + env(safe-area-inset-left,0px));
 padding-right:calc(12px + env(safe-area-inset-bottom,0px))}
/* iOS congelamento/safe-area girado (pos-295): esquerda local =
   Dynamic Island (inset-top), direita local = barra inferior
   (inset-bottom). Regras finais vencem o padding do layout-alvo. */
body.wvPhoneDevice #play.wvFsTarget.wvFsLandscape .wvLiveFullHead{
 padding-left:max(54px,calc(20px + env(safe-area-inset-top,0px)));
 padding-right:max(34px,calc(20px + env(safe-area-inset-bottom,0px)))}
body.wvPhoneDevice #play.wvFsTarget.wvFsLandscape .premiumTransport,
body.wvPhoneDevice #play.wvFsTarget.wvFsLandscape .wvLiveInfo{
 padding-left:max(54px,calc(20px + env(safe-area-inset-top,0px)));
 padding-right:max(34px,calc(20px + env(safe-area-inset-bottom,0px)));
 box-sizing:border-box}
body.wvPhoneDevice #play.wvFsLandscape .wvManagedReconnecting,
body.wvPhoneDevice #play.wvFsLandscape .wvLiveReconnect{
 left:max(54px,calc(4% + env(safe-area-inset-top,0px)));right:auto;
 max-width:calc(100% - 88px - env(safe-area-inset-top,0px) - env(safe-area-inset-bottom,0px));
 box-sizing:border-box;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#play:has(.player.wvOpening) #playMsg.wvManagedReconnecting,
#play:has(.player.wvOpening) .wvLiveReconnect{visibility:hidden!important}

/* ===== Layout-alvo paisagem (wvFsTarget: girado ou paisagem real) =====
   Geometria em %/px do elemento paisagem (904x407 no aparelho):
   nenhuma unidade vw/vh aqui dentro, pois no retrato elas sao os
   eixos trocados e cortavam guia/qualidade/toast. Topo: voltar +
   AO VIVO/categoria/numero + titulo, Inteira/PiP a direita.
   Embaixo: programa atual + A SEGUIR e fileira circular com rotulo. */
body.wvPhoneDevice #play.wvFsTarget .player{height:100%}
body.wvPhoneDevice #play.wvFsTarget .wvLiveFullHead{
 padding:12px 20px 34px;align-items:flex-start;z-index:4}
body.wvPhoneDevice #play.wvFsTarget .wvLiveIdentity{
 flex:1 1 auto;min-width:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveCategory{
 font-size:11px;letter-spacing:.12em;font-weight:800;color:#d8cdea;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body.wvPhoneDevice #play.wvFsTarget .wvLiveFullHead .wvLiveName{
 font-size:26px;line-height:1.12;white-space:nowrap;overflow:hidden;
 text-overflow:ellipsis}
body.wvPhoneDevice #play.wvFsTarget .wvLiveFullBack{
 width:44px;height:44px;flex:0 0 auto}
body.wvPhoneDevice #play.wvFsTarget .wvFsAspectPill{
 flex:0 0 auto;min-height:40px;padding:8px 16px;border-radius:999px;
 background:rgba(7,8,11,.55);border:1px solid rgba(255,255,255,.35);
 color:#fff;font-size:14px;font-weight:800;pointer-events:auto}
body.wvPhoneDevice #play.wvFsTarget .wvFsPipBtn{
 flex:0 0 auto;width:44px;height:44px;border-radius:50%;padding:0;
 background:rgba(7,8,11,.55);border:1px solid rgba(255,255,255,.35);
 color:#fff;font-size:18px;pointer-events:auto}
body.wvPhoneDevice #play.wvFsTarget .wvLiveScreenAction{display:none!important}
body.wvPhoneDevice #play.wvFsTarget .premiumTransport{
 padding:34px 20px 10px;z-index:3}
body.wvPhoneDevice #play.wvFsTarget .wvLiveInfo{
 background:transparent;border:0;padding:0;margin:0}
body.wvPhoneDevice #play.wvFsTarget .wvLivePrograms{
 display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);
 grid-gap:20px;max-width:64%;align-items:start}
body.wvPhoneDevice #play.wvFsTarget .wvLivePrograms>div{min-width:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveLabel{
 font-size:10px;letter-spacing:.14em;font-weight:900;color:#ff8f9d}
body.wvPhoneDevice #play.wvFsTarget .wvLiveNext .wvLiveLabel{color:#b9b2c9}
body.wvPhoneDevice #play.wvFsTarget .wvLiveProgram{
 display:block;font-size:15px;line-height:1.3;white-space:nowrap;
 overflow:hidden;text-overflow:ellipsis}
body.wvPhoneDevice #play.wvFsTarget .wvLiveProgress{
 height:3px;margin-top:5px;border-radius:2px}
body.wvPhoneDevice #play.wvFsTarget .wvLivePrograms.wvEpgEmpty{
 max-width:42%}
body.wvPhoneDevice #play.wvFsTarget .wvEpgEmpty .wvLiveNext{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvEpgEmpty .wvLiveProgram{
 font-size:13px;color:#cfc6e6}
body.wvPhoneDevice #play.wvFsTarget.wvOsdTouch .wvLiveActions,
body.wvPhoneDevice #play.wvFsTarget.wvLiveControlMode .wvLiveActions{
 display:flex;flex-wrap:nowrap;gap:8px;margin-top:10px;
 align-items:flex-start;justify-content:flex-start;overflow:visible}
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions>*+*{margin-left:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl{
 width:76px;min-width:76px;max-width:76px;flex:0 0 auto;padding:0;
 background:transparent;border:0;color:#fff;display:flex;
 flex-direction:column;align-items:center;pointer-events:auto}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl[hidden]{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlIcon{
 width:48px;height:48px;font-size:21px;border-radius:50%;
 display:flex;align-items:center;justify-content:center;
 background:rgba(7,8,11,.55);border:1px solid rgba(255,255,255,.35)}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlIcon svg{
 width:22px;height:22px}
body.wvPhoneDevice #play.wvFsTarget #wvQualityButton .wvLiveControlIcon{
 font-size:13px;font-weight:900}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlLabel{
 display:block;font-size:11px;line-height:1.2;margin-top:4px;
 white-space:nowrap;color:#fff}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlValue{
 display:block;font-size:11px;line-height:1.2;min-height:13px;
 max-width:76px;white-space:nowrap;overflow:hidden;
 text-overflow:ellipsis;color:#d8bdea}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl:active .wvLiveControlIcon,
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl:focus .wvLiveControlIcon{
 background:#fff;color:#07080B;border-color:#fff}
/* Painel aberto (guia/qualidade/programacao/zoom/diagnostico):
   OSD de fundo some, sem sobreposicao com o drawer. */
body.wvPhoneDevice #play.wvPanelOpen .premiumTransport,
body.wvPhoneDevice #play.wvPanelOpen .wvLiveFullHead{
 visibility:hidden!important;pointer-events:none!important}
/* Guia lateral direito inteiro, rolavel por toque. */
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer{
 width:min(380px,44%);max-width:44%;top:0;bottom:0;right:0;left:auto;
 height:100%;padding:12px 14px;display:flex;flex-direction:column;
 box-sizing:border-box;z-index:12}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead{
 display:flex;flex-wrap:nowrap;align-items:center;gap:8px;flex:0 0 auto}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead>*+*{margin-left:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead h2{
 flex:1 1 auto;min-width:0;font-size:17px;line-height:1.2;margin:0;
 white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;
 -webkit-line-clamp:2;overflow:hidden}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead button{
 flex:0 0 auto;min-width:38px;min-height:38px}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCatsBtn{
 min-height:38px;padding:6px 12px;font-size:13px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead .wvGuideArrow{display:flex;
 align-items:center;justify-content:center;width:36px;min-width:36px;padding:0;
 background:#242033;border:1px solid #53416f;border-radius:10px;font-size:18px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead{
 flex-wrap:wrap;gap:5px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead h2{
 display:block;flex:1 1 0;overflow-wrap:break-word;overflow:visible;
 font-size:15px;line-height:1.25;max-height:none}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCategoryCount{
 display:block;font-size:10px;font-weight:500;color:#c2b5d4;margin-top:2px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerHead button[aria-label="Fechar lista de canais"]{
 position:absolute;left:-45px;top:12px;width:40px;min-width:40px;border-radius:50%;
 background:rgba(10,10,15,.72)}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCatsBtn{
 display:block;flex:0 0 100%;min-height:32px;padding:5px 8px;margin:2px 0 0;
 background:rgba(255,255,255,.06);border-color:rgba(255,255,255,.14)}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer{
 width:44%;max-width:44%;min-width:0;max-height:100%;padding:10px 12px;
 background:rgba(16,13,23,.96);border-left:1px solid #49345f;overflow:visible}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer.wvGuideCatsOpen .wvGuideCats{
 flex:1 1 auto;min-height:0;max-height:none;margin:6px 0;overflow:auto}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer.wvGuideCatsOpen .wvQuickRows{
 display:none}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer .wvQuickRows[aria-busy=true]{
 opacity:.35;pointer-events:none}
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer .wvQuickRows[hidden]{
 display:none!important}
body.wvPhoneDevice #play.wvFsTarget .wvQuickChannel{
 border-radius:9px;background:rgba(255,255,255,.045);min-height:48px}
body.wvPhoneDevice #play.wvFsTarget .wvQuickChannel[aria-current=true]{
 background:#33244a;border-color:#7954ad}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCats{
 max-height:46%;overflow-y:auto;-webkit-overflow-scrolling:touch;
 touch-action:pan-y;flex:0 1 auto}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCat{
 min-height:44px;font-size:14px}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCat span{
 flex:1 1 auto;min-width:0;white-space:normal;line-height:1.25}
body.wvPhoneDevice #play.wvFsTarget .wvGuideCat small{flex:0 0 auto}
body.wvPhoneDevice #play.wvFsTarget .wvQuickStatus{
 flex:0 0 auto;margin:6px 0 0;font-size:13px;min-height:0}
body.wvPhoneDevice #play.wvFsTarget .wvQuickStatus:empty{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvQuickRows{
 flex:1 1 auto;min-height:0;overflow-y:auto;overflow-x:hidden;
 -webkit-overflow-scrolling:touch;touch-action:pan-y;
 scroll-padding:6px;padding-right:2px}
body.wvPhoneDevice #play.wvFsTarget .wvQuickChannel{
 min-height:54px;padding:8px 10px;flex-shrink:0;width:100%;
 box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvQuickNumber{
 flex:0 0 28px;font-size:13px;text-align:center}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerLogo{
 flex:0 0 44px;height:34px;line-height:34px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerName{
 flex:1 1 auto;min-width:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerName strong{
 white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;
 -webkit-line-clamp:2;font-size:15px;line-height:1.25;overflow:hidden}
body.wvPhoneDevice #play.wvFsTarget .wvLiveDrawerProgram{
 display:block;font-size:12px;white-space:nowrap;overflow:hidden;
 text-overflow:ellipsis;color:#b9b2c9}
body.wvPhoneDevice #play.wvFsTarget .wvLiveWatching{
 position:static;flex:0 0 auto;margin-left:6px;font-size:9px;
 padding:2px 6px;border-radius:4px}
/* Qualidade/zoom/diagnostico: dialogo inteiro, toque direto. */
body.wvPhoneDevice #play.wvFsTarget .wvQualityDialog{
 position:absolute;top:12px;bottom:12px;right:20px;left:auto;
 width:min(340px,42%);max-width:42%;max-height:calc(100% - 24px);
 margin:0;padding:14px;overflow-y:auto;
 -webkit-overflow-scrolling:touch;touch-action:pan-y;z-index:13;
 box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvQualityDialog h2{
 font-size:18px;margin:0 0 6px}
body.wvPhoneDevice #play.wvFsTarget .wvQualityDialog .caption{
 font-size:13px;margin:0 0 10px}
body.wvPhoneDevice #play.wvFsTarget .wvQualityChoices{gap:6px}
body.wvPhoneDevice #play.wvFsTarget .wvQualityChoices button{
 width:100%;min-height:46px;padding:10px 12px;font-size:15px;
 text-align:left;box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvQualityDialog>button{
 width:100%;min-height:44px;margin-top:8px}
body.wvPhoneDevice #play.wvFsTarget .wvLivePop{
 right:20px;bottom:110px;width:min(340px,42%);max-width:42%;
 max-height:calc(100% - 24px);overflow-y:auto;
 -webkit-overflow-scrolling:touch;touch-action:pan-y;padding:14px;
 box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvLivePop h2{font-size:18px}
body.wvPhoneDevice #play.wvFsTarget .wvLivePop .caption{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvLiveZoomValues button{
 min-width:48px;min-height:48px;font-size:20px}
body.wvPhoneDevice #play.wvFsTarget .wvLiveStats{
 font-size:13px;max-height:240px;overflow-y:auto;
 -webkit-overflow-scrolling:touch}
/* Drawer Programacao Hoje/Amanha inteiro a direita. */
body.wvPhoneDevice #play.wvFsTarget .wvSchedulePanel{
 position:absolute;top:0;right:0;bottom:0;height:100%;
 width:min(420px,48%);max-width:48%;padding:14px;box-sizing:border-box;
 z-index:13}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleHeader h2{font-size:20px}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleChannel{font-size:14px}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleClose{min-height:42px}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleDays{
 overflow-x:auto;-webkit-overflow-scrolling:touch;touch-action:pan-x}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleDays button{min-height:40px}
body.wvPhoneDevice #play.wvFsTarget .wvSchedulePrograms{
 overflow-y:auto;-webkit-overflow-scrolling:touch;touch-action:pan-y;
 min-height:0}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleProgram{min-height:52px}
body.wvPhoneDevice #play.wvFsTarget .wvScheduleTips{display:none}
/* Toasts/reconexao dentro da area segura girada. */
body.wvPhoneDevice #play.wvFsTarget .wvLiveToast{
 left:20px;bottom:132px;max-width:60%;font-size:14px;z-index:14}
body.wvPhoneDevice #play.wvFsTarget .wvLiveReconnect{
 top:64px;right:20px;max-width:55%;font-size:14px;z-index:14}
body.wvPhoneDevice #play.wvFsTarget #playMsg{
 left:20px;right:auto;bottom:150px;max-width:50%;text-align:left}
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
/* ===== VOD (filmes/series) paisagem no celular =====
   Assistir abre horizontal igual ao Ao Vivo: mesmo overlay
   girado/fullscreen nativo (wvVodFull), controles VOD dentro
   da area segura, sem letterbox vertical. */
body.wvPhoneDevice #play.wvVodFull .player{
 height:100%;position:relative;overflow:hidden;background:#000}
body.wvPhoneDevice #play.wvVodFull #video{
 width:100%;height:100%;max-height:none;object-fit:contain;
 display:block;background:#000}
body.wvPhoneDevice #play.wvVodFull .playerbar{
 position:absolute;top:0;left:0;right:0;margin:0;z-index:4;
 display:flex;align-items:center;flex-wrap:nowrap;gap:8px;
 padding:10px calc(16px + env(safe-area-inset-right,0px)) 26px
  calc(16px + env(safe-area-inset-left,0px));
 background:linear-gradient(180deg,rgba(7,8,11,.88),transparent)}
body.wvPhoneDevice #play.wvVodFull .playerbar h2{
 flex:1 1 auto;min-width:0;font-size:19px;line-height:1.15;margin:0;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body.wvPhoneDevice #play.wvVodFull .playerbar button{
 flex:0 0 auto;min-height:42px}
body.wvPhoneDevice #play.wvVodFull #cinemaToggle,
body.wvPhoneDevice #play.wvVodFull .sleepLabel{display:none!important}
body.wvPhoneDevice #play.wvVodFull .premiumTransport{
 position:absolute;bottom:0;left:0;right:0;z-index:4;
 padding:26px calc(16px + env(safe-area-inset-right,0px))
  calc(8px + env(safe-area-inset-bottom,0px))
  calc(16px + env(safe-area-inset-left,0px));
 background:linear-gradient(0deg,rgba(7,8,11,.92),transparent)}
body.wvPhoneDevice #play.wvVodFull .transportButtons{
 display:flex;justify-content:center;flex-wrap:nowrap;gap:14px}
body.wvPhoneDevice #play.wvVodFull #playMsg{
 position:absolute;left:16px;right:16px;bottom:128px;z-index:5;
 margin:0;text-align:center}
body.wvPhoneDevice #play.wvVodFull #playRetry{
 position:absolute;left:50%;bottom:118px;z-index:7;
 transform:translateX(-50%);min-height:44px}
/* Mensagem única: o painel de carregamento já diz o estado; o playMsg
   duplicava o mesmo texto sobreposto no player girado. */
body.wvPhoneDevice #play.wvVodFull.wvVodLoading #playMsg{display:none!important}
body.wvPhoneDevice #play.wvVodFull .playBlocked{
 position:absolute;top:72px;left:16px;right:16px;bottom:176px;z-index:6;
 min-height:0;overflow-y:auto;border-radius:16px;
 background:rgba(8,7,12,.94);padding:20px 22px;box-sizing:border-box}
body.wvPhoneDevice #play.wvVodFull .playBlocked strong{font-size:22px}
body.wvPhoneDevice #play.wvVodFull .playBlocked p{font-size:15px;line-height:1.45}
/* Overlay girado: eixos locais trocados (esquerda local = topo
   fisico/status, direita local = rodape fisico/home indicator,
   topo local = direita fisica). */
body.wvPhoneDevice #play.wvVodFull.wvFsLandscape .playerbar{
 padding-top:calc(10px + env(safe-area-inset-right,0px));
 padding-left:calc(16px + env(safe-area-inset-top,0px));
 padding-right:calc(16px + env(safe-area-inset-bottom,0px))}
body.wvPhoneDevice #play.wvVodFull.wvFsLandscape .premiumTransport{
 padding-left:calc(16px + env(safe-area-inset-top,0px));
 padding-right:calc(16px + env(safe-area-inset-bottom,0px));
 padding-bottom:calc(8px + env(safe-area-inset-left,0px))}
/* ===== Home mobile: cartazes 2:3 sem numeral gigante, nomes de duas linhas ===== */
@media(max-width:900px) and (orientation:portrait) and (pointer:coarse){
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail{
  grid-auto-columns:calc((100vw - 56px)/3)!important;
  column-gap:9px!important;padding:5px 16px 9px!important;margin:0 -16px!important}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile{
  width:100%!important;min-width:0!important;max-width:100%!important;
  padding:0!important;margin:0!important;overflow:hidden!important;outline:none!important}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile:focus-visible{
  outline:2px solid #b78af9!important;outline-offset:-2px!important}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile .poster{
  width:100%!important;margin:0!important;overflow:hidden!important;
  height:auto!important;min-height:0!important;max-height:none!important;
  aspect-ratio:2/3;background:#171321!important;border-radius:9px!important}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile .poster:before{
  content:'';display:block;padding-top:150%}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile .rank{display:none!important}
 body.wvHome.wv-mobile-portrait #catalog #content .wvHomeView .homeRankings .rankRail .tile .name{
  width:100%!important;max-width:100%!important;margin:0!important;padding:0 1px!important;
  font-size:13px!important;line-height:17px!important;height:34px!important;
  min-height:34px!important;max-height:34px!important;margin-top:6px!important;
  white-space:normal!important;overflow:hidden!important;text-align:left!important;
  display:-webkit-box!important;-webkit-box-orient:vertical!important;-webkit-line-clamp:2!important}
 body.wvHome.wv-mobile-portrait #content .homeSection{margin:0 0 12px!important}
 body.wvHome.wv-mobile-portrait #content .homeSection>h2{
  font-size:20px!important;line-height:1.2;padding:0 0 4px!important}
 body.wv-mobile-portrait.wvUnifiedLive .wvLivePhoneFilters button:first-child{
  font-size:15px;min-height:44px;font-weight:700}
 body.wv-mobile-portrait .wvLiveCategorySheet{
  display:flex;flex-direction:column;box-sizing:border-box;overflow:hidden}
 body.wv-mobile-portrait .wvLiveCategoryRows{
  min-height:0;flex:1 1 auto;overflow-y:auto;-webkit-overflow-scrolling:touch}
 body.wv-mobile-portrait .wvLiveCategoryRows small,
 body.wv-mobile-portrait .wvUnifiedShell .categoryButton small{
  font-size:12px!important;font-weight:500}
}
/* ===== Preview mobile: so icones, sem botao textual ===== */
body.wvPhoneDevice .wvUnifiedActions button.wvIconBtn,
body.wvPhoneDevice .wvLivePhoneFilters button.wvIconBtn{
 flex:0 0 auto;width:50px;height:50px;min-height:50px;border-radius:50%;
 padding:0;font-size:0!important;line-height:1;
 background:rgba(255,255,255,.07);
 border:1px solid rgba(255,255,255,.18);color:#fff}
body.wvPhoneDevice .wvIconBtn:before{
 content:attr(data-wv-icon);font-size:21px}

/* ===== Correção geral iPhone 25/12: safe-area final (vence shorthands
   posteriores e o !important do parity), OSD sem duplicação/corte,
   guia acima do OSD, preview sem corte no topo. ===== */
body.wvPhoneDevice #play.wvFsTarget .wvLiveFullHead{
 padding-top:calc(12px + env(safe-area-inset-top,0px))!important;
 padding-left:calc(20px + env(safe-area-inset-left,0px))!important;
 padding-right:calc(20px + env(safe-area-inset-right,0px))!important}
body.wvPhoneDevice #play.wvFsLandscape .wvLiveFullHead{
 padding-top:calc(12px + env(safe-area-inset-right,0px))!important;
 padding-left:calc(20px + env(safe-area-inset-top,0px))!important;
 padding-right:calc(20px + env(safe-area-inset-bottom,0px))!important}
body.wvPhoneDevice #play.wvFsTarget .premiumTransport{
 padding-left:calc(20px + env(safe-area-inset-left,0px))!important;
 padding-right:calc(20px + env(safe-area-inset-right,0px))!important;
 padding-bottom:calc(10px + env(safe-area-inset-bottom,0px))!important}
body.wvPhoneDevice #play.wvFsLandscape .premiumTransport{
 padding-left:calc(20px + env(safe-area-inset-top,0px))!important;
 padding-right:calc(20px + env(safe-area-inset-bottom,0px))!important;
 padding-bottom:calc(10px + env(safe-area-inset-left,0px))!important}
body.wvPhoneDevice #play.wvVodFull .playerbar{
 padding-left:calc(16px + env(safe-area-inset-left,0px))!important;
 padding-right:calc(16px + env(safe-area-inset-right,0px))!important;
 padding-top:calc(10px + env(safe-area-inset-top,0px))!important}
body.wvPhoneDevice #play.wvVodFull.wvFsLandscape .playerbar{
 padding-left:calc(16px + env(safe-area-inset-top,0px))!important;
 padding-right:calc(16px + env(safe-area-inset-bottom,0px))!important;
 padding-top:calc(10px + env(safe-area-inset-right,0px))!important}
body.wvPhoneDevice #play.wvVodFull .premiumTransport{
 padding-left:calc(16px + env(safe-area-inset-left,0px))!important;
 padding-right:calc(16px + env(safe-area-inset-right,0px))!important;
 padding-bottom:calc(8px + env(safe-area-inset-bottom,0px))!important}
body.wvPhoneDevice #play.wvVodFull.wvFsLandscape .premiumTransport{
 padding-left:calc(16px + env(safe-area-inset-top,0px))!important;
 padding-right:calc(16px + env(safe-area-inset-bottom,0px))!important;
 padding-bottom:calc(8px + env(safe-area-inset-left,0px))!important}
/* Fileira OSD: uma linha rolável, rótulo+valor sem sobrepor vizinho. */
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions{
 overflow-x:auto!important;overflow-y:hidden!important;flex-wrap:nowrap!important;
 scrollbar-width:none;max-width:100%;box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions::-webkit-scrollbar{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlLabel,
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlValue{
 max-width:76px;overflow:hidden;text-overflow:ellipsis}
/* Guia/drawers acima do OSD, nunca sobrepostos a ele. */
body.wvPhoneDevice #play.wvFsTarget #wvLiveChannelDrawer,
body.wvPhoneDevice #play.wvFsTarget .wvSchedulePanel,
body.wvPhoneDevice #play.wvFsTarget .wvLivePop{z-index:20!important}
/* Preview/minimizado: respiro do topo (status/cabeçalho) sem corte. */
body.wvPhoneDevice .wvLiveTouchPremium .liveCinema{
 padding-top:calc(10px + env(safe-area-inset-top,0px))!important}
body.wvPhoneDevice #play.wvLiveDocked{z-index:11}

/* ===== Ao Vivo iPhone pos-#282: OSD sem sobreposicao, preview sem
   corte, buffer settings sem valores sobrepostos ===== */
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions{
 display:flex!important;flex-wrap:nowrap!important;gap:6px;
 overflow-x:auto!important;overflow-y:hidden!important;
 align-items:flex-start!important;justify-content:flex-start!important;
 max-width:100%;box-sizing:border-box;padding:2px 2px 6px;
 scrollbar-width:none}
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions::-webkit-scrollbar{display:none}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl{
 flex:0 0 84px!important;width:84px;min-width:84px!important;max-width:84px!important;
 display:grid;justify-items:center;align-content:start;gap:3px;box-sizing:border-box}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlIcon{
 width:52px;height:52px;flex:0 0 auto}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlLabel{
 display:block;width:100%;max-width:84px;min-height:26px;
 font-size:11px;line-height:1.18;text-align:center;
 white-space:normal;overflow:hidden;overflow-wrap:break-word}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlValue{
 display:block;width:100%;max-width:84px;min-height:15px;
 font-size:11px;line-height:1.2;text-align:center;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body.wvPhoneDevice #play.wvFsTarget .premiumTransport{
 max-height:46%;overflow:visible;box-sizing:border-box}
/* Preview/minimizado: respiro real do topo (status + cabecalho). */
body.wvPhoneDevice .wvLiveTouchPremium .liveCinema{
 padding-top:calc(14px + env(safe-area-inset-top,0px))!important;
 box-sizing:border-box}
body.wvPhoneDevice .wvPreviewStage{margin-top:6px;box-sizing:border-box}
body.wvPhoneDevice #play.wvLiveDocked #video{
 border-radius:12px;overflow:hidden}
/* Fundo continuo sob a barra de status (limite iOS web). */
html,body{background:#06070c}
/* Configuracoes de buffer: botoes e valores quebram, nunca sobrepoem. */
body #settingsModal #wvLiveBufferStatus{
 overflow-wrap:anywhere;white-space:normal;line-height:1.45}
body #settingsModal #wvLiveBufferMode,
body #settingsModal .playerbar{
 display:flex;flex-wrap:wrap;gap:8px;box-sizing:border-box;max-width:100%}
body #settingsModal #wvLiveBufferMode button,
body #settingsModal .playerbar button{
 flex:1 1 140px;min-width:0;white-space:normal;overflow-wrap:break-word;
 text-align:center;box-sizing:border-box}

/* ===== Layout iPhone proporcional pos-#284: compacto, safe-area,
   video sem deformar (contain) no preview e na tela cheia ===== */
@media (max-width:480px) and (orientation:portrait){
 body.wvPhoneDevice .wvLiveTouchPremium .liveCinema,
 body.wvPhoneDevice .wvUnifiedShell .liveCinema{
  padding:calc(8px + env(safe-area-inset-top,0px)) 10px 0!important;
  grid-gap:8px!important;box-sizing:border-box}
 body.wvPhoneDevice .wvPreviewStage{margin:0!important;border-radius:12px;overflow:hidden}
 body.wvPhoneDevice .wvPreviewStage #video,
 body.wvPhoneDevice #play.wvLiveDocked #video,
 body.wvPhoneDevice #play.wvFsTarget #video{
  object-fit:contain!important;transform:none;background:#000}
 body.wvPhoneDevice .wvUnifiedShell .livePreview h2{font-size:18px!important;margin:4px 0!important}
 body.wvPhoneDevice .wvUnifiedShell .channelButton{
  padding:7px 10px!important;min-height:54px!important;box-sizing:border-box}
 body.wvPhoneDevice .wvUnifiedShell .channelButton img{width:34px!important;height:34px!important}
 body.wvPhoneDevice .wvUnifiedShell .categoryButton{padding:7px 10px!important;min-height:44px!important}
 body.wvPhoneDevice .mobileNav{
  padding:4px 4px calc(4px + env(safe-area-inset-bottom,0px))!important;box-sizing:border-box}
 body.wvPhoneDevice .mobileNav .nav span:last-child{font-size:11px!important}
 body.wvPhoneDevice .wvmd.wvmdTouch .wvmdPoster{
  width:min(46vw,176px)!important;margin:0 auto!important}
 body.wvPhoneDevice .wvmd.wvmdTouch h1{font-size:26px!important;line-height:1.15!important}
}
/* pos-300 OSD/Diagnostico: rotulos contidos, sem scrollbar,
   uma unica area rolavel opaca no Diagnostico. */
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions{
 scrollbar-width:none!important}
body.wvPhoneDevice #play.wvFsTarget .wvLiveActions::-webkit-scrollbar{display:none!important;width:0;height:0}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControl{overflow:hidden}
body.wvPhoneDevice #play.wvFsTarget .wvLiveControlLabel{
 white-space:normal!important;overflow:hidden!important;
 overflow-wrap:break-word!important;min-height:26px!important}
body.wvPhoneDevice #play.wvFsTarget #wvLiveDiagnostics{
 overflow:hidden!important;background:#120d1d!important;
 top:12px!important;bottom:110px!important;height:auto!important;
 display:flex!important;flex-direction:column!important}
body.wvPhoneDevice #play.wvFsTarget #wvLiveDiagnostics .wvLiveStats{
 overflow-y:auto!important;-webkit-overflow-scrolling:touch;
 overscroll-behavior:contain;flex:1 1 auto!important;
 min-height:120px!important;max-height:none!important;
 scrollbar-width:none}
body.wvPhoneDevice #play.wvFsTarget #wvLiveDiagnostics .wvLiveStats::-webkit-scrollbar{display:none;width:0}
body.wvPhoneDevice #play.wvFsTarget #wvLiveDiagnostics .wvLiveStats dt,
body.wvPhoneDevice #play.wvFsTarget #wvLiveDiagnostics .wvLiveStats dd{
 min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* pos-305: Top10 sem ghosting/sobreposicao ao rolar no iPhone. */
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail{
 overflow-x:auto!important;overflow-y:hidden!important;
 background:#06070c!important;scrollbar-width:none!important}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail::-webkit-scrollbar{display:none!important;width:0;height:0}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile{
 overflow:hidden!important;background:#06070c!important}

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
 function panelOpen(){
  return !!(document.getElementById('wvLiveChannelDrawer')||
   document.getElementById('wvQualityDialog')||
   document.getElementById('wvEpgFull')||
   document.getElementById('wvLiveZoom')||
   document.getElementById('wvLiveDiagnostics'));
 }
 function hideOsd(){
  var root=play();if(!root)return;
  if(panelOpen()){clearTimeout(osdTimer);
   osdTimer=setTimeout(hideOsd,4500);return}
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
  /* Janela aberta fecha tocando no video pelo handler unico do
     player (todas as janelas, mesmo padrao do guia); aqui o toque
     so alterna o OSD quando nenhuma janela esta aberta. */
  if(panelOpen())return;
  if(root.classList.contains('wvOsdTouch')){clearTimeout(osdTimer);hideOsd()}
  else showOsd();
 },true);
 /* ===== Layout-alvo: Inteira/PiP no topo, painel sem sobreposicao,
    EPG vazio discreto (idempotente, roda no intervalo do iconify) ===== */
 function decorateTarget(){
  if(!phone())return;
  var root=play();if(!root)return;
  if(panelOpen())root.classList.add('wvPanelOpen');
  else root.classList.remove('wvPanelOpen');
  var programs=root.querySelector&&root.querySelector('.wvLivePrograms');
  if(programs){
   var now=programs.querySelector&&programs.querySelector('.wvLiveProgram');
   var empty=!now||/indispon|Consultando/.test(now.textContent||'');
   if(empty)programs.classList.add('wvEpgEmpty');
   else programs.classList.remove('wvEpgEmpty');
  }
  var head=document.getElementById('wvLiveFullHead');
  if(!head)return;
  var aspect=document.getElementById('wvLiveAspect');
  var value=aspect&&aspect.querySelector('.wvLiveControlValue');
  var pill=head.querySelector&&head.querySelector('.wvFsAspectPill');
  if(!pill){
   pill=document.createElement('button');
   pill.type='button';pill.className='wvFsAspectPill';
   pill.setAttribute('aria-label','Aspecto da tela');
   pill.addEventListener('click',function(){
    var b=document.getElementById('wvLiveAspect');
    if(b)b.click();decorateTarget();
   });
   head.appendChild(pill);
  }
  if(aspect&&!aspect._wvPillSync){
   aspect._wvPillSync=true;
   aspect.addEventListener('click',function(){
    setTimeout(decorateTarget,0)});
  }
  var label=value&&value.textContent?value.textContent:'Inteira';
  if(pill.textContent!==label)pill.textContent=label;
  var video=document.getElementById('video');
  if(video&&document.pictureInPictureEnabled&&
     typeof video.requestPictureInPicture==='function'&&
     !(head.querySelector&&head.querySelector('.wvFsPipBtn'))){
   video.removeAttribute('disablepictureinpicture');
   var pip=document.createElement('button');
   pip.type='button';pip.className='wvFsPipBtn';
   pip.textContent='\u29C9';
   pip.setAttribute('aria-label','Picture in picture');
   pip.addEventListener('click',function(){
    var v=document.getElementById('video');
    if(!v||!v.requestPictureInPicture)return;
    try{
     var q=document.pictureInPictureElement?
      document.exitPictureInPicture():v.requestPictureInPicture();
     if(q&&q.catch)q.catch(function(){});
    }catch(e){}
   });
   head.appendChild(pip);
  }
 }
 /* ===== Fullscreen horizontal =====
    Regra de ouro (causa do bug pos-#190): elemento em :fullscreen
    nativo tem transform:none !important da UA stylesheet, entao
    NUNCA girar por CSS o elemento que esta em fullscreen nativo.
    Em retrato o fullscreen e overlay girado fora do nativo; o
    nativo so entra em paisagem real (ai nao precisa girar). */
 var fullWanted=false,nativeLandscape=false,suppressExit=false,
     nativeTried=false,nativeWindowActive=false,
     vodFull=false,vodSuppressed=false;
 function setNativeWindow(active){
  var api=window.WhoVisionNative;
  if(!api||typeof api.setLiveFullscreen!=='function')return false;
  try{return api.setLiveFullscreen(active)===true}catch(e){return false}
 }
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
  if(!root||portrait()||nativeFs()||nativeTried||nativeWindowActive)return;
  nativeTried=true;
  var req=root.requestFullscreen||root.webkitRequestFullscreen||
   root.mozRequestFullScreen||root.msRequestFullscreen;
  if(!req){lockLandscape();return}
  try{
   var p=req.call(root,{navigationUI:'hide'});
   if(p&&p.then)p.then(function(){nativeLandscape=true;lockLandscape()},
    function(){lockLandscape()});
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
 function measureViewport(){
  /* Medida real da area visivel (iOS: visualViewport exclui a
     faixa da barra de status que 100vh inclui). */
  var root=play();if(!root)return;
  var w=window.innerWidth||0,h=window.innerHeight||0;
  try{
   if(window.visualViewport){
    w=Math.round(window.visualViewport.width)||w;
    h=Math.round(window.visualViewport.height)||h;
   }
  }catch(e){}
  if(w&&h&&root.style&&root.style.setProperty){
   root.style.setProperty('--wvFsW',h+'px');
   root.style.setProperty('--wvFsH',w+'px');
  }
 }
 function settleLandscape(){
  var root=play();
  if(!root||!fullWanted)return;
  measureViewport();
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
  if(vodPlayback()){vodFull=true;
   var vr=play();if(vr)vr.classList.add('wvVodFull')}
  nativeWindowActive=setNativeWindow(true);
  var root=play();
  document.body.classList.add('wvFsActive');
  if(root)root.classList.add('wvFsFill','wvFsTarget');
  decorateTarget();
  showOsd();
  /* Bridge/lock podem girar a activity; se girar, o resize cai
     na paisagem real. Em retrato NAO chama requestFullscreen:
     era isso que anulava a rotacao CSS (UA !important). */
  if(!nativeWindowActive)lockLandscape();
  settleLandscape();
  setTimeout(settleLandscape,400);
  setTimeout(settleLandscape,1100);
 };
 window.wvMobileExitFull=function(){
  fullWanted=false;nativeLandscape=false;suppressExit=false;
  nativeTried=false;
  if(vodFull&&vodPlayback())vodSuppressed=true;
  vodFull=false;
  var vr2=play();if(vr2)vr2.classList.remove('wvVodFull');
  clearTimeout(osdTimer);hideOsd();
  var root=play();
  if(root)root.classList.remove(
   'wvFsLandscape','wvFsFill','wvFsTarget','wvPanelOpen');
  document.body.classList.remove('wvFsActive');
  try{
   if(document.pictureInPictureElement&&document.exitPictureInPicture){
    var pq=document.exitPictureInPicture();
    if(pq&&pq.catch)pq.catch(function(){});
   }
  }catch(e){}
  if(nativeWindowActive){setNativeWindow(false);nativeWindowActive=false}
  else unlockOrientation();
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
   if(root)root.classList.remove(
    'wvFsLandscape','wvFsFill','wvFsTarget','wvPanelOpen');
   document.body.classList.remove('wvFsActive');
   unlockOrientation();
   if(vodFull){
    /* Gesto do sistema saiu do fullscreen do filme: fica em
       retrato sem o watcher girar de novo; voltar fecha. */
    vodFull=false;vodSuppressed=true;
    if(root)root.classList.remove('wvVodFull');
   }else{
    var back=document.querySelector('#play .wvLiveFullBack');
    if(back)back.click();
   }
  }else{
   nativeLandscape=false;settleLandscape();
  }
 }
 document.addEventListener('fullscreenchange',onFullChange);
 document.addEventListener('webkitfullscreenchange',onFullChange);
 window.addEventListener('resize',settleLandscape);
 try{
  if(window.visualViewport)
   window.visualViewport.addEventListener('resize',settleLandscape);
 }catch(e){}
 window.addEventListener('pagehide',function(){
  if(nativeWindowActive){setNativeWindow(false);nativeWindowActive=false}
 });
 /* ===== VOD paisagem: Assistir abre horizontal =====
    Filme/serie nao chamava wvMobileEnterFull (so o Ao Vivo
    promovia): ficava vertical letterbox. Watcher gira assim
    que #play abre fora do Ao Vivo/preview e desfaz ao fechar,
    voltando ao retrato sem travar. */
 function vodPlayback(){
  var root=play();
  return !!(root&&!root.classList.contains('hidden')&&
   !root.classList.contains('wvLiveMode')&&
   !root.classList.contains('wvLiveDocked'));
 }
 function vodWatch(){
  if(!phone())return;
  var root=play();if(!root)return;
  if(vodPlayback()){
   if(!vodFull&&!vodSuppressed&&!fullWanted)
    window.wvMobileEnterFull();
  }else{
   vodSuppressed=false;
   if(vodFull){
    vodFull=false;root.classList.remove('wvVodFull');
    /* Ao Vivo assumiu a tela cheia: nao desfaz o giro dele. */
    if(!root.classList.contains('wvLiveMode')&&fullWanted)
     window.wvMobileExitFull();
   }
  }
 }
 try{
  if(typeof MutationObserver==='function'){
   var vodRoot=play();
   if(vodRoot)new MutationObserver(vodWatch).observe(vodRoot,
    {attributes:true,attributeFilter:['class']});
  }
 }catch(e){}
 setInterval(vodWatch,300);
 // Safety: if playback was stopped by another route, restore system bars.
 setInterval(function(){
  if(nativeWindowActive&&fullWanted){
   var root=play();
   if(root&&(root.classList.contains('hidden')||root.classList.contains('wvLiveDocked')))
    window.wvMobileExitFull();
  }
 },700);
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
 setInterval(function(){iconify();decorateTarget()},700);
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
    # Grade/lista: entrada vazia expira em 12s (nao perpetua o
    # vazio legado); entrada com programa mantem 60s.
    html = _counted(
        html,
        "entry&&(entry.promise||t-entry.at<60000)",
        "entry&&(entry.promise||t-entry.at<(entry.rows.length?60000:12000))",
        1,
    )
    html = _counted(
        html,
        "entry&&(entry.promise||clock-entry.at<60000)",
        "entry&&(entry.promise||clock-entry.at<"
        "(entry.rows.length?60000:12000))",
        1,
    )

    # --- Um caminho so de fullscreen no celular ---
    # Causa da 1a expansao no OSD antigo vertical: re-toque no canal
    # ja selecionado (e canal pendente pos-autorizacao) chamava
    # promote() sem webOnly, caindo no player nativo Media3 em
    # retrato; o icone expandir chamava promote(true) e girava.
    # No celular todo promote e web (overlay girado); TV/MSX mantem
    # o caminho nativo/foco atual.
    html = _once(html, "promote();return",
                 "promote(wvIsMobile());return")
    html = _once(html, "if(promote()&&!managed)return",
                 "if(promote(wvIsMobile())&&!managed)return")
    # Troca de canal sem tela preta longa: nao desanexa o stream
    # atual antes da autorizacao do novo; o attach do novo canal
    # desanexa/libera o anterior. Sem stream atual, detach normal.
    html = _once(
        html, "var stamp=++channelStamp;resetAttempt(true);",
        "var stamp=++channelStamp;"
        "resetAttempt(!($('video').currentSrc&&!$('video').error));")
    # Qualidade no celular e toque direto, sem dica de controle.
    html = _once(
        html, "'Use \u2191 \u2193 e OK para escolher.'",
        "(document.body.classList.contains('wvPhoneDevice')"
        "?'Toque em uma qualidade.'"
        ":'Use \u2191 \u2193 e OK para escolher.')")
    # Setas de categoria do guia: classe para esconder no celular
    # (categorias pelo botao Categorias, rolagem por toque).
    html = _once(
        html,
        "var prev=btn('\u25c4',function(){p._wvCategory(-1)}),"
        "next=btn('\u25ba',function(){p._wvCategory(1)});",
        "var prev=btn('\u25c4',function(){p._wvCategory(-1)},'wvGuideArrow'),"
        "next=btn('\u25ba',function(){p._wvCategory(1)},'wvGuideArrow');")
    # Guia: trocar categoria usa o cache e mantem a lista pintada;
    # 'Carregando canais...' so discreto se demorar de verdade.
    html = _once(
        html,
        "  var run=++serial;selectedCat=target.id;"
        "title.textContent=target.name||'Ao vivo';"
        "msg.textContent='Carregando canais\u2026';\n"
        "  currentData=null;list.textContent='';back.focus();\n"
        "  available.load(target.id).then(function(data)"
        "{if(p.isConnected&&run===serial&&data)render(data)})"
        ".catch(function(){if(p.isConnected&&run===serial)"
        "{title.textContent=target.name||'Ao vivo';"
        "msg.textContent='N\u00e3o foi poss\u00edvel carregar canais.'}})",
        "  var run=++serial;selectedCat=target.id;"
        "title.textContent=target.name||'Ao vivo';msg.textContent='';\n"
        "  var wvGuideLoadingTimer=setTimeout(function()"
        "{if(p.isConnected&&run===serial)"
        "msg.textContent='Carregando canais\u2026'},350);\n"
        "  if(!document.body.classList.contains('wvPhoneDevice'))"
        "back.focus();\n"
        "  available.load(target.id).then(function(data)"
        "{clearTimeout(wvGuideLoadingTimer);"
        "if(p.isConnected&&run===serial&&data)render(data)})"
        ".catch(function(){clearTimeout(wvGuideLoadingTimer);"
        "if(p.isConnected&&run===serial)"
        "{title.textContent=target.name||'Ao vivo';"
        "if(document.body.classList.contains('wvPhoneDevice')){list.hidden=true;list.removeAttribute('aria-busy');currentData=null;}"
        "msg.textContent='N\u00e3o foi poss\u00edvel carregar canais.'}})")
    # Guia rolavel por toque alem da primeira janela de 50: o scroll
    # anexa a proxima janela sem resetar posicao nem foco.
    html = _once(
        html,
        " function listWindow(index){\n"
        "  var data=currentData,size=50;"
        "windowStart=Math.max(0,Math.min(data.groups.length-size,"
        "Math.floor(index/size)*size));\n"
        "  windowEnd=Math.min(data.groups.length,windowStart+size);"
        "list.textContent='';var selected=null;",
        " function listWindow(index,append){\n"
        "  var data=currentData,size=50;"
        "if(append)windowStart=windowEnd;"
        "else{windowStart=Math.max(0,Math.min(data.groups.length-size,"
        "Math.floor(index/size)*size));list.textContent=''}\n"
        "  windowEnd=Math.min(data.groups.length,windowStart+size);"
        "var selected=null;")
    html = _once(
        html,
        "  list.scrollTop=0;"
        "focusLiveList(selected||list.firstElementChild||back,list)",
        "  if(!append){list.scrollTop=0;"
        "focusLiveList(selected||list.firstElementChild||back,list)}")
    html = _once(
        html,
        " render(available);return true\n}\nfunction liveOsdDrawerKey",
        " list.addEventListener('scroll',function(){"
        "if(document.body.classList.contains('wvPhoneDevice')&&"
        "currentData&&windowEnd<currentData.groups.length&&"
        "list.scrollTop+list.clientHeight>=list.scrollHeight-240)"
        "listWindow(windowEnd,true)});\n"
        " render(available);return true\n}\nfunction liveOsdDrawerKey")
    html = _once(html,
        "  ORDER.forEach(function(id){",
        "  if(phone()){var wanted=ORDER.map(function(id){return document.getElementById(id)})"
        ".filter(function(node){return node&&node.parentNode===actions});"
        "var current=Array.prototype.filter.call(actions.children,function(node){return wanted.indexOf(node)>=0});"
        "if(wanted.some(function(node,index){return current[index]!==node}))"
        "{wanted.forEach(function(node){actions.appendChild(node)})}return;}\n"
        "  ORDER.forEach(function(id){")
    html = _once(html,
        "back.setAttribute('aria-label','Fechar lista de canais');",
        "back.setAttribute('aria-label','Fechar lista de canais');"
        "p._wvDismissTouch=function(){closeLiveGuide(false);leaveLiveControls()};")
    html = _once(html,
        "if(liveControlMode()){leaveLiveControls();return}if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.demote())return;",
        "if(liveControlMode()){leaveLiveControls();"
        "if(!document.body.classList.contains('wvFsActive'))return}"
        "if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.demote())return;")
    # Mobile: category label is data, not a string with a big count suffix.
    html = _once(html,
        "categoryTrigger.textContent=catTitle.textContent+(pending||pageCat&&(pageCat.next!=null||pageCat.cursor>0)?'':' '+total);",
        "categoryTrigger.textContent=catTitle.textContent;")
    html = _once(html,
        "title.textContent=(data.name||'Ao vivo')+' · '+(data.total||data.groups.length)+' canais';",
        "title.textContent=data.name||'Ao vivo';"
        "if(document.body.classList.contains('wvPhoneDevice'))"
        "title.appendChild(el('small','wvGuideCategoryCount',String(data.total==null?data.groups.length:data.total)+' canais'));"
        "else title.textContent+=' · '+(data.total||data.groups.length)+' canais';"
        "list.removeAttribute('aria-busy');list.hidden=false;")
    # Do not allow tuning a channel from the old category while a network load is pending.
    html = _once(html,
        "var run=++serial;selectedCat=target.id;title.textContent=target.name||'Ao vivo';msg.textContent='';",
        "var run=++serial;selectedCat=target.id;title.textContent=target.name||'Ao vivo';msg.textContent='';"
        "if(document.body.classList.contains('wvPhoneDevice')){list.setAttribute('aria-busy','true');"
        "p.classList.remove('wvGuideCatsOpen');var catsButton=p.querySelector('.wvGuideCatsBtn');"
        "if(catsButton)catsButton.setAttribute('aria-expanded','false');}")
    # Preview/lista: 'Carregando canais...' nao sobrepoe a lista ja
    # pintada; so aparece quando ainda nao ha canal na tela.
    html = _once(
        html,
        "  display(false);\n  if(cat&&!data[key]){\n"
        "   status.textContent='Carregando canais\u2026';",
        "  display(false);\n  if(cat&&!data[key]){\n"
        "   status.textContent='Carregando canais\u2026';"
        "status.hidden=!!currentGroups.length;")
    html = _once(html,
        "wvCatalogPosterFallback(i,slot).then(function(url){",
        "wvCatalogPosterFallback(i,slot,false,eager?5:2).then(function(url){")
    html = _once(html,
        "var placeholder=homeCoverPlaceholder(slot,i),candidates=homePosterOptions(i),n=0,triedFallback=false;",
        "var placeholder=homeCoverPlaceholder(slot,i),candidates=homePosterOptions(i),n=0,triedFallback=false;"
        "var wvCoverRetry=0,wvCoverRev=rev,wvCoverOwner=profileDevice,wvCoverToken=token,wvCoverProfile=profileId;")
    html = _once(html,
        "wvMarkMissingCover(placeholder);if(onFailure)onFailure(i)",
        "wvMarkMissingCover(placeholder);if(onFailure)onFailure(i);"
        "if(homeView()&&wvCoverRetry<2){"
        "var attempt=++wvCoverRetry;setTimeout(function(){"
        "if(attempt!==wvCoverRetry||wvCoverRev!==rev||wvCoverOwner!==profileDevice||"
        "wvCoverToken!==token||wvCoverProfile!==profileId||!homeView()||!wvPosterAttached(img)||img.naturalWidth>0)return;"
        "var r=slot.getBoundingClientRect();if(r.bottom<0||r.top>innerHeight+160||r.right<0||r.left>innerWidth+80)return;"
        "triedFallback=false;n=0;candidates=homePosterOptions(i);if(candidates.length)wvSchedulePoster(img,candidates[0].url,3);else fetchFallback()},attempt===1?1600:4600)}")
    return html
