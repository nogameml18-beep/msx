"""Capas todas, bonitas e inteiras (prioridade máxima, 2026-12-23).

Diagnóstico (evidência no código anterior):
- A grade usava object-fit:cover num card 2:3: capa fora de 2:3
  (quadrada, 3:4, quase-paisagem) virava "trecho" cortado.
- Erro/timeout/429 de uma capa real avançava direto para a próxima
  candidata/TMDB/placeholder, sem tentar a mesma capa de novo.
- Capa descartada da fila (maxPending) voltava para _wvPosterSrc e
  ninguém reativava: sumia até sair e voltar da tela.
- Cache do cliente parava em 240 capas/8MB e o aquecimento inicial
  em 10+10: catálogo de dezenas de milhares nunca ficava pronto e
  a próxima abertura baixava tudo de novo.
- TMDB de pôster era pedido em w342 (w185 no legado).

Correção, paridade Android/MSX (mesmo bundle /tv):
- Pôster inteiro: object-fit:contain sobre fundo escuro premium;
  capa 2:3 de verdade preenche igual, capa fora do padrão aparece
  inteira, sem recorte. Hero/backdrop e Continue (16:9) intactos.
- Retry com backoff da MESMA capa real antes de cair para a
  próxima candidata/TMDB; forma errada (still paisagem) não repete.
- Fila descartada reativa sozinha com backoff.
- Cache do cliente sobe para 6.000 capas/96MB (teto, poda LRU por
  inserção continua) e a poda completa roda a cada 50 gravações,
  não a cada capa (era O(n²) ao aquecer o catálogo).
- Aquecedor em segundo plano: ao iniciar, depois da Home pronta e
  sem bloquear a abertura (<7s), percorre filmes e séries em
  prioridade mínima, concorrência adaptativa, pausa ao
  reproduzir/ocultar, progresso persistido por aparelho+revisão,
  capas que falharam voltam numa segunda rodada. Ordem:
  Top 10 -> primeira página de cada categoria -> restante A-Z.
  Páginas de 100 com pausa adaptativa (antes: 36/página e pausa
  fixa de 1,2s = 16,3min só de pausa em 29.274 títulos). A fila
  do aparelho e o servidor reservam slots para a capa visível;
  o aquecimento vai pela via 'warm' e nunca compete com a tela.
- TMDB pôster moderno em w500; legado continua w185 (TV antiga).
"""

STYLE = """
<style>
/* ===== Capas inteiras, sem trecho ===== */
body #content .tile .poster,body #content .wvCompactGrid .tile .poster,
body #content .wvVodPosterFrame,body.wvHome #content .homeSection .tile .poster,
body.wvHome #content .homeRankings .tile .poster{
 background:radial-gradient(120% 90% at 50% 0%,#241b38 0%,#151522 55%,#0d0d16 100%)!important}
body #content .tile .poster img,body #content .wvCompactGrid .tile .poster img,
body #content img.wvVodPoster,body.wvHome #content .homeSection .tile .poster img,
body.wvHome #content .homeRankings .tile .poster img,
body.wv-mobile-portrait #content .vodGrid .poster img,
body.wv-mobile-portrait #content .searchGroups .grid .poster img,
body.wv-mobile-portrait #content > .grid .poster img,
body.wv-mobile-portrait #content .homeSection .tile .poster img{
 object-fit:contain!important;object-position:center!important}
/* ===== Top 10: número vazado estilo referência, sem invadir a capa =====
   Antes: algarismo preenchido roxo sólido, fonte .66 do card numa
   coluna de 36% — o glifo do "2" passava da coluna e invadia o
   pôster. Agora: coluna de 34% só do número, pôster de 66% à
   direita (2:3), número outline alinhado à base, atrás do pôster,
   glifo de ~31% do card (nunca encosta na capa) e altura ~65% do
   pôster via scaleY. O "10" condensa no eixo X, mesma altura. */
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .poster{
 width:66%!important;min-width:66%!important;max-width:66%!important;
 margin:0 0 0 34%!important;position:relative!important;z-index:1!important;
 height:calc(var(--wvRankCardW)*.99)!important;
 min-height:calc(var(--wvRankCardW)*.99)!important;
 max-height:calc(var(--wvRankCardW)*.99)!important}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile>.rank{
 width:34%!important;left:0!important;z-index:0!important;
 top:calc(var(--wvRankCardW)*.99)!important;
 transform:translateY(-100%) scaleY(1.42)!important;
 transform-origin:50% 100%!important;
 font-size:calc(var(--wvRankCardW)*.56)!important;
 line-height:.82!important;letter-spacing:-.02em!important;
 text-align:center!important;
 color:#9a83c4!important;-webkit-text-fill-color:#9a83c4!important;
 -webkit-text-stroke:0!important;text-shadow:none!important}
@supports (-webkit-text-stroke:1px black){
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile>.rank{
  color:transparent!important;-webkit-text-fill-color:transparent!important;
  -webkit-text-stroke:2px #e3d5ff!important}
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:focus>.rank,
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile[data-tv-focus]>.rank,
 body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:hover>.rank{
  -webkit-text-fill-color:rgba(139,92,246,.25)!important;
  -webkit-text-stroke:2px #ffffff!important}
}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile:nth-child(10)>.rank{
 font-size:calc(var(--wvRankCardW)*.54)!important;
 letter-spacing:-.04em!important;
 transform:translateY(-100%) scaleX(.50) scaleY(1.42)!important}
body.wvHome #catalog #content .wvHomeView .homeRankings .rankRail.rail .tile .name{
 width:66%!important;max-width:66%!important;margin:6px 0 0 34%!important}
</style>
"""

RUNTIME = r"""
<script>
/* BEGIN WV CAPAS TODAS */
/* Retry da mesma capa real: 429/timeout/fila cheia são transitórios,
   não prova de que a capa da lista não existe. Forma errada (still
   paisagem, naturalWidth>0) não entra aqui. */
function wvCoverRetryDelay(map,url){
 if(!map||!url)return 0;
 var tries=map[url]||0,ticket=url.indexOf('/api/device/artwork-thumb/')===0;
 if(ticket&&tries>=2)return 0;
 if(!ticket&&tries>=1)return 0;
 map[url]=tries+1;
 return ticket?(tries?2600:700):900
}
/* Aquecedor de todas as capas em segundo plano. Prioridade 0 na
   fila compartilhada: capa visível (2-7) sempre passa na frente.
   Não bloqueia a abertura, pausa reproduzindo/oculto, retoma de
   onde parou (progresso por aparelho+revisão, sem token/URL). */
var wvCapasTodasState=null;
function wvCapasTodasStatus(){
 var s=wvCapasTodasState;
 return s?{phase:s.phase,movie:{offset:s.movie.offset,total:s.movie.total,done:s.movie.done,loaded:s.loaded},
           series:{offset:s.series.offset,total:s.series.total,done:s.series.done},
           failed:s.failed,running:s.running}:null
}
function wvCapasTodasStart(){
 var scope=[profileDevice,rev,profileId].join('|');
 if(wvCapasTodasState&&wvCapasTodasState.scope===scope)return;
 var version=rev,auth=token,device=profileDevice;
 function valid(){return active&&token===auth&&rev===version&&profileDevice===device&&v3&&v3.version===version}
 var key='wv-capas-todas-v1:'+device+':'+version;
 var saved=null;
 try{saved=JSON.parse(window.localStorage.getItem(key)||'null')}catch(ignore){}
 function family(name){
  var row=saved&&saved[name];
  return {kind:name,offset:row&&row.offset>0?row.offset:0,
          total:row&&row.total>0?row.total:0,done:!!(row&&row.done),
          catIndex:row&&row.catIndex>0?row.catIndex:0,
          failedOffsets:row&&Array.isArray(row.failedOffsets)?row.failedOffsets.slice(0,400):[]}
 }
 var phase=saved&&saved.phase;
 if(['top10','categories','rest','revisit'].indexOf(phase)<0)
  phase=(saved&&((saved.movie&&saved.movie.offset>0)||(saved.series&&saved.series.offset>0)))?'rest':'top10';
 var state=wvCapasTodasState={scope:scope,phase:phase,movie:family('movie'),series:family('series'),
  loaded:0,failed:0,running:false,seen:Object.create(null),seenCount:0,round:0};
 function persist(){
  try{window.localStorage.setItem(key,JSON.stringify({
   phase:state.phase,
   movie:{offset:state.movie.offset,total:state.movie.total,done:state.movie.done,catIndex:state.movie.catIndex,failedOffsets:state.movie.failedOffsets},
   series:{offset:state.series.offset,total:state.series.total,done:state.series.done,catIndex:state.series.catIndex,failedOffsets:state.series.failedOffsets},
   at:Date.now()}))}catch(ignore){}
 }
 var queue=window.WvArtworkQueue&&window.WvArtworkQueue.shared;
 if(!queue)return;
 var legacy=typeof homeArtLegacy==='function'&&homeArtLegacy();
 var maxSlots=legacy?2:6,slots=maxSlots,failStreak=0,pauseUntil=0;
 /* Pausa adaptativa: página saudável respira proporcional ao
    tempo gasto (teto 500ms); falha respira mais. Sem pausa fixa
    de 1,2s por página. */
 function pagePause(elapsed,failedHere){
  if(failedHere>0)return Math.min(3000,400+failedHere*100);
  return Math.max(60,Math.min(500,Math.round(elapsed*0.08)))
 }
 function loadCover(src){
  return queue.offer({priority:0,valid:valid,load:function(){
   var cache=window.WvHomeArtworkCache;
   if(cache&&/^\/api\/device\/artwork-thumb\/[A-Za-z0-9_-]{32}$/.test(src)&&
      typeof wvHomeArtworkAvailable==='function'&&wvHomeArtworkAvailable()){
    return Promise.resolve(cache.resolve(src,valid,true,false,null,'warm')).then(function(hit){
     if(hit&&hit.url){window.URL.revokeObjectURL(hit.url);return true}
     return false
    },function(){return false})
   }
   return new Promise(function(done){
    var img=document.createElement('img'),settled=false;
    var timer=setTimeout(function(){finish(false)},14000);
    function finish(ok){if(settled)return;settled=true;clearTimeout(timer);
     img.onload=img.onerror=null;done(ok)}
    img.onload=function(){finish(img.naturalWidth>0)};
    img.onerror=function(){finish(false)};
    img.referrerPolicy='no-referrer';img.src=src;
    if(img.complete&&img.naturalWidth>0)finish(true)
   })
  }})
 }
 function warmPage(rows){
  var refs=[];
  rows.forEach(function(row){
   if(!row||row.adult===true||(typeof wvParentalItem==='function'&&wvParentalItem(row)))return;
   var src=homeArtSize(row.thumb||row.poster_url||row.logo,'catalog-poster');
   if(!src||state.seen[src])return;
   state.seen[src]=true;state.seenCount++;
   if(state.seenCount>40000){state.seen=Object.create(null);state.seenCount=0}
   refs.push(src)
  });
  var index=0,failedHere=0;
  function worker(){
   if(index>=refs.length||!valid())return Promise.resolve();
   var src=refs[index++];
   return loadCover(src).then(function(ok){
    if(ok){state.loaded++;failStreak=0;
     if(slots<maxSlots)slots++}
    else{state.failed++;failedHere++;failStreak++;
     /* Host limitando (429) ou rede ruim: reduz e respira em vez
        de martelar todas as capas seguintes; recupera sozinho. */
     if(failStreak>=6){slots=Math.max(2,slots-2);pauseUntil=Date.now()+8000;failStreak=0}
     else if(failStreak>=3)slots=Math.max(2,slots-1)}
    return worker()
   })
  }
  var workers=[];
  for(var n=0;n<Math.min(slots,refs.length||1);n++)workers.push(worker());
  return Promise.all(workers).then(function(){return failedHere})
 }
 function wait(ms){return new Promise(function(done){setTimeout(done,ms)})}
 function step(fam){
  if(!valid())return Promise.resolve(false);
  if(playing||document.hidden)return wait(4000).then(function(){return step(fam)});
  var waitMs=pauseUntil-Date.now();
  if(waitMs>0)return wait(Math.min(waitMs,5000)).then(function(){return step(fam)});
  var offset=fam.offset,startedAt=Date.now();
  return boundedCheck('catalog/vod-browse',{token:auth,version:version,kind:fam.kind,
   order:'az',offset:offset,limit:100,parental_filter:true,artwork_thumbs:true},20000)
  .then(function(data){
   if(!valid()||!data||data.version!==version||!Array.isArray(data.items))return false;
   if(typeof data.total==='number')fam.total=data.total;
   return warmPage(data.items).then(function(failedHere){
    if(!valid())return false;
    if(failedHere&&fam.failedOffsets.indexOf(offset)<0&&fam.failedOffsets.length<400)
     fam.failedOffsets.push(offset);
    fam.offset=offset+data.items.length;
    if(!data.items.length||(fam.total&&fam.offset>=fam.total))fam.done=true;
    persist();
    return {more:!fam.done,pause:pagePause(Date.now()-startedAt,failedHere)}
   })
  },function(){return wait(8000).then(function(){return valid()?{more:true,pause:0}:false})})
  .then(function(next){
   if(!next||!next.more||!valid())return false;
   return wait(next.pause).then(function(){return step(fam)})
  })
 }
 function revisit(fam){
  /* Segunda rodada só nas páginas com falha: capa que falhou por
     429/lentidão volta; capa inexistente não trava o progresso. */
  var offsets=fam.failedOffsets.slice();fam.failedOffsets=[];
  var chain=Promise.resolve();
  offsets.forEach(function(offset){
   chain=chain.then(function(){
    if(!valid()||playing||document.hidden)return wait(3000);
    return boundedCheck('catalog/vod-browse',{token:auth,version:version,kind:fam.kind,
     order:'az',offset:offset,limit:100,parental_filter:true,artwork_thumbs:true},20000)
    .then(function(data){
     if(!valid()||!data||!Array.isArray(data.items))return;
     state.seen=Object.create(null);state.seenCount=0;
     return warmPage(data.items)
    },function(){})
    .then(function(){return wait(300)})
   })
  });
  return chain.then(function(){persist()})
 }
 function browse(args){
  args.token=auth;args.version=version;args.parental_filter=true;args.artwork_thumbs=true;
  return boundedCheck('catalog/vod-browse',args,20000)
 }
 function warmTop10(){
  /* 1) Top 10 de filmes e séries (o que a Home mostra). */
  var chain=Promise.resolve();
  ['movie','series'].forEach(function(kind){
   chain=chain.then(function(){
    if(!valid()||playing||document.hidden)return wait(2000);
    return boundedCheck('catalog/home',{token:auth,version:version,kind:kind,
     home_fast:true,artwork_thumbs:true},20000)
    .then(function(data){
     if(!valid()||!data||!Array.isArray(data.items))return;
     return warmPage(data.items.slice(0,10))
    },function(){})
   })
  });
  return chain
 }
 function warmCategories(fam){
  /* 2) Primeira página de cada categoria (o que o usuário vê ao
     abrir Filmes/Séries), na ordem das categorias da lista. */
  return browse({kind:fam.kind,order:'az',offset:0,limit:1,category_keys:true})
  .then(function(data){
   if(!valid()||!data||!Array.isArray(data.categories))return;
   var cats=data.categories.filter(function(cat){
    return cat&&cat.name&&cat.adult!==true&&
     !(typeof wvParentalItem==='function'&&wvParentalItem(cat))
   });
   var chain=Promise.resolve();
   cats.forEach(function(cat,index){
    chain=chain.then(function attempt(){
     if(!valid()||index<fam.catIndex)return;
     if(playing||document.hidden)return wait(3000).then(attempt);
     var startedAt=Date.now();
     var args={kind:fam.kind,order:'az',offset:0,limit:100,category:String(cat.name)};
     if(cat.cat_key)args.cat_key=cat.cat_key;
     return browse(args).then(function(page){
      if(!valid()||!page||!Array.isArray(page.items))return;
      return warmPage(page.items)
     },function(){}).then(function(){
      fam.catIndex=index+1;persist();
      return wait(pagePause(Date.now()-startedAt,0))
     })
    })
   });
   return chain
  },function(){})
 }
 state.running=true;
 /* Ordem: Top 10 -> categorias -> restante A-Z -> falhas.
    Tudo em segundo plano, retomável por fase. */
 var startPhase=state.phase;
 var chain=Promise.resolve();
 if(startPhase==='top10')
  chain=chain.then(function(){return valid()?warmTop10():null})
   .then(function(){state.phase='categories';persist()});
 if(startPhase==='top10'||startPhase==='categories')
  chain=chain.then(function(){return valid()?warmCategories(state.movie):null})
   .then(function(){return valid()?warmCategories(state.series):null})
   .then(function(){state.phase='rest';persist()});
 chain.then(function(){return valid()?step(state.movie):false})
  .then(function(){return valid()?step(state.series):false})
  .then(function(){state.phase='revisit';persist();
   return valid()&&state.round<1?(state.round++,revisit(state.movie)):null})
  .then(function(){return valid()&&state.round<=1?revisit(state.series):null})
  .then(function(){state.running=false;persist()},function(){state.running=false})
}
(function(){
 var tries=0;
 var timer=setInterval(function(){
  tries++;
  try{
   if(active&&token&&rev&&v3&&v3.version===rev&&!playing&&
      typeof boundedCheck==='function'&&typeof homeArtSize==='function'){
    /* Só depois da Home pronta: abertura nunca espera o aquecedor. */
    if(document.getElementById('wvHomePreload'))return;
    clearInterval(timer);
    if(typeof requestIdleCallback==='function')
     requestIdleCallback(function(){wvCapasTodasStart()},{timeout:6000});
    else setTimeout(wvCapasTodasStart,4000)
   }
  }catch(ignore){}
  if(tries>120)clearInterval(timer)
 },3000);
})();
/* END WV CAPAS TODAS */
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('Capas todas anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def apply(html):
    # TMDB moderno em w500 (legado w185 intacto).
    html = _once(
        html,
        "role==='catalog-poster'&&Number(window.innerWidth)>=900?'w342':legacy?'w185':'w342'",
        "role==='catalog-poster'&&Number(window.innerWidth)>=900?'w500':legacy?'w185':'w500'",
    )
    # Cache do cliente: de 240 capas/8MB para 6.000/96MB; capa
    # individual até 1MB (pôster 480x720 q90 cabe).
    if html.count('8388608') != 2 or html.count('count>240') != 1 or html.count('524288') != 4:
        raise ValueError('Capas todas cache anchor changed')
    html = html.replace('8388608', '100663296')
    html = html.replace('count>240', 'count>6000')
    html = html.replace('524288', '1048576')
    # Poda completa a cada 50 gravações, não a cada capa.
    html = _once(
        html,
        " wvHomeArtworkPendingBytes+=blob.size;\n"
        " wvHomeArtworkWrites=wvHomeArtworkWrites.catch(function(){}).then(function(){\n"
        "  if(!current()||scope!==wvHomeArtworkRetained)return;\n"
        "  return cache.keys()",
        " wvHomeArtworkPendingBytes+=blob.size;\n"
        " var wvTrimArt=(window._wvArtSaveCount=(window._wvArtSaveCount||0)+1)%50===1;\n"
        " wvHomeArtworkWrites=wvHomeArtworkWrites.catch(function(){}).then(function(){\n"
        "  if(!current()||scope!==wvHomeArtworkRetained)return;\n"
        "  if(!wvTrimArt)return cache.put(src,new Response(blob,{headers:{'Content-Type':blob.type,'Content-Length':String(blob.size),'Cache-Control':'private, no-store'}}));\n"
        "  return cache.keys()",
    )
    # Aquecimento inicial: primeira página inteira, não só 10.
    html = _once(html, 'rows.slice(0,10).forEach(function(row){',
                 'rows.slice(0,36).forEach(function(row){')
    html = _once(html, 'seen.count>=40', 'seen.count>=2000')
    # Fila descartada reativa sozinha com backoff.
    html = _once(
        html,
        "if(loaded===null&&valid()&&!img.getAttribute('src'))img._wvPosterSrc=src;",
        "if(loaded===null&&valid()&&!img.getAttribute('src')){img._wvPosterSrc=src;"
        "var wvDrops=(img._wvDropRetry=(img._wvDropRetry||0)+1);"
        "if(wvDrops<=6)setTimeout(function(){"
        "if(valid()&&img._wvPosterSrc===src&&typeof wvLazyPoster==='function')wvLazyPoster(img)"
        "},600*wvDrops)}",
    )
    # Home/grade mobile: retry da mesma capa antes de avançar.
    html = _once(
        html,
        'var cameraDeferred=homeDeferCover(eager),deferred=!eager,img=coverImage(\'\',eager);',
        'var cameraDeferred=homeDeferCover(eager),deferred=!eager,img=coverImage(\'\',eager),wvRetries={};',
    )
    html = _once(
        html,
        " img.onerror=function(){\n"
        "  if(img._wvFireSuspended)return;\n"
        "  if(++n<candidates.length){wvSchedulePoster(img,candidates[n].url,eager?5:2);return}",
        " img.onerror=function(){\n"
        "  if(img._wvFireSuspended)return;\n"
        "  var wvCur=candidates[n]&&candidates[n].url;\n"
        "  var wvDelay=!img.naturalWidth&&wvCur&&typeof wvCoverRetryDelay==='function'?wvCoverRetryDelay(wvRetries,wvCur):0;\n"
        "  if(wvDelay){img.style.visibility='hidden';img.removeAttribute('src');"
        "setTimeout(function(){if(slot.isConnected&&!img.naturalWidth)"
        "wvSchedulePoster(img,wvCur,eager?5:2)},wvDelay);return}\n"
        "  if(++n<candidates.length){wvSchedulePoster(img,candidates[n].url,eager?5:2);return}",
    )
    # Grade TV/MSX: mesmo retry na mesma capa.
    html = _once(
        html,
        "src=candidates.shift()||'',poster=el('img','wvVodPoster'),fallback=false,",
        "src=candidates.shift()||'',poster=el('img','wvVodPoster'),fallback=false,wvRetries={},",
    )
    html = _once(
        html,
        "  poster.onerror=function(){\n"
        "   if(candidates.length){src=candidates.shift();wvSchedulePoster(poster,src,6);return}",
        "  poster.onerror=function(){\n"
        "   var wvDelay=!poster.naturalWidth&&src&&typeof wvCoverRetryDelay==='function'?wvCoverRetryDelay(wvRetries,src):0;\n"
        "   if(wvDelay){poster.style.visibility='hidden';poster.removeAttribute('src');"
        "var wvRetrySrc=src;setTimeout(function(){if(b.isConnected&&valid()&&!poster.naturalWidth)"
        "wvSchedulePoster(poster,wvRetrySrc,6)},wvDelay);return}\n"
        "   if(candidates.length){src=candidates.shift();wvSchedulePoster(poster,src,6);return}",
    )
    # Timeout alinhado ao orçamento do servidor (12s): o cliente
    # esperava 8,5s pelo ticket e abortava o fetch em 7,9s, antes
    # de o servidor responder; a capa real era marcada perdida.
    if html.count('?8500:') != 3 or html.count(',8500)') != 1:
        raise ValueError('Capas todas timeout anchor changed')
    html = html.replace('?8500:', '?14000:').replace(',8500)', ',14000)')
    html = _once(html, 'controller.abort()},7900)', 'controller.abort()},13500)')
    # Via do aquecimento no fetch de capas (reserva de slots no
    # servidor); capa visível segue pela via principal.
    html = _once(
        html,
        'resolve:function(src,valid,cacheMiss,initialized,onCancel){',
        'resolve:function(src,valid,cacheMiss,initialized,onCancel,lane){',
    )
    html = _once(
        html,
        'done(window.WvHomeArtworkCache.resolve(src,valid,cacheMiss,true,onCancel))',
        'done(window.WvHomeArtworkCache.resolve(src,valid,cacheMiss,true,onCancel,lane))',
    )
    html = _once(
        html,
        "var options={credentials:'same-origin',cache:'no-store',redirect:'error'};",
        "var options={credentials:'same-origin',cache:'no-store',redirect:'error',"
        "headers:{'X-WV-Artwork-Lane':lane==='warm'?'warm':'visible'}};",
    )
    html = _once(html, '</head>', STYLE + '</head>')
    html = _once(html, '</body>', RUNTIME + '</body>')
    return html
