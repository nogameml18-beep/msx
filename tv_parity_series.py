"""Use only actual provider/catalog metadata in the series detail rails."""

CSS = r"""
<style>
#detail.wvSeriesDetail .wvParitySeriesCast,#detail.wvSeriesDetail .wvParitySeriesSuggested{margin:18px 0;color:#fff}
#detail.wvSeriesDetail .wvParitySeriesCast h3,#detail.wvSeriesDetail .wvParitySeriesSuggested h3{margin-bottom:10px}
#detail.wvSeriesDetail .wvParitySeriesCast ul,#detail.wvSeriesDetail .wvParitySeriesRail{display:flex;flex-wrap:wrap;gap:8px;padding:6px 4px 10px;overflow:auto;list-style:none}
#detail.wvSeriesDetail .wvParitySeriesCast li{flex:0 0 auto;margin-right:8px;padding:7px 11px;background:#261b38;border-radius:7px}
#detail.wvSeriesDetail .wvParitySeriesPick{flex:0 0 142px;padding:0;width:142px;margin-right:12px;background:transparent;border:0;text-align:left}
#detail.wvSeriesDetail .wvParitySeriesPoster{display:flex;align-items:center;justify-content:center;width:142px;height:213px;position:relative;overflow:hidden;background:#14161f;border-radius:8px;color:#cfd3e0;font-size:15px;font-weight:700;line-height:1.35;text-align:center;padding:14px;box-sizing:border-box}
#detail.wvSeriesDetail .wvParitySeriesPoster img{display:block;position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover}
#detail.wvSeriesDetail .wvParitySeriesPick strong{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;max-width:142px;height:calc(2*1.3em + 12px);padding-top:6px;overflow:hidden;white-space:normal;text-overflow:ellipsis;overflow-wrap:break-word;line-height:1.3;font-size:15px}
#detail.wvSeriesDetail .wvParitySeriesPick:focus{outline:4px solid #fff;outline-offset:2px}
#detail.wvParityEpisodesOpen.wvSeriesDetail .wvSeriesDetailTop,
#detail.wvParityEpisodesOpen.wvSeriesDetail #detailArt{display:none}
#detail.wvParityEpisodesOpen.wvSeriesDetail .wvSeriesDetailPort{display:block}
#detail.wvParityEpisodesOpen.wvSeriesDetail .detailBody{max-height:none;overflow:visible}
#detail.wvParityEpisodesOpen .detailBody>:not(.wvParityEpisodeSection){display:none}
.wvParityEpisodeSection{color:#fff;padding:8px 0 28px;padding-bottom:calc(28px + env(safe-area-inset-bottom));max-width:100%;box-sizing:border-box}
.wvParityEpisodeSection header h2{margin:12px 0 14px;font-size:1.25em}
.wvParityEpisodeSection button{max-width:100%;min-height:40px;margin:0 8px 8px 0;text-align:left}
.wvParityEpisodeSection .wvParityEpisodeItems button{display:block;width:100%;white-space:normal;overflow-wrap:break-word}
.wvParityEpisodeSection button[aria-pressed=true]{background:#4d2579;border:2px solid #d2a7ff}
.wvParityEpisodeSection button:focus{outline:4px solid #fff;outline-offset:-4px}
</style>
"""

JS = r"""
var wvParitySeriesStack=[],wvParitySeriesLayerOpened=false;
function wvPremiumDetailTouch(){
 var ua=navigator.userAgent||'';
 return document.body.classList.contains('wv-screen-touch')||
  !!(!/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\bAFT\w*|\bMSX\b)/i.test(ua)&&
      typeof matchMedia==='function'&&matchMedia('(pointer:coarse)').matches);
}
// Artwork is a scoped, real provider/catalog image, never a synthetic backdrop.
// A failed banner falls through to the genuine poster already used in catalog.
function wvSeriesDetailArtwork(i,extra,valid,changed){
 if(!i||!valid())return;
 var art=$('detailArt'),panel=$('detail');if(!art||!panel)return;
 var info=extra||{};if(info.tmdb_backdrop&&!info.backdrop)info=Object.assign({},info,{backdrop:info.tmdb_backdrop});
 var candidates=wvVodEditorialCandidates(i,info).slice(0,6),serial=candidates.map(function(c){return c.url}).join('|');
 panel.classList.toggle('wvPremiumSeriesTouch',wvPremiumDetailTouch());
 if(art._wvSeriesArtOwner!==i){
  art._wvSeriesArtOwner=i;art._wvSeriesArtRequest=null;
  art.style.backgroundImage='';art.classList.remove('wvSeriesArtReady','wvSeriesArtPoster');panel.classList.add('wvSeriesNoArt')
 }
 if(art._wvSeriesArtRequest&&art._wvSeriesArtRequest.serial===serial)return;
 var task={serial:serial},index=0;art._wvSeriesArtRequest=task;
 function current(){return art._wvSeriesArtRequest===task&&art._wvSeriesArtOwner===i&&valid()}
 function next(){
  if(!current()||index>=candidates.length)return;
  var row=candidates[index++],img=new Image(),settled=false,timeout;
  function finish(ok){
   if(settled)return;settled=true;clearTimeout(timeout);img.onload=img.onerror=null;
   if(!current())return;
   if(!ok){next();return}
   art.style.backgroundImage='url('+JSON.stringify(row.url)+')';
   art.classList.add('wvSeriesArtReady');
   art.classList.toggle('wvSeriesArtPoster',!!(row.portrait||img.naturalWidth&&img.naturalHeight>img.naturalWidth*1.1));
   panel.classList.remove('wvSeriesNoArt');
   if(changed)changed()
  }
  img.onload=function(){finish(true)};img.onerror=function(){finish(false)};
  timeout=setTimeout(function(){finish(false)},4000);img.src=row.url
 }
 next()
}

function wvParitySeriesCast(value){
 var old=$('wvParitySeriesCast');if(old)old.remove();
 if(typeof value!=='string'||!value.trim())return;
 var section=el('section','wvParitySeriesCast'),names=el('ul','');
 section.id='wvParitySeriesCast';section.appendChild(el('h3','','Elenco'));section.appendChild(names);
 value.split(/[,;|]+/).slice(0,12).forEach(function(name){
  name=name.trim().slice(0,90);if(name)names.appendChild(el('li','',name))
 });
 if(names.children.length)$('detailSynopsis').parentNode.appendChild(section)
}
function wvIndexedSeries(i){return !!(i&&!i.direct&&i.version&&/^[1-9][0-9]*$/.test(String(i.seq||'')))}
function wvIndexedSeriesEpisodes(i){
 return boundedCheck('catalog/episodes',{token:token,version:i.version,seq:Number(i.seq)},7000).then(function(data){
  if(!data||data.version!==i.version||!Array.isArray(data.items))throw Error('Resposta de episódios inválida');
  var slots=Object.create(null);
  return data.items.filter(function(e){
   if(!e||e.version!==i.version||e.kind!=='series'||!/^[1-9][0-9]*$/.test(String(e.seq||''))||
      !/^[0-9]{1,3}$/.test(String(e.season))||!/^[1-9][0-9]{0,5}$/.test(String(e.episode)))return false;
   var key=Number(e.season)+'|'+Number(e.episode);if(slots[key])return false;slots[key]=true;return true
  }).map(function(e){
   var item=Object.assign({},e,{seriesName:e.series_title||i.name,group:e.category});
   homeApplySavedArt(item,i);return item
  })
 })
}
function wvParityEpisodeTitle(value,series){
 var title=String(value||'').trim(),show=String(series||'').trim(),
     lead=/^\s*(?:(?:[ST]\d{1,3}\s*[EX]\d{1,6}|\d{1,3}x\d{1,6}|(?:epis[oó]dio\s*|E)\d{1,6})(?=$|[\s.·:|\-_])[\s.·:|\-_]*)+/i;
 title=title.replace(lead,'');
 var match=/(?:^|[\s.·:|\-_])(?:[ST]\d{1,3}\s*[EX]\d{1,6}|\d{1,3}x\d{1,6})(?=$|[\s.·:|\-_])/i.exec(title);
 if(match){
  var prefix=title.slice(0,match.index).replace(/[\s.·:|\-_]+$/,'').trim();
  if(!prefix||show&&prefix.toLowerCase()===show.toLowerCase())
   title=title.slice(match.index+match[0].length).replace(/^[\s.·:|\-_]+/,'').replace(lead,'')
 }
 if(title.toLowerCase()===show.toLowerCase()||/^(?:epis[oó]dio|[\[\s]*(?:4K|UHD|FHD|HD|HDR10|HDR|2160p|1080p)[\]\s]*)$/i.test(title))return '';
 return title
}
function wvIndexedSeriesLabel(e){
 var num=Number(e.episode),label=wvParityEpisodeTitle(e.episode_title||e.name,e.seriesName||e.series_title);
 return 'E'+(num<10?'0':'')+num+(label?' · '+label:'')
}
var wvParityEpisode=null;
function wvParityEpisodeClose(restore){
 var s=wvParityEpisode;if(!s)return false;wvParityEpisode=null;
 s.panel.classList.remove('wvParityEpisodesOpen');
 if(s.section.parentNode)s.section.parentNode.removeChild(s.section);
 if(restore&&document.documentElement.contains(s.opener)){
  try{s.opener.focus({preventScroll:true})}catch(e){s.opener.focus()}
  s.scroll.forEach(function(saved){saved.node.scrollTop=saved.top})
 }
 return true
}
function wvParityEpisodeOpen(i,opener,valid){
 if(wvParityEpisode||!valid())return;
 var panel=$('detail'),section=el('section','wvParityEpisodeSection'),
  head=el('header'),back=btn('‹ Voltar à ficha',function(){wvParityEpisodeClose(true)}),
  tabs=el('div','wvParityEpisodeTabs'),list=el('div','wvParityEpisodeItems'),
  more=el('div','wvParityEpisodeMore'),msg=el('p','caption','Consultando temporadas…'),
  scope=wvMovieScope(),s={panel:panel,section:section,opener:opener,scroll:[]};
 [panel,panel.querySelector('.detailCinema'),panel.querySelector('.wvSeriesDetailPort'),panel.querySelector('.detailBody')].forEach(function(node){
  if(node)s.scroll.push({node:node,top:node.scrollTop})
 });
 wvParityEpisode=s;section.setAttribute('aria-label','Temporadas e episódios');
 tabs.setAttribute('role','group');tabs.setAttribute('aria-label','Temporadas');
 msg.setAttribute('role','status');head.appendChild(back);head.appendChild(el('h2','','Temporadas e episódios'));
 section.appendChild(head);section.appendChild(msg);section.appendChild(tabs);section.appendChild(list);section.appendChild(more);
 panel.querySelector('.detailBody').appendChild(section);panel.classList.add('wvParityEpisodesOpen');
 var port=panel.querySelector('.wvSeriesDetailPort');if(port)port.scrollTop=0;
 try{back.focus({preventScroll:true})}catch(ignore){back.focus()}
 function current(){return wvParityEpisode===s&&scope===wvMovieScope()&&valid()}
 section.addEventListener('keydown',function(e){
  var key=normalizedRemoteKey(e);if(!/^Arrow(Up|Down|Left|Right)$/.test(key))return;
  var buttons=Array.prototype.slice.call(section.querySelectorAll('button')),index=buttons.indexOf(e.target);
  if(index<0)return;
  var next=index+((key==='ArrowUp'||key==='ArrowLeft')?-1:1);
  e.preventDefault();e.stopPropagation();if(buttons[next])buttons[next].focus()
 });
 wvIndexedSeriesEpisodes(i).then(function(items){
  if(!current())return;
  var seasons=Object.create(null);
  items.forEach(function(e){(seasons[e.season]||(seasons[e.season]=[])).push(e)});
  var keys=Object.keys(seasons).sort(function(a,b){return Number(a)-Number(b)});
  msg.textContent=keys.length?keys.length+(keys.length===1?' temporada':' temporadas'):'Nenhum episódio disponível.';
  function draw(key,start){
   Array.prototype.forEach.call(tabs.children,function(node){node.setAttribute('aria-pressed',String(node.getAttribute('data-season')===key))});
   var rows=seasons[key];list.textContent='';more.textContent='';
   rows.slice(start,start+40).forEach(function(ep){
    list.appendChild(btn(wvIndexedSeriesLabel(ep),function(){
     if(!current())return;
     var upcoming=readResume()[resumeKey(ep)];
     wvParityEpisodeClose(false);
     if(upcoming&&upcoming.position>=10&&upcoming.position<upcoming.duration)resumeItem(upcoming);else play(ep)
    }))
   });
   function paging(label,next){more.appendChild(btn(label,function(){draw(key,next);if(list.firstChild)list.firstChild.focus()}))}
   if(start>0)paging('Episódios anteriores',start-40);
   if(start+40<rows.length)paging('Mais episódios',start+40)
  }
  keys.forEach(function(key){var b=btn('Temporada '+key,function(){draw(key,0)});b.setAttribute('data-season',key);tabs.appendChild(b)});
  if(keys.length)draw(keys[0],0)
 }).catch(function(){if(current())msg.textContent='Não foi possível carregar os episódios. Volte e tente novamente.'})
}
function wvParitySeriesOpen(i,valid){
 wvParityEpisodeClose(false);
 ['wvParityEpisodeToggle','wvParitySeriesCast','wvParitySeriesSuggested'].forEach(function(id){var node=$(id);if(node)node.remove()});
 if(!wvParitySeriesLayerOpened)wvParitySeriesStack=[];
 wvParitySeriesLayerOpened=false;
 if(!i||i.kind!=='series'||!valid())return;
 if(typeof wvMsxSeriesAllowed==='function'&&wvMsxSeriesAllowed(i))return;
 if(!wvMovieEnabled())return;
 if($('detailArt'))$('detailArt')._wvSeriesArtOwner=null;
 wvSeriesDetailArtwork(i,null,valid);
 if(!i.version||i.category==null)return;
 if(wvMovieEnabled()&&wvIndexedSeries(i)){
  var toggle=btn('Ver temporadas',function(){wvParityEpisodeOpen(i,toggle,valid)});
  toggle.id='wvParityEpisodeToggle';$('detailPlay').parentNode.appendChild(toggle)
 }
 var args={token:token,version:rev,kind:'series',category:i.category,limit:12,parental_filter:true},
     scope=wvMovieScope();
 args.artwork_thumbs=true;
 boundedCheck(i.direct?'xtream/page':'catalog/page',args,5000).then(function(data){
  if(!valid()||scope!==wvMovieScope()||!data||!Array.isArray(data.items))return;
  var section=el('section','wvParitySeriesSuggested'),rail=el('div','wvParitySeriesRail'),seen=Object.create(null);
  section.id='wvParitySeriesSuggested';section.appendChild(el('h3','','Mais em '+String(i.group||i.category_name||'Séries').slice(0,70)));section.appendChild(rail);
  data.items.some(function(row){
   if(!row||row.kind!=='series'||row.adult||!row.name||String(row.id||row.seq)===String(i.id||i.seq))return false;
   var title=homeTitle(row.name),key=title.toLowerCase();if(seen[key])return false;seen[key]=true;
   var cover=wvGrantedArtwork(row),ref=Object.assign({},row,{direct:!!i.direct,version:rev,group:i.group,category:i.category});
   var b=btn('',function(){
    if(!valid())return;
    wvParitySeriesStack.push({item:i,scope:scope});
    if(wvParitySeriesStack.length>12)wvParitySeriesStack.shift();
    wvParitySeriesLayerOpened=true;details(ref)
   },'wvParitySeriesPick'),art=el('span','wvParitySeriesPoster',title);
   b.setAttribute('aria-label',title);if(cover)art.appendChild(coverImage(cover,true));
   b.appendChild(art);b.appendChild(el('strong','',title));rail.appendChild(b);return rail.children.length>=7
  });
  if(rail.children.length)$('detailSynopsis').parentNode.appendChild(section)
 }).catch(function(){})
}
function wvParitySeriesBack(){
 if(wvParityEpisodeClose(true))return true;
 var prev=wvParitySeriesStack.pop();
 if(!prev||prev.scope!==wvMovieScope()){wvParitySeriesStack=[];return false}
 wvParitySeriesLayerOpened=true;details(prev.item);return true
}
"""


def with_tv_parity_series(html):
    edits=(
        ('</head>',CSS+'</head>'),
        ('function details(i){',JS+'\nfunction details(i){'),
        ("show('detail',true);$('detailPlay').focus();if(i.direct",
         "show('detail',true);$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"),
        ("var backdrop=homeArtSize(d.backdrop_thumb||d.backdrop||d.tmdb_backdrop,'backdrop');\n  if(backdrop)$('detailArt').style.backgroundImage='linear-gradient(0deg,#15101f,transparent 45%),url('+JSON.stringify(backdrop)+')';",
         "wvSeriesDetailArtwork(i,d,current);"),
        ("$('detailSynopsis').textContent=[d.plot,d.cast?'Elenco: '+d.cast:'',d.director?'Direção: '+d.director:'']",
         """if(i.kind==='series'&&!(typeof wvMsxSeriesAllowed==='function'&&wvMsxSeriesAllowed(i)))wvParitySeriesCast(d.cast);
 $('detailSynopsis').textContent=[d.plot,i.kind!=='series'&&d.cast?'Elenco: '+d.cast:'',d.director?'Direção: '+d.director:'']"""),
        ("$('detailClose').onclick=function(){playSerial++;show('detail',false);if(!msxVodRestoreDetail",
         "$('detailClose').onclick=function(){if(chosen&&chosen.kind==='series'&&wvParitySeriesBack())return;playSerial++;show('detail',false);if(!msxVodRestoreDetail"),
    )
    for anchor,value in edits:
        if html.count(anchor)!=1:
            raise ValueError('WhoVision series parity anchor changed: '+anchor[:90])
        html=html.replace(anchor,value,1)
    return html
