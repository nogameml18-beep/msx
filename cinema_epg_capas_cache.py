"""EPG/capas/cache instantaneo (pedido do usuario, 2026-12-22).

Capas de series: still paisagem de episodio nao vira capa retrato
cortada. Se a arte da lista carrega em paisagem num card de filme/serie,
ela e tratada como candidata invalida e o fluxo existente tenta a
proxima arte real / complemento TMDB / placeholder limpo. A capa
agrupada do servidor (catalog_store) ja nao promove still de episodio.

Cache instantaneo: apos a primeira abertura/sincronizacao, categorias e
primeira pagina abrem do cache persistente do cliente (localStorage,
chave por aparelho+revisao da lista+versao do app) e revalidam em
segundo plano sem travar; revisao nova nunca le dado da lista antiga.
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
function wvCatCacheRead(key){
 try{
  var raw=window.localStorage.getItem(key);
  if(!raw||raw.length>131072)return null;
  var entry=JSON.parse(raw);
  if(!entry||entry.rev!==rev||typeof entry.at!=='number'||
     entry.at>Date.now()+60000||Date.now()-entry.at>604800000)return null;
  return entry.data
 }catch(ignore){return null}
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
        "if((i.kind==='series'&&img.naturalWidth>img.naturalHeight)||"
        "(i.kind==='movie'&&img.naturalWidth>img.naturalHeight*1.2)){"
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
        "if((i.kind==='series'&&poster.naturalWidth>poster.naturalHeight)||"
        "poster.naturalWidth>poster.naturalHeight*1.2){poster.style.visibility='hidden';"
        "if(typeof poster.onerror==='function')poster.onerror();return}"
        "placeholder.hidden=true;frame.classList.remove('wvCoverFrameMissing');"
        "poster.style.visibility='visible'};",
    )

    # --- Cache API de capas tambem fora da Home (categorias) ---
    # O escopo continua exigindo sessao/revisao/titular atuais; so sai a
    # exigencia de estar na Home, que impedia guardar capa de categoria.
    html = _once(
        html,
        "if(!active||!token||!homeView()||!v3||",
        "if(!active||!token||!v3||",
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
        "  /* Pinta ja; revalida sem travar e so atualiza o cache. */\n"
        "  fresh().then(function(data){if(rev===version)wvCatCacheWrite(key,data)},"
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
    # 'Carregando canais...'. So live, primeira pagina, sem busca e
    # fora do MSX (filtro parental nao entra na chave).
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
        "var key=!msxCinema&&kind==='live'&&!q&&!(cursor||0)?"
        "wvCatCacheKey('page',{kind:kind,category:category,after:0}):'';"
        "if(!key)return fresh().then(paint);"
        "var cached=wvCatCacheRead(key);"
        "if(cached){fresh().then(function(data)"
        "{if(rev===version)wvCatCacheWrite(key,data)},function(){});"
        "return Promise.resolve(paint(JSON.parse(JSON.stringify(cached))))}"
        "return fresh().then(function(data)"
        "{if(rev===version)wvCatCacheWrite(key,data);return paint(data)})}",
    )
    return html
