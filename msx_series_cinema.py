"""MSX-only presentation layer for the existing authorized series flow."""

CSS = r"""
body.wvMsxSeries .stage>.top,body.wvMsxSeries .side{visibility:hidden!important}
body.wvMsxSeries #detail.wvSeriesDetail:not(.hidden){position:fixed;display:block;top:0;right:0;bottom:0;left:0;
 z-index:9100;padding:0;overflow:hidden;background:#080a12;outline:none}
body.wvMsxSeries #detail.wvSeriesDetail>.detailCinema{width:100%!important;max-width:none!important;
 height:100%;max-height:none;margin:0;border:0;border-radius:0;background:#080a12}
body.wvMsxSeries #detail .wvSeriesDetailTop{z-index:2;position:relative;background:#11121e;padding:7px 5vw}
body.wvMsxSeries #detail .wvSeriesDetailPort{display:block;position:relative;overflow:hidden;flex:1 1 auto}
.wvMsxSeriesTrack{position:relative;min-height:100%;background:#080a12}
.wvMsxSeriesTrack #detailArt{position:absolute;top:0;right:0;left:0;height:52vh;width:auto;
 background-position:65% 25%;background-size:cover;border-radius:0;pointer-events:none}
.wvMsxSeriesTrack #detailArt:after{content:'';position:absolute;top:0;right:0;bottom:0;left:0;background:
 linear-gradient(90deg,rgba(8,10,18,.96),rgba(8,10,18,.55) 53%,rgba(8,10,18,.1)),
 linear-gradient(0deg,#080a12,transparent 72%)}
.wvMsxSeriesTrack .detailBody{position:relative;padding:5vh 5vw 7vh}
.wvMsxSeriesTrack #detailTitle{max-width:68vw;font-size:5vh;line-height:1.07;text-transform:uppercase}
.wvMsxSeriesTrack #detailSynopsis{max-width:59vw}
.wvMsxSeriesTrack button{min-height:43px}
body.wvMsxSeries [data-series-focus=true]{outline:4px solid #fff!important;outline-offset:2px}
.wvSeriesCast{position:relative;margin:18px 0 8px;max-width:68vw}
.wvSeriesCast button{display:inline-flex;align-items:center;text-align:left;margin:0 10px 10px 0;padding:6px 11px;background:#201a30;border-radius:6px}
.wvSeriesCast .wvSeriesAvatar{position:relative;display:inline-flex;flex:none;align-items:center;justify-content:center;width:47px;height:47px;margin-right:8px;border-radius:50%;overflow:hidden;background:#614484}
.wvM3uSeriesSection{margin:18px 0;padding:10px 0}
.wvM3uSeriesSection button{margin:0 8px 8px 0}
.wvM3uSeriesEpisodes button{display:block;max-width:100%;text-align:left}
.wvSeriesAvatar img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover;object-position:50% 20%}
"""
JS = r"""
var wvMsxSeriesState=null,wvMsxSeriesReturn=null;
function wvMsxSeriesAllowed(i){
 return wvMsxHtmlOnly&&wvMovieEnabled()&&i&&i.kind==='series';
}
function wvMsxSeriesMeasure(){
 var s=wvMsxSeriesState;if(!s||s.root.classList.contains('hidden'))return;
 s.nodes=Array.prototype.slice.call(s.root.querySelectorAll('button')).filter(function(b){
  return !b.disabled&&!b.hidden&&b.offsetWidth>0&&b.offsetHeight>0
 });
 var saved=s.node;
 s.box=s.nodes.map(function(b){
  var br=b.getBoundingClientRect(),pr=s.port.getBoundingClientRect();
  return {x:br.left,y:br.top+(s.port.contains(b)?s.y:0),port:s.port.contains(b),
          bottom:br.bottom-pr.top+s.y,top:br.top-pr.top+s.y}
 });
 s.h=s.port.clientHeight;s.max=Math.max(0,s.track.scrollHeight-s.h);
 wvMsxSeriesFocus(Math.max(0,s.nodes.indexOf(saved||$('detailPlay'))));
}
function wvMsxSeriesFocus(index){
 var s=wvMsxSeriesState;if(!s||!s.nodes||!s.nodes[index])return;
 var b=s.nodes[index],r=s.box[index],y=s.y;
 if(s.node)s.node.removeAttribute('data-series-focus');
 s.node=b;s.index=index;b.setAttribute('data-series-focus','true');
 s.root.setAttribute('aria-activedescendant',b.id||(b.id='wvSeriesFocus'+index));
 if(r.port){if(r.bottom>y+s.h-12)y=r.bottom-s.h+12;if(r.top<y+12)y=r.top-12}
 else y=0;
 s.y=Math.max(0,Math.min(s.max,y));s.track.style.transform='translate3d(0,'+(-s.y)+'px,0)';
 s.track.style.webkitTransform=s.track.style.transform;
}
function wvMsxSeriesKey(e){
 var s=wvMsxSeriesState;if(!s||s.root.classList.contains('hidden')||playing||!s.node)return false;
 var k=normalizedRemoteKey(e);
 if(k==='Enter'){if(!e.repeat){var control=s.node;requestAnimationFrame(function(){if(wvMsxSeriesState===s&&s.node===control&&control.isConnected)control.click()})}return true}
 if(!/^Arrow(Up|Down|Left|Right)$/.test(k))return false;
 var here=s.box[s.index],best=-1,score=Infinity,horizontal=k==='ArrowLeft'||k==='ArrowRight';
 var sign=k==='ArrowLeft'||k==='ArrowUp'?-1:1;
 s.box.forEach(function(r,index){
  var dx=r.x-here.x,dy=r.y-here.y,primary=(horizontal?dx:dy)*sign,secondary=Math.abs(horizontal?dy:dx);
  if(primary<5||horizontal&&secondary>22)return;
  var d=primary+secondary*4;if(d<score){score=d;best=index}
 });
 if(best>=0)wvMsxSeriesFocus(best);return true;
}
function wvMsxSeriesClear(){
 var s=wvMsxSeriesState;if(!s)return;
 if(s.node)s.node.removeAttribute('data-series-focus');
 s.root.removeAttribute('aria-activedescendant');
 s.root.removeAttribute('tabindex');
 var added=s.track.querySelectorAll('.wvSeriesResume,.wvSeriesCast,.wvM3uSeriesToggle,.wvM3uSeriesSection');
 Array.prototype.forEach.call(added,function(node){node.remove()});
 while(s.track.firstChild)s.port.insertBefore(s.track.firstChild,s.track);
 s.port.removeChild(s.track);
 document.body.classList.remove('wvMsxSeries');wvMsxSeriesState=null;
}
function wvMsxSeriesStart(i){
 if(!wvMsxSeriesAllowed(i))return false;
 var root=$('detail'),port=root.querySelector('.wvSeriesDetailPort');
 if(!port)return false;
 var track=port.querySelector('.wvMsxSeriesTrack');
 if(!track){
  track=el('div','wvMsxSeriesTrack');
  while(port.firstChild)track.appendChild(port.firstChild);
  port.appendChild(track)
 }
 document.body.classList.add('wvMsxSeries');root.tabIndex=-1;
 track.style.transform=track.style.webkitTransform='none';
 var prior=track.querySelector('.wvSeriesResume');if(prior)prior.remove();
 prior=track.querySelector('.wvSeriesCast');if(prior)prior.remove();
 wvMsxSeriesState={root:root,port:port,track:track,y:0};
 var history=readResume(),best=null;
 Object.keys(history).forEach(function(key){
  var h=history[key],e=h;
  var direct=e&&i.direct&&e.kind==='episode'&&String(e.series_id)===String(i.id);
  var list=e&&!i.direct&&e.kind==='series'&&e.seq===i.seq;
  if((direct||list)&&e.version===i.version&&String(e.category)===String(i.category)&&h.position>=10&&h.position<h.duration&&
      (!best||Number(h.updated||h.at||0)>Number(best.updated||best.at||0)))best=h
 });
 if(best){
  var resume=btn('▶ Continuar · '+mediaClock(best.position),function(){
   resumeItem(best)
  },'wvSeriesResume');$('detailPlay').parentNode.insertBefore(resume,$('detailPlay'))
 }
 if(!i.direct&&i.seq&&wvMsxM3uSeriesTitle(i.name)){
  var more=btn('Ver temporadas',function(){wvMsxM3uSeriesOpen(i)},'wvM3uSeriesToggle');
  $('detailPlay').parentNode.appendChild(more)
 }
 function ownFocus(){try{root.focus({preventScroll:true})}catch(e){root.focus()}}
 ownFocus();var frame=wvMsxSeriesState;
 requestAnimationFrame(function(){
  if(wvMsxSeriesState===frame&&!root.classList.contains('hidden')&&!root.contains(document.activeElement))ownFocus()
 });
 wvMsxSeriesMeasure();return true;
}
function wvMsxM3uSeriesTitle(value){
 var name=String(value||'').trim(),
     m=/^(.+?)[\s.\-_]+[ST](\d{1,3})\s*[EX](\d{1,3})(?:\b|[._\-])/i.exec(name);
 if(!m)m=/^(.+?)[\s.\-_]+(\d{1,3})x(\d{1,3})(?:\b|[._\-])/i.exec(name);
 if(!m)return null;
 var title=m[1].replace(/[.\-_]+/g,' ').replace(/\s+/g,' ').trim(),
     key=title.toLowerCase();
 if(title.normalize)key=key.normalize('NFD').replace(/[\u0300-\u036f]/g,'');
 return title&&Number(m[3])>0?{title:title,key:key,season:Number(m[2]),episode:Number(m[3])}:null;
}
function wvMsxM3uSeriesOpen(item){
 var s=wvMsxSeriesState,identity=wvMsxM3uSeriesTitle(item.name),scope=wvMovieScope();
 if(!s||!identity||item.direct||!item.seq||item.version!==rev)return;
 var prior=s.track.querySelector('.wvM3uSeriesSection');if(prior)prior.remove();
 var section=el('section','wvM3uSeriesSection'),tabs=el('div'),episodes=el('div','wvM3uSeriesEpisodes'),
     msg=el('p','caption','Consultando temporadas…'),seasons=Object.create(null),total=0;
 var close=btn('‹ Voltar à ficha',function(){section.remove();s.actor=null;s.node=s.track.querySelector('.wvM3uSeriesToggle');wvMsxSeriesMeasure()});
 section.appendChild(close);section.appendChild(el('h3','',identity.title));section.appendChild(msg);
 section.appendChild(tabs);section.appendChild(episodes);
 s.track.querySelector('.detailBody').appendChild(section);s.actor=close;s.node=close;wvMsxSeriesMeasure();
 function valid(){return wvMsxSeriesState===s&&scope===wvMovieScope()&&section.isConnected}
 function draw(n){
  episodes.textContent='';Array.prototype.forEach.call(tabs.children,function(b){
   b.setAttribute('aria-pressed',String(String(n)===b.dataset.season))
  });
  seasons[n].sort(function(a,b){return a.ep-b.ep||a.item.seq-b.item.seq}).forEach(function(row){
   episodes.appendChild(btn('Episódio '+row.ep+' · '+row.item.name,function(){
    if(!valid())return;
    var ep=row.item,progress=readResume()[resumeKey(ep)];
    if(progress&&progress.position>=10&&progress.position<progress.duration)resumeItem(progress);else play(ep)
   }))
  });wvMsxSeriesMeasure()
 }
 function finish(partial){
  var keys=Object.keys(seasons).sort(function(a,b){return Number(a)-Number(b)});
  msg.textContent=total?total+' episódios'+(partial?' · recorte da lista':''):
   'Não foi possível agrupar episódios com o mesmo título nesta categoria.';
  keys.forEach(function(k){
   var b=btn('Temporada '+k,function(){draw(k)});b.dataset.season=k;tabs.appendChild(b)
  });
  if(keys.length)draw(seasons[identity.season]?identity.season:keys[0]);else wvMsxSeriesMeasure()
 }
 function next(after,round){
  boundedCheck('catalog/page',{token:token,version:item.version,kind:'series',category:item.category||item.group,
   query:identity.title.slice(0,180),after:after,limit:60,parental_filter:true},3500).then(function(result){
   if(!valid())return;
   (result.items||[]).forEach(function(row){
    var part=wvMsxM3uSeriesTitle(row.name);
    if(!part||part.key!==identity.key||row.kind!=='series'||row.adult||!row.seq||total>=120)return;
    var list=seasons[part.season]||(seasons[part.season]=[]);
    if(list.some(function(e){return e.ep===part.episode}))return;
    list.push({ep:part.episode,item:Object.assign({},row,{version:item.version,group:row.category,
      season:part.season,episode:part.episode,seriesName:identity.title})});total++
   });
   if(result.next&&round<3&&total<120)next(result.next,round+1);else finish(!!result.next)
  }).catch(function(){if(valid())finish(true)})
 }
 next(0,1)
}
function wvMsxSeriesQuery(i,actor){
 var data={token:token,version:rev,category:String(i.category),id:String(i.id)};
 if(actor){data.actor_name=actor.name;if(actor.tmdb_person_id)data.actor=actor.tmdb_person_id}
 return boundedCheck('msx/series/details',data,6200)
}
function wvMsxSeriesActor(i,person,cached){
 var s=wvMsxSeriesState;if(!s)return;
 var block=s.track.querySelector('.wvSeriesCast');if(!block)return;
 var old=block.querySelector('.wvSeriesActorsResult');if(old)old.remove();
 var list=el('section','wvSeriesActorsResult'),msg=el('p','caption','Consultando a lista…');
 var close=btn('‹ Voltar ao elenco',function(){
  list.remove();s.actor=null;s.node=Array.prototype.find.call(block.querySelectorAll('[data-actor]'),function(b){return b.dataset.actor===person.name});
  wvMsxSeriesMeasure()
 });
 list.appendChild(close);list.appendChild(el('h3','',person.name+' · Filmes na lista'));list.appendChild(msg);
 block.appendChild(list);s.actor=close;s.node=close;wvMsxSeriesMeasure();
 (cached?Promise.resolve(cached):wvMsxSeriesQuery(i,person)).then(function(d){
  if(wvMsxSeriesState!==s||!list.isConnected)return;
  var found=0;(d.actor_results||[]).forEach(function(row){
   var item=wvMovieResolveCard(row);if(!item)return;
   found++;
   list.appendChild(btn(row.name,function(){
    wvMsxSeriesReturn={series:i,person:person,results:d,scope:wvMovieScope()};
    show('detail',false);details(item)
   }))
  });
  msg.textContent=found?'':d.actor_search_state==='complete'?'Nenhum filme desta pessoa na lista.':'Busca de elenco incompleta no momento.';
  wvMsxSeriesMeasure()
 }).catch(function(){if(wvMsxSeriesState===s&&list.isConnected)msg.textContent='Não foi possível consultar o elenco no momento.'})
}
function wvMsxSeriesMetadata(i,d){
 if(!wvMsxSeriesAllowed(i)||!wvMsxSeriesState)return;
 var state=wvMsxSeriesState,art=$('detailArt'),f=homeSnapshotSafeArt(d,'backdrop');
 if(f)art.style.backgroundImage='url('+JSON.stringify(f)+')';
 $('detailSynopsis').textContent=d.plot||d.overview||'Sinopse não disponibilizada pelo provedor.';
 if(!i.direct){wvMsxSeriesMeasure();return}
 wvMsxSeriesQuery(i,null).then(function(meta){
  if(wvMsxSeriesState!==state||chosen!==i||state.root.classList.contains('hidden'))return;
  if(meta.backdrop&&(/^(?:https:\/\/|\/api\/)/.test(meta.backdrop)))art.style.backgroundImage='url('+JSON.stringify(meta.backdrop)+')';
  if(meta.overview)$('detailSynopsis').textContent=meta.overview;
  var cast=el('section','wvSeriesCast');cast.appendChild(el('h2','','Elenco'));
  (meta.cast||[]).slice(0,16).forEach(function(person){
   var b=btn(person.name+(person.character?' · '+person.character:''),function(){wvMsxSeriesActor(i,person)});
   var initials=String(person.name).replace(/[^A-Za-zÀ-ÿ\s]/g,'').trim().split(/\s+/).slice(0,2).map(function(word){return word.charAt(0)}).join('').toUpperCase();
   var avatar=el('span','wvSeriesAvatar',initials);avatar.setAttribute('aria-hidden','true');
   if(/^https:\/\/image\.tmdb\.org\//i.test(person.photo||'')){
    var img=el('img');img.alt='';img.onerror=function(){img.remove()};img.src=person.photo;avatar.appendChild(img)
   }
   b.insertBefore(avatar,b.firstChild);
   b.dataset.actor=person.name;cast.appendChild(b)
  });
  if(cast.children.length>1)state.track.querySelector('.detailBody').appendChild(cast);
  if(state.afterCast&&cast.isConnected){var back=state.afterCast;state.afterCast=null;wvMsxSeriesActor(i,back.person,back.results)}
  wvMsxSeriesMeasure()
 }).catch(function(){});
 wvMsxSeriesMeasure()
}
function wvMsxSeriesRestore(){
 var back=wvMsxSeriesReturn;wvMsxSeriesReturn=null;
 if(!back||back.scope!==wvMovieScope())return false;
 details(back.series);if(wvMsxSeriesState)wvMsxSeriesState.afterCast=back;return true
}
window.addEventListener('resize',function(){if(wvMsxSeriesState)requestAnimationFrame(wvMsxSeriesMeasure)});
"""

def apply(html):
    """Apply to the copy served exclusively through the MSX entry."""
    patches = (
        ('</head>', '<style>'+CSS+'</style></head>'),
        ('var detailReturn=null,episodeOrigin=null;', JS+'\nvar detailReturn=null,episodeOrigin=null;'),
        ("function show(id,on){", "function show(id,on){if(id==='detail'&&!on)wvMsxSeriesClear();"),
        ("show('detail',true);$('detailPlay').focus();if(i.direct", "show('detail',true);if(!wvMsxSeriesStart(i))$('detailPlay').focus();if(i.direct"),
        ("wvMovieReset();show('detail',false);detailReturn=null;\n if(msxVodRestoreDetail(target))", "wvMovieReset();show('detail',false);detailReturn=null;\n if(wvMsxSeriesRestore())return true;\n if(msxVodRestoreDetail(target))"),
        ("function cinemaBack(){", "function cinemaBack(){if(wvMsxSeriesState&&wvMsxSeriesState.actor){var state=wvMsxSeriesState,back=state.actor;requestAnimationFrame(function(){if(wvMsxSeriesState===state&&state.actor===back&&back.isConnected)back.click()});return}"),
        ("if(wvMovieKey(e))", "if(wvMsxSeriesKey(e)||wvMovieKey(e))"),
        ("||'Sinopse não disponibilizada pelo provedor.'}).catch", "||'Sinopse não disponibilizada pelo provedor.';wvMsxSeriesMetadata(i,d)}).catch"),
    )
    for old,new in patches:
        if old==new:
            continue
        if html.count(old)!=1 and old=="show('detail',true);$('detailPlay').focus();if(i.direct":
            old="show('detail',true);$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"
            new="show('detail',true);if(!wvMsxSeriesStart(i))$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"
        if html.count(old)!=1:
            raise ValueError('Series Cinema anchor changed: '+old[:90])
        html=html.replace(old,new,1)
    return html
