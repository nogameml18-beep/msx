"""Etapa 2 do layout Cinema: tela Ao vivo em 3 colunas + grades sem recorte.

Aplicado somente ao bundle compartilhado servido em /tv (Android Mobile/TV,
Fire TV Stick, LG webOS, Samsung Tizen) do qual /msx/cinema deriva. O
snapshot legado (Windows/Roku) não recebe este módulo.

O shell unificado existente já monta as 3 colunas (categorias | canais |
preview + EPG) com foco real/virtual, preview acoplado ao #video global,
fullscreen pelo mesmo player e EPG 100% da lista cadastrada
(url-tvg/x-tvg-url/xmltv.php/get_short_epg via catalog/epg e xtream/epg).
Este módulo só reestiliza/regeometriza esse shell para o padrão da
referência: foco em bloco sólido branco com texto escuro, contagens reais
alinhadas sem sobreposição, preview 16:9 com selo AO VIVO e barra
inferior, blocos AGORA/A SEGUIR legíveis e ações Favoritar/Guia do dia.
Nenhum dado é inventado: canal sem EPG na lista mantém o estado limpo
"Programação indisponível no momento" já existente.

Também estende a regra de cards 2:3 sem recorte da Etapa 1 às grades de
Filmes/Séries (virtualizada de TV e grade touch/mobile), com foco branco
de 4px íntegro e títulos legíveis em até 2 linhas. Sem backdrop-filter.
"""

STYLE = """
<style>
/* ===== Etapa 2: Ao vivo 3 colunas (referência) ===== */
body.wvUnifiedLive .wvUnifiedShell{background:#07080B;color:#fff;
 --wvcols:minmax(190px,21%) minmax(300px,34%) minmax(0,1fr)}
body.wvUnifiedLive .wvLiveContext{background:#07080B;border-bottom:1px solid rgba(255,255,255,.08);
 padding:10px 18px}
body.wvUnifiedLive .wvLiveContext .brand{font-size:30px;font-weight:900;font-style:italic;letter-spacing:-.03em}
body.wvUnifiedLive .wvLiveContext h1{font-size:20px;font-weight:800;min-width:0;
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvLiveContext h1 small{color:#b9b2c9;font-size:14px;font-weight:600}
body.wvUnifiedLive .wvUnifiedShell .liveCinema{grid-gap:0;padding:0}
body.wvUnifiedLive .wvUnifiedShell .liveCategories{border-right:1px solid rgba(255,255,255,.08);
 padding:10px 10px 0 14px;box-sizing:border-box}
body.wvUnifiedLive .wvUnifiedShell .liveChannels{border-right:1px solid rgba(255,255,255,.08);
 padding:10px 12px 0;box-sizing:border-box}
body.wvUnifiedLive .wvUnifiedShell .livePreview{padding:10px 16px 12px;box-sizing:border-box}
/* Coluna 1: atalhos + categorias, nome legível e contagem à direita. */
body.wvUnifiedLive .wvUnifiedShell .categoryButton{display:flex;align-items:center;
 width:100%;min-height:46px;padding:8px 12px;margin:0 0 4px;box-sizing:border-box;
 border:0;border-radius:8px;background:transparent;color:#d9d4e6;
 font-size:16px;font-weight:600;text-align:left}
body.wvUnifiedLive .wvUnifiedShell .wvCategoryLabel{display:flex;align-items:center;
 flex:1 1 auto;min-width:0}
body.wvUnifiedLive .wvUnifiedShell .wvCategoryText{flex:1 1 auto;min-width:0;
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvCategoryIcon{flex:0 0 auto;margin-right:10px}
body.wvUnifiedLive .wvUnifiedShell .wvCategoryNumber{flex:0 0 auto;margin-left:12px;
 color:#9d95b3;font-size:14px;font-weight:700;font-variant-numeric:tabular-nums;
 white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .categoryButton.selected{background:rgba(255,255,255,.10);color:#fff}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedDivider{border:0;border-top:1px solid rgba(255,255,255,.10);
 margin:8px 4px}
/* Coluna 2: linhas de canal com número, logo, nome e programa atual. */
body.wvUnifiedLive .wvUnifiedShell .channelButton{display:flex;align-items:center;
 width:100%;min-height:64px;padding:8px 12px;margin:0 0 4px;box-sizing:border-box;
 border:0;border-radius:8px;background:transparent;color:#fff;text-align:left}
body.wvUnifiedLive .wvUnifiedShell .wvChannelCountIndex{flex:0 0 38px;color:#9d95b3;
 font-size:15px;font-weight:700;font-variant-numeric:tabular-nums;text-align:right}
body.wvUnifiedLive .wvUnifiedShell .channelArt{flex:0 0 auto;width:58px;height:40px;
 margin-left:12px;border-radius:6px;background:rgba(255,255,255,.08);
 display:flex;align-items:center;justify-content:center;overflow:hidden}
body.wvUnifiedLive .wvUnifiedShell .channelArt img{max-width:100%;max-height:100%;object-fit:contain}
body.wvUnifiedLive .wvUnifiedShell .wvChannelText{flex:1 1 auto;min-width:0;margin-left:12px}
body.wvUnifiedLive .wvUnifiedShell .channelName{display:block;font-size:17px;font-weight:800;
 line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvChannelProgram{display:block;margin-top:2px;
 color:#b9b2c9;font-size:13px;line-height:1.3;
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvChannelQuality{flex:0 0 auto;margin-left:10px;
 color:#9d95b3;font-size:12px;font-weight:700;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .liveChannels .channelButton.selected{
 background:rgba(255,255,255,.10);border:0;color:#fff}
/* Foco da referência: bloco sólido branco, texto escuro, leitura imediata. */
body.wvUnifiedLive .wvUnifiedShell .categoryButton:focus,
body.wvUnifiedLive .wvUnifiedShell .channelButton:focus,
body.wvUnifiedLive .wvUnifiedShell .categoryButton.tv-focused,
body.wvUnifiedLive .wvUnifiedShell .channelButton.tv-focused{
 background:#fff!important;color:#07080B!important;outline:none!important;
 box-shadow:none!important}
body.wvUnifiedLive .wvUnifiedShell .categoryButton:focus *,
body.wvUnifiedLive .wvUnifiedShell .channelButton:focus *,
body.wvUnifiedLive .wvUnifiedShell .categoryButton.tv-focused *,
body.wvUnifiedLive .wvUnifiedShell .channelButton.tv-focused *{color:#07080B!important}
body.wvUnifiedLive .wvUnifiedShell .channelButton:focus .channelArt,
body.wvUnifiedLive .wvUnifiedShell .channelButton.tv-focused .channelArt{
 background:rgba(7,8,11,.08)}
body.wvUnifiedLive .wvUnifiedShell .channelButton.selected .channelName:before{content:none}
/* Coluna 3: VOLTAR menu + data por extenso/relógio, preview e EPG. */
body.wvUnifiedLive .wvUnifiedShell .livePreview .wvLiveContextAside{
 display:flex;align-items:center;justify-content:space-between;min-height:30px;margin:0 0 10px}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside button{
 border:1px solid rgba(255,255,255,.28);border-radius:999px;background:transparent;
 color:#fff;font-size:13px;font-weight:700;padding:6px 14px}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside button:focus,
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside button.tv-focused{
 background:#fff;color:#07080B;outline:none}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside time{color:#d9d4e6;font-size:14px;
 font-variant-numeric:tabular-nums;text-transform:capitalize}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewStage{border-radius:10px;overflow:hidden;
 outline:1px solid rgba(255,255,255,.14);background:#000}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewOverlayTop{
 display:flex;align-items:center;padding:10px 12px;
 background:linear-gradient(180deg,rgba(0,0,0,.72),transparent)}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewOverlayTop strong{color:#fff;font-size:13px;
 font-weight:900;letter-spacing:.08em}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewOverlayBottom{
 display:flex;align-items:center;padding:26px 12px 10px;
 background:linear-gradient(0deg,rgba(0,0,0,.82),transparent)}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewLogo{flex:0 0 auto;min-width:44px;height:32px;
 margin-right:10px;border-radius:5px;background:rgba(255,255,255,.14);color:#fff;
 display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:800}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewIdentity{flex:1 1 auto;min-width:0}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewIdentity h2{font-size:18px;font-weight:800;
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvPreviewHint{color:#d9d4e6;font-size:12px;font-weight:700}
body.wvUnifiedLive .wvUnifiedShell .wvGradeGuide{margin-top:12px;min-height:0;overflow:hidden}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNowHeader strong{color:#ff4d5e;font-size:14px;
 font-weight:900;letter-spacing:.08em}
body.wvUnifiedLive .wvUnifiedShell .wvGradeRemaining{color:#b9b2c9;font-size:13px;font-weight:700}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNowTitle{font-size:20px;font-weight:800;
 line-height:1.25;margin:6px 0 8px;overflow-wrap:break-word}
body.wvUnifiedLive .wvUnifiedShell .wvGradeProgress{height:5px;border-radius:3px;
 background:rgba(255,255,255,.16);overflow:hidden}
body.wvUnifiedLive .wvUnifiedShell .wvGradeProgressFill{display:block;height:100%;
 background:#ff4d5e;border-radius:3px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeHours{display:flex;justify-content:space-between;
 margin-top:5px;color:#b9b2c9;font-size:13px;font-variant-numeric:tabular-nums}
body.wvUnifiedLive .wvUnifiedShell .wvGradeSynopsis{color:#d9d4e6;font-size:14px;line-height:1.45;
 margin:8px 0 0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext{margin-top:14px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext h3{color:#9d95b3;font-size:13px;font-weight:900;
 letter-spacing:.10em;margin:0 0 6px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li{display:flex;align-items:baseline;
 padding:7px 0;border-bottom:1px solid rgba(255,255,255,.08);font-size:15px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li time{flex:0 0 52px;color:#d9d4e6;
 font-variant-numeric:tabular-nums}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li strong{flex:1 1 auto;min-width:0;
 overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:700}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li small{flex:0 0 auto;margin-left:12px;
 color:#9d95b3;font-size:13px;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvGradeUnavailable{color:#9d95b3;font-size:14px;margin:12px 0}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions{display:flex;margin-top:14px}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button{
 border:1px solid rgba(255,255,255,.28);border-radius:999px;background:transparent;
 color:#fff;font-size:14px;font-weight:800;padding:10px 18px;margin-right:10px}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button:focus,
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button.tv-focused{
 background:#fff;color:#07080B;outline:none;box-shadow:none!important}
/* Telas menores/TV antiga: colunas proporcionais, sem esmagar contagens. */
@media(max-width:1100px){
 body.wvUnifiedLive .wvUnifiedShell{--wvcols:minmax(150px,22%) minmax(230px,36%) minmax(0,1fr)}
 body.wvUnifiedLive .wvUnifiedShell .categoryButton{font-size:14px;min-height:42px}
 body.wvUnifiedLive .wvUnifiedShell .channelName{font-size:15px}
 body.wvUnifiedLive .wvUnifiedShell .channelArt{width:46px;height:34px}
}
/* Android mobile retrato: empilha preview/categorias/canais (fluxo atual),
   foco por toque limpo e linhas legíveis. */
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .liveCategories{border-right:0;padding:6px 12px 0}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .liveChannels{border-right:0;padding:6px 12px 0}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .livePreview{padding:8px 12px 4px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelButton{min-height:60px}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelButton:focus,
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .categoryButton:focus{
 background:rgba(255,255,255,.10)!important;color:#fff!important}
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .channelButton:focus *,
body.wv-mobile-portrait.wvUnifiedLive .wvUnifiedShell .categoryButton:focus *{color:inherit!important}
/* ===== Grades Filmes/Séries: cards 2:3 sem recorte, foco 4px, título 2 linhas ===== */
.wvVodCatalog{--wv-vod-name-line:18px;--wv-vod-year-line:15px}
.wvVodCardTitle{font-size:15px}
.wvVodCatalog button.tv-focused,.wvVodCatalog button:focus-visible{
 outline:4px solid #fff;outline-offset:-4px;box-shadow:none}
.vodGrid{display:grid;grid-gap:14px;padding:6px;box-sizing:border-box}
body:not(.wv-screen-touch) .vodGrid{grid-template-columns:repeat(6,minmax(0,1fr))}
.vodGrid .tile{min-width:0;box-sizing:border-box;overflow:visible;background:transparent;
 border:0;border-radius:8px;padding:0}
.vodGrid .tile .poster{position:relative;width:100%;border-radius:8px;overflow:hidden}
.vodGrid .tile .poster:before{content:'';display:block;padding-top:150%}
.vodGrid .tile .poster img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover}
.vodGrid .tile .name{box-sizing:border-box;font-size:15px;line-height:1.3;font-weight:700;
 height:calc(2*1.3em + 14px);padding:7px 2px;overflow:hidden;text-overflow:ellipsis;
 display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow-wrap:break-word}
.vodGrid .tile:focus,.vodGrid .tile.tv-focused{outline:4px solid #fff;outline-offset:2px}
@media(max-width:720px) and (orientation:portrait){
 .vodGrid{grid-template-columns:repeat(3,minmax(0,1fr));grid-gap:10px}
 .vodGrid .tile .name{font-size:13px}
}
@media(max-height:450px) and (orientation:landscape){
 .vodGrid{grid-template-columns:repeat(6,minmax(0,1fr));grid-gap:10px}
 .vodGrid .tile .name{font-size:13px}
}
/* ===== Séries/Filmes MSX+TV: foco branco em bloco e título legível =====
   A foto da TV mostrava foco roxo na categoria e títulos truncados em
   1 linha; o CSS legado (webOS) forçava nowrap. Vale /tv e /msx/cinema. */
.wvVodCatalog .wvVodSidebar button:focus,
.wvVodCatalog .wvVodSidebar button.tv-focused,
.wvVodCatalog .wvVodSidebar button[aria-current=true]:focus,
.wvVodCatalog .wvVodSidebar button[aria-current=true].tv-focused{
 background:#fff!important;color:#07080B!important;outline:none!important;
 box-shadow:none!important;border-left-color:#fff!important}
.wvVodCatalog .wvVodSidebar button:focus *,
.wvVodCatalog .wvVodSidebar button.tv-focused *{color:#07080B!important}
.wvVodCatalog .wvVodSidebar button.selected,
.wvVodCatalog .wvVodSidebar button[aria-current=true]{
 background:rgba(255,255,255,.10)!important;border-left:3px solid #fff!important;color:#fff!important}
.wvVodCatalog button.tv-focused,.wvVodCatalog button:focus-visible{
 outline:4px solid #fff!important;outline-offset:-4px!important;box-shadow:none!important}
body.wv-tv-focus .wvVodCatalog .tv-focused:not(video),
body.wv-screen-tv .wvVodCatalog button:focus,
body.wv-remote .wvVodCatalog button:focus{
 outline:4px solid #fff!important;outline-offset:-4px!important;box-shadow:none!important}
body.wv-screen-tv .wvVodCatalog .wvVodSidebar button:focus,
body.wv-remote .wvVodCatalog .wvVodSidebar button:focus{
 background:#fff!important;color:#07080B!important;outline:none!important;box-shadow:none!important}
.wvVodCatalog .wvVodCardTitle,#catalog #content .wvVodCardTitle{
 white-space:normal!important;text-overflow:ellipsis!important;
 display:-webkit-box!important;-webkit-box-orient:vertical!important;
 -webkit-line-clamp:2!important;overflow:hidden!important;
 height:calc(2 * var(--wv-vod-name-line,14px))!important;
 max-height:calc(2 * var(--wv-vod-name-line,14px))!important;line-height:1.3!important}
#catalog #content .grid:not(.livegrid) .name,
#catalog #content .tile .name{
 white-space:normal!important;display:-webkit-box!important;
 -webkit-box-orient:vertical!important;-webkit-line-clamp:2!important;
 overflow:hidden!important;text-overflow:ellipsis!important}

/* Keep virtual focus for D-pad navigation, not a frame around the video. */
html body #play video,html body #play video:focus,
html body #play #experimentalTsCanvas,html body #play #experimentalTsCanvas:focus,
html body #play .player:focus,html body #play:focus,
html body .wvVodCatalog[aria-activedescendant]:focus,
html body .wvHomeView[aria-activedescendant]:focus{
 outline:none!important;box-shadow:none!important;border-color:transparent!important}
body.wv-tv-focus:not(.entry-mode) .stage>.top button.tv-focused,
body.wv-tv-focus:not(.entry-mode) .stage>.top button:focus,
body.perf-lite.wv-tv-focus:not(.entry-mode) .stage>.top button[data-tv-focus="true"].tv-focused,
body.wvUnifiedLive.wvUnifiedMenu.wv-tv-focus:not(.entry-mode) .stage>.top button:focus{
 outline:4px solid #cb9aff!important;outline-offset:-4px!important;
 box-shadow:none!important;border-color:transparent!important;background:#291840!important;color:#fff!important}
body.wv-tv-focus:not(.entry-mode) .wvVodCatalog .wvVodCard.tv-focused{
 box-shadow:none!important}
</style>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Etapa 2 anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    html = _once(html, '</head>', STYLE + '</head>')

    # Cabeçalho da coluna 3 exatamente como a referência.
    html = _once(
        html,
        "aside.appendChild(btn('VOLTAR Menu',function(){menu(true)}));",
        "aside.appendChild(btn('VOLTAR menu',function(){menu(true)}));",
    )

    # fav nao e mais anexado ao layout (sem botoes flutuantes), mas o
    # texto continua sendo a ancora do patch MSX de favoritos.
    html = _once(
        html,
        "var fav=btn('☆ Favoritar',function(){if(!selectedRaw)return;toggleFav(selectedRaw);"
        "fav.textContent=favorite(selectedRaw)?'★ Favoritado':'☆ Favoritar';",
        "var fav=btn('★ Favoritar',function(){if(!selectedRaw)return;toggleFav(selectedRaw);"
        "fav.textContent=favorite(selectedRaw)?'★ Favoritado':'★ Favoritar';",
    )
    return html
