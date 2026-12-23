"""Atualização geral visual WhoVision (Top 10 estilo referência + app inteiro).

Aplicado por último ao bundle compartilhado /tv, do qual /msx/cinema deriva:
Android Mobile/TV, Fire TV Stick, LG webOS, Samsung Tizen e Media Station X
recebem o mesmo visual (paridade). Somente CSS de identidade/geometria —
nenhum fluxo, dado, botão ou regra muda: Home só Top 10 reais (+ Continue
real), sem canais na Home, nada fictício, fullscreen/EPG/painel intactos.

Top 10: número destacado em coluna própria, pôster real 2:3 e prateleiras
independentes, sem moldura e sem vazamento de algarismos. O nó de ranking
fica no tile, fora do clip da imagem, mantendo a informação e a ação reais.
"""

STYLE = """
<style>
/* ===== Atualização geral: identidade WhoVision em todo o app ===== */
:root{
 --wvBg:#07080B;--wvSurface:#10121c;--wvSurface2:#171a29;
 --wvText:#fff;--wvMuted:#b9b4cc;--wvAccent:#8b5cf6;--wvAccent2:#4f7cff;
 --wvBorder:rgba(255,255,255,.10);--wvRadius:12px;
 --wvFocus:0 0 0 3px #07080B,0 0 0 6px #fff,0 14px 34px rgba(0,0,0,.55)}
body{background:var(--wvBg);color:var(--wvText)}
body.wvHome{background:
 radial-gradient(1100px 520px at 12% -8%,rgba(79,124,255,.14),transparent 60%),
 radial-gradient(1100px 560px at 96% -6%,rgba(139,92,246,.16),transparent 60%),
 var(--wvBg)!important}
/* Tipografia e títulos de seção consistentes em todas as abas. */
body.wvHome #content h2,body .wvUnifiedShell h2{
 font-weight:850;letter-spacing:-.01em;color:var(--wvText)}
body.wvHome #content .homeSection>h2,body.wvHome #content .homeRankings>h2{
 font-size:clamp(20px,2.4vw,30px);text-transform:uppercase;
 letter-spacing:.04em;margin:0 0 6px}
body.wvHome #content .homeSection>h2::before,
body.wvHome #content .homeRankings>h2::before{
 content:'';display:inline-block;width:5px;height:.92em;margin-right:12px;
 border-radius:3px;vertical-align:-.12em;
 background:linear-gradient(180deg,var(--wvAccent2),var(--wvAccent))}
/* Foco de controle remoto/toque bem visível, sem mudar geometria. */
body.wvHome #content .tile:focus,body .vodGrid .tile:focus,
body .wvUnifiedLive .channelButton:focus,body .categoryButton:focus{
 box-shadow:var(--wvFocus)!important}
/* Cards/capas: raio e sombra uniformes, capa real sem distorção. */
body.wvHome #content .tile .poster,body .vodGrid .tile .poster{
 border-radius:10px;box-shadow:0 10px 26px rgba(0,0,0,.45)}
body.wvHome #content .tile .name,body .vodGrid .tile .name{
 color:#f2effc;font-weight:650}
/* Botões primários e navegação no mesmo padrão premium. */
body.wvHome #content .heroActions>.primary,body .wvUnifiedShell .primary{
 background:linear-gradient(92deg,var(--wvAccent2),var(--wvAccent))!important;
 color:#fff!important;border:0!important;border-radius:999px!important;
 font-weight:850;box-shadow:0 10px 26px rgba(99,80,246,.38)}
body.wvHome #topNav .nav{border-radius:999px}
body.wvHome #topNav .nav.active{
 background:rgba(255,255,255,.10);border-bottom:0!important;
 box-shadow:inset 0 0 0 1px var(--wvBorder)}
/* Superfícies: busca, categorias, diálogos e detalhes. */
body input[type=search],body input[type=text],body select{
 background:var(--wvSurface)!important;color:var(--wvText)!important;
 border:1px solid var(--wvBorder)!important;border-radius:999px!important}
body .dialog,body .wvPremiumCategoryPanel{
 background:var(--wvSurface)!important;color:var(--wvText);
 border:1px solid var(--wvBorder);border-radius:16px;
 box-shadow:0 24px 60px rgba(0,0,0,.6)}
body .wvSeriesDetail .poster,body .wvSeriesDetail img{border-radius:12px}
/* Ao Vivo/Futebol: linhas com respiro e estado selecionado claro. */
body .wvUnifiedLive .channelButton{border-radius:12px}
body .wvUnifiedLive .channelButton.selected,
body .categoryButton.selected{
 background:linear-gradient(92deg,rgba(79,124,255,.24),rgba(139,92,246,.24))!important;
 box-shadow:inset 0 0 0 1px rgba(255,255,255,.22)}
/* Entrada/loading no mesmo fundo degradê da Home. */
.wvHomePreload,.wvEntryProfiles,.wvCatalogSync{
 background:
  radial-gradient(900px 520px at 18% 0%,rgba(79,124,255,.20),transparent 60%),
  radial-gradient(900px 560px at 88% 0%,rgba(139,92,246,.22),transparent 60%),
  var(--wvBg)!important}

/* ===== Top 10: número dentro do próprio tile, fora do clip da capa =====
   O layout mobile anterior ocultava .rank (display:none!important) e o
   ranking anterior usava left negativo no interior do .poster. Este
   módulo é a última camada do bundle: a geometria abaixo prevalece
   explicitamente no retrato e no motor de câmera/controle remoto. */
body.wvHome #catalog #content .wvHomeView .homeRankings{
 background:transparent!important;border:0!important;border-radius:0!important;
 box-shadow:none!important;padding:0!important;margin:14px 0!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .homeSection{
 margin:0 0 18px!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .homeSection>h2{
 margin-bottom:8px!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail{
 --wvRankCardW:var(--wvCardW,184px);
 grid-auto-columns:var(--wvRankCardW)!important;
 column-gap:var(--wvGap,16px)!important;
 scroll-padding-left:8px!important;scroll-padding-right:8px!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile{
 position:relative!important;width:184px!important;width:var(--wvRankCardW)!important;
 min-width:184px!important;min-width:var(--wvRankCardW)!important;
 max-width:184px!important;max-width:var(--wvRankCardW)!important;
 flex:0 0 184px!important;flex:0 0 var(--wvRankCardW)!important;
 box-sizing:border-box!important;padding:0!important;margin:0!important;
 background:transparent!important;border:0!important;overflow:visible!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .poster{
 position:relative!important;display:block!important;
 width:64%!important;margin:0 0 0 36%!important;min-width:64%!important;max-width:64%!important;border-radius:9px!important;
 height:176px!important;height:calc(var(--wvRankCardW)*.96)!important;
 min-height:176px!important;min-height:calc(var(--wvRankCardW)*.96)!important;
 max-height:176px!important;max-height:calc(var(--wvRankCardW)*.96)!important;
 overflow:hidden!important;transform:none!important;background:#151522!important;
 box-shadow:0 6px 18px rgba(0,0,0,.4)!important;aspect-ratio:auto!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .poster:before{
 content:none!important;display:none!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile>.rank{
 display:block!important;position:absolute!important;z-index:2!important;
 top:176px!important;top:calc(var(--wvRankCardW)*.96)!important;
 left:0!important;right:auto!important;bottom:auto!important;
 transform:translateY(-100%)!important;pointer-events:none!important;
 width:36%!important;min-width:0!important;max-width:36%!important;
 margin:0!important;padding:0 1px!important;border:0!important;border-radius:0!important;
 box-sizing:border-box!important;background:transparent!important;
 font-family:Arial,sans-serif!important;font-weight:900!important;
 font-size:126px!important;font-size:calc(var(--wvRankCardW)*.66)!important;
 line-height:1!important;letter-spacing:-.055em!important;text-align:center!important;
 color:#c2a8ef!important;-webkit-text-fill-color:#9c76d6!important;
 -webkit-text-stroke:1.5px #f2e7ff!important;text-shadow:0 3px 9px rgba(0,0,0,.8)!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:nth-child(10)>.rank{
 font-size:83px!important;font-size:calc(var(--wvRankCardW)*.45)!important;
 transform:translateY(-100%) scaleX(.76)!important;
 letter-spacing:-.09em!important;line-height:1.04!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile[data-tv-focus=true]{
 box-shadow:none!important;outline:none!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus .poster,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile[data-tv-focus=true] .poster{
 outline:4px solid #fff!important;outline-offset:-4px!important
}
@media(pointer:coarse){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus .poster{
  outline:none!important
 }
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus-visible .poster{
  outline:2px solid #c4a8ff!important;outline-offset:-2px!important
 }
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus>.rank,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile[data-tv-focus]>.rank,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:hover>.rank{
 -webkit-text-fill-color:#d7bfff!important;-webkit-text-stroke-color:white!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .name{
 width:64%!important;min-width:0!important;max-width:64%!important;margin:6px 0 0 36%!important;
 box-sizing:border-box!important;padding:0 1px!important;text-align:left!important;
 display:-webkit-box!important;-webkit-box-orient:vertical!important;-webkit-line-clamp:2!important;
 white-space:normal!important;overflow:hidden!important;overflow-wrap:break-word
}
/* If a real poster is unavailable, retain an accessible title in the tile
   but avoid printing a second enormous text block over the placeholder. */
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .wvCoverPlaceholder{
 font-size:0!important;color:transparent!important;background:#151522!important
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .wvCoverPlaceholder:after{
 content:'';display:block;width:23px;height:33px;border:2px solid #6b567f;
 border-radius:4px;box-sizing:border-box
}
@media(max-width:1024px) and (orientation:portrait){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail{
  --wvRankCardW:calc((100vw - 68px)/2);
  grid-auto-columns:var(--wvRankCardW)!important;
  column-gap:10px!important;padding:6px 16px 10px!important;margin:0 -16px!important;
  scroll-padding-left:16px!important;scroll-padding-right:16px!important;
  scroll-snap-type:x proximity!important
 }
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile>.rank{
  -webkit-text-stroke-width:1.25px!important
 }
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .name{
  font-size:13px!important;height:34px!important;min-height:34px!important;max-height:34px!important;
  line-height:17px!important
 }
}
@media(min-width:600px) and (max-width:1024px) and (orientation:portrait){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail{
  --wvRankCardW:calc((100vw - 90px)/4)
 }
}
@media(max-width:1024px) and (orientation:landscape) and (pointer:coarse){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail{
  --wvRankCardW:calc((100vw - 152px)/4)
 }
}
@media(prefers-reduced-motion:reduce){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .poster{transition:none!important}
}
/* In a stalled startup, the real entry focus may be the hero or Home
   container instead of a tile. Keep its remote feedback visible too. */
body.wvHome #catalog #content .wvHomeLaunchFocus:focus,
body.wvHome #catalog #content.wvHomeLaunchFocus:focus,
body.wvHome #topNav .nav.wvHomeLaunchFocus:focus,
body.wvHome #mobileNav .wvHomeLaunchFocus:focus{
 outline:3px solid #fff!important;outline-offset:-3px!important
}
/* TV antiga/modo performance: sem sombra pesada nem animação nova. */
body.perf-lite #content .homeRankings,body.wv-light-motion #content .homeRankings{
 background:transparent!important}
body.perf-lite #content .tile:focus,body.wv-light-motion #content .tile:focus{
 box-shadow:0 0 0 3px #07080B,0 0 0 6px #fff!important}
@media(prefers-reduced-motion:reduce){
 body.wvHome #content .tile,body .vodGrid .tile{transition:none!important}}
</style>
"""


def apply(html):
    if html.count('</head>') != 1:
        raise ValueError('Atualização geral anchor changed: </head>')
    # The rank is an independent visual sibling: poster clipping is solely
    # for artwork, never the numeral. The tile still owns the same action,
    # identity, data order and focus target.
    old = "if(rank)poster.appendChild(el('span','rank',String(rank)))"
    if html.count(old) != 1:
        raise ValueError('Atualização geral rank anchor changed')
    html = html.replace(old, "if(rank){var rankLabel=el('span','rank',String(rank));rankLabel.setAttribute('aria-hidden','true');b.appendChild(rankLabel);b.setAttribute('aria-description','Posição '+String(rank)+' no Top 10')}", 1)
    # Stale-while-revalidate may reorder the existing nodes. Keep the
    # spoken rank synchronized without recreating tiles or losing focus.
    old = "if(badge&&badge.textContent!==String(n+1))badge.textContent=n+1;"
    if html.count(old) != 1:
        raise ValueError('Atualização geral rerank anchor changed')
    html = html.replace(old, "if(badge){if(badge.textContent!==String(n+1))badge.textContent=n+1;node.setAttribute('aria-description','Posição '+String(n+1)+' no Top 10')}", 1)
    return html.replace('</head>', STYLE + '</head>', 1)
