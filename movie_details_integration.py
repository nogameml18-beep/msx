"""Connect the cinematic film screen to the existing catalog and player."""
from movie_details_ui import HTML, SCRIPT, STYLE

ACTOR_CSS = r"""
#detail.wv-movie-mode{position:fixed;z-index:9100;padding:0;display:block;top:0;right:0;bottom:0;left:0;overflow:hidden;background:#080a12}
#detail.wv-movie-mode,#detail.wv-movie-mode #wvMovieDetails,#detail.wv-movie-mode #wvMovieActorSearch{
 background:#080a12!important;opacity:1!important;transition:none!important;animation:none!important}
#detail.wvMovieActorOpen #wvMovieDetails{display:none!important}
body.wvMovieDetailOpen .stage>.top,body.wvMovieDetailOpen #mobileNav{display:none!important}
body.wvMovieDetailOpen #catalog #content,body.wvMovieDetailOpen .side{visibility:hidden!important}
body.wvMovieDetailOpen{overflow:hidden}
#detail.wv-movie-mode.hidden,#detail.wv-movie-mode>.detailCinema,#wvMovieActorSearch[hidden]{display:none!important}
#detail.wv-movie-mode #wvMovieDetails{position:absolute}
body.wvMovieDetailOpen #wvMobileBack{display:none!important}
body.wv-mobile-portrait #wvMovieDetails .wvmdAction{min-height:48px}

@media(max-width:900px) and (orientation:portrait){
 body.wv-mobile-portrait #detail.wv-movie-mode:not(.hidden){top:0;bottom:0;padding:0}
 body.wv-mobile-portrait.wvMovieDetailOpen:not(.entry-mode):not(.wvMobileWatch) .stage>.top,
 body.wv-mobile-portrait.wvMovieDetailOpen:not(.entry-mode):not(.wvMobileWatch) #mobileNav{display:none!important}
}

/* Keep the legacy series route and its real Back action, only separate
   the chrome from the content that can scroll underneath it. */
#detail.wvSeriesDetail:not(.wv-movie-mode)>.detailCinema{display:flex!important;flex-direction:column;
 overflow:hidden!important;padding:0;min-height:0}
#detail.wvSeriesDetail .wvSeriesDetailTop{display:flex;align-items:center;flex:0 0 auto;
 min-height:56px;padding:6px 16px;background:#121120;border-bottom:1px solid #342841}
#detail.wvSeriesDetail .wvSeriesDetailTop button{min-width:48px;min-height:44px;padding:7px 12px}
#detail.wvSeriesDetail .wvSeriesDetailTop button:focus{outline:4px solid #fff;outline-offset:1px}
#detail.wvSeriesDetail .wvSeriesDetailPort{display:block;display:grid;grid-template-columns:minmax(0,34%) minmax(0,1fr);
 flex:0 1 auto;min-height:0;max-width:100%;overflow:auto;overscroll-behavior:contain;scroll-padding:12px}
#detail.wvSeriesDetail .wvSeriesDetailPort .detailBody{min-width:0}
body.wvSeriesDetailOpen #wvMobileBack{display:none!important}
@media(max-width:900px) and (orientation:portrait){
 body.wv-mobile-portrait #detail.wvSeriesDetail:not(.wv-movie-mode){grid-template-columns:minmax(0,1fr)}
 body.wv-mobile-portrait #detail.wvSeriesDetail:not(.wv-movie-mode)>.detailCinema{
   width:100%!important;max-width:100%!important;min-width:0;max-height:100%}
 body.wv-mobile-portrait #detail.wvSeriesDetail .wvSeriesDetailPort{display:block}
 body.wv-mobile-portrait #detail.wvSeriesDetail .wvSeriesDetailPort .detailArt{height:34vh;max-height:220px}
}
#wvMovieActorSearch{position:absolute;z-index:110;top:0;right:0;bottom:0;left:0;box-sizing:border-box;
 display:flex;flex-direction:column;align-items:flex-start;overflow:auto;padding:22px 5vw 6vh;color:#fff;outline:none}
#wvMovieActorSearch h2{margin:14px 0}
#wvMovieActorSearch input{width:100%;max-width:480px;min-height:44px;box-sizing:border-box;margin-bottom:12px}
#wvMovieActorSearch button{min-height:44px}
#wvMovieActorSearch button.wvActorFocused{outline:3px solid white;outline-offset:2px;border-radius:7px}
#wvMovieActorSearch button:focus-visible{outline:3px solid white;outline-offset:2px;border-radius:7px}
#wvMovieActorSearch .wvActorViewport{width:100%;flex:1 0 auto}
#wvMovieActorSearch.wvActorVirtual,.wvActorVirtual .wvActorViewport{overflow:hidden}
#wvMovieActorSearch.wvActorVirtual .wvActorViewport{flex:1 1 auto;min-height:0}
#wvMovieActorSearch .wvMovieActorGrid{display:flex;flex-wrap:wrap;align-items:flex-start;position:relative;padding:6px;box-sizing:border-box}
#wvMovieActorSearch .wvActorStatus{width:100%;margin:3px 0 10px}
#wvMovieActorSearch .wvMovieActorGrid .tile{flex:0 0 140px;width:140px;min-width:0;margin:0 12px 12px 0}
#wvMovieActorSearch .wvActorPoster{display:flex;align-items:center;justify-content:center;position:relative;
 flex:none;width:100%;height:210px;overflow:hidden;background:#252139;color:#ece2ff;font-size:28px;font-weight:800}
#wvMovieActorSearch .wvActorPoster img{display:block;position:absolute;top:0;left:0;width:100%;height:100%;
 object-fit:cover;visibility:visible;opacity:1;transition:none;animation:none}
#wvMovieActorSearch .wvActorInitials[hidden]{display:none}
#wvMovieActorSearch .tile strong{display:block;max-width:100%;text-overflow:ellipsis;overflow:hidden;white-space:nowrap;padding:7px}
@media(max-width:900px) and (orientation:portrait){
 #wvMovieActorSearch{padding:16px 16px 24px}
 #wvMovieActorSearch .wvMovieActorGrid .tile{flex:0 0 29%;width:29%;margin:0 3% 12px 0}
 #wvMovieActorSearch .wvActorPoster{height:145px}
}
"""

BRIDGE = r"""
/* BEGIN MOVIE DETAILS BRIDGE */
var wvMovieDeck=[],wvMovieUi=null,wvMovieInitial=null,wvMovieOldIds=[],wvMovieActorPanel=null;
var wvMovieCategoryPending=null,wvMovieFavoriteScope='',wvMovieFavoriteReadAt=0,
    wvMovieFavoriteEpoch=0,wvMovieFavoriteTouched=Object.create(null),wvMovieFavoriteQueue=Object.create(null);
function wvMovieEnabled(){
 return !/(?:Windows NT|Win32|Win64|Roku|VIDAA)/i.test(navigator.userAgent||'')&&
        !!(window.WvMovieDetails&&$('wvMovieDetails'));
}
function wvSeriesDetailLayout(item){
 var root=$('detail'),panel=root.querySelector('.detailCinema'),on=wvMovieEnabled()&&item&&item.kind==='series';
 if(!panel||!!on===root.classList.contains('wvSeriesDetail'))return;
 var close=$('detailClose');
 if(on){
  var art=$('detailArt'),body=panel.querySelector('.detailBody'),
      top=el('header','wvSeriesDetailTop'),port=el('div','wvSeriesDetailPort');
  close.textContent='‹ Voltar';close.setAttribute('aria-label','Voltar');
  top.appendChild(close);port.appendChild(art);port.appendChild(body);
  panel.appendChild(top);panel.appendChild(port);
  root.classList.add('wvSeriesDetail')
 }else{
  var scroll=panel.querySelector('.wvSeriesDetailPort'),header=panel.querySelector('.wvSeriesDetailTop');
  while(scroll.firstChild)panel.insertBefore(scroll.firstChild,scroll);
  panel.querySelector('.heroActions').appendChild(close);
  close.textContent='Fechar';close.removeAttribute('aria-label');
  panel.removeChild(header);panel.removeChild(scroll);
  root.classList.remove('wvSeriesDetail')
 }
}
function wvMovieScope(){return JSON.stringify([profileDevice,profileId,rev,token])}
function wvMovieFrame(){return wvMovieDeck&&wvMovieDeck[wvMovieDeck.length-1]||null}
function wvMovieScreen(){return !!(wvMovieFrame()&&!$('detail').classList.contains('hidden'))}
function wvMovieAllowed(i){return i&&i.kind==='movie'&&wvMovieEnabled()}
function wvMovieLookup(i){
 var r={token:token,version:rev,parental_filter:true};
 if(typeof wvParentalItem==='function'&&wvParentalItem(i))r.adult_category=true;
 if(i.direct){r.id=String(i.id);r.category=String(i.category==null?'':i.category)}
 else if(i.seq&&i.version)r.seq=i.seq;
 else if(wvNativeVodLegacy(i))r.legacy_index=i._wvLegacyIndex;
 else return null;
 return r
}
function wvMovieResolveCard(i){
 if(!i||i.kind!=='movie'||(i.version&&i.version!==rev))return null;
 if(i.direct||i.seq)return i;
 if(i._wvLegacyVersion!==rev||typeof i._wvLegacyIndex!=='number')return null;
 var local=items[i._wvLegacyIndex];
 return local&&local.kind==='movie'?local:null
}
function wvMoviePoster(url,kind){
 return homeArtSize(url,kind==='backdrop'?'backdrop':'poster')
}
function wvMoviePosters(row){
 var urls=homePosterOptions(row).map(function(value){return value.url});
 [row.cover,row.stream_icon,row.tmdb_poster].forEach(function(value){
  var source=wvMoviePoster(value,'poster');if(source&&urls.indexOf(source)<0)urls.push(source)
 });
 return urls
}
function wvMovieLocal(i){
 var title=homeTitle(i.name),suffix=/\(((?:18|19|20|21)\d{2})\)\s*$/.exec(title),
     remembered=i._wvBrowseDetails||{},year=homeYear(remembered.year||i.year||i.releaseDate||i.releasedate)||(suffix?suffix[1]:''),
     local={title:title,overview:remembered.plot||i.plot||i.synopsis||'',year:year,
       genres:remembered.genre||i.genre,duration:homeDuration(remembered.duration||i.duration),rating:remembered.rating||i.rating,
       category_name:i.group||i.category_name,category:i.category,backdrop:remembered.backdrop||i.snapshot_backdrop||i.backdrop};
 var source=remembered.cast||i.cast;
 if(typeof source==='string')local.cast=source.split(/[,;]+/).map(function(n){return {name:n.trim()}}).filter(function(n){return !!n.name}).slice(0,25);
 if(remembered.director||i.director)local.directors=[remembered.director||i.director];
 return local
}
function wvMovieResume(i){
 var r=readResume()[resumeKey(i)];
 return r&&!r.completed&&r.position>=10&&r.position<r.duration-5?r:null
}
function wvMovieViewOpts(f,focus){
 var resume=wvMovieResume(f.item);
 return {progress:resume,favorite:favorite(f.item),canLater:laterAllowed(f.item),
      later:laterHas(f.item),focusTarget:focus,mobile:wvIsMobile(),synopsisState:f.synopsisState,actorPosition:f.actorPosition,
      performance:document.body.classList.contains('perf-lite')}
}
function wvMovieShiftIds(){
 if(wvMovieOldIds.length)return;
 var legacy=$('detail').querySelector('.detailCinema');
 if(!legacy)return;
 Array.prototype.forEach.call(legacy.querySelectorAll('[id]'),function(node){
  wvMovieOldIds.push([node,node.id]);node.id='wvLegacyMovie_'+node.id
 })
}
function wvMovieUnshiftIds(){
 wvMovieOldIds.forEach(function(pair){pair[0].id=pair[1]});wvMovieOldIds=[]
}
function wvMovieEnsureUi(){
 if(wvMovieUi)return wvMovieUi;
 wvMovieUi=window.WvMovieDetails.create($('wvMovieDetails'),{
  image:wvMoviePoster,posters:wvMoviePosters,
  posterFallback:function(row,img){
   return typeof wvCatalogPosterFallback==='function'?wvCatalogPosterFallback(row,img):Promise.resolve('')
  },
  artworkValid:function(row){return !!(active&&row&&(!row.version||row.version===rev))},
  back:wvMovieBack,
  play:function(i){
   var f=wvMovieFrame(),r=wvMovieResume(i);
   if(f)f.focus=wvMovieUi.captureFocus();
   play(r?Object.assign({},i,{resumeAt:r.position}):i)
  },
  favorite:function(i){
   var f=wvMovieFrame();if(!f||f.item!==i)return;
   if(toggleFav(i)===false){
    wvMovieStatus('Não foi possível salvar neste aparelho.');return
   }
   wvMovieUi.patch(null,wvMovieViewOpts(f))
  },
  later:function(i){
   var f=wvMovieFrame();if(!f||f.item!==i)return;
   if(laterToggle(i,false))wvMovieUi.patch(null,wvMovieViewOpts(f));
   else wvMovieStatus('Não foi possível salvar em Assistir mais tarde.')
  },
  related:function(i){
   var row=wvMovieResolveCard(i),f=wvMovieFrame();
   if(!row||!f||itemKey(row)===itemKey(f.item))return;
   f.focus=wvMovieUi.captureFocus();wvMovieOpen(row,true)
  },
  actor:function(p){wvMovieOpenActor(p)},
  category:function(i){wvMovieOpenCategory(i)}
 });
 return wvMovieUi
}
function wvMovieStatus(message){
 var box=$('wvMoviePlaybackStatus');
 if(box){box.textContent=message||'';box.hidden=!message;return true}
 return false
}
function wvMovieRestoreFocus(control){
 if(!wvMovieScreen()||!wvMovieUi||wvMovieFrame().actor)return false;
 var root=$('wvMovieDetails');if(!wvIsMobile()&&document.activeElement!==root)tvFocusNoScroll(root);
 wvMovieUi.focusControl(control||'detailPlay');return true
}
function wvMovieHideActor(){
 if(wvMovieActorPanel){
  var frame=wvMovieActorPanel._wvActorFrame;
  if(frame&&frame.actorRequest&&wvMovieDeck.indexOf(frame)<0){frame.actorEpoch++;frame.actorRequest.abort();frame.actorRequest=null}
  wvMovieActorCancelImages(wvMovieActorPanel);
  window.removeEventListener('resize',wvMovieActorPanel._wvResizeActor);
  wvMovieActorPanel.remove();wvMovieActorPanel=null
 }
 $('detail').classList.remove('wvMovieActorOpen')
}
function wvMovieSuspend(){
 if(!wvMovieDeck||!wvMovieDeck.length)return;
 if(wvMovieUi)wvMovieUi.hide();wvMovieHideActor();wvMovieUnshiftIds();
 document.body.classList.remove('wvMovieDetailOpen');$('detail').classList.remove('wv-movie-mode');$('detail').setAttribute('aria-labelledby','detailTitle')
}
function wvMovieReset(){
 if(!wvMovieDeck||!wvMovieDeck.length)return;
 wvMovieSuspend();wvMovieDeck=[];wvMovieInitial=null
}
function wvMoviePresent(f,focus){
 if(!f||f.scope!==wvMovieScope()||!active)return false;
 wvMovieHideActor();wvMovieShiftIds();document.body.classList.add('wvMovieDetailOpen');$('detail').classList.add('wv-movie-mode');show('detail',true);
 if(f.actor){$('detail').setAttribute('aria-labelledby','wvMovieActorTitle');if(wvMovieUi)wvMovieUi.hide(true);wvMovieRenderActor(f);return true}
 $('detail').setAttribute('aria-labelledby','detailTitle');chosen=f.item;
 wvMovieEnsureUi().show(f.item,f.details,wvMovieViewOpts(f,focus||f.focus||'detailPlay'));
 return true
}
function wvMovieOpen(i,nested){
 if(!wvMovieAllowed(i))return false;
 var currentFrame=wvMovieFrame(),same=wvMovieScreen()&&currentFrame&&!currentFrame.actor&&itemKey(currentFrame.item)===itemKey(i);
 if(same){chosen=currentFrame.item;return true}
 if(!nested){
  wvMovieReset();var opener=homeLogicalFocus();
  msxVodRememberDetail(opener);detailReturn=opener;
  wvMovieInitial={opener:opener,key:opener&&opener.dataset&&opener.dataset.itemKey}
 }
 clearTimeout(focusDelay);playSerial++;
 // Bound history without losing the original catalog entry point.
 if(wvMovieDeck.length>=24)wvMovieDeck.splice(1,1);
 var r=wvMovieLookup(i),f={item:i,scope:wvMovieScope(),details:wvMovieLocal(i),focus:'detailPlay',
  synopsisState:r?'loading':'ready'};
 wvMovieDeck.push(f);
 wvMoviePresent(f);
 if(r)boundedCheck('movie/details',r,6500).then(function(info){
  if(!info||f.scope!==wvMovieScope()||wvMovieDeck.indexOf(f)<0)return;
  f.synopsisState='ready';
  Object.keys(info).forEach(function(k){
   var v=info[k];if(v!==undefined&&v!==null&&v!==''&&(!Array.isArray(v)||v.length))f.details[k]=v
  });
  return homeWhenQuiet().then(function(ok){
   if(ok&&f.scope===wvMovieScope()&&wvMovieFrame()===f&&wvMovieScreen()&&!playing)
    wvMovieUi.patch(f.details,wvMovieViewOpts(f))
  })
 }).catch(function(){
  f.synopsisState='failed'
 });
 return true
}
function wvMovieBack(){
 if(!wvMovieDeck||!wvMovieDeck.length)return false;
 playSerial++;
 if(wvMovieDeck.length>1){
  wvMovieDeck.pop();wvMoviePresent(wvMovieFrame());return true
 }
 var initial=wvMovieInitial,target=detailReturn||(initial&&initial.opener);
 wvMovieReset();show('detail',false);detailReturn=null;
 if(msxVodRestoreDetail(target))return true;
 if(!usableFocus(target)&&initial&&initial.key){
  target=Array.prototype.find.call($('catalog').querySelectorAll('[data-item-key]'),function(node){return node.dataset.itemKey===initial.key})
 }
 if(usableFocus(target))remoteFocus(target);else focusFirst($('catalog'));
 return true
}
function wvMoviePlayerHome(){
 var f=wvMovieFrame();
 // The usual first-level playback exit remains on its original catalog
 // card. A related-film/actor path still returns to that film's details.
 if(!f||f.actor||f.scope!==wvMovieScope()||wvMovieDeck.length<2){wvMovieReset();return false}
 return wvMoviePresent(f)
}
function wvMovieOpenActor(person){
 var parent=wvMovieFrame();
 if(!parent||parent.actor||!person||typeof person.name!=='string'||!person.name.trim())return;
 parent.focus=wvMovieUi.captureFocus();
 if(wvIsMobile()){
  var root=$('wvMovieDetails'),rail=root.querySelector('.wvmdCast .wvmdRailViewport'),port=root.querySelector('.wvmdPort');
  parent.actorPosition={top:port?port.scrollTop:0,left:rail?rail.scrollLeft:0};
 }
 if(wvMovieDeck.length>=24)wvMovieDeck.splice(1,1);
 var f={actor:person,source:parent.item,scope:parent.scope,rows:null,searchState:'loading',actorIndex:0};
 wvMovieDeck.push(f);wvMoviePresent(f);wvMovieFetchActor(f)
}
function wvMovieFetchActor(f){
 var r=wvMovieLookup(f.source),id=Number(f.actor.tmdb_person_id||f.actor.id);
 if(f.actorRequest)f.actorRequest.abort();
 f.actorRequest=typeof AbortController==='function'?new AbortController():null;
 var request=(f.actorEpoch||0)+1;f.actorEpoch=request;
 f.rows=null;f.searchState='loading';wvMovieDrawActor(f);
 function valid(){return f.actorEpoch===request&&f.scope===wvMovieScope()&&wvMovieDeck.indexOf(f)>=0}
 function finish(rows,state){
  if(!valid())return;
  f.actorRequest=null;f.rows=rows;f.searchState=state;
  if(wvMovieFrame()===f)wvMovieDrawActor(f)
 }
 if(!r){finish([],'unavailable');return}
 r.actor_name=f.actor.name.trim().slice(0,160);
 if(isFinite(id)&&id>=1&&id<=2147483647&&Math.floor(id)===id)r.actor=id;
 boundedCheck('movie/details',r,6700,f.actorRequest&&f.actorRequest.signal).then(function(d){
  if(!valid())return;
  var rows=(d&&Array.isArray(d.actor_results)?d.actor_results:[]).map(function(data){
   var row=wvMovieResolveCard(data);
   return row&&row!==data?Object.assign({},row,{thumb:data.thumb||row.thumb,
    logo:data.logo||row.logo,tmdb_poster:data.tmdb_poster}):row
  }).filter(function(row){return row&&itemKey(row)!==itemKey(f.source)});
  var state=d&&d.actor_search_state;
  finish(rows,state==='complete'||state==='partial'||state==='unavailable'?state:'unavailable')
 }).catch(function(){finish([],'unavailable')})
}
function wvMovieRenderActor(f){
 var panel=el('section');panel.id='wvMovieActorSearch';panel.setAttribute('aria-labelledby','wvMovieActorTitle');
 panel.tabIndex=-1;
 var back=btn('‹ Voltar',wvMovieBack),title=el('h2','','Buscar filmes por elenco'),input=el('input');
 var touch=wvIsMobile();
 if(!touch){panel.setAttribute('role','application');panel.classList.add('wvActorVirtual')}
 back.id='wvActorBack';back.tabIndex=touch?0:-1;
 title.id='wvMovieActorTitle';input.id='wvMovieActorName';input.value=f.actor.name;input.readOnly=true;input.setAttribute('aria-label','Nome do ator');
 if(!touch)input.tabIndex=-1;
 var windowBox=el('div','wvActorViewport'),result=el('div','wvMovieActorGrid');result.id='wvMovieActorGrid';
 panel.appendChild(back);panel.appendChild(title);panel.appendChild(input);windowBox.appendChild(result);panel.appendChild(windowBox);
 $('detail').classList.add('wvMovieActorOpen');$('detail').appendChild(panel);
 wvMovieActorPanel=panel;panel._wvActorFrame=f;
 panel._wvResizeActor=function(){wvMovieActorMeasure(f)};
 window.addEventListener('resize',panel._wvResizeActor);
 wvMovieDrawActor(f);
 if(!touch)tvFocusNoScroll(panel)
}
function wvMovieDrawActor(f){
 var result=$('wvMovieActorGrid');if(!result||!wvMovieActorPanel||wvMovieActorPanel._wvActorFrame!==f)return;
 wvMovieActorCancelImages(wvMovieActorPanel);result.textContent='';
 var focus=f.actorIndex||0,touch=!wvMovieActorPanel.classList.contains('wvActorVirtual');
 f.actorNodes=[$('wvActorBack')];f.actorRects=[];
 var incomplete=f.searchState==='partial'||f.searchState==='unavailable';
 if(f.searchState==='loading'||incomplete||!f.rows||!f.rows.length){
  var msg=f.searchState==='loading'?'Procurando na sua lista…':incomplete?
    'Não foi possível confirmar toda a filmografia agora.':'Nenhum outro título deste ator encontrado na lista.';
  var note=el('p','caption wvActorStatus',msg);
  note.setAttribute('role','status');result.appendChild(note);
 }
 if(incomplete&&(!f.rows||!f.rows.length)){
  var retry=btn('Tentar novamente',function(){f.actorIndex=0;wvMovieFetchActor(f)});
  retry.id='wvActorRetry';retry.tabIndex=touch?0:-1;
  f.actorNodes.push(retry);result.appendChild(retry)
 }
 (f.rows||[]).forEach(function(i,n){
  var index=f.actorNodes.length,b=btn('',function(){f.actorIndex=index;wvMovieOpen(i,true)},'tile'),
      name=homeTitle(i.name),poster=el('span','wvActorPoster');
  poster.setAttribute('aria-hidden','true');
  wvMovieActorPoster(wvMovieActorPanel,poster,i,name);
  b.id='wvActorResult'+n;b.tabIndex=touch?0:-1;
  b.setAttribute('aria-label',name);b.appendChild(poster);b.appendChild(el('strong','',name));
  f.actorNodes.push(b);result.appendChild(b)
 });
 wvMovieActorPump(wvMovieActorPanel);
 if(!touch){wvMovieActorSelect(f,Math.min(focus,f.actorNodes.length-1));wvMovieActorMeasure(f)}
}
function wvMovieActorPosters(row){
 var urls=[],primary=Object.assign({},row,{tmdb_poster:''});
 function add(src){if(src&&urls.indexOf(src)<0)urls.push(src)}
 // Catalog sources, including opaque JPEG alternatives, precede the
 // filmography image. Leave other rows and the shared home cache unchanged.
 [primary.thumb,primary.logo].concat(Array.isArray(row.poster_alternates)?row.poster_alternates.slice(0,3):[]).forEach(function(src){
  add(wvMoviePoster(src,'poster'))
 });
 wvMoviePosters(primary).forEach(add);
 add(wvMoviePoster(row.tmdb_poster,'poster'));
 return urls
}
function wvMovieActorPoster(panel,box,row,name){
 var urls=wvMovieActorPosters(row),fallback=el('span','wvActorInitials',wvMovieUi.initials(name));
 fallback.hidden=!!urls.length;box.appendChild(fallback);
 if(!urls.length)return;
 var img=el('img');img.alt='';img.width=140;img.height=210;
 img.setAttribute('loading','eager');img.setAttribute('referrerpolicy','no-referrer');
 box.appendChild(img);panel._wvActorImages.push({img:img,urls:urls,fallback:fallback})
}
function wvMovieActorCancelImages(panel){
 var pending=panel._wvActorLoading||[];
 panel._wvActorLoading=[];panel._wvActorImages=[];
 pending.forEach(function(job){
  clearTimeout(job.timer);job.img.onload=job.img.onerror=null;job.img.removeAttribute('src')
 })
}
function wvMovieActorStart(panel,job){
 var img=job.img,index=0;
 function next(){
  clearTimeout(job.timer);
  if(index>=job.urls.length){finish(false);return}
  job.timer=setTimeout(next,5000);img.src=job.urls[index++]
 }
 function finish(ok){
  var i=panel._wvActorLoading.indexOf(job);if(i<0)return;
  panel._wvActorLoading.splice(i,1);clearTimeout(job.timer);img.onload=img.onerror=null;
  if(!ok){img.parentNode.removeChild(img);job.fallback.hidden=false}
  wvMovieActorPump(panel)
 }
 img.onload=function(){finish(true)};img.onerror=next;
 panel._wvActorLoading.push(job);next()
}
function wvMovieActorPump(panel){
 // The JPEG relay has three download slots. Load the first cards immediately,
 // then drain the rest without IntersectionObserver, scroll or decoding hooks.
 while(panel===wvMovieActorPanel&&panel._wvActorImages.length&&panel._wvActorLoading.length<3)
  wvMovieActorStart(panel,panel._wvActorImages.shift())
}
function wvMovieActorMeasure(f){
 var panel=wvMovieActorPanel,grid=$('wvMovieActorGrid');
 if(!panel||panel._wvActorFrame!==f||!grid||!panel.classList.contains('wvActorVirtual')||panel._wvActorMeasure)return;
 panel._wvActorMeasure=(window.requestAnimationFrame||function(fn){return setTimeout(fn,16)})(function(){
  panel._wvActorMeasure=0;
  if(wvMovieActorPanel!==panel||!f.actorNodes)return;
  f.actorHeight=grid.parentNode.clientHeight;
  f.actorMax=Math.max(0,grid.offsetHeight-f.actorHeight);
  f.actorRects=f.actorNodes.map(function(b,i){return i?{x:b.offsetLeft,y:b.offsetTop,bottom:b.offsetTop+b.offsetHeight}:null});
  wvMovieActorSelect(f,f.actorIndex||0)
 })
}
function wvMovieActorSelect(f,index){
 var panel=wvMovieActorPanel,grid=$('wvMovieActorGrid'),nodes=f.actorNodes;
 if(!panel||!grid||!nodes||!nodes[index])return;
 var old=panel.querySelector('.wvActorFocused');
 if(old&&old!==nodes[index])old.classList.remove('wvActorFocused');
 f.actorIndex=index;nodes[index].classList.add('wvActorFocused');
 panel.setAttribute('aria-activedescendant',nodes[index].id);
 var r=f.actorRects[index], y=Number(f.actorScroll)||0;
 if(!index)y=0;
 else if(r){
  if(r.y<y+6)y=r.y-6;
  else if(r.bottom>y+f.actorHeight-7)y=r.bottom-f.actorHeight+7
 }
 y=Math.max(0,Math.min(f.actorMax||0,y));f.actorScroll=y;
 grid.style.transform='translate3d(0,'+(-y)+'px,0)'
}
function wvMovieActorKey(f,e,key){
 if(!wvMovieActorPanel||!wvMovieActorPanel.classList.contains('wvActorVirtual')||e.ctrlKey||e.altKey||e.metaKey)return false;
 var nodes=f.actorNodes||[], i=f.actorIndex||0, next=i;
 if(key==='Enter'){if(!e.repeat&&nodes[i])nodes[i].click();return true}
 if(key==='Tab')next=(i+(e.shiftKey?nodes.length-1:1))%nodes.length;
 else if(key==='ArrowLeft'||key==='ArrowRight'){
  var side=i+(key==='ArrowLeft'?-1:1),a=f.actorRects[i],b=f.actorRects[side];
  if(nodes[side]&&(!a||!b||a.y===b.y))next=side
 }else if(key==='ArrowDown'||key==='ArrowUp'){
  if(!i&&key==='ArrowDown'&&nodes.length>1)next=1;
  else if(i){
   var origin=f.actorRects[i],best=Infinity,direction=key==='ArrowDown'?1:-1;
   if(origin)f.actorRects.forEach(function(rect,index){
    if(!rect||(rect.y-origin.y)*direction<=0)return;
    var score=Math.abs(rect.y-origin.y)*10000+Math.abs(rect.x-origin.x);
    if(score<best){best=score;next=index}
   });
   if(next===i&&direction<0)next=0;
  }
 }else return false;
 if(next!==i)wvMovieActorSelect(f,next);
 return true
}
function wvMovieKey(e){
 var f=wvMovieFrame();if(!f||!wvMovieScreen()||!wvMovieUi)return false;
 var key=normalizedRemoteKey(e);
 if(!wvIsMobile()&&/^Arrow/.test(key))homeCameraQuiet=performance.now()+230;
 return f.actor?wvMovieActorKey(f,e,key):wvMovieUi.handleKey(e)
}
function wvMovieOpenCategory(i){
 var f=wvMovieFrame();if(!i||!f)return;
 var label=String(f.details.category_name||i.group||''),
  category=i.category!=null&&String(i.category)!==''?i.category:i.group;
 if(category==null||!String(category))return;
 wvMovieReset();detailReturn=null;
 wvMovieCategoryPending={id:String(category),label:label,scope:wvMovieScope()};
 go('movie',{filter:'movie',group:i.direct?category:label||category,vodFilter:'',after:0,history:[],scroll:0})
}
function wvMovieUseCategory(view){
 var pending=wvMovieCategoryPending;
 if(!pending||view.kind!=='movie'||current!=='movie'||pending.scope!==wvMovieScope())return false;
 var hit=view.sidebar().find(function(b){
  return b.dataset.vodCategory==='group:'+pending.id||
   b.dataset.vodCategory.indexOf('group:')===0&&pending.label&&b._wvName.textContent===pending.label
 });
 if(!hit)return false;
 wvMovieCategoryPending=null;
 view.enterCategory(hit);return true
}
function wvMovieFavoriteBody(i,action){
 if(!profileId||!profileDevice||!active||!wvMovieEnabled())return null;
 var r=action==='list'?{token:token,version:rev,parental_filter:true}:wvMovieLookup(i);
 if(!r||(i&&(i.adult||msxRestrictedLabel(i.group))))return null;
 r.action=action;r.profile=profileId;return r
}
function wvMovieFavoriteOutbox(){
 var raw=localRead(profileKey('wv_movie_favorites_outbox_v1'),{}),valid=Object.create(null);
 if(!raw||typeof raw!=='object'||Array.isArray(raw))return valid;
 Object.keys(raw).slice(0,100).forEach(function(k){
  var e=raw[k],d=e&&e.data;
  if(!d||d.action!=='set'||d.profile!==profileId||d.version!==rev||
      typeof d.favorite!=='boolean'||typeof e.stamp!=='string')return;
  var clean={action:'set',profile:profileId,version:rev,parental_filter:true,favorite:d.favorite};
  if(Number.isInteger(d.legacy_index)&&d.legacy_index>=0)clean.legacy_index=d.legacy_index;
  else if(Number.isInteger(d.seq)&&d.seq>0)clean.seq=d.seq;
  else if(typeof d.id==='string'&&typeof d.category==='string'){clean.id=d.id;clean.category=d.category}
  else return;
  valid[k]={stamp:e.stamp,data:clean}
 });
 return valid
}
function wvMovieFavoriteCommit(id,entry,scope){
 var key=scope+'|'+id,prev=wvMovieFavoriteQueue[key]||Promise.resolve(),p;
 p=prev.catch(function(){}).then(function(){
  if(wvMovieScope()!==scope||!active||entry.data.version!==rev)return;
  return boundedCheck('movie/favorites',Object.assign({token:token},entry.data),6000).then(function(d){
   if(!d||typeof d.favorite!=='boolean'||wvMovieScope()!==scope)return;
   var pending=wvMovieFavoriteOutbox();
   if(pending[id]&&pending[id].stamp===entry.stamp){delete pending[id];localWrite(profileKey('wv_movie_favorites_outbox_v1'),pending)}
  })
 }).catch(function(){});
 wvMovieFavoriteQueue[key]=p;p.then(function(){if(wvMovieFavoriteQueue[key]===p)delete wvMovieFavoriteQueue[key]})
}
function wvMovieFavoriteWrite(i){
 if(!i||i.kind!=='movie')return;
 var data=wvMovieFavoriteBody(i,'set'),scope=wvMovieScope();if(!data)return;
 data.favorite=favorite(i);delete data.token;
 var id=itemKey(i),key=scope+'|'+id,pending=wvMovieFavoriteOutbox();
 wvMovieFavoriteTouched[key]=++wvMovieFavoriteEpoch;
 var entry={data:data,stamp:String(Date.now())+':'+wvMovieFavoriteEpoch};
 pending[id]=entry;
 Object.keys(pending).filter(function(k){return pending[k].data.version!==rev}).forEach(function(k){delete pending[k]});
 Object.keys(pending).sort(function(a,b){return pending[b].stamp.localeCompare(pending[a].stamp)}).slice(100).forEach(function(k){delete pending[k]});
 localWrite(profileKey('wv_movie_favorites_outbox_v1'),pending);
 wvMovieFavoriteCommit(id,entry,scope)
}
function wvMovieFavoriteSync(){
 var data=wvMovieFavoriteBody(null,'list'),scope=wvMovieScope(),now=Date.now();
 if(!data||!rev||wvMovieFavoriteScope===scope&&now-wvMovieFavoriteReadAt<60000)return;
 wvMovieFavoriteScope=scope;wvMovieFavoriteReadAt=now;
 var earlier=wvMovieFavoriteEpoch,pending=wvMovieFavoriteOutbox();
 // Keep offline intentions local and retry a bounded batch when this
 // profile and catalog become active again. Do not persist the bearer.
 Object.keys(pending).filter(function(k){return pending[k].data.version===rev&&
    !wvMovieFavoriteQueue[scope+'|'+k]}).slice(0,8).forEach(function(k){wvMovieFavoriteCommit(k,pending[k],scope)});
 boundedCheck('movie/favorites',data,6500).then(function(d){
  if(!d||!Array.isArray(d.entries)||scope!==wvMovieScope()||!active)return;
  var changed=false;
  d.entries.forEach(function(e){
   var i=wvMovieResolveCard(e.item);
   if(!i||typeof e.favorite!=='boolean'||typeof wvCloudHasFavorite==='function'&&wvCloudHasFavorite(i))return;
   var key=itemKey(i);
   if(pending[key]||(wvMovieFavoriteTouched[scope+'|'+key]||0)>earlier)return;
   if(e.favorite&&!favs[key]){
    favs[key]=i._wvLegacyIndex!=null&&!i.version?true:i;changed=true
   }else if(!e.favorite&&favs[key]){delete favs[key];changed=true}
  });
  if(!changed)return;
  localWrite(profileKey('wv_favs'),favs);
  if(homeView()&&v3&&$('content').querySelector('.hero'))homePersonalRows($('content').querySelector('.wvHomePersonal')||$('content'),true);
  if(msxVodView&&msxVodView.valid())msxVodView.refreshPersonal();
  var f=wvMovieFrame();if(f&&!f.actor&&wvMovieScreen())wvMovieUi.patch(f.details,wvMovieViewOpts(f))
 }).catch(function(){})
}
/* END MOVIE DETAILS BRIDGE */
"""

def apply(html):
    html = html.replace('</head>', '<style>'+STYLE+ACTOR_CSS+'</style><script>'+SCRIPT+'</script></head>',1)
    anchor = 'aria-labelledby="detailTitle"><article class="detailCinema">'
    assert html.count(anchor) == 1
    html=html.replace(anchor, 'aria-labelledby="detailTitle">'+HTML+'<article class="detailCinema">',1)
    anchor = 'var detailReturn=null,episodeOrigin=null;'
    assert html.count(anchor) == 1
    return html.replace(anchor, BRIDGE+'\n'+anchor,1)
