"""MSX-only presentation layer for the existing authorized series flow."""

import re

from movie_details import lookup_title, series_title


def catalog_series_title(value, declared_title=None):
    """Strip known import indices, not numeric words in actual show names."""
    title = series_title(value)
    explicit = re.sub(r'^\s*(?:(?:#\s*\d{1,4}|\[\d{1,4}\])\s*(?:[·|:-]\s*|\s+)|0\d{2,3}\.\s+|\d{1,4}\)\s+|(?P<index>\d{1,4})\s+[·|:-]\s+(?=(?P=index)\b))', '', title).strip()
    if explicit != title and explicit:
        return explicit
    alias = re.fullmatch(r'\d{1,4}\s+(?:[·|:-]\s+)?(.+)', title)
    declared = series_title(declared_title)
    if alias and declared and lookup_title(alias[1]) == lookup_title(declared):
        return declared
    return title


CSS = r"""
body.wvMsxSeries .stage>.top,body.wvMsxSeries .side{visibility:hidden!important}
body.wvMsxSeries #detail.wvSeriesDetail:not(.hidden){position:fixed;display:block;top:0;right:0;bottom:0;left:0;
 z-index:9100;padding:0;overflow:hidden;background:#080a12;outline:none}
body.wvMsxSeries #detail.wvSeriesDetail>.detailCinema{width:100%!important;max-width:none!important;
 height:100%;max-height:none;margin:0;border:0;border-radius:0;background:#080a12}
body.wvMsxSeries #detail .wvSeriesDetailTop{z-index:2;position:relative;background:#080a12;padding:7px 5vw}
body.wvMsxSeries #detail .wvSeriesDetailTop #detailClose{display:block;width:42px;height:42px;
 min-width:0;min-height:0;padding:0;border-radius:50%;background:#232435;font-size:29px;line-height:40px}
body.wvMsxSeries #detail .wvSeriesDetailTop #detailClose[data-series-focus=true]{background:#fff;color:#080a12}
body.wvMsxSeries #catalog,body.wvMsxSeries .mobileNav{visibility:hidden}
body.wvMsxSeries #detail .wvSeriesDetailPort{display:block;position:relative;overflow:hidden;flex:1 1 auto}
.wvMsxSeriesTrack{position:relative;min-height:100%;background:#080a12}
.wvMsxSeriesTrack #detailArt{position:absolute;top:0;right:0;left:0;height:61vh;min-height:0;width:auto;
 background-position:65% 25%;background-size:cover;border-radius:0;pointer-events:none}
.wvMsxSeriesTrack #detailArt:after{content:'';position:absolute;top:0;right:0;bottom:0;left:0;background:
 linear-gradient(90deg,rgba(8,10,18,.95),rgba(8,10,18,.56) 54%,rgba(8,10,18,.08)),
 linear-gradient(0deg,#080a12,transparent 77%)}
body.wvMsxSeries #detail .wvMsxSeriesTrack .detailBody{position:relative;padding:2vh 5vw 7vh}
.wvMsxSeriesTrack .wvSeriesHero{min-height:38vh;padding-bottom:12px}
.wvMsxSeriesTrack #detailTitle{max-width:62vw;font-size:5.8vh;line-height:1;text-transform:uppercase;
 font-weight:900;letter-spacing:-.02em;margin:9px 0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.wvMsxSeriesTrack #detailSynopsis{width:58vw;max-height:4.35em;line-height:1.45;overflow:hidden;display:-webkit-box;
 -webkit-line-clamp:3;-webkit-box-orient:vertical;margin:6px 0}
.wvMsxSeriesTrack #detailFacts,.wvMsxSeriesTrack #detailGroup,.wvMsxSeriesTrack #detailType{display:none}
.wvMsxSeriesTrack .wvSeriesMeta{display:flex;align-items:center;overflow:hidden;white-space:nowrap;
 font-size:1.9vh;min-height:24px}
.wvSeriesMeta span{flex:0 0 auto;margin-right:10px}
.wvSeriesMeta .wvSeriesGenre{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;max-width:34vw}
.wvSeriesMeta .wvSeriesPill{padding:2px 6px;border:1px solid #77758c;border-radius:4px;font-weight:bold}
.wvSeriesMeta .wvSeriesCert{min-width:22px;padding:3px;text-align:center;color:#101018;font-weight:bold;border-radius:3px;background:#eee}
.wvSeriesMeta .wvSeriesCert[data-rating="L"]{background:#70df9d}.wvSeriesMeta .wvSeriesCert[data-rating="10"]{background:#6dbffe}
.wvSeriesMeta .wvSeriesCert[data-rating="12"]{background:#f5d564}.wvSeriesMeta .wvSeriesCert[data-rating="14"]{background:#ffac69}
.wvSeriesMeta .wvSeriesCert[data-rating="16"]{background:#ff737b}.wvSeriesMeta .wvSeriesCert[data-rating="18"]{background:#181924;color:#fff;border:1px solid #a8a9b8}
.wvSeriesMeta .wvSeriesRating{color:#ffd485}
.wvMsxSeriesTrack .heroActions{display:flex;flex-wrap:nowrap;margin:11px 0 0;gap:0}
.wvMsxSeriesTrack .heroActions button{min-height:42px;margin:0 8px 0 0;padding:7px 12px;white-space:nowrap}
.wvMsxSeriesTrack #detailPlay{background:#d30f19;color:#fff;border-color:#d30f19}
.wvMsxSeriesTrack #detailLater{min-width:42px;padding-left:9px;padding-right:9px}
.wvSeriesLaterIcon{display:block;width:22px;height:22px;margin:0 auto}
.wvMsxSeriesTrack #detailLater[aria-pressed=true]{background:#4e3178}
body.wvMsxSeries [data-series-focus=true]{outline:4px solid #fff!important;outline-offset:2px}
.wvSeriesCast,.wvSeriesRelated,.wvM3uSeriesSection{position:relative;margin:0 0 18px;min-width:0}
.wvSeriesRelatedRoot,.wvSeriesRail{width:100%;min-width:0;max-width:100%;box-sizing:border-box}
.wvSeriesRelatedRoot,.wvSeriesActorsResult{overflow:hidden}
.wvSeriesRelated h2{padding-left:8px}
.wvSeriesCast h2,.wvSeriesRelated h2{font-size:2.9vh;margin:0 0 5px}
.wvSeriesRail{position:relative;overflow:hidden;padding:8px 8px 10px}
.wvSeriesRailTrack{display:flex;align-items:flex-start}
.wvSeriesRailTrack button{flex:0 0 auto;margin:0 12px 0 0;min-width:0;text-align:center;padding:0}
.wvSeriesCast button{width:96px;background:#181829;border-color:#343247;border-radius:7px}
.wvSeriesCast .wvSeriesAvatar{position:relative;display:flex;align-items:center;justify-content:center;
 width:74px;height:74px;margin:6px auto 5px;border-radius:50%;overflow:hidden;background:#493264}
.wvSeriesInitials{visibility:visible}
.wvSeriesMediaLoading .wvSeriesInitials,.wvSeriesMediaLoaded .wvSeriesInitials{visibility:hidden}
.wvSeriesName,.wvSeriesCharacter{display:block;width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:0 3px}
.wvSeriesCast .wvSeriesName,.wvSeriesCast .wvSeriesCharacter{box-sizing:border-box;height:2.5em;line-height:1.25;
 white-space:normal;overflow-wrap:break-word;word-wrap:break-word;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;padding:0 5px}
.wvSeriesCast .wvSeriesCharacter{color:#c5c0d4;font-size:.8em}
.wvSeriesAvatar img,.wvSeriesCover img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover;object-position:50% 20%}
.wvSeriesCover{position:relative;display:flex;align-items:center;justify-content:center;
 width:140px;height:210px;background:#281e41;border-radius:6px;overflow:hidden}
.wvSeriesRelated button{width:142px;background:#181829}
.wvSeriesRelated .wvSeriesName{padding:7px 4px;text-align:left}
body.wvMsxSeries #detail.wvSeriesEpisodesOpen .wvSeriesDetailTop{display:none}
body.wvMsxSeries #detail.wvSeriesEpisodesOpen .detailBody{height:auto;max-height:none;overflow:visible}
.wvM3uSeriesSection{padding:12px 0 28px;padding-bottom:calc(28px + env(safe-area-inset-bottom))}
.wvSeriesEpisodeMode .wvM3uSeriesSectionHead button{min-height:40px;flex:0 0 auto}
.wvM3uSeriesSection button{margin:0 8px 8px 0}
.wvM3uSeriesSectionHead{display:flex;flex-wrap:wrap;align-items:center;margin:0 0 10px}
.wvM3uSeriesSectionHead h2{margin:0 0 8px 8px;font-size:3vh}
.wvM3uSeriesTabs{display:flex;flex-wrap:wrap;margin:0 0 8px}
.wvM3uSeriesTabs button{min-height:38px;border:2px solid #655776}
.wvM3uSeriesTabs button[aria-pressed=true]{background:#4d2579;border-color:#d2a7ff;color:#fff;font-weight:bold}
.wvM3uSeriesTabs button[aria-pressed=true]:before{content:'';display:inline-block;width:7px;height:7px;
 margin-right:7px;border-radius:50%;background:#e0c4ff;vertical-align:2px}
.wvM3uSeriesEpisodes button{display:block;max-width:100%;text-align:left}
.wvSeriesActorMode .wvSeriesHero,.wvSeriesActorMode #detailArt,.wvSeriesActorMode .wvSeriesCast,
.wvSeriesActorMode .wvSeriesRelated,.wvSeriesActorMode .wvM3uSeriesSection{display:none}
.wvSeriesActorsResult .wvSeriesRelated{display:block}
.wvSeriesEpisodeMode .wvSeriesHero,.wvSeriesEpisodeMode #detailArt,.wvSeriesEpisodeMode .wvSeriesCast,
.wvSeriesEpisodeMode .wvSeriesRelated{display:none}
@media(max-height:620px){
 .wvSeriesCast button{width:77px;margin-right:9px}.wvSeriesCast .wvSeriesAvatar{width:56px;height:56px}
 .wvSeriesCover{width:110px;height:165px}.wvSeriesRelated button{width:112px}
 .wvMsxSeriesTrack .heroActions button{min-height:36px}.wvMsxSeriesTrack .wvSeriesHero{min-height:36vh}
}
@media(min-width:1600px) and (min-height:870px){
 .wvSeriesCast button{width:149px;margin-right:17px}.wvSeriesCast .wvSeriesAvatar{width:100px;height:100px}
 .wvSeriesCover{width:198px;height:297px}.wvSeriesRelated button{width:200px;margin-right:17px}
}

/* ===== Premium MSX: detalhes sem sobreposição/flash, elenco e Mais em ===== */
.wvMsxSeriesTrack #detailArt{background-color:#07080B;
 transition:opacity 180ms ease}
.wvMsxSeriesTrack #detailArt:after{background:
 linear-gradient(90deg,rgba(7,8,11,.97) 0%,rgba(7,8,11,.82) 42%,rgba(7,8,11,.28) 72%,rgba(7,8,11,.05) 100%),
 linear-gradient(0deg,#07080B 0%,rgba(7,8,11,.55) 34%,transparent 72%)}
.wvMsxSeriesTrack .wvSeriesHero{min-height:44vh;display:flex;flex-direction:column;
 justify-content:flex-end;padding-bottom:18px;box-sizing:border-box}
.wvMsxSeriesTrack #detailTitle{max-width:58vw;text-shadow:0 2px 14px rgba(0,0,0,.65)}
.wvMsxSeriesTrack #detailSynopsis{width:54vw;max-width:820px;font-size:2.05vh;
 line-height:1.5;max-height:4.5em;margin:10px 0 4px;color:#f2eef8;
 text-shadow:0 1px 8px rgba(0,0,0,.7)}
.wvMsxSeriesTrack .heroActions{flex-wrap:wrap;gap:10px;margin-top:16px;max-width:62vw}
.wvMsxSeriesTrack .heroActions button{min-height:48px;margin:0;padding:10px 20px;
 border-radius:999px;font-size:2vh;font-weight:800;white-space:nowrap;overflow:hidden}
.wvMsxSeriesTrack #detailPlay{min-width:150px}
.wvSeriesCast button{width:116px}
.wvSeriesCast .wvSeriesAvatar{width:86px;height:86px}
.wvSeriesCast .wvSeriesName{font-size:15px;font-weight:700}
.wvSeriesCast .wvSeriesCharacter{font-size:13px}
.wvSeriesCover{width:150px;height:225px;background:#14161f}
.wvSeriesRelated button{width:152px;background:transparent;border:0}
.wvSeriesRelated .wvSeriesName{box-sizing:border-box;height:calc(2*1.3em + 14px);
 padding:7px 2px;font-size:15px;line-height:1.3;white-space:normal;
 display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;
 overflow:hidden;text-overflow:ellipsis;overflow-wrap:break-word}
.wvSeriesCoverTitle{display:flex;align-items:center;justify-content:center;
 box-sizing:border-box;width:100%;height:100%;padding:14px;color:#cfd3e0;
 font-size:15px;font-weight:700;line-height:1.35;text-align:center;
 overflow:hidden;overflow-wrap:break-word}
.wvSeriesCast h2,.wvSeriesRelated h2{font-size:3vh;margin-bottom:8px}
body.wvMsxSeries [data-series-focus=true]{outline:4px solid #fff!important;outline-offset:2px}
@media(min-width:1600px) and (min-height:870px){
 .wvSeriesCover{width:198px;height:297px}.wvSeriesRelated button{width:200px}
 .wvSeriesCast button{width:149px}.wvSeriesCast .wvSeriesAvatar{width:104px;height:104px}
}
@media(max-height:620px){
 /* Preserve the compact cast rail on 540p/legacy projectors. The premium
    base styles above otherwise override the earlier compact dimensions. */
 .wvSeriesCast button{width:90px;margin-right:9px}
 .wvSeriesCast .wvSeriesAvatar{width:64px;height:64px}
 .wvSeriesCast .wvSeriesName{font-size:13px}
 .wvSeriesCast .wvSeriesCharacter{font-size:11px}
 .wvMsxSeriesTrack .wvSeriesHero{min-height:40vh}
 .wvMsxSeriesTrack #detailSynopsis{font-size:14px}
 .wvMsxSeriesTrack .heroActions button{min-height:40px;font-size:14px}
 .wvSeriesCover{width:110px;height:165px}.wvSeriesRelated button{width:112px}
}
"""
JS = r"""
var wvMsxSeriesState=null,wvMsxSeriesReturn=null,wvMsxSeriesTrail=[],wvMsxSeriesNested=false,wvMsxSeriesReopen=null,wvMsxSeriesPlayed=null;
function wvSeriesIndexTitle(value){
 var title=String(value||'').trim();
 return title.replace(/^(?:(?:#\s*\d{1,4}|\[\d{1,4}\])\s*(?:[·|:-]\s*|\s+)|0\d{2,3}\.\s+|\d{1,4}\)\s+|(\d{1,4})\s+[·|:-]\s+(?=\1\b))/,'')||title
}
function wvSeriesTitle(value){
 var part=wvMsxM3uSeriesTitle(value);
 return homeTitle(part?part.title:wvSeriesIndexTitle(value));
}
function wvSeriesDetached(s){return s&&s.scope===wvMovieScope()}
function wvSeriesFocusRoot(s){
 try{s.root.focus({preventScroll:true})}catch(e){s.root.focus()}
 s.port.scrollTop=0;s.port.scrollLeft=0
}
function wvSeriesRetain(s,keepMounted){
 var copy={scope:s.scope,item:s.item,savedY:s.savedY,returnId:s.returnId,meta:s.meta,metaDone:s.metaDone,rows:s.rows,y:s.y,nodeId:s.node&&s.node.id,
  opener:s.opener,selected:s.selected,mode:s.track.classList.contains('wvSeriesActorMode')?'actor':
    s.track.classList.contains('wvSeriesEpisodeMode')?'episode':'', sections:[]};
 Array.prototype.forEach.call(s.track.querySelectorAll('.wvSeriesCast,.wvSeriesRelatedRoot,.wvSeriesActorsResult,.wvM3uSeriesSection'),function(node){
  copy.sections.push(node);if(!keepMounted)node.parentNode.removeChild(node)
 });
 return copy
}
function wvSeriesReopen(row){
 if(!wvSeriesDetached(row))return false;
 wvMsxSeriesReopen=row;details(row.item);return true
}
function wvSeriesLaterIcon(saved){
 var ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 svg.setAttribute('class','wvSeriesLaterIcon');svg.setAttribute('viewBox','0 0 24 24');
 svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
 path.setAttribute('d','M6 3h12v18l-6-4-6 4z');path.setAttribute('stroke','currentColor');
 path.setAttribute('stroke-width','2');path.setAttribute('stroke-linejoin','round');
 path.setAttribute('fill',saved?'currentColor':'none');svg.appendChild(path);return svg
}
function wvSeriesButtonState(s){
 var later=$('detailLater'),fav=$('detailFav'),saved=laterHas(s.item);
 if(!later.firstChild||s.laterSaved!==saved){later.textContent='';later.appendChild(wvSeriesLaterIcon(saved));s.laterSaved=saved}
 later.setAttribute('aria-label',saved?'Remover de Assistir mais tarde':'Assistir mais tarde');
 later.title=later.getAttribute('aria-label');later.setAttribute('aria-pressed',String(saved));
 fav.textContent=favorite(s.item)?'★ Favoritado':'☆ Favoritar';fav.setAttribute('aria-pressed',String(favorite(s.item)))
}
function wvSeriesRefresh(s){
 if(wvMsxSeriesState!==s)return;
 var m=s.meta||{},i=s.item,bar=s.track.querySelector('.wvSeriesMeta'),
  year=homeYear(m.year||i.year||i.releaseDate)||((/\(((?:19|20)\d{2})\)/.exec(i.name)||[])[1]||''),
  count=Number(m.seasons||i.seasons||(s.rows&&Object.keys(s.rows).length)||0),
  rating=Number(m.rating||i.rating||0),cert=String(m.certification||i.certification||'').trim().toUpperCase(),
  genres=Array.isArray(m.genres)?m.genres.join(', '):i.genre||'',title=wvSeriesTitle(m.title||i.name);
 bar.textContent='';bar.appendChild(el('span','wvSeriesPill','SÉRIE'));
 if(year)bar.appendChild(el('span','',year));
 if(genres)bar.appendChild(el('span','wvSeriesGenre',genres));
 if(count>0)bar.appendChild(el('span','',count+(count===1?' temporada':' temporadas')));
 if(/^(?:L|10|12|14|16|18)$/.test(cert)){
  var badge=el('span','wvSeriesCert',cert);badge.setAttribute('data-rating',cert);badge.title='Classificação indicativa: '+cert;bar.appendChild(badge)
 }
 if(rating>0&&rating<=10)bar.appendChild(el('span','wvSeriesRating','★ '+rating.toFixed(1).replace('.',',')));
 $('detailTitle').textContent=title.replace(/\s*[([](?:19|20)\d{2}[)\]]\s*$/,'');
 var backdrop=homeArtSize(m.backdrop||homeSnapshotSafeArt(i,'backdrop'),'backdrop');
 if(backdrop&&s._wvBackdrop!==backdrop){
  s._wvBackdrop=backdrop;
  var preload=new Image();
  preload.onload=function(){
   if(wvMsxSeriesState===s&&s._wvBackdrop===backdrop)
    $('detailArt').style.backgroundImage='url('+JSON.stringify(backdrop)+')'
  };
  preload.onerror=function(){
   if(wvMsxSeriesState===s&&s._wvBackdrop===backdrop){s._wvBackdrop='';$('detailArt').style.backgroundImage=''}
  };
  preload.src=backdrop
 }else if(!backdrop){s._wvBackdrop='';$('detailArt').style.backgroundImage=''}
 $('detailSynopsis').textContent=m.overview||i.plot||i.synopsis||'';
 wvSeriesButtonState(s);wvMsxSeriesMeasure()
}
function wvSeriesInitials(name){
 var words=wvSeriesTitle(name).replace(/\[[^\]]*\]|\([^)]*\)/g,' ').replace(/\b(?:4K|UHD|FHD|HDR10|HDR|HEVC|H265|2160p|1080p)\b/gi,' ')
  .replace(/[^A-Za-zÀ-ÖØ-öø-ÿ ]/g,' ').trim().split(/\s+/);
 return words.slice(0,2).map(function(word){return word.charAt(0)}).join('').toUpperCase()||'S'
}
function wvSeriesImage(box,urls,row){
 if(!urls.length&&!row)return;
 var img=el('img'),index=0,attempted=false;img.alt='';img.setAttribute('referrerpolicy','no-referrer');
 box.classList.add('wvSeriesMediaLoading');
 img.onload=function(){box.classList.remove('wvSeriesMediaLoading');box.classList.add('wvSeriesMediaLoaded')};
 function missing(){box.classList.remove('wvSeriesMediaLoading');if(img.parentNode)img.parentNode.removeChild(img)}
 function fallback(){
  if(!row||attempted){missing();return}attempted=true;
  wvCatalogPosterFallback(row,img).then(function(src){if(src&&urls.indexOf(src)<0&&img.isConnected)img.src=src;else missing()},missing)
 }
 img.onerror=function(){index++;if(urls[index])img.src=urls[index];else fallback()};
 box.appendChild(img);if(urls.length)img.src=urls[0];else Promise.resolve().then(fallback)
}
function wvSeriesRail(section){
 var rail=el('div','wvSeriesRail'),track=el('div','wvSeriesRailTrack');
 track._wvShift=0;rail.appendChild(track);section.appendChild(rail);return track
}
function wvSeriesCards(section,rows,open){
 var track=wvSeriesRail(section);
 rows.forEach(function(row,index){
  var b=btn('',function(){open(row,b)}),cover=el('span','wvSeriesCover');
  cover.appendChild(el('span','wvSeriesInitials wvSeriesCoverTitle',wvSeriesTitle(row.name)));
  b.id='wvSeriesCard'+section.dataset.rail+index;b.setAttribute('aria-label',row.name);
  wvSeriesImage(cover,wvMoviePosters(row),row);b.appendChild(cover);b.appendChild(el('span','wvSeriesName',wvSeriesTitle(row.name)));
  track.appendChild(b)
 })
}
function wvSeriesRelated(s){
 var m=s.meta||{},root=el('div','wvSeriesRelatedRoot');
 [['category',m.related_category,'Mais em '+(m.category_name||s.item.group||'Séries')],
  ['year',m.related_year,'Lançados em '+m.year]].forEach(function(spec){
  var rows=(spec[1]||[]).filter(function(row){return row.kind==='series'&&row.version===rev&&(row.direct||row.seq)});
  if(!rows.length)return;
  var section=el('section','wvSeriesRelated');section.dataset.rail=spec[0];section.appendChild(el('h2','',spec[2]));
  wvSeriesCards(section,rows,function(row,b){
   var current=wvMsxSeriesState;if(!current||current.item!==s.item)return;
   current.node=b;if(wvMsxSeriesTrail.length>=12)wvMsxSeriesTrail.shift();
   wvMsxSeriesTrail.push(wvSeriesRetain(current));seriesCloseInternal();wvMsxSeriesNested=true;
   details(Object.assign({},row,{_wvSeriesLookup:row.series_episode_name||row.name}));
   if(wvMsxSeriesState){wvMsxSeriesState.opener=current.opener;detailReturn=current.opener}
  });
  root.appendChild(section)
 });
 if(root.firstChild)s.track.querySelector('.detailBody').appendChild(root)
}
function seriesCloseInternal(){show('detail',false);detailReturn=null}
function wvSeriesExit(){
 var s=wvMsxSeriesState;if(!s)return false;
 wvMsxSeriesPlayed=null;
 if(s.track.classList.contains('wvSeriesActorMode')||s.track.classList.contains('wvSeriesEpisodeMode')){
  wvSeriesReturnHero(s);return true
 }
 if(wvMsxSeriesTrail.length){playSerial++;seriesCloseInternal();if(wvSeriesReopen(wvMsxSeriesTrail.pop()))return true}
 return false
}
function wvSeriesReturnHero(s){
 var actor=s.track.querySelector('.wvSeriesActorsResult'),episode=s.track.querySelector('.wvM3uSeriesSection');
 if(actor)actor.parentNode.removeChild(actor);
 if(episode)episode.parentNode.removeChild(episode);
 s.track.classList.remove('wvSeriesActorMode');s.track.classList.remove('wvSeriesEpisodeMode');
 s.root.classList.remove('wvSeriesEpisodesOpen');
 s.y=s.savedY||0;s.track.style.transform=s.track.style.webkitTransform='translate3d(0,'+(-s.y)+'px,0)';
 s.node=document.getElementById(s.returnId||'detailPlay');wvMsxSeriesMeasure()
}
function wvSeriesPlayingBack(item){
 var row=wvMsxSeriesPlayed;wvMsxSeriesPlayed=null;
 if(!wvSeriesDetached(row)||!item||resumeKey(item)!==row.playKey)return false;
 if(wvMsxSeriesState&&wvMsxSeriesState.item===row.item&&!$('detail').classList.contains('hidden')){
  wvSeriesFocusRoot(wvMsxSeriesState);wvMsxSeriesMeasure();return true
 }
 return wvSeriesReopen(row)
}

function wvMsxSeriesAllowed(i){
 return wvMsxHtmlOnly&&wvMovieEnabled()&&i&&i.kind==='series';
}
function wvMsxSeriesMeasure(){
 var s=wvMsxSeriesState;if(!s||s.root.classList.contains('hidden'))return;
 Array.prototype.forEach.call(s.root.querySelectorAll('[data-series-focus]'),function(b){b.removeAttribute('data-series-focus')});
 s.nodes=Array.prototype.slice.call(s.root.querySelectorAll('button')).filter(function(b){
  if(!b.hasAttribute('data-wv-series-tab')){
   b.setAttribute('data-wv-series-tab',b.getAttribute('tabindex')||'');b.tabIndex=-1
  }
  return !b.disabled&&!b.hidden&&b.offsetWidth>0&&b.offsetHeight>0
 });
 var saved=s.node, pr=s.port.getBoundingClientRect(),box=s.root.getBoundingClientRect();
 s.box=s.nodes.map(function(b){
  var br=b.getBoundingClientRect(),rail=b.parentNode.classList.contains('wvSeriesRailTrack')?b.parentNode:null,
      view=rail&&rail.parentNode.getBoundingClientRect(),offset=rail?rail._wvShift||0:0;
  return {x:br.left+offset,y:br.top+(s.port.contains(b)?s.y:0),port:s.port.contains(b),
          rail:rail,left:br.left+offset-(view?view.left:box.left),right:br.right+offset-(view?view.left:box.left),
          width:view?view.width:box.width,bottom:br.bottom-pr.top+s.y,top:br.top-pr.top+s.y}
 });
 // The root is the actual clipping viewport, even on legacy engines
 // that grow the inner flex port to its content height.
 s.h=Math.max(0,Math.min(s.port.clientHeight,box.bottom-pr.top));s.max=Math.max(0,s.track.scrollHeight-s.h);
 wvMsxSeriesFocus(Math.max(0,s.nodes.indexOf(saved||$('detailPlay'))));
}
function wvMsxSeriesFocus(index){
 var s=wvMsxSeriesState;if(!s||!s.nodes||!s.nodes[index])return;
 var b=s.nodes[index],r=s.box[index],y=s.y;
 if(s.node)s.node.removeAttribute('data-series-focus');
 s.node=b;s.index=index;b.setAttribute('data-series-focus','true');
 s.root.setAttribute('aria-activedescendant',b.id||(b.id='wvSeriesFocus'+index));
 if(r.rail){
  var rail=r.rail,shift=rail._wvShift||0;
  if(r.right>shift+r.width-8)shift=r.right-r.width+8;
  if(r.left<shift+8)shift=r.left-8;
  rail._wvShift=Math.max(0,shift);
  rail.style.transform=rail.style.webkitTransform='translate3d('+(-rail._wvShift)+'px,0,0)'
 }
 if(r.port){if(r.bottom>y+s.h-12)y=r.bottom-s.h+12;if(r.top<y+12)y=r.top-12}
 else y=0;
 s.y=Math.max(0,Math.min(s.max,y));s.track.style.transform='translate3d(0,'+(-s.y)+'px,0)';
 s.track.style.webkitTransform=s.track.style.transform;
}
function wvMsxSeriesKey(e){
 var s=wvMsxSeriesState;if(!s||s.root.classList.contains('hidden')||playing||!s.node)return false;
 var k=normalizedRemoteKey(e);
 if(k==='Enter'){if(!e.repeat){var control=s.node;requestAnimationFrame(function(){if(wvMsxSeriesState===s&&s.node===control&&document.documentElement.contains(control))control.click()})}return true}
 if(!/^Arrow(Up|Down|Left|Right)$/.test(k))return false;
 var here=s.box[s.index],best=-1,score=Infinity,horizontal=k==='ArrowLeft'||k==='ArrowRight';
 var sign=k==='ArrowLeft'||k==='ArrowUp'?-1:1;
 s.box.forEach(function(r,index){
  var dx=r.x-(r.rail?r.rail._wvShift||0:0)-here.x+(here.rail?here.rail._wvShift||0:0),dy=r.y-here.y,primary=(horizontal?dx:dy)*sign,secondary=Math.abs(horizontal?dy:dx);
  if(primary<5||horizontal&&(secondary>22||r.rail!==here.rail))return;
  var d=primary+secondary*4;if(d<score){score=d;best=index}
 });
 if(best>=0)wvMsxSeriesFocus(best);return true;
}
function wvSeriesNoPointerFocus(e){
 var node=e.target;
 while(node&&node!==e.currentTarget){if(node.tagName==='BUTTON'){e.preventDefault();return}node=node.parentNode}
}
function wvSeriesLockedScroll(e){e.target.scrollTop=0;e.target.scrollLeft=0}
function wvMsxSeriesClear(){
 var s=wvMsxSeriesState;if(!s)return;
 if(s.node)s.node.removeAttribute('data-series-focus');
 s.root.classList.remove('wvSeriesEpisodesOpen');s.root.removeAttribute('aria-activedescendant');
 s.root.removeAttribute('tabindex');s.root.removeEventListener('mousedown',wvSeriesNoPointerFocus);
 Array.prototype.forEach.call(s.root.querySelectorAll('[data-wv-series-tab]'),function(b){
  var prior=b.getAttribute('data-wv-series-tab');
  if(prior)b.setAttribute('tabindex',prior);else b.removeAttribute('tabindex');
  b.removeAttribute('data-wv-series-tab')
 });
 s.port.removeEventListener('scroll',wvSeriesLockedScroll);
 var hero=s.track.querySelector('.wvSeriesHero'),body=s.track.querySelector('.detailBody');
 Array.prototype.forEach.call(hero.querySelectorAll('.wvSeriesMeta,.wvM3uSeriesToggle'),function(node){node.parentNode.removeChild(node)});
 hero.parentNode.removeChild(hero);body.textContent='';
 while(hero.firstChild)body.appendChild(hero.firstChild);
 $('detailLater').textContent='';$('detailLater').removeAttribute('aria-label');$('detailLater').removeAttribute('aria-pressed');$('detailLater').removeAttribute('title');
 $('detailFav').removeAttribute('aria-pressed');
 while(s.track.firstChild)s.port.insertBefore(s.track.firstChild,s.track);
 s.port.removeChild(s.track);
 document.body.classList.remove('wvMsxSeries');wvMsxSeriesState=null
}
function wvMsxSeriesStart(i){
 if(!wvMsxSeriesAllowed(i))return false;
 var root=$('detail'),port=root.querySelector('.wvSeriesDetailPort'),body=root.querySelector('.detailBody');
 if(!port||!body)return false;
 var old=wvMsxSeriesReopen;wvMsxSeriesReopen=null;
 if(!old&&!wvMsxSeriesNested)wvMsxSeriesTrail=[];
 wvMsxSeriesNested=false;
 var track=el('div','wvMsxSeriesTrack'),hero=el('div','wvSeriesHero'),meta=el('div','wvSeriesMeta');
 while(port.firstChild)track.appendChild(port.firstChild);
 port.appendChild(track);
 while(body.firstChild)hero.appendChild(body.firstChild);
 body.appendChild(hero);hero.insertBefore(meta,hero.firstChild);
 document.body.classList.add('wvMsxSeries');root.tabIndex=-1;root.addEventListener('mousedown',wvSeriesNoPointerFocus);
 port.addEventListener('scroll',wvSeriesLockedScroll);
 $('detailClose').textContent='‹';
 var s=wvMsxSeriesState={root:root,port:port,track:track,item:i,scope:wvMovieScope(),y:0,
  opener:detailReturn,rows:null,meta:null,metaDone:false};
 var options=btn('Ver temporadas',function(){wvSeriesEpisodesView(wvMsxSeriesState)},'wvM3uSeriesToggle');
 options.id='wvSeriesSeasons';
 if(i.direct||wvIndexedSeries(i))$('detailPlay').parentNode.appendChild(options);
 s.playLabel=function(){var item=wvSeriesBest(s);$('detailPlay').textContent=item&&item.position?'▶ Continuar':'▶ Assistir'};
 if(old&&wvSeriesDetached(old)){
  s.opener=old.opener;detailReturn=s.opener;
  s.rows=old.rows;s.selected=old.selected;s.meta=old.meta;s.metaDone=old.metaDone;s.y=old.y||0;
  s.savedY=old.savedY;s.returnId=old.returnId;
  old.sections.forEach(function(node){body.appendChild(node)});
  if(old.mode)track.classList.add(old.mode==='actor'?'wvSeriesActorMode':'wvSeriesEpisodeMode');
  if(old.mode==='episode')root.classList.add('wvSeriesEpisodesOpen');
  track.style.transform=track.style.webkitTransform='translate3d(0,'+(-s.y)+'px,0)';
  s.node=document.getElementById(old.nodeId)
 }
 wvSeriesFocusRoot(s);wvSeriesRefresh(s);s.playLabel();
 if(!s.metaDone)wvMsxSeriesMetadata(i);
 // Discover the episode list only when it is requested. Existing progress
 // is available instantly; no blocking provider call during first paint.
 return true
}
function wvSeriesBest(s){
 var history=readResume(),recent=readRecent(),latest=null,complete=null;
 function matches(e){
  if(!e||e.version!==s.item.version)return false;
  if(s.item.direct&&String(e.category)!==String(s.item.category))return false;
  if(s.item.direct)return e.kind==='episode'&&String(e.series_id)===String(s.item.id);
  if(e.seq===s.item.seq)return true;
  var a=wvMsxM3uSeriesTitle(e.name),b=wvMsxM3uSeriesTitle(s.item._wvSeriesLookup||s.item.name);
  if(String(e.category)===String(s.item.category)&&e.kind==='series'&&a&&b&&a.key===b.key)return true;
  return !!(e.kind==='series'&&s.rows&&Object.keys(s.rows).some(function(season){
   return s.rows[season].some(function(row){return row.seq===e.seq})
  }))
 }
 Object.keys(history).forEach(function(k){var e=history[k];if(matches(e)&&e.position>=10&&e.position<e.duration&&(!latest||e.updated>latest.updated))latest=e});
 Object.keys(recent).forEach(function(k){var e=recent[k];if(matches(e)&&e.completed&&(!complete||e.updated>complete.updated))complete=e});
 if(latest&&(!complete||latest.updated>=complete.updated))return latest;
 if(!s.rows)return null;
 var ordered=[];Object.keys(s.rows).sort(function(a,b){return Number(a)-Number(b)}).forEach(function(n){ordered=ordered.concat(s.rows[n])});
 if(complete){
  for(var index=0;index<ordered.length;index++){
   var e=ordered[index],part=wvMsxM3uSeriesTitle(complete.name);
   var sameSlot=!s.item.direct&&part&&Number(e.season)===part.season&&Number(e.episode)===part.episode;
   if(resumeKey(e)===resumeKey(complete)||sameSlot)return ordered[index+1]||ordered[0]
  }
 }
 return ordered[0]||null
}
function wvSeriesPlayEpisode(s,episode){
 if(wvMsxSeriesState!==s||!wvSeriesDetached(s)||!episode)return;
 var upcoming=readResume()[resumeKey(episode)]||episode;
 // Keep live DOM through playback without stripping state on a failed request.
 wvMsxSeriesPlayed=wvSeriesRetain(s,true);wvMsxSeriesPlayed.playKey=resumeKey(episode);
 if(upcoming.position>=10&&upcoming.position<upcoming.duration)resumeItem(upcoming);else play(episode)
}
function wvSeriesPlayPrimary(s){
 if(!s||s.loadingPlay)return;
 var best=wvSeriesBest(s);
 if(best){wvSeriesPlayEpisode(s,best);return}
 if(!s.item.direct&&!wvIndexedSeries(s.item)){wvSeriesPlayEpisode(s,s.item);return}
 s.loadingPlay=true;detailPlaybackStatus('Preparando episódios…');
 wvSeriesFetchEpisodes(s).then(function(){
  if(wvMsxSeriesState!==s)return;
  s.loadingPlay=false;var episode=wvSeriesBest(s);
  if(episode||!s.item.direct)wvSeriesPlayEpisode(s,episode||s.item);else detailPlaybackStatus('Nenhum episódio está disponível.')
 }).catch(function(){
  s.loadingPlay=false;if(wvMsxSeriesState===s)detailPlaybackStatus('Não foi possível carregar os episódios. Tente novamente.')
 })
}
var wvSeriesEpisodeCode=/[\s._·:|\-]+(?:[ST](\d{1,3})\s*[EX](\d{1,3})|(\d{1,3})x(\d{1,3}))(?=$|[\s._·:|\-])/i;
function wvSeriesKey(value){
 var key=String(value||'').toLowerCase().replace(/[.\-_]+/g,' ').replace(/\s+/g,' ').trim();
 return key.normalize?key.normalize('NFD').replace(/[\u0300-\u036f]/g,''):key
}
function wvMsxM3uSeriesTitle(value){
 var name=String(value||'').trim(),m=wvSeriesEpisodeCode.exec(name),
     prefix=m&&name.slice(0,m.index),title,lookup,episode;
 if(!m||!prefix)return null;
 lookup=prefix.replace(/[\s.·:|\-_]+$/,'');title=wvSeriesIndexTitle(lookup);
 episode=Number(m[2]||m[4]);
 if(!title||episode<=0)return null;
 return {title:title,key:wvSeriesKey(title),season:Number(m[1]||m[3]),episode:episode,
     episode_title:name.slice(m.index+m[0].length).replace(/^[\s.·:|\-_]+/,'')}
}
var wvSeriesEpisodeLead=/^\s*(?:(?:[ST]\d{1,3}\s*[EX]\d{1,3}|\d{1,3}x\d{1,3}|(?:epis[oó]dio\s*|E)\d{1,3})(?=$|[\s.·:|\-_])[\s.·:|\-_]*)+/i;
function wvSeriesEpisode(raw,seriesName,number){
 var title=String(raw.name||'').trim(), code,part=wvMsxM3uSeriesTitle(title.replace(wvSeriesEpisodeLead,'')),
     season=raw.season,episode=raw.episode;
 if(!/^\d{1,3}$/.test(String(season)))season=part?part.season:1;
 if(!episode||!/^\d{1,3}$/.test(String(episode))||Number(episode)<=0)episode=part&&part.episode||number;
 if(part&&(!part.title||wvSeriesKey(part.title)===wvSeriesKey(seriesName)||!raw.direct))title=part.episode_title;
 title=title.replace(wvSeriesEpisodeLead,'');
 code=Number(episode);
 if(/^(?:epis[oó]dio|[\[\s]*(?:4K|UHD|FHD|HD|HDR10|HDR|2160p|1080p)[\]\s]*)$/i.test(title))title='';
 return {series_title:seriesName,season_number:Number(season),episode_number:code,episode_title:title}
}
function wvSeriesEpisodeLabel(ep,number){
 var data=ep.episode_data||wvSeriesEpisode(ep,ep.seriesName,number);
 return 'E'+(data.episode_number<10?'0':'')+data.episode_number+(data.episode_title?' · '+data.episode_title:'')
}
function wvSeriesFetchEpisodes(s){
 if(s.rows)return Promise.resolve(s.rows);
 if(s.episodeRequest)return s.episodeRequest;
 var i=s.item,seasons=Object.create(null),seen=Object.create(null);
 function add(e){
  if(e.direct&&e.id){if(seen[e.id])return;seen[e.id]=true}
  var part=wvSeriesEpisode(e,e.seriesName,1),n=part.season_number,list=seasons[n]||(seasons[n]=[]);
  e.episode_data=wvSeriesEpisode(e,e.seriesName,list.length+1);
  list.push(e)
 }
 var request=i.direct?boundedCheck('xtream/resolve',{token:token,version:i.version,kind:'series',category:i.category,id:i.id},7000).then(function(resolved){
  if(!wvSeriesDetached(s)||wvMsxSeriesState!==s)return [];
  return boundedCheck('xtream/episodes',{token:token,version:i.version,item_token:resolved.token},7000)
 }).then(function(rows){
  (rows||[]).forEach(function(ep){add(Object.assign({},ep,{kind:'episode',direct:true,series_id:i.id,
    version:i.version,category:i.category,group:'Temporada '+ep.season,seriesName:wvSeriesTitle(i.name)}))});
  return seasons
 }):wvIndexedSeries(i)?wvIndexedSeriesEpisodes(i).then(function(rows){
  rows.forEach(function(e){
   e.episode_data={episode_number:Number(e.episode),episode_title:e.episode_title||e.name||''};
   (seasons[e.season]||(seasons[e.season]=[])).push(e)
  });
  return seasons
 }):Promise.resolve(seasons);
 s.episodeRequest=request.then(function(result){
  Object.keys(result).forEach(function(n){result[n].sort(function(a,b){return a.episode_data.episode_number-b.episode_data.episode_number})});
  s.rows=result;s.episodeRequest=null;
  if(wvMsxSeriesState===s){wvSeriesRefresh(s);s.playLabel()}
  return result
 },function(error){s.episodeRequest=null;throw error});
 return s.episodeRequest
}
function wvSeriesEpisodesView(s){
 if(!s)return;
 var section=el('section','wvM3uSeriesSection'),head=el('header','wvM3uSeriesSectionHead'),
     tabs=el('div','wvM3uSeriesTabs'),episodes=el('div','wvM3uSeriesEpisodes'),
     msg=el('p','caption','Consultando temporadas…'),slot=el('div');
 tabs.setAttribute('role','group');tabs.setAttribute('aria-label','Temporadas');
 var close=btn('‹ Voltar à ficha',function(){if(wvMsxSeriesState)wvSeriesReturnHero(wvMsxSeriesState)});
 close.id='wvSeriesEpisodeBack';head.appendChild(close);head.appendChild(el('h2','','Temporadas e episódios'));section.appendChild(head);
 section.appendChild(msg);section.appendChild(tabs);section.appendChild(episodes);section.appendChild(slot);
 s.returnId='wvSeriesSeasons';s.savedY=s.y;
 s.track.querySelector('.detailBody').appendChild(section);s.track.classList.add('wvSeriesEpisodeMode');s.root.classList.add('wvSeriesEpisodesOpen');s.node=close;s.y=0;s.track.style.transform=s.track.style.webkitTransform='';wvMsxSeriesMeasure();
 function draw(n,start){
  var current=wvMsxSeriesState;if(!current||current.item!==s.item||!current.rows)return;
  current.selected=n;episodes.textContent='';slot.textContent='';
  Array.prototype.forEach.call(tabs.children,function(b){b.setAttribute('aria-pressed',String(n===b.dataset.season))});
  var list=current.rows[n];
  list.slice(start,start+40).forEach(function(ep,index){
   var b=btn(wvSeriesEpisodeLabel(ep,start+index+1),function(){
    var state=wvMsxSeriesState;if(state&&state.item===s.item){state.node=b;wvSeriesPlayEpisode(state,ep)}
   });
   b.id='wvSeriesEpisode'+n+'_'+(start+index);episodes.appendChild(b)
  });
  if(start>0)slot.appendChild(btn('Episódios anteriores',function(){draw(n,start-40);focusPart()}));
  if(list.length>start+40)slot.appendChild(btn('Mais episódios',function(){draw(n,start+40);focusPart()}));
  function focusPart(){current.node=episodes.firstChild;wvMsxSeriesMeasure()}
  wvMsxSeriesMeasure()
 }
 wvSeriesFetchEpisodes(s).then(function(){
  if(wvMsxSeriesState!==s||!section.parentNode)return;
  var keys=Object.keys(s.rows).sort(function(a,b){return Number(a)-Number(b)});
  msg.textContent=keys.length?keys.length+(keys.length===1?' temporada':' temporadas'):'Nenhum episódio está disponível.';
  keys.forEach(function(k){var b=btn('Temporada '+k,function(){
   var current=wvMsxSeriesState;if(current&&current.item===s.item){current.node=b;draw(k,0)}
  });b.dataset.season=k;b.id='wvSeriesSeason'+k;tabs.appendChild(b)});
  if(keys.length)draw(s.rows[s.selected]?s.selected:keys[0],0);else wvMsxSeriesMeasure()
 }).catch(function(){if(wvMsxSeriesState===s&&section.parentNode)msg.textContent='Não foi possível carregar as temporadas. Volte e tente novamente.'})
}
function wvMsxSeriesQuery(i,actor){
 var data={token:token,version:rev};
 if(i.direct){data.category=String(i.category);data.id=String(i.id)}else data.seq=i.seq;
 if(actor){data.actor_name=actor.name;if(actor.tmdb_person_id)data.actor=actor.tmdb_person_id}
 return boundedCheck('msx/series/details',data,6500)
}
function wvMsxSeriesActor(i,person,button){
 var s=wvMsxSeriesState;if(!s||s.item!==i)return;
 var block=el('section','wvSeriesActorsResult'),msg=el('p','caption','Consultando a lista…');
 var close=btn('‹ Voltar ao elenco',function(){if(wvMsxSeriesState)wvSeriesReturnHero(wvMsxSeriesState)});
 close.id='wvSeriesActorBack';
 block.appendChild(close);block.appendChild(el('h3','',person.name+' · Filmes na lista'));block.appendChild(msg);
 s.track.querySelector('.detailBody').appendChild(block);s.track.classList.add('wvSeriesActorMode');
 s.returnId=button.id;s.savedY=s.y;s.node=close;wvMsxSeriesMeasure();
 wvMsxSeriesQuery(i,person).then(function(d){
  if(wvMsxSeriesState!==s||!block.parentNode)return;
  var rows=(d.actor_results||[]).map(wvMovieResolveCard).filter(Boolean);
  var section=el('section','wvSeriesRelated');section.dataset.rail='actor';block.appendChild(section);
  wvSeriesCards(section,rows,function(item,b){
   var current=wvMsxSeriesState;if(!current||current.item!==i)return;
   current.node=b;wvMsxSeriesReturn=wvSeriesRetain(current);
   wvMsxSeriesReturn.savedY=current.savedY;wvMsxSeriesReturn.returnId=current.returnId;
   seriesCloseInternal();details(item)
  });
  msg.textContent=rows.length?'':d.actor_search_state==='complete'?'Nenhum filme desta pessoa na lista.':'Busca de elenco incompleta no momento.';
  wvMsxSeriesMeasure()
 }).catch(function(){if(wvMsxSeriesState===s&&block.parentNode)msg.textContent='Não foi possível consultar o elenco no momento.'})
}
function wvMsxSeriesMetadata(i){
 var state=wvMsxSeriesState;
 if(!state||state.item!==i)return;
 function valid(){return wvMsxSeriesState===state&&wvSeriesDetached(state)&&!state.root.classList.contains('hidden')}
 if(!i.direct&&!i.seq){state.metaDone=true;wvSeriesRefresh(state);return}
 wvMsxSeriesQuery(i,null).then(function(meta){
  if(!valid())return;
  state.meta=meta;state.metaDone=true;
  var cast=el('section','wvSeriesCast');cast.appendChild(el('h2','','Elenco'));var cards=wvSeriesRail(cast);
  (meta.cast||[]).slice(0,16).forEach(function(person,index){
   var b=btn('',function(){wvMsxSeriesActor(i,person,b)}),avatar=el('span','wvSeriesAvatar');
   avatar.appendChild(el('span','wvSeriesInitials',wvSeriesInitials(person.name)));
   b.setAttribute('aria-label',person.name+(person.character?' · '+person.character:''));b.id='wvSeriesCast'+index;
   avatar.setAttribute('aria-hidden','true');wvSeriesImage(avatar,[homeArtSize(person.photo,'poster')].filter(Boolean));
   b.appendChild(avatar);b.appendChild(el('span','wvSeriesName',person.name));b.appendChild(el('span','wvSeriesCharacter',person.character||''));
   b.dataset.actor=person.name;cards.appendChild(b)
  });
  if(cards.firstChild)state.track.querySelector('.detailBody').appendChild(cast);
  wvSeriesRelated(state);wvSeriesRefresh(state)
 }).catch(function(){if(valid()){state.metaDone=false;$('detailSynopsis').textContent=i.plot||'Não foi possível consultar a sinopse.'}})
}
function wvMsxSeriesRestore(){
 var back=wvMsxSeriesReturn;wvMsxSeriesReturn=null;return back?wvSeriesReopen(back):false
}
window.addEventListener('resize',function(){if(wvMsxSeriesState)requestAnimationFrame(wvMsxSeriesMeasure)});
"""

def apply(html):
    """Apply to the copy served exclusively through the MSX entry."""
    patches = (
        ('</head>', '<style>'+CSS+'</style></head>'),
        ('var detailReturn=null,episodeOrigin=null;', JS+'\nvar detailReturn=null,episodeOrigin=null;'),
        ("function show(id,on){", "function show(id,on){if(id==='detail'&&!on)wvMsxSeriesClear();"),
        ("show('detail',true);$('detailPlay').focus();if(i.direct", "show('detail',true);if(wvMsxSeriesStart(i))return;$('detailPlay').focus();if(i.direct"),
        ("wvMovieReset();show('detail',false);detailReturn=null;\n if(msxVodRestoreDetail(target))", "wvMovieReset();show('detail',false);detailReturn=null;\n if(wvMsxSeriesRestore())return true;\n if(msxVodRestoreDetail(target))"),
        ("$('detailPlay').onclick=function(){if(chosen)", "$('detailPlay').onclick=function(){if(wvMsxSeriesState){wvSeriesPlayPrimary(wvMsxSeriesState);return}if(chosen)"),
        ("$('detailLater').onclick=function(){if(chosen", "$('detailLater').onclick=function(){if(wvMsxSeriesState){var s=wvMsxSeriesState;if(laterToggle(s.item,false))wvSeriesButtonState(s);return}if(chosen"),
        ("$('detailFav').onclick=function(){if(chosen)", "$('detailFav').onclick=function(){if(wvMsxSeriesState){var s=wvMsxSeriesState;if(toggleFav(s.item)!==false)wvSeriesButtonState(s);return}if(chosen)"),
        # The base /tv layer also prepends a Back handler (PR #135).
        # Anchor on the assignment, not the mutable first statement.
        ("$('detailClose').onclick=function(){", "$('detailClose').onclick=function(){if(wvSeriesExit())return;wvMsxSeriesTrail=[];"),
        ("function cinemaBack(){", "function cinemaBack(){if(wvMsxSeriesState&&!playing){var state=wvMsxSeriesState;requestAnimationFrame(function(){if(wvMsxSeriesState===state)$('detailClose').click()});return}"),
        ("if(wvMovieKey(e))", "if(wvMsxSeriesKey(e)||wvMovieKey(e))"),
        ("if(origin.detail&&wvMovieFrame()", "if(origin.detail&&wvSeriesPlayingBack(chosen))return;\n if(origin.detail&&wvMovieFrame()"),
        ("if(chosen!==i||$('detail').classList.contains('hidden'))details(i);detailPlaybackStatus(playbackOpenMessage(e));",
         "if(wvSeriesPlayingBack(i)){detailPlaybackStatus(playbackOpenMessage(e));return}if(chosen!==i||$('detail').classList.contains('hidden'))details(i);detailPlaybackStatus(playbackOpenMessage(e));"),

        ("stop();show('catalog',active);if(wvMoviePlayerHome())", "stop();show('catalog',active);if(wvSeriesPlayingBack(item))return;if(wvMoviePlayerHome())"),
    )
    for old,new in patches:
        if old==new:
            continue
        if html.count(old)!=1 and old=="show('detail',true);$('detailPlay').focus();if(i.direct":
            old="show('detail',true);$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"
            # Cinema owns synopsis, geometry and virtual focus when it starts.
            # Only fall through to the shared source and parity UI on refusal.
            new="show('detail',true);if(wvMsxSeriesStart(i))return;$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"
        if html.count(old)!=1:
            raise ValueError('Series Cinema anchor changed: '+old[:90])
        html=html.replace(old,new,1)
    return html
