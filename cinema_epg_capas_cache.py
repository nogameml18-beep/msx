"""EPG/capas/cache instantaneo (pedido do usuario, 2026-12-22).

Capas de series: still paisagem de episodio nao vira capa retrato
cortada. Se a arte da lista carrega em paisagem num card de filme/serie,
ela e tratada como candidata invalida e o fluxo existente tenta a
proxima arte real / complemento TMDB / placeholder limpo. A capa
agrupada do servidor (catalog_store) ja nao promove still de episodio.

Cache instantaneo: apos a primeira abertura/sincronizacao, categorias e
primeira pagina abrem do cache persistente do cliente (localStorage,
chave por aparelho+revisao da lista+versao do app). Dentro da janela de
frescor (15 min) nao ha pedido de catalogo nenhum; passada ela, pinta do
cache e revalida em segundo plano sem travar (conteudo novo entra na
proxima pintura); revisao nova nunca le dado da lista antiga. A primeira
pagina M3U ao vivo tambem e instantanea no MSX, com o filtro parental
na chave (nunca mistura escopos).
As capas (tickets artwork-thumb) passam a usar a Cache API tambem fora
da Home, com o mesmo escopo autenticado (aparelho+revisao+titular+
logout+digest da sessao) e teto limitado; sem suporte, o carregamento
normal continua. Nenhum dado ficticio; sem backdrop-filter; ES5.
"""

RUNTIME = r"""
<script>
/* BEGIN WV CATEGORY CACHE */
/* Categorias/primeira pagina: pintura instantanea da revisao atual +
   revalidacao em segundo plano. Chave por aparelho+revisao+versao do
   app; nada de token, URL de stream ou categoria adulta e guardado. */
var wvCatCachePrefix='wv-cat-cache-v1:';
function wvCatCacheKey(action,args){
 if(!args||typeof APP_VERSION!=='string'||!profileDevice||!rev)return '';
 if(action==='categories'&&['live','movie','series'].indexOf(args.kind)>=0)
  return wvCatCachePrefix+[profileDevice,rev,APP_VERSION,'categories',args.kind].join(':');
 if(action==='page'&&['live','movie','series'].indexOf(args.kind)>=0&&
    Number(args.after||0)===0&&!args.adult_category&&!args.query)
  return wvCatCachePrefix+[profileDevice,rev,APP_VERSION,'page',args.kind,
   String(args.category==null?'':args.category),String(args.order||'provider')].join(':');
 return ''
}
var wvCatCacheFreshMs=900000;
function wvCatCacheEntry(key){
 try{
  var raw=window.localStorage.getItem(key);
  if(!raw||raw.length>131072)return null;
  var entry=JSON.parse(raw);
  if(!entry||entry.rev!==rev||typeof entry.at!=='number'||
     entry.at>Date.now()+60000||Date.now()-entry.at>604800000)return null;
  return entry
 }catch(ignore){return null}
}
function wvCatCacheRead(key){
 var entry=wvCatCacheEntry(key);
 return entry?entry.data:null
}
function wvCatCacheFresh(key){
 var entry=wvCatCacheEntry(key);
 return !!entry&&Date.now()-entry.at<=wvCatCacheFreshMs
}
function wvCatCacheWrite(key,data){
 try{
  if(!data||typeof data!=='object')return;
  if(Array.isArray(data.items)&&data.items.some(function(i){return i&&i.adult===true}))return;
  var raw=JSON.stringify({rev:rev,at:Date.now(),data:data});
  if(raw.length>131072)return;
  var store=window.localStorage,entries=[];
  for(var n=store.length-1;n>=0;n--){
   var old=store.key(n);
   if(!old||old.indexOf(wvCatCachePrefix)!==0||old===key)continue;
   /* Revisao antiga nunca volta a ser lida: poda na escrita. */
   if(old.indexOf(wvCatCachePrefix+profileDevice+':'+rev+':')!==0){store.removeItem(old);continue}
   var parsed=null;
   try{parsed=JSON.parse(store.getItem(old)||'null')}catch(ignore){}
   if(!parsed||typeof parsed.at!=='number')store.removeItem(old);
   else entries.push({key:old,at:parsed.at})
  }
  entries.sort(function(a,b){return b.at-a.at});
  for(var j=15;j<entries.length;j++)store.removeItem(entries[j].key);
  store.setItem(key,raw)
 }catch(ignore){}
}
/* END WV CATEGORY CACHE */
</script>
"""


def _once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('EPG/capas/cache anchor changed: ' + old[:90])
    return html.replace(old, new, 1)


def _one_of(html, alternatives, new):
    matches = [(old, html.count(old)) for old in alternatives]
    if sum(count for _, count in matches) != 1:
        raise ValueError('EPG/capas/cache anchor changed: ' + alternatives[0][:90])
    return _once(html, next(old for old, count in matches if count == 1), new)


def apply(html):
    html = _once(html, '</body>', RUNTIME + '</body>')

    # #187 and #188 have distinct exact onload anchors. Both are supported
    # without relaxing the one-match guard. Keep #188's strict portrait
    # rejection for series while adding #189's movie handling.
    html = _one_of(
        html,
        (
            "img.onload=function(){if(!img._wvFireSuspended){placeholder.hidden=true;"
            "img.style.visibility='visible'}};",
            "img.onload=function(){if(!img._wvFireSuspended){if(i.kind==='series'&&"
            "img.naturalWidth>img.naturalHeight){img.onerror();return}placeholder.hidden=true;"
            "img.style.visibility='visible'}};",
        ),
        "img.onload=function(){if(img._wvFireSuspended)return;"
        "if((i.kind==='series'||i.kind==='movie')&&(img.naturalWidth<64||img.naturalHeight<96||"
        "(i.kind==='series'?img.naturalWidth>img.naturalHeight:img.naturalWidth>img.naturalHeight*1.08))){"
        "img.style.visibility='hidden';if(typeof img.onerror==='function')img.onerror();return}"
        "placeholder.hidden=true;img.style.visibility='visible'};",
    )
    html = _one_of(
        html,
        (
            "poster.onload=function(){if(poster.naturalWidth){placeholder.hidden=true;"
            "frame.classList.remove('wvCoverFrameMissing');poster.style.visibility='visible'}};",
            "poster.onload=function(){if(poster.naturalWidth){if(i.kind==='series'&&"
            "poster.naturalWidth>poster.naturalHeight){poster.onerror();return}placeholder.hidden=true;"
            "frame.classList.remove('wvCoverFrameMissing');poster.style.visibility='visible'}};",
        ),
        "poster.onload=function(){if(!poster.naturalWidth)return;"
        "if((i.kind==='series'||i.kind==='movie')&&(poster.naturalWidth<64||poster.naturalHeight<96||"
        "(i.kind==='series'?poster.naturalWidth>poster.naturalHeight:poster.naturalWidth>poster.naturalHeight*1.08))){poster.style.visibility='hidden';"
        "if(typeof poster.onerror==='function')poster.onerror();return}"
        "placeholder.hidden=true;frame.classList.remove('wvCoverFrameMissing');"
        "poster.style.visibility='visible'};",
    )

    html = _once(html,
        "function missing(){if(!wvPosterAttached(img)||img.naturalWidth>0)return;wvMarkMissingCover(placeholder);if(onFailure)onFailure(i)}",
        "function missing(){if(!wvPosterAttached(img)||(img.naturalWidth>0&&img.style.visibility==='visible'))return;wvMarkMissingCover(placeholder);if(onFailure)onFailure(i);"
        "if(!homeView())wvRetryCatalogPoster(i,img,slot,function(){triedFallback=false;n=0;fetchFallback()})}")
    html = _once(html,
        "if(url&&!candidates.some(function(row){return row.url===url})){wvSchedulePoster(img,url,eager?5:2);return}",
        "if(url&&(img._wvCatalogRetry||!candidates.some(function(row){return row.url===url}))){wvSchedulePoster(img,url,eager?5:2);return}")
    html = _once(html,
        "function missing(){if(wvPosterAttached(poster)&&valid()&&!poster.naturalWidth){wvMarkMissingCover(placeholder);frame.classList.add('wvCoverFrameMissing')}}",
        "function missing(){if(wvPosterAttached(poster)&&valid()&&!(poster.naturalWidth&&poster.style.visibility==='visible')){wvMarkMissingCover(placeholder);frame.classList.add('wvCoverFrameMissing');"
        "wvRetryCatalogPoster(i,poster,b,function(){if(valid()){fallback=false;recover()}})}}")
    html = _once(html,
        "if(url){url=homeArtSize(url,'catalog-poster')}if(url&&url!==src){src=url;wvSchedulePoster(poster,url,6)}else missing()",
        "if(url){url=homeArtSize(url,'catalog-poster')}if(url&&(url!==src||poster._wvCatalogRetry)){src=url;wvSchedulePoster(poster,url,6)}else missing()")

    # --- Cache API de capas tambem fora da Home (categorias) ---
    # O escopo continua exigindo sessao/revisao/titular atuais; so sai a
    # exigencia de estar na Home, que impedia guardar capa de categoria.
    html = _once(
        html,
        "if(!active||!token||!homeView()||!v3||",
        "if(!active||!token||!v3||wvParentalViewing||wvParentalLease||",
    )
    # Teto da Cache API: primeira dobra + categorias sincronizadas.
    html = _once(
        html,
        "if(wvHomeArtworkPendingBytes+blob.size>2097152)return;",
        "if(wvHomeArtworkPendingBytes+blob.size>8388608)return;",
    )
    html = _once(
        html,
        "(total>2097152||count>24)",
        "(total>8388608||count>240)",
    )

    # --- Categorias/primeira pagina instantaneas (SWR persistente) ---
    html = _once(
        html,
        "function directPost(action,args){return post('xtream/'+action,"
        "Object.assign({token:token,version:v3.version},args))}",
        "function directPost(action,args){\n"
        " var key=wvCatCacheKey(action,args),version=v3.version;\n"
        " function fresh(){return post('xtream/'+action,"
        "Object.assign({token:token,version:version},args))}\n"
        " if(!key)return fresh();\n"
        " var cached=wvCatCacheRead(key);\n"
        " if(cached){\n"
        "  /* Fresco: zero pedidos. Velho: pinta ja e revalida em fundo. */\n"
        "  if(!wvCatCacheFresh(key))fresh().then(function(data){if(rev===version)wvCatCacheWrite(key,data)},"
        "function(){});\n"
        "  return Promise.resolve(JSON.parse(JSON.stringify(cached)))\n"
        " }\n"
        " return fresh().then(function(data){"
        "if(rev===version)wvCatCacheWrite(key,data);return data})\n"
        "}",
    )

    # --- Primeira pagina M3U tambem instantanea (mesmo SWR) ---
    # Antes so o caminho Xtream (directPost) pintava do cache; a
    # lista M3U buscava a categoria na rede a cada troca e segurava
    # 'Carregando canais...'. So live, primeira pagina, sem busca.
    # MSX entra com o filtro parental na chave (escopo separado).
    html = _once(
        html,
        "function pageV3(kind,category,q,cursor,lim){"
        "var args={token:token,version:v3.version,after:cursor||0,"
        "limit:Math.min(WV_CLIENT_PAGE,lim||WV_CLIENT_PAGE)};"
        "if(kind)args.kind=kind;if(category)args.category=category;"
        "if(q)args.query=q;"
        "if(msxCinema){args.parental_filter=true;"
        "if(msxRestrictedLabel(category))args.adult_category=true}"
        "return post('catalog/page',args).then(function(d)"
        "{d.items=d.items.map(function(i)"
        "{i.group=i.category;i.version=d.version;return i});return d})}",
        "function pageV3(kind,category,q,cursor,lim){"
        "var args={token:token,version:v3.version,after:cursor||0,"
        "limit:Math.min(WV_CLIENT_PAGE,lim||WV_CLIENT_PAGE)};"
        "if(kind)args.kind=kind;if(category)args.category=category;"
        "if(q)args.query=q;"
        "if(msxCinema){args.parental_filter=true;"
        "if(msxRestrictedLabel(category))args.adult_category=true}"
        "var version=v3.version;"
        "function fresh(){return post('catalog/page',args)}"
        "function paint(d){d.items=d.items.map(function(i)"
        "{i.group=i.category;i.version=d.version;return i});return d}"
        "var key=kind==='live'&&!q&&!(cursor||0)&&!args.adult_category?"
        "wvCatCacheKey('page',{kind:kind,category:category,after:0,"
        "order:msxCinema?'msx-family':'provider'}):'';"
        "if(!key)return fresh().then(paint);"
        "var cached=wvCatCacheRead(key);"
        "if(cached){if(!wvCatCacheFresh(key))fresh().then(function(data)"
        "{if(rev===version)wvCatCacheWrite(key,data)},function(){});"
        "return Promise.resolve(paint(JSON.parse(JSON.stringify(cached))))}"
        "return fresh().then(function(data)"
        "{if(rev===version)wvCatCacheWrite(key,data);return paint(data)})}",
    )
    return improve_initial_artwork(html)

# Startup uses the existing authorized revision, not a new provider request
# for each image. Bound all prewarming by the shared six-slot queue.
def improve_initial_artwork(html):
    # A decoder may assign src asynchronously; a src-less visible candidate
    # is pending artwork, not evidence of completed startup.
    html = _once(html,
        "var hero=job.root.querySelector('.heroActions button'),",
        "var artPending=false,hero=job.root.querySelector('.heroActions button'),")
    html = _once(html,
        "if(images.length>=7)return true;",
        "if(images.length>=12)return true;")
    html = _once(html,
        """if(job.seen.indexOf(img)!==-1||job.total>=7||!(img.getAttribute('src')||img.currentSrc))return;
    job.seen.push(img);job.total++;job.queued.push(img);
    img.setAttribute('fetchpriority','high')""",
        """img.setAttribute('fetchpriority','high');
    var placeholder=img._wvPosterPlaceholder;
    if(!(img.getAttribute('src')||img.currentSrc)){
     if(!placeholder||!placeholder.classList.contains('wvCoverMissing')){
      artPending=true;
      if(typeof activateDeferredPoster==='function')activateDeferredPoster(img)
     }
     return
    }
    if(job.seen.indexOf(img)!==-1||job.total>=12)return;
    job.seen.push(img);job.total++;job.queued.push(img)""")
    html = _once(html,
        "(hero&&(ranks===2||settled)||settled&&!content)&&job.done===job.total",
        "(hero&&(ranks===2||settled)||settled&&!content)&&!artPending&&job.done===job.total")
    # Keep the absolute 6.9-second entry deadline; a solo profile formerly
    # opened forcibly after 1.4s, even before the fast provider image arrived.
    html = _once(html,
        "Math.min(wvEntryRemaining(),choices.length?7000:1400)",
        "Math.min(wvEntryRemaining(),choices.length?7000:2700)")
    # Wait a little on a selected profile but never reset the main deadline.
    html = _once(html,
        "current.profileDeadline=setTimeout(function(){finish(current)},1300);",
        "current.profileDeadline=setTimeout(function(){finish(current)},Math.min(2200,typeof wvEntryRemaining==='function'?wvEntryRemaining():2200));")
    html = _once(html,
        "img.width=185;img.height=278;img._wvPosterPlaceholder=placeholder;",
        "img.width=185;img.height=278;img._wvPosterPlaceholder=placeholder;img._wvPrivateArtwork=wvParentalItem(i);")
    html = _once(html,
        "var version=rev,owner=profileDevice,scopeToken=token,stamp=(img._wvPosterStamp||0)+1;",
        "var version=rev,owner=profileDevice,pid=profileId,scopeToken=token,stamp=(img._wvPosterStamp||0)+1;")
    html = _once(html,
        "return version===rev&&owner===profileDevice&&scopeToken===token&&stamp===img._wvPosterStamp&&",
        "return version===rev&&owner===profileDevice&&(!img._wvPrivateArtwork||pid===profileId)&&scopeToken===token&&stamp===img._wvPosterStamp&&")
    html = _once(html,
        "b._wvPosterImage=poster;poster._wvPosterSrc=src;poster._wvPosterPlaceholder=placeholder;",
        "b._wvPosterImage=poster;poster._wvPosterSrc=src;poster._wvPosterPlaceholder=placeholder;poster._wvPrivateArtwork=wvParentalItem(i);")
    html = _once(html,
        "drawHomeRail(rail,state);\n}",
        """drawHomeRail(rail,state);
 if(state.rank&&state.entries.length&&homeView()){
  var kind=state.entries[0].kind,key=msxVodScope(kind),rows=state.entries.slice(state.priority?8:0,10);
  // The remaining Top10 posters need not block the entry. Prepare only
  // authorized ticket images in idle queue slots for the next scroll.
  setTimeout(function(){if(msxVodScope(kind)===key)wvWarmCatalogPosters(rows,key,kind)},1000)
 }
}""")
    html = _once(html,
        "button._wvPosterImage=img;img._wvPosterPlaceholder=stub;",
        "button._wvPosterImage=img;img._wvPosterPlaceholder=stub;img._wvPrivateArtwork=wvParentalItem(item);")
    html = _once(html,
        "img.alt='';img._wvEditorialKey=detailKey(i);",
        "img.alt='';img._wvEditorialKey=detailKey(i);img._wvPrivateArtwork=wvParentalItem(i);")
    # Warm both first-page catalogues using the same grants as the real TV
    # grid and phone grid. No raw URL or page body is written to localStorage.
    html = _once(html,
        "function msxVodPrefetch(){",
        """var wvInitialPosterWarm={};
function wvWarmCatalogPosters(rows,key,kind){
 var cache=window.WvHomeArtworkCache,queue=window.WvArtworkQueue&&window.WvArtworkQueue.shared;
 if(!cache||!queue||!Array.isArray(rows))return;
 function valid(){return active&&!playing&&msxVodScope(kind)===key&&homeView()&&!wvParentalViewing}
 var seen=wvInitialPosterWarm[kind];
 if(!seen||seen.key!==key)seen=wvInitialPosterWarm[kind]={key:key,refs:Object.create(null),count:0};
 rows.slice(0,10).forEach(function(row){
  if(!row||wvParentalItem(row))return;
  var src=homeArtSize(row.poster_url||row.thumb||row.logo,'catalog-poster');
  if(!/^\\/api\\/device\\/artwork-thumb\\/[A-Za-z0-9_-]{32}$/.test(src))return;
  if(seen.refs[src]||seen.count>=40||!valid())return;seen.refs[src]=true;seen.count++;
  // Older TV engines cannot use CacheStorage. Warm the same authorized
  // server thumbnail (HTTP private revalidation) with the shared queue.
  var warm=typeof wvHomeArtworkAvailable==='function'&&!wvHomeArtworkAvailable()?
   queue.image(document.createElement('img'),src,valid,1,8500):
   queue.offer({priority:1,valid:valid,load:function(){
    return Promise.resolve(cache.resolve(src,valid,true)).then(function(hit){
     if(hit&&hit.url){window.URL.revokeObjectURL(hit.url);return true}return false
    })
   }});
  warm.then(function(ok){if(!ok){delete seen.refs[src];seen.count--}})
 })
}
function msxVodPrefetch(){""")
    html = _once(html,
        "['movie'].forEach(function(kind){\n   var key=msxVodScope(kind)",
        "['movie','series'].forEach(function(kind){\n   var key=msxVodScope(kind)")
    html = _once(html,
        "var params={token:token,version:rev,kind:kind,order:'az',offset:0,limit:WV_CLIENT_PAGE,parental_filter:true,artwork_thumbs:true};",
        "var params={token:token,version:rev,kind:kind,order:'az',offset:0,limit:WV_CLIENT_PAGE,parental_filter:true,artwork_thumbs:true,category_keys:true};")
    html = _once(html,
        "if(msxVodPrimed[kind]===job&&msxVodScope(kind)===key)job.response=d;",
        "if(msxVodPrimed[kind]===job&&msxVodScope(kind)===key&&d&&d.version===rev){job.response=d;wvWarmCatalogPosters(d.items,key,kind)}")
    html = _once(html,
        "msxVodIdle=setTimeout(run,2100)",
        "msxVodIdle=setTimeout(run,800)")
    return html
