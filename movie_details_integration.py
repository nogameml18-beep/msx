"""Connect the cinematic film screen to the existing catalog and player."""
from movie_details_ui import HTML, SCRIPT, STYLE

ACTOR_CSS = r"""
#detail.wv-movie-mode{position:fixed;z-index:9100;padding:0;display:block;top:0;right:0;bottom:0;left:0;overflow:hidden;background:#070913}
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

#wvMovieActorSearch{position:absolute;top:0;right:0;bottom:0;left:0;overflow:auto;padding:22px 5vw 7vh;background:#101025;color:#fff}
#wvMovieActorSearch h2{margin:14px 0}
#wvMovieActorSearch input{width:100%;max-width:480px;height:44px;box-sizing:border-box}
#wvMovieActorSearch button:focus{background:#fff!important;color:#0b0f1a!important;outline:3px solid white;outline-offset:2px}
#wvMovieActorSearch button{min-height:44px}
#wvMovieActorSearch .wvMovieActorGrid{display:flex;flex-wrap:wrap;align-items:flex-start}
#wvMovieActorSearch .wvMovieActorGrid .tile{flex:0 0 140px;margin:0 12px 12px 0}
@media(max-width:900px) and (orientation:portrait){#wvMovieActorSearch{padding:16px 16px 85px}#wvMovieActorSearch .wvMovieActorGrid .tile{flex:0 0 30%;margin:0 3% 12px 0}}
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
function wvMovieScope(){return JSON.stringify([profileDevice,profileId,rev,token])}
function wvMovieFrame(){return wvMovieDeck&&wvMovieDeck[wvMovieDeck.length-1]||null}
function wvMovieScreen(){return !!(wvMovieFrame()&&!$('detail').classList.contains('hidden'))}
function wvMovieAllowed(i){return i&&i.kind==='movie'&&wvMovieEnabled()}
function wvMovieLookup(i){
 var r={token:token,version:rev,parental_filter:true};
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
 [row.cover,row.stream_icon,row.backdrop].forEach(function(value){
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
      later:laterHas(f.item),focusTarget:focus,mobile:wvIsMobile(),synopsisState:f.synopsisState,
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
 if(wvMovieActorPanel){wvMovieActorPanel.remove();wvMovieActorPanel=null}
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
 if(f.actor){$('detail').setAttribute('aria-labelledby','wvMovieActorTitle');if(wvMovieUi)wvMovieUi.hide();wvMovieRenderActor(f);return true}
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
 if(!parent||!person||!person.name)return;
 parent.focus=wvMovieUi.captureFocus();
 var f={actor:person,source:parent.item,scope:parent.scope,rows:null};
 wvMovieDeck.push(f);wvMoviePresent(f);
 var r=wvMovieLookup(parent.item),identity=Number(person.id);
 if(!r||!isFinite(identity)||identity<1){f.rows=[];if(wvMovieFrame()===f)wvMovieDrawActor(f);return}
 r.actor=identity;
 boundedCheck('movie/details',r,6500).then(function(d){
  if(f.scope!==wvMovieScope()||wvMovieDeck.indexOf(f)<0)return;
  f.rows=(Array.isArray(d.actor_results)?d.actor_results:[]).map(wvMovieResolveCard).filter(Boolean)
     .filter(function(i){return itemKey(i)!==itemKey(f.source)});
  if(wvMovieFrame()===f)wvMovieDrawActor(f)
 }).catch(function(){if(wvMovieFrame()===f){f.error=true;f.rows=[];wvMovieDrawActor(f)}})
}
function wvMovieRenderActor(f){
 var panel=el('section');panel.id='wvMovieActorSearch';
 var back=btn('‹ Voltar',wvMovieBack),title=el('h2','','Buscar filmes por elenco'),input=el('input');
 title.id='wvMovieActorTitle';input.id='wvMovieActorName';input.value=f.actor.name;input.readOnly=true;input.setAttribute('aria-label','Nome do ator');
 var result=el('div','wvMovieActorGrid');result.id='wvMovieActorGrid';
 panel.appendChild(back);panel.appendChild(title);panel.appendChild(input);panel.appendChild(result);$('detail').appendChild(panel);
 wvMovieActorPanel=panel;wvMovieDrawActor(f);homeFocus(back)
}
function wvMovieDrawActor(f){
 var result=$('wvMovieActorGrid');if(!result)return;
 result.textContent='';
 if(!f.rows||!f.rows.length){
  var note=el('p','caption',f.error?'Não foi possível consultar o elenco agora.':f.rows?'Nenhum outro título deste ator encontrado na lista.':'Procurando na sua lista…');
  note.setAttribute('role','status');result.appendChild(note);return
 }
 f.rows.forEach(function(i){
  var b=btn('',function(){wvMovieOpen(i,true)},'tile'),name=homeTitle(i.name),poster=el('span','poster');
  var src=wvMoviePoster(i.thumb||i.logo,'poster');
  if(src)poster.appendChild(coverImage(src,true,false));
  b.setAttribute('aria-label',name);b.appendChild(poster);b.appendChild(el('strong','',name));result.appendChild(b)
 })
}
function wvMovieKey(e){
 var f=wvMovieFrame();if(!f||!wvMovieScreen()||f.actor||!wvMovieUi)return false;
 var key=normalizedRemoteKey(e);
 if(!wvIsMobile()&&/^Arrow/.test(key))homeCameraQuiet=performance.now()+230;
 return wvMovieUi.handleKey(e)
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
   if(!i||typeof e.favorite!=='boolean')return;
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
