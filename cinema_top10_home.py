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
 var main=document.querySelector('.stage>.main'),pad=0;
 if(main&&window.getComputedStyle){
  var style=window.getComputedStyle(main);
  pad=(parseFloat(style.paddingLeft)||0)+(parseFloat(style.paddingRight)||0);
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

    # Badge discreto TOP 1..10 no canto da capa (sem número gigante).
    html = _once(
        html,
        "if(rank)poster.appendChild(el('span','rank',rank))",
        "if(rank)poster.appendChild(el('span','rank','TOP '+rank))",
    )
    html = _once(
        html,
        "if(badge&&badge.textContent!==String(n+1))badge.textContent=n+1;",
        "if(badge&&badge.textContent!=='TOP '+(n+1))badge.textContent='TOP '+(n+1);",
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
