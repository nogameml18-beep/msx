"""Atualização geral visual WhoVision (Top 10 estilo referência + app inteiro).

Aplicado por último ao bundle compartilhado /tv, do qual /msx/cinema deriva:
Android Mobile/TV, Fire TV Stick, LG webOS, Samsung Tizen e Media Station X
recebem o mesmo visual (paridade). Somente CSS de identidade/geometria —
nenhum fluxo, dado, botão ou regra muda: Home só Top 10 reais (+ Continue
real), sem canais na Home, nada fictício, fullscreen/EPG/painel intactos.

Top 10 (referência enviada por Kauan, layout apenas, sem marca de terceiro):
número grande outline/vazado ao lado esquerdo do pôster 2:3 inteiro, título
de seção premium e faixa escura com degradê sutil. A geometria anterior
deixava o número vazar para fora do tile sem espaço reservado: o 1º card e
o nº 10 podiam ser cortados pela borda da prateleira. Aqui a prateleira
reserva respiro à esquerda e entre cards para o número viver inteiro ao
lado do pôster, com o pôster sobrepondo só a borda direita do algarismo,
como na referência.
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

/* ===== Top 10: número outline ao lado do pôster (referência) =====
   Faixa escura com degradê, título premium e respiro reservado para o
   algarismo: padding-left da prateleira + gap maior absorvem o vazamento
   do número sem cortar o 1º card nem o nº 10, em mobile/TV/MSX. */
body.wvHome #content .homeRankings{
 background:
  linear-gradient(100deg,rgba(24,38,92,.55) 0%,rgba(7,8,11,0) 42%,
   rgba(7,8,11,0) 62%,rgba(88,28,92,.50) 100%),
  var(--wvSurface);
 border:1px solid var(--wvBorder);border-radius:18px;
 padding:18px 0 10px;margin:14px var(--wvSafe,48px)}
body.wvHome #content .homeRankings .homeSection{
 padding-left:calc(var(--wvSafe,48px) - 8px)!important;
 padding-right:calc(var(--wvSafe,48px) - 8px)!important}
body.wvHome #content .homeRankings .rankRail{
 column-gap:calc(var(--wvGap,16px) + 22px)!important;
 padding-left:34px!important;padding-right:10px!important;
 scroll-padding-left:34px!important}
body.wvHome #content .homeRankings .rankRail .tile .poster{
 box-shadow:0 16px 34px rgba(0,0,0,.55)!important}
body.wvHome #content .homeRankings .rankRail .tile .rank,
body.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank,
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail .tile .rank{
 left:-52%!important;top:50%!important;transform:translateY(-52%)!important;
 font-size:calc(var(--wvCardW,184px)*.92)!important;font-weight:900!important;
 letter-spacing:-.08em!important;line-height:.9!important;
 color:transparent!important;-webkit-text-fill-color:transparent!important;
 -webkit-text-stroke:3px rgba(255,255,255,.62)!important}
body.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank{
 left:-74%!important;font-size:calc(var(--wvCardW,184px)*.72)!important}
body.wvHome #content .homeRankings .rankRail .tile:focus .rank,
body.wvHome #content .homeRankings .rankRail .tile:hover .rank{
 -webkit-text-stroke-color:#fff!important}
body.wvHome #content .homeRankings .rankRail .tile .name{
 width:74%!important;margin-left:26%!important}
/* Mobile retrato: faixa de ponta a ponta, número proporcional sem corte. */
@media(max-width:900px) and (orientation:portrait){
 body.wvHome #content .homeRankings{margin:10px 10px;border-radius:16px;padding-top:14px}
 body.wvHome #content .homeRankings .homeSection{
  padding-left:8px!important;padding-right:8px!important}
 body.wvHome #content .homeRankings .rankRail{
  column-gap:calc(var(--wvGap,10px) + 16px)!important;padding-left:26px!important}
 body.wvHome #content .homeRankings .rankRail .tile .rank{
  -webkit-text-stroke-width:2px!important}
}
/* TV antiga/modo performance: sem sombra pesada nem animação nova. */
body.perf-lite #content .homeRankings,body.wv-light-motion #content .homeRankings{
 background:var(--wvSurface)}
body.perf-lite #content .tile:focus,body.wv-light-motion #content .tile:focus{
 box-shadow:0 0 0 3px #07080B,0 0 0 6px #fff!important}
@media(prefers-reduced-motion:reduce){
 body.wvHome #content .tile,body .vodGrid .tile{transition:none!important}}
</style>
"""


def apply(html):
    if html.count('</head>') != 1:
        raise ValueError('Atualização geral anchor changed: </head>')
    return html.replace('</head>', STYLE + '</head>', 1)
