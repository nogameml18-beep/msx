"""Responsive premium details for the supported shared /tv and /msx/cinema shells.

Installed after the excluded-client snapshot.  Preserve the real movie and
series navigation, actions, image grants, profiles and keyboard controllers.
"""
CSS = r"""
<style id="wv-premium-detail-v3">
/* A single, consistent primary action; TV focus remains prominent. */
#wvMovieDetails #detailPlay,
#detail.wvSeriesDetail #detailPlay {
 background:#7040b5;border-color:#945cdb;color:#fff;
 background-image:linear-gradient(135deg,#6133a5,#8650c9);
}
#wvMovieDetails .wvmdAction,
#detail.wvSeriesDetail .heroActions button{border-radius:10px}
#wvMovieDetails .wvmdBackdrop.wvmdPortraitArt img{object-fit:contain;object-position:right center}
#wvMovieDetails .wvmdEditorial{overflow-wrap:break-word}
#wvMovieDetails .wvmdMetadata{max-width:100%}
#detail.wvSeriesDetail:not(.wv-movie-mode) .detailBody{min-width:0;overflow-wrap:break-word}
#detail.wvSeriesDetail:not(.wv-movie-mode) .detailSynopsis:empty{display:none}

/* The shared series sheet owns the whole screen instead of nesting a modal
   inside the portrait shell. The top bar is fixed in flex, the content scrolls. */
body.wvSeriesDetailOpen:not(.wvMsxSeries) #detail.wvSeriesDetail:not(.wv-movie-mode):not(.hidden){
 position:fixed;z-index:9100;display:block;top:0;right:0;bottom:0;left:0;
 box-sizing:border-box;padding:0!important;margin:0;overflow:hidden;background:#080a12
}
body.wvSeriesDetailOpen:not(.wvMsxSeries) #detail.wvSeriesDetail:not(.wv-movie-mode)>.detailCinema{
 width:100%!important;max-width:none!important;height:100%!important;max-height:none!important;
 min-width:0;min-height:0;overflow:hidden!important;margin:0;padding:0;border:0;border-radius:0;background:#080a12
}
body.wvSeriesDetailOpen:not(.wvMsxSeries) .stage>.top,
body.wvSeriesDetailOpen:not(.wvMsxSeries) #mobileNav{visibility:hidden}
body.wvSeriesDetailOpen:not(.wvMsxSeries){overflow:hidden}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .wvSeriesDetailTop{
 flex:0 0 auto;min-height:52px;padding:6px 18px;padding-top:calc(6px + env(safe-area-inset-top,0px));
 background:#0d1019;border-bottom:1px solid #292138
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .wvSeriesDetailTop #detailClose{
 min-height:42px;min-width:42px;padding:0 14px;font-size:14px;border-radius:10px;
 background:#1e192b;border:1px solid #3e3150;color:#f5f1fb
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .wvSeriesDetailPort{
 display:block;display:grid;grid-template-columns:minmax(0,36%) minmax(0,1fr);
 flex:1 1 auto;min-height:0;max-width:100%;overflow-x:hidden;overflow-y:auto;
 overscroll-behavior:contain;-webkit-overflow-scrolling:touch;
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvSeriesNoArt .wvSeriesDetailPort{
 display:block
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailArt{
 width:100%;min-height:0;max-width:100%;margin:0;border:0;border-radius:0;
 background-color:#100d18;background-position:center 25%;background-repeat:no-repeat
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailArt:not(.wvSeriesArtReady){display:none!important}
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailArt.wvSeriesArtPoster{background-size:contain;background-position:center top}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .detailBody{
 padding:18px 24px 32px;padding-bottom:calc(32px + env(safe-area-inset-bottom,0px));
 max-height:none!important;min-width:0;overflow:visible!important
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailTitle{font-size:34px;line-height:1.15;overflow-wrap:break-word}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .detailFacts:empty{display:none}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .heroActions{
 display:flex;flex-wrap:wrap;margin:14px -4px 6px
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail .heroActions button{
 flex:0 1 auto;min-width:0;min-height:46px;margin:4px!important;padding:8px 14px;
 font-size:15px;line-height:1.25;white-space:normal;overflow-wrap:break-word
}
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailPlay,
body:not(.wvMsxSeries) #detail.wvSeriesDetail #detailLater{grid-column:auto!important}
body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvParityEpisodesOpen .wvSeriesDetailPort{display:block}
#detail.wvSeriesDetail.wvParityEpisodesOpen .detailBody>:not(.wvParityEpisodeSection){display:none!important}
#detail.wvSeriesDetail.wvParityEpisodesOpen #detailArt,
#detail.wvSeriesDetail.wvParityEpisodesOpen .wvSeriesDetailTop{display:none!important}
#detail.wvSeriesDetail.wvParityEpisodesOpen .detailBody{max-height:none!important;overflow:visible!important}
#detail.wvSeriesDetail .wvParityEpisodeSection{padding:0;max-width:780px;margin:0 auto}
#detail.wvSeriesDetail .wvParityEpisodeSection header h2{margin:14px 0 8px;font-size:24px}
#detail.wvSeriesDetail .wvParityEpisodeTabs{display:flex;flex-wrap:wrap;margin:8px -4px}
#detail.wvSeriesDetail .wvParityEpisodeTabs button{margin:4px}
#detail.wvSeriesDetail .wvParityEpisodeItems button,
body.wvMsxSeries #detail .wvM3uSeriesEpisodes button{
 display:block;box-sizing:border-box;width:100%;max-width:100%;min-height:48px;
 margin:0 0 8px;padding:11px 14px;border:1px solid #403153;
 border-radius:10px;background:#181423;color:#f9f5ff;
 font-size:15px;line-height:1.35;text-align:left;white-space:normal;overflow-wrap:break-word
}
/* Hide no-art MSX hero whitespace, never hide title or real media. */
body.wvMsxSeries #detail.wvSeriesNoArt .wvSeriesHero{min-height:0;padding-bottom:20px;justify-content:flex-start}
body.wvMsxSeries #detail.wvSeriesNoArt #detailArt{display:none}
body.wvMsxSeries #detail #detailArt.wvSeriesArtPoster{background-size:contain;background-repeat:no-repeat;background-position:right center}
body.wvMsxSeries #detail .wvMsxSeriesTrack .heroActions button{border-radius:10px}
body.wvMsxSeries #detail .wvMsxSeriesTrack #detailPlay{background-color:#7040b5;border-color:#945cdb}

/* Touch styling also works after phone rotation. Keyboard focus stays visible
   via :focus-visible; the TV virtual-focus path above is untouched. */
#wvMovieDetails.wvmdTouch button.wvmdFocused,
#wvMovieDetails.wvmdTouch .wvmdRelated.wvmdFocused .wvmdPoster{outline:none}
#wvMovieDetails.wvmdTouch button:focus-visible{outline:2px solid #ca9cff;outline-offset:1px}
#wvMovieDetails.wvmdTouch .wvmdRelated:focus-visible .wvmdPoster{outline:2px solid #ca9cff;outline-offset:-2px}
body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch button:focus{outline:none}
body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch #detailPlay,
#wvMovieDetails.wvmdTouch #detailPlay{min-height:48px}
body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch button:focus-visible{outline:2px solid #ca9cff;outline-offset:1px}
#wvMovieDetails.wvmdTouch .wvmdTop{height:54px;height:calc(54px + env(safe-area-inset-top,0px))}
#wvMovieDetails.wvmdTouch .wvmdPort{top:54px;top:calc(54px + env(safe-area-inset-top,0px))}
#wvMovieDetails.wvmdTouch .wvmdBack{left:16px;top:auto;bottom:6px;transform:none;width:42px;height:42px}
#wvMovieDetails.wvmdTouch .wvmdHero{min-height:0;align-items:flex-start;padding:16px}
#wvMovieDetails.wvmdTouch .wvmdActions{display:flex;flex-wrap:wrap;margin:10px -4px 0;gap:0}
#wvMovieDetails.wvmdTouch .wvmdAction{
 min-height:46px;height:auto;min-width:0;padding:9px 12px;margin:4px;
 flex:0 1 auto;font-size:14px;line-height:1.25;white-space:normal
}
#wvMovieDetails.wvmdTouch .wvmdLater{min-width:46px;width:auto;padding:9px 12px}
#wvMovieDetails.wvmdTouch .wvmdSynopsis{display:block;max-height:none;overflow:visible;font-size:15px}
#wvMovieDetails.wvmdTouch .wvmdBelow{padding:0 16px 28px;padding-bottom:calc(28px + env(safe-area-inset-bottom,0px))}
#wvMovieDetails.wvmdTouch .wvmdRailViewport{padding:4px 0 8px;scroll-padding:0;scroll-snap-type:x proximity}
#wvMovieDetails.wvmdTouch .wvmdCard{scroll-snap-align:start}
#wvMovieDetails.wvmdTouch .wvmdAbout{margin-right:0}
#wvMovieDetails.wvmdTouch .wvmdBackdrop:after{
 background:linear-gradient(90deg,rgba(8,10,18,.93),rgba(8,10,18,.68) 60%,rgba(8,10,18,.35)),
 linear-gradient(0deg,#080a12,rgba(8,10,18,.3) 25%,transparent 70%)
}
@media (orientation:portrait) and (max-width:1024px){
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch .wvSeriesDetailPort,
 body.wv-mobile-portrait:not(.wvMsxSeries) #detail.wvSeriesDetail .wvSeriesDetailPort{display:block}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch #detailArt,
 body.wv-mobile-portrait:not(.wvMsxSeries) #detail.wvSeriesDetail #detailArt{
  height:56.25vw;max-height:34vh;min-height:0;box-shadow:inset 0 -60px 55px -30px #080a12
 }
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch .detailBody,
 body.wv-mobile-portrait:not(.wvMsxSeries) #detail.wvSeriesDetail .detailBody{padding:14px 16px 28px;padding-bottom:calc(28px + env(safe-area-inset-bottom,0px))}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch #detailTitle{font-size:25px;line-height:1.15}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch .heroActions button{flex:1 1 42%;padding:8px 9px;font-size:14px}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch #detailPlay{flex:1 1 42%}
 #wvMovieDetails.wvmdTouch .wvmdHero{display:block;padding:0 16px 16px}
 #wvMovieDetails.wvmdTouch .wvmdEditorial{width:100%;padding-top:13px}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop{position:relative;display:block;margin:0 -16px;width:auto;height:56.25vw;max-height:34vh;background:#0d0a16}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop img{opacity:0;transition:opacity .3s ease}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop.wvmdArtReady img{opacity:1}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop img{object-position:center 22%}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop.wvmdPortraitArt img{object-fit:contain;object-position:center}
 #wvMovieDetails.wvmdTouch .wvmdBackdrop:after{
  background:linear-gradient(0deg,#080a12 0%,rgba(8,10,18,.52) 16%,transparent 45%)
 }
 #wvMovieDetails.wvmdTouch h1,#wvMovieDetails.wvmdTouch h1.wvmdLongTitle{
  font-size:25px;line-height:1.15;display:block;text-transform:none;max-height:none
 }
 #wvMovieDetails.wvmdTouch h2{font-size:18px;overflow-wrap:break-word}
 #wvMovieDetails.wvmdTouch .wvmdMetadata{font-size:12px;flex-wrap:wrap}
 #wvMovieDetails.wvmdTouch .wvmdAction{flex:1 1 28%;padding:8px}
 #wvMovieDetails.wvmdTouch .wvmdLater{flex:0 1 auto}
 #wvMovieDetails.wvmdTouch .wvmdRelated{width:98px;width:calc((100vw - 56px)/3);max-width:none;margin:3px 8px 4px 0}
 #wvMovieDetails.wvmdTouch .wvmdRelated .wvmdPoster{height:147px;height:calc((100vw - 56px)/2);aspect-ratio:auto}
 #wvMovieDetails.wvmdTouch .wvmdCardName{font-size:13px}
}
@media (orientation:portrait) and (min-width:600px) and (max-width:1024px){
 #wvMovieDetails.wvmdTouch .wvmdRelated{width:calc((100vw - 72px)/5)}
 #wvMovieDetails.wvmdTouch .wvmdRelated .wvmdPoster{height:calc((100vw - 72px)*.3)}
}
@media (orientation:landscape) and (max-height:600px){
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch .wvSeriesDetailTop{min-height:48px}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch .detailBody{padding:10px 16px 26px}
 body:not(.wvMsxSeries) #detail.wvSeriesDetail.wvPremiumSeriesTouch #detailTitle{font-size:24px}
 #wvMovieDetails.wvmdTouch .wvmdHero{min-height:0;padding:10px 16px 14px}
 #wvMovieDetails.wvmdTouch .wvmdEditorial{width:70%}
 #wvMovieDetails.wvmdTouch h1,#wvMovieDetails.wvmdTouch h1.wvmdLongTitle{font-size:27px;line-height:1.1;max-height:none;display:block}
}
</style>
"""


def apply(html):
    def once(old, new):
        nonlocal html
        if html.count(old) != 1:
            raise ValueError('Premium details anchor changed: ' + old[:100])
        html = html.replace(old, new, 1)

    once('</head>', CSS + '</head>')
    # Keep mobile rotation/tablets on real scroll behavior, not the TV transform.
    once("document.body.classList.contains('wv-mobile-portrait') ||\n      global.matchMedia",
         "document.body.classList.contains('wv-mobile-portrait') || document.body.classList.contains('wv-screen-touch') ||\n      global.matchMedia")
    once("global.matchMedia('(max-width:900px) and (orientation:portrait) and (pointer:coarse)').matches",
         "(!/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|AFT[A-Z0-9]*|MSX)/i.test(navigator.userAgent||'')&&global.matchMedia('(pointer:coarse)').matches)")
    # Preserve actual item poster candidates (including opaque playlist grants)
    # and don't change artwork selection in the excluded legacy snapshot.
    old = "image(backdrop,[text(details.backdrop),text(item.backdrop),text(details.tmdb_backdrop),text(item.logo),text(details.poster),text(item.cover)].map(function(url){return callback('image',[url,'backdrop'])||url;}),'backdrop');"
    new = """var backUrls=[text(details.backdrop),text(item.backdrop),text(details.tmdb_backdrop),text(item.backdrop_thumb)].map(function(url){return callback('image',[url,'backdrop'])||url;});
    var realPosters=callback('posters',[item])||[];
    image(backdrop,backUrls.concat(realPosters,[text(item.logo),text(details.poster),text(item.cover)].map(function(url){return callback('image',[url,'poster'])||url;})),'backdrop');"""
    once(old, new)
    once("if(ok)img.classList.add('wvmdLoaded');",
         "if(ok){img.classList.add('wvmdLoaded');var art=img.parentNode;if(art&&art.classList.contains('wvmdBackdrop')){art.classList.add('wvmdArtReady');art.classList.toggle('wvmdPortraitArt',!!(img.naturalWidth&&img.naturalHeight>img.naturalWidth*1.1));}}")
    # Filter duplicates across recommendation shelves, not metadata or IDs.
    once("addRail(below,'related-category',category,details.related_category,false);\n    addRail(below,'related-year',year&&'Lançados em '+year,details.related_year,false);",
         """var relatedSeen=Object.create(null);
    function distinctRelated(data){return (Array.isArray(data)?data:[]).filter(function(entry){
      if(!entry)return false;
      var ident=entry.id!=null?'id:'+String(entry.id):entry.seq!=null?'seq:'+String(entry.seq):'name:'+text(entry.name||entry.title).toLowerCase()+'|'+String(entry.year||'');
      if(relatedSeen[ident])return false;relatedSeen[ident]=true;return true;
    });}
    addRail(below,'related-category',category,distinctRelated(details.related_category),false);
    addRail(below,'related-year',year&&'Lançados em '+year,distinctRelated(details.related_year),false);""")
    return html
