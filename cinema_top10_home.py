"""Etapa 1 do layout Cinema: Entrada/Carregamento minimalistas, Home com
Top 10 Filmes/Séries reais e catálogos sem recorte.

Aplicado somente ao bundle compartilhado servido em /tv (Android Mobile/TV,
Fire TV Stick, LG webOS, Samsung Tizen) do qual /msx/cinema deriva. O
snapshot legado (Windows/Roku) não recebe este módulo.

Regras preservadas: nenhum dado fictício (o selo do Hero só diz
"TOP 1 DA SEMANA" quando o item é de fato o nº 1 da prateleira Top 10 do
seu tipo), nenhum canal ao vivo na Home, capas da lista primeiro com TMDB
apenas como fallback já existente, fluxo MAC fixo/perfil intacto.
"""

STYLE = """
<style>
/* ===== Etapa 1: identidade minimalista #07080B ===== */
.wvHomePreload,.wvEntryProfiles,.wvCatalogSync{
 background:#07080B radial-gradient(ellipse at 50% 42%,rgba(88,52,140,.34) 0%,rgba(7,8,11,0) 62%)!important;
 color:#fff}
.wvHomePreloadCard{background:transparent!important;border:0!important;box-shadow:none!important;
 width:auto;max-width:92vw;padding:24px;text-align:center}
.wvHomePreloadBrand{font-size:64px;font-weight:900;font-style:italic;letter-spacing:-.04em;line-height:1.1}
.wvHomePreloadTitle{display:none!important}
.wvHomePreloadStage{color:#d8d2e6;font-size:16px;line-height:1.45;margin:14px 0 0;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:88vw}
.wvHomePreloadBar{display:none!important}
.wvEtapa1Spinner{display:block;width:34px;height:34px;margin:22px auto 0;box-sizing:border-box;
 border:2px solid rgba(255,255,255,.18);border-top-color:#fff;border-radius:50%;
 animation:wvEtapa1Spin .9s linear infinite}
@keyframes wvEtapa1Spin{to{transform:rotate(360deg)}}
body.perf-lite .wvEtapa1Spinner,body.wv-light-motion .wvEtapa1Spinner{animation:none}
@media(prefers-reduced-motion:reduce){.wvEtapa1Spinner{animation:none}}
.wvCatalogSyncPanel{background:transparent!important;border:0!important;box-shadow:none!important}
.wvCatalogSyncMeter,.wvCatalogSyncPercent{display:none!important}
.wvCatalogSyncSpinner{width:34px;height:34px;border-width:2px;border-color:rgba(255,255,255,.18);
 border-top-color:#fff;margin:18px auto 14px}
.wvCatalogSyncStatus{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:88vw;margin:0 auto}
/* Entrada: boas-vindas + ENTRAR AGORA, sem mudar o fluxo de perfil/MAC. */
.wvEtapa1Welcome{color:#cfc8de;font-size:14px;font-weight:700;letter-spacing:.42em;
 text-transform:uppercase;text-align:center;margin:18px 0 0;text-indent:.42em}
.wvEtapa1Rule{width:120px;height:1px;background:rgba(255,255,255,.35);margin:16px auto 22px}
.wvEtapa1Enter{display:block;margin:26px auto 0;min-height:52px;padding:12px 34px;
 border:2px solid rgba(255,255,255,.55);border-radius:999px;background:transparent;color:#fff;
 font-size:17px;font-weight:800;letter-spacing:.08em;cursor:pointer}
.wvEtapa1Enter:focus{outline:4px solid #fff;outline-offset:3px;background:#fff;color:#07080B}
.wvEntryProfileBody .wvHomePreloadBrand{text-align:center}
/* ===== Cabeçalho fixo limpo ===== */
body.wvHome .stage>.top{background:rgba(7,8,11,.92)!important;backdrop-filter:none!important;
 -webkit-backdrop-filter:none!important;border-bottom:1px solid rgba(255,255,255,.08)}
body.wvHome #topNav .nav.active{color:#fff!important;border-bottom:3px solid #fff;border-radius:0}
body.wvHome #expiryNotice{border:1px solid rgba(255,255,255,.28);border-radius:999px;
 padding:3px 10px;font-size:12px;color:#e8e2f4;background:rgba(255,255,255,.06)}
/* ===== Hero Cinema full-bleed ===== */
body.wvHome #content .homeHero{background:#07080B!important}
body.wvHome #content .homeHero>.wvHeroBackdrop{object-fit:cover!important;background-size:cover}
/* A portrait-only source is real artwork, not a 16:9 backdrop. Keep the
   full poster visible beside the text on TV instead of magnifying its crop. */
body.wvHome:not(.wv-mobile-portrait) #content .homeHero>.wvHeroBackdrop.wvHeroPortrait{
 left:auto!important;right:5%!important;width:42%!important;height:100%!important;
 object-fit:contain!important;object-position:center!important}

body.wvHome #content .homeHero::after{background:
 linear-gradient(90deg,rgba(7,8,11,.96) 0%,rgba(7,8,11,.78) 34%,rgba(7,8,11,.18) 68%,transparent 100%),
 linear-gradient(0deg,#07080B 0%,rgba(7,8,11,.55) 22%,transparent 55%)!important}
body.wvHome #content .homeHero h1{text-transform:uppercase!important;font-weight:900}
body.wvHome #content .homeHero .heroSynopsis{display:-webkit-box;-webkit-box-orient:vertical;
 -webkit-line-clamp:2;overflow:hidden;line-height:1.4;max-height:2.8em}
body.wvHome #content .homeHero .wvHeroCommand{display:flex!important;align-items:center;min-width:0}
body.wvHome #content .homeHero .wvHeroCommand .dots{margin:0 0 0 auto!important;flex:0 0 auto}
body.wvHome #content .homeHero .heroActions>.heroInfoButton{width:44px!important;min-width:44px!important;
 height:44px;border-radius:50%!important;padding:0!important;font-size:20px;line-height:1}
body.wvHome #content .homeHero .heroInfoButton svg,
body.wvHome #content .homeHero .heroInfoButton .wvHeroInfoLabel{display:none!important}
body.wvHome #content .homeHero .heroInfoButton::before{content:'\\24D8';display:block;text-align:center}
/* ===== Prateleiras Top 10 + catálogos sem recorte =====
   --wvCardW/--wvSafe/--wvGap são calculados em px inteiros pelo script
   abaixo para caber um número inteiro de cards 2:3 por linha. */
body.wvHome #content .homeSection,body.wvHome #content .homePersonalSection{padding-left:var(--wvSafe,48px);padding-right:var(--wvSafe,48px);
 box-sizing:border-box}
body.wvHome #content .homeSection .rail,body.wvHome #content .homePersonalSection .rail{display:grid;grid-auto-flow:column;
 grid-auto-columns:var(--wvCardW,184px);column-gap:var(--wvGap,16px);
 padding:10px 6px 14px;margin:0 -6px;overflow-x:auto;overflow-y:hidden;
 scroll-padding-left:6px;scroll-padding-right:6px;scrollbar-width:none}
body.wvHome #content .homeSection .rail::-webkit-scrollbar,body.wvHome #content .homePersonalSection .rail::-webkit-scrollbar{display:none}
body.wvHome #content .homeSection .tile,body.wvHome #content .homePersonalSection .tile{width:var(--wvCardW,184px);box-sizing:border-box;
 padding:0!important;background:transparent;border:0;border-radius:8px;overflow:visible}
body.wvHome #content .homeSection .tile .poster,body.wvHome #content .homePersonalSection .tile .poster{position:relative;width:100%;
 height:calc(var(--wvCardW,184px)*1.5);border-radius:8px;overflow:hidden}
body.wvHome #content .homeSection .tile .poster img,body.wvHome #content .homePersonalSection .tile .poster img{object-fit:cover}
body.wvHome #content .homeSection .tile:focus,body.wvHome #content .homePersonalSection .tile:focus{outline:4px solid #fff;outline-offset:2px}
body.wvHome #content .homeSection .tile .name,body.wvHome #content .homePersonalSection .tile .name{box-sizing:border-box;font-size:15px;line-height:1.3;
 height:calc(2*1.3em + 14px);padding:7px 2px;overflow:hidden;text-overflow:ellipsis;
 display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow-wrap:break-word}
body.wvHome #content .rankRail .tile .rank{position:absolute;top:8px;left:8px;z-index:2;
 padding:3px 8px;border-radius:5px;background:rgba(7,8,11,.82);color:#fff;
 font-size:12px;font-weight:800;letter-spacing:.06em;line-height:1.3;
 -webkit-text-stroke:0;-webkit-text-fill-color:#fff;pointer-events:none}
@media(max-width:720px) and (orientation:portrait){
 body.wvHome #content .homeSection .tile .name{font-size:13px}
 .wvHomePreloadBrand{font-size:42px}
 .wvEtapa1Welcome{font-size:12px;letter-spacing:.3em}
}
/* ===== Correção pós-teste real: Home só Top 10 + layout sem vazamentos =====
   O CSS antigo do ranking (.homeRankings .rankRail, especificidade maior)
   vencia a Etapa 1: padding-left:24% deslocava a capa e o número gigante
   (105px; 44px no 10º) cobria o card sem capa. As regras abaixo usam
   seletores mais fortes + !important cirúrgico só nessas propriedades. */
body.wvHome #content .homeRankings .rankRail .tile,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail .tile{
 padding:0!important;width:var(--wvCardW,184px)!important;box-sizing:border-box!important}
body.wvHome #content .homeRankings .rankRail .tile .poster,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail .tile .poster{
 width:100%!important;margin:0!important;transform:none!important}
body.wvHome #content .homeRankings .rankRail .tile .rank,
body.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail .tile .rank{
 position:absolute!important;top:8px!important;left:8px!important;right:auto!important;
 z-index:3!important;padding:3px 8px!important;border-radius:5px!important;
 background:rgba(7,8,11,.85)!important;color:#fff!important;
 font-size:12px!important;font-weight:800!important;letter-spacing:.06em!important;
 line-height:1.3!important;-webkit-text-stroke:0!important;
 -webkit-text-fill-color:#fff!important;pointer-events:none!important}
/* Placeholder limpo e discreto: fundo neutro + título real, sem número
   gigante e sem capa fictícia (a capa da lista/TMDB cobre quando existe). */
body.wvHome #content .tile .poster .wvCoverPlaceholder{
 display:flex;align-items:center;justify-content:center;box-sizing:border-box;
 padding:14px;background:#14161f;color:#cfd3e0;font-size:14px;font-weight:700;
 line-height:1.35;text-align:center;overflow:hidden;overflow-wrap:break-word}
body.wvHome #content .tile .poster .wvCoverPlaceholder[hidden]{display:none!important}
/* Cabeçalho fixo opaco: conteúdo não vaza por trás ao rolar (sem blur). */
body.wvHome .stage>.top{
 background:#07080B!important;backdrop-filter:none!important;
 -webkit-backdrop-filter:none!important;z-index:40!important;animation:none!important}
/* Hero: backdrop/capa real visível (cover) e ações sem sobreposição. */
body.wvHome #content .homeHero>.wvHeroBackdrop{
 position:absolute!important;top:0!important;right:0!important;bottom:0!important;
 left:0!important;width:100%!important;height:100%!important;
 object-fit:cover!important;object-position:center 20%!important}
body.wvHome #content .homeHero .wvHeroCommand{
 display:flex!important;flex-wrap:wrap!important;align-items:center!important;
 min-width:0!important;max-width:100%!important;box-sizing:border-box!important}
body.wvHome #content .homeHero .heroActions{
 display:flex!important;flex-wrap:nowrap!important;align-items:center!important;
 min-width:0!important;max-width:100%!important;margin:0!important}
body.wvHome #content .homeHero .heroActions>button{
 box-sizing:border-box!important;white-space:nowrap!important;overflow:hidden!important}
body.wvHome #content .homeHero .heroActions>.primary{
 flex:0 1 auto!important;min-width:118px!important;padding:0 18px!important;
 text-overflow:clip!important}
body.wvHome #content .homeHero .heroActions>.heroFavorite{
 flex:0 1 auto!important;min-width:0!important}
body.wvHome #content .homeHero .heroActions>.heroInfoButton{
 flex:0 0 44px!important;width:44px!important;min-width:44px!important;
 max-width:44px!important;height:44px!important;border-radius:50%!important;
 padding:0!important}
body.wvHome #content .homeHero .wvHeroCommand .dots{
 flex:0 1 auto!important;min-width:0!important;max-width:100%!important;
 overflow:hidden!important;margin:0 0 0 auto!important}
/* Prateleiras: safe-area + snap, título em até 2 linhas sem corte. */
body.wvHome #content .homeSection .rail{
 scroll-padding-left:calc(var(--wvSafe,48px) + 6px)!important;
 scroll-padding-right:calc(var(--wvSafe,48px) + 6px)!important;
 scroll-snap-type:x proximity!important}
body.wvHome #content .homeSection .rail>.tile{scroll-snap-align:start!important}
body.wvHome #content .homeSection .tile .name,
body.wvHome #catalog #content .wvHomeView .tile .name{
 white-space:normal!important;text-overflow:ellipsis!important;
 display:-webkit-box!important;-webkit-box-orient:vertical!important;
 -webkit-line-clamp:2!important;overflow:hidden!important;
 height:calc(2*1.3em + 14px)!important;min-height:calc(2*1.3em + 14px)!important}
/* Home só Top 10: nenhuma outra prateleira/categoria/pessoal é exibida. */
body.wvHome #content .homeCategories,
body.wvHome #content .wvHomePersonal,
body.wvHome #content .homePersonalSection,
body.wvHome #content .homeRecommendations,
body.wvHome #content .homeUtilities{display:none!important}
@media(max-width:900px) and (orientation:portrait){
 /* Hero proporcional no retrato: sem blocão preto empurrando o Top 10. */
 body.wvHome #content .homeHero,body.wv-mobile-portrait #content .homeHero{
  height:54vh!important;min-height:330px!important;max-height:540px!important;
  padding:0 16px 14px!important;box-sizing:border-box!important}
 body.wvHome #content .homeHero .wvHeroCommand .dots{
  order:2!important;flex:1 1 100%!important;justify-content:center!important;
  margin:6px 0 0!important}
 body.wvHome #content .homeHero .heroActions{flex:1 1 auto!important;width:100%!important}
 body.wvHome #content .homeHero .heroActions>.primary{flex:1 1 auto!important}
 body.wvHome #content .homeHero .heroActions>.heroFavorite{
  flex:0 0 46px!important;width:46px!important;min-width:46px!important;padding:0!important}
 body.wvHome #content .homeSection{padding-left:16px!important;padding-right:16px!important}
 body.wvHome #content .homeSection .rail{
  scroll-padding-left:22px!important;scroll-padding-right:22px!important}
 /* Vinheta vertical no retrato: a horizontal cobria a capa inteira. */
 body.wvHome #content .homeHero::after{background:
  linear-gradient(180deg,rgba(7,8,11,.45) 0%,transparent 30%,rgba(7,8,11,.35) 55%,#07080B 100%)!important}
}
/* Modo câmera TV/MSX: safe-area e geometria do card sem fatiar. */
body.wvHome #content .wvPivotShelf{padding-left:0!important;padding-right:0!important}
body.wvHome #content .wvPivotTrack{padding:10px var(--wvSafe,48px) 7px!important}
body.wvHome #content .homeRankings .rankRail .tile{margin:0!important}
body.wvHome #content .homeRankings .rankRail .tile .poster{
 height:calc(var(--wvCardW,184px)*1.5)!important;
 min-height:calc(var(--wvCardW,184px)*1.5)!important;
 max-height:calc(var(--wvCardW,184px)*1.5)!important}

/* ===== Premium MSX/TV: Top 10 com número grande vazado (referência) =====
   Número outline à esquerda, pôster 2:3 real sobrepondo levemente.
   O tile mantém --wvCardW (geometria/safe-area intactas): o pôster ocupa
   74% à direita e o número vive nos 26% da esquerda, sem fatiar card. */
body.wvHome #content .homeRankings .rankRail .tile{position:relative!important}
body.wvHome #content .homeRankings .rankRail .tile .poster{
 width:74%!important;margin:0 0 0 26%!important;overflow:visible!important;
 background:transparent!important;
 height:calc(var(--wvCardW,184px)*1.11)!important;
 min-height:calc(var(--wvCardW,184px)*1.11)!important;
 max-height:calc(var(--wvCardW,184px)*1.11)!important}
body.wvHome #content .homeRankings .rankRail .tile .poster img,
body.wvHome #content .homeRankings .rankRail .tile .poster .wvCoverPlaceholder{
 border-radius:8px!important;position:absolute!important;top:0!important;left:0!important;
 width:100%!important;height:100%!important;object-fit:cover!important;z-index:1!important}
body.wvHome #content .homeRankings .rankRail .tile .rank,
body.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail .tile .rank{
 top:50%!important;left:-44%!important;right:auto!important;z-index:0!important;
 transform:translateY(-52%)!important;padding:0!important;border-radius:0!important;
 background:transparent!important;color:transparent!important;
 -webkit-text-fill-color:transparent!important;
 -webkit-text-stroke:3px rgba(255,255,255,.55)!important;
 font-size:calc(var(--wvCardW,184px)*.80)!important;font-weight:900!important;
 letter-spacing:-.08em!important;line-height:.9!important;pointer-events:none!important}
body.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank{
 left:-66%!important;font-size:calc(var(--wvCardW,184px)*.68)!important;
 -webkit-text-stroke-width:3px!important}
body.wvHome #content .homeRankings .rankRail .tile .name{
 width:74%!important;margin-left:26%!important;box-sizing:border-box!important}
body.wvHome #content .homeRankings .rankRail .tile:focus{
 outline:4px solid #fff!important;outline-offset:2px!important}
@media(max-width:720px) and (orientation:portrait){
 body.wvHome #content .homeRankings .rankRail .tile .rank{
  -webkit-text-stroke-width:2px!important}
}
</style>
"""

SCRIPT = """
<script>
(function(){
'use strict';
/* Geometria exata dos cards 2:3: safe-area lateral + N cards inteiros
   dentro da largura útil (viewport menos o padding do container).
   720p TV/AFTM (1280): safe 48, gap 16, 6 cards inteiros.
   1080p TV (1920): safe 72, gap 20, 7 cards inteiros.
   540p (960): safe 36, gap 12, 6 cards. Mobile retrato: safe 16, 3 cards. */
function wvEtapa1Cards(){
 var w=window.innerWidth||0,h=window.innerHeight||0,safe,gap,cols;
 if(w<=720&&h>=w){safe=16;gap=10;cols=3}
 else if(w>=1700){safe=72;gap=20;cols=7}
 else if(w>=1100){safe=48;gap=16;cols=6}
 else if(w>=800){safe=36;gap=12;cols=6}
 else{safe=20;gap=10;cols=4}
 /* O container principal já tem padding lateral em TV; a conta usa a
    largura útil real para nunca fatiar o último card da linha. */
 var pad=0;
 if(window.getComputedStyle){
  ['.stage>.main','#catalog'].forEach(function(selector){
   var node=document.querySelector(selector);
   if(!node)return;
   var style=window.getComputedStyle(node);
   pad+=(parseFloat(style.paddingLeft)||0)+(parseFloat(style.paddingRight)||0);
  });
 }
 var card=Math.floor((w-pad-2*safe-(cols-1)*gap)/cols);
 if(card<64)card=64;
 var root=document.documentElement;
 root.style.setProperty('--wvSafe',safe+'px');
 root.style.setProperty('--wvGap',gap+'px');
 root.style.setProperty('--wvCardW',card+'px');
 root.style.setProperty('--wvCardCols',String(cols));
}
wvEtapa1Cards();
if(document.addEventListener)document.addEventListener('DOMContentLoaded',wvEtapa1Cards);
window.addEventListener('resize',wvEtapa1Cards);
window.addEventListener('orientationchange',wvEtapa1Cards);
})();
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Etapa 1 anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    # Estilo + geometria dos cards.
    html = _once(html, '</head>', STYLE + SCRIPT + '</head>')

    # Carregamento minimalista: spinner fino + linha única de status real.
    html = _once(
        html,
        '<p class="wvHomePreloadTitle">Carregando conteúdos...</p>',
        '<p class="wvHomePreloadTitle">Carregando conteúdos...</p>'
        '<span class="wvEtapa1Spinner" aria-hidden="true"></span>',
    )
    html = _once(
        html,
        '<p class="wvHomePreloadStage">Preparando sua experiência...</p>',
        '<p class="wvHomePreloadStage">Carregando Ao vivo, filmes e séries...</p>',
    )

    # Entrada: subtítulo de boas-vindas, linha fina e ENTRAR AGORA que
    # confirma o perfil preferido (mesmo clique da escolha de perfil).
    html = _once(
        html,
        'panel.appendChild(profileBrand);panel.appendChild(heading);panel.appendChild(choices);',
        "panel.appendChild(profileBrand);"
        "panel.appendChild(node('p','wvEtapa1Welcome','SEJA BEM-VINDO DE VOLTA'));"
        "panel.appendChild(node('div','wvEtapa1Rule'));"
        'panel.appendChild(heading);panel.appendChild(choices);'
        "var wvEnter=node('button','wvEtapa1Enter','\\u25B6 ENTRAR AGORA');wvEnter.type='button';"
        'wvEnter.onclick=function(){var target=buttons[preferred]||buttons[0];'
        'if(target)target.click()};panel.appendChild(wvEnter);',
    )

    # Prateleiras obrigatórias com capitalização exata e marcação do
    # ranking real para o selo do Hero (sem inventar posição).
    html = _once(
        html,
        "renderRows(lanes[kind],kind==='movie'?'Top 10 filmes':'Top 10 séries',rows,true)",
        "rows.forEach(function(item,index){item._wvTopRank=index+1});"
        "renderRows(lanes[kind],kind==='movie'?'Top 10 Filmes':'Top 10 Séries',rows,true)",
    )

    # Número grande vazado 1..10 ao lado do pôster (estilo referência).
    html = _once(
        html,
        "if(rank)poster.appendChild(el('span','rank',rank))",
        "if(rank)poster.appendChild(el('span','rank',String(rank)))",
    )
    html = _once(
        html,
        "if(badge&&badge.textContent!==String(n+1))badge.textContent=n+1;",
        "if(badge&&badge.textContent!==String(n+1))badge.textContent=n+1;",
    )

    # Remoção definitiva dos blocos genéricos da Home. As telas próprias
    # (surpriseScreen/laterScreen e ações nos detalhes) permanecem fora
    # da Home; só os atalhos/blocos da Home deixam de ser montados.
    html = _once(
        html,
        """ if(!premium){
  // Compatibility HTML remains unchanged. Premium uses actual poster shelves.
  var utilities=el('div','homeUtilities'),surprise=el('section','surpriseEntry'),intro=el('div');
  intro.appendChild(el('h2','','Sessão Surpresa'));intro.appendChild(el('p','caption','Descubra um filme ou uma série da sua lista.'));
  surprise.appendChild(intro);var choose=btn('🎲 Escolher por mim',function(){homeOpenShortcut('surprise','wvSurpriseShortcut')},'primary');choose.id='wvSurpriseShortcut';surprise.appendChild(choose);if(!legacy)utilities.appendChild(surprise);laterShortcut(utilities);c.appendChild(utilities)
 }
""",
        '',
    )

    # Home só Top 10 (pedido explícito pós-teste): não montar a terceira
    # prateleira (Lançamentos/Adicionados/Em alta), as categorias nem as
    # prateleiras pessoais (Meus favoritos/Minha Lista) na Home. Hero,
    # Continue assistindo (só com itens reais, via continueRow) e
    # Top 10 Filmes/Séries permanecem. As abas próprias não mudam.
    html = _once(
        html,
        'c.appendChild(top);top.appendChild(movieLane);top.appendChild(seriesLane);top.appendChild(third);',
        'c.appendChild(top);top.appendChild(movieLane);top.appendChild(seriesLane);',
    )
    html = _once(
        html,
        ' if(premium)c.appendChild(categoryRoot);c.appendChild(personal);\n'
        ' homePersonalRows(personal);',
        '',
    )
    html = _once(
        html,
        'thirdRows();categoryRows();if(visible())homeRestoreCard(false)',
        'if(visible())homeRestoreCard(false)',
    )
    # Chamadas tardias (favoritar/Minha Lista/detalhes) não recriam
    # prateleiras pessoais na Home; fora da Home o comportamento fica.
    html = _once(
        html,
        'function homePersonalRows(parent,onlyFavorites,onlyLater){\nif(!v3)return;',
        'function homePersonalRows(parent,onlyFavorites,onlyLater){\n'
        "if(homeView()){if(parent&&parent.classList&&parent.classList.contains('wvHomePersonal'))parent.textContent='';return;}\n"
        'if(!v3)return;',
    )

    # Placeholder discreto com o título real do item (sem capa fictícia e
    # sem número gigante); some assim que a capa real carrega.
    html = _once(
        html,
        "function homeCoverPlaceholder(slot,i){\n"
        " var placeholder=el('span','wvCoverPlaceholder');",
        "function homeCoverPlaceholder(slot,i){\n"
        " var placeholder=el('span','wvCoverPlaceholder',homeTitle(i&&i.name||''));",
    )

    # Hero sem blocão preto: a capa real do próprio item (thumb da lista,
    # ex.: 120x180) não pode ser rejeitada pelo limiar antigo de 120px, e
    # um backdrop real um pouco menor/mais alto que o ideal continua sendo
    # a arte real do destaque — melhor que fundo vazio. Sem arte real,
    # nada é inventado (o fallback TMDB existente segue as mesmas regras).
    html = _once(
        html,
        'if(poster ? img.naturalWidth<120||img.naturalHeight<120 : '
        'img.naturalWidth<480||img.naturalHeight<250||'
        'img.naturalWidth/img.naturalHeight<1.35||'
        'img.naturalWidth/img.naturalHeight>3)',
        'if(poster ? img.naturalWidth<60||img.naturalHeight<60 : '
        'img.naturalWidth<320||img.naturalHeight<160||'
        'img.naturalWidth/img.naturalHeight<1.05||'
        'img.naturalWidth/img.naturalHeight>3.5)',
    )

    # Hero nunca fica blocão vazio: sem candidatos verificados, usa o
    # próprio Top 10 (capa real da lista); sem imagem aprovada, mostra
    # título/botões e continua tentando a arte de forma assíncrona.
    html = _once(
        html,
        'var source=premium&&plan?plan.hero:items;',
        'var source=premium&&plan?(plan.hero.length?plan.hero:plan.top):items;',
    )
    html = _once(
        html,
        'if(!premium)return showOpening(slides[0],null);',
        'return showOpening(slides[0],null);',
    )
    # Capas do Top 10 inteiro (9/10 inclusive) são prioridade: sem isso
    # ficavam pretas até o foco em TV/MSX.
    html = _once(
        html,
        'var priority=lane===movieLane||lane===seriesLane&&!c.querySelector(\'.continueRail\');',
        'var priority=true;',
    )
    html = _once(
        html,
        'node=tile(record,state.rank?n+1:0,{eager:state.priority&&n<8,onPosterError:state.onPosterError});',
        'node=tile(record,state.rank?n+1:0,{eager:state.priority&&n<10,onPosterError:state.onPosterError});',
    )

    # Hero: selo verdadeiro, Favoritar com estrela e botão ⓘ limpo.
    html = _once(
        html,
        'var part=h._wvParts={content:d,title:title,meta:meta,synopsis:synopsis,dots:dots,controls:controls,favorite:fav,info:infoButton,showFavorite:showFavorite};',
        'var part=h._wvParts={content:d,title:title,meta:meta,tag:tag,synopsis:synopsis,dots:dots,controls:controls,favorite:fav,info:infoButton,showFavorite:showFavorite};',
    )
    html = _once(
        html,
        'part.title.textContent=homeTitle(i.name);',
        "if(part.tag)part.tag.textContent=i._wvTopRank===1?'TOP 1 DA SEMANA':'DESTAQUE DO CATÁLOGO';"
        'part.title.textContent=homeTitle(i.name);',
    )
    html = _once(
        html,
        "fav.textContent=on?'♥ Favorito':'♡ Favoritar'",
        "fav.textContent=on?'★ Favorito':'☆ Favoritar'",
    )
    return html
