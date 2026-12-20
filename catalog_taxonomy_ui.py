"""Lightweight HTML catalogue controls, shared by Android and MSX Cinema."""

SCRIPT=r"""
/* BEGIN CATALOG TAXONOMY UI */
function wvCategoryCaption(value){return String(value==null?'':value).replace(/^\s*(?:\|\s*)+/,'').trim()}
function wvCategoryBand(row){
 var label=wvCategoryCaption(row.label||row.name||'');
 if(row.adult===true||/^🔒\s*/.test(label)||/(?:^|\s)(?:\+18|18\+|adult[oa]s?|xxx)(?:\b|$)/i.test(label))return 2;
 return /^(?:colet[aâ]n[ei]a|shows?)(?:\s*[:|/—–-]|\s*$)/i.test(label)?1:0
}
function wvCategoryCount(value){return typeof value==='number'&&isFinite(value)&&value>=0&&Math.floor(value)===value?value:null}
function wvCategoryCountText(value){var n=wvCategoryCount(value);return n===null?'':n.toLocaleString('pt-BR')}
function wvCatalogCountSnapshot(data,prior){
 var revision=data.playlist_revision_hash||data.version,groups=Array.isArray(data.categories)?data.categories:null,total=wvCategoryCount(data.catalog_total);
 if(prior&&prior.revision===revision)return prior;
 if(data.counts_ready===false||!groups||total===null)return null;
 var counts=Object.create(null),valid=true;
 groups.forEach(function(group){var n=wvCategoryCount(group.count);if(n===null)valid=false;counts[String(group.id)]=n});
 return valid?{revision:revision,total:total,recent:wvCategoryCount(data.recent_total),counts:counts}:null
}
function wvCategoryPickerClose(id,restore){
 var modal=$(id);if(!modal||!modal._wvCategoryClose)return false;
 modal._wvCategoryClose(restore);return true
}
function wvRefreshCategoryPicker(id){
 var modal=$(id);if(modal&&modal._wvCategoryCounts)modal._wvCategoryCounts()
}
function wvCloseCategoryChoosers(restore){
 return wvCategoryPickerClose('wvParityCategoryDialog',restore)||wvCategoryPickerClose('wvParityPortraitCats',restore)||
        wvCategoryPickerClose('wvLiveCategoryPicker',restore)
}
function wvCategoryPicker(cfg){
 if($(cfg.id))return false;
 var pane=el('section','wvParityCategoryDialog wvTaxPicker '+(cfg.className||'')),box=el('article'),fixed=el('div','wvTaxFixed'),
     title=el('h2','',cfg.title),controls=el('div','wvTaxControls'),search=el('input','search wvTaxFilter'),
     rows=el('div','wvParityCategoryRows wvTaxRows'),nav=el('div','wvTaxNav'),pageNo=el('span',''),size=7,
     opts=[],nodes=[],cursor=0,page=0,filter='',remote=false,serial=0,groups=(cfg.groups||[]).slice();
 groups.sort(function(a,b){return wvCategoryBand(a)-wvCategoryBand(b)||a.label.localeCompare(b.label,'pt-BR')});
 pane.id=cfg.id;pane.tabIndex=-1;pane.setAttribute('role','dialog');pane.setAttribute('aria-modal','true');
 pane.setAttribute('aria-label',cfg.title);pane._wvCategoryClose=close;pane._wvCategoryCounts=refreshCounts;
 search.type='search';search.placeholder='Filtrar categorias';search.setAttribute('aria-label','Filtrar categorias');
 var closeButton=btn(cfg.closeLabel||'Fechar',function(){close(true)}),prev=btn('Anterior',function(){turn(-1)}),next=btn('Próxima',function(){turn(1)});
 box.appendChild(title);controls.appendChild(search);controls.appendChild(closeButton);box.appendChild(controls);
 box.appendChild(fixed);box.appendChild(rows);box.appendChild(nav);nav.appendChild(prev);nav.appendChild(pageNo);nav.appendChild(next);
 cfg.host.appendChild(pane);pane.appendChild(box);
 function close(restore){
  window.removeEventListener('keydown',key,true);
  if(pane.parentNode)pane.parentNode.removeChild(pane);
  if(restore!==false&&cfg.valid()&&cfg.opener&&cfg.opener.isConnected)cfg.focus(cfg.opener)
 }
 function pick(data){
  close(false);if(cfg.valid())cfg.select(data)
 }
 function paintCount(node){
  var data=node._wvTaxData;if(!data)return;
  var text=wvCategoryCountText(cfg.readCount?cfg.readCount(data):data.count),count=node._wvTaxCount;
  if(text===''){if(count){node.removeChild(count);node._wvTaxCount=null}return}
  if(!count){count=node._wvTaxCount=el('small','wvTaxCount',text);node.appendChild(count)}
  else if(count.textContent!==text)count.textContent=text
 }
 function refreshCounts(){if(cfg.valid())nodes.forEach(paintCount)}
 function button(data,host){
  var node=btn('',function(){pick(data)},'wvTaxChoice');
  node.id=cfg.id+'Choice'+(++serial);node.tabIndex=-1;node.setAttribute('aria-pressed',String(data.id===cfg.selected));
  node.appendChild(el('span','wvTaxLabel',data.label));
  node._wvTaxData=data;paintCount(node);
  host.appendChild(node);nodes.push(node);return node
 }
 function paint(i){
  if(nodes[cursor])nodes[cursor].classList.remove('wvTaxFocus');
  cursor=Math.max(0,Math.min(nodes.length-1,i));if(!nodes[cursor])return;
  nodes[cursor].classList.add('wvTaxFocus');
 }
 function draw(initial){
  var term=filter,visible=groups.filter(function(row){return !term||titleMatches(row.label,term)});
  if(initial){var chosen=visible.findIndex(function(row){return row.id===cfg.selected});if(chosen>=0)page=Math.floor(chosen/size)}
  page=Math.max(0,Math.min(Math.ceil(visible.length/size)-1,page));rows.textContent='';fixed.textContent='';nodes=[closeButton,search];
  var marked=-1;
  (cfg.shortcuts||[]).forEach(function(data){button(data,fixed);if(data.id===cfg.selected)marked=nodes.length-1});
  visible.slice(page*size,page*size+size).forEach(function(data){button(data,rows);if(data.id===cfg.selected)marked=nodes.length-1});
  if(!visible.length)rows.appendChild(el('p','caption',term?'Nenhuma categoria para este filtro.':'Nenhuma categoria disponível.'));
  prev.disabled=page===0;next.disabled=(page+1)*size>=visible.length;
  pageNo.textContent=visible.length>size?String(page+1)+' / '+Math.ceil(visible.length/size):'';
  nav.hidden=visible.length<=size;
  if(initial)paint(marked>=0?marked:0);else paint(0)
 }
 function turn(step){if(step<0?prev.disabled:next.disabled)return;page+=step;draw(false);paint(2+(cfg.shortcuts||[]).length)}
 function key(event){
  if(!pane.isConnected||!cfg.valid()){close(false);return}
  var k=normalizedRemoteKey(event),typing=document.activeElement===search;
  if(k==='Escape'||k==='BrowserBack'||k==='Backspace'&&!typing){event.preventDefault();event.stopImmediatePropagation();close(true);return}
  if(k!=='Tab'&&k!=='Enter'&&!/^Arrow(Up|Down|Left|Right)$/.test(k))return;
  if(typing&&/^(?:ArrowLeft|ArrowRight)$/.test(k))return;
  event.preventDefault();event.stopImmediatePropagation();
  if(typing&&k==='Enter'){pane.focus();paint(2+(cfg.shortcuts||[]).length);return}
  if(!remote||typing){pane.focus();remote=true}
  if(k==='ArrowLeft'||k==='ArrowRight'){turn(k==='ArrowLeft'?-1:1);return}
  if(k==='Enter'){
   if(!event.repeat&&nodes[cursor]){if(nodes[cursor]===search)search.focus();else nodes[cursor].click()}return
  }
  var step=k==='ArrowUp'||k==='Tab'&&event.shiftKey?-1:1;
  if(k!=='Tab'&&step>0&&cursor===nodes.length-1&&!next.disabled){turn(1);return}
  if(k!=='Tab'&&step<0&&cursor===2+(cfg.shortcuts||[]).length&&!prev.disabled){turn(-1);paint(nodes.length-1);return}
  paint((cursor+step+nodes.length)%nodes.length)
 }
 search.oninput=function(){filter=search.value.trim().slice(0,120);page=0;draw(false);paint(1)};
 pane.onclick=function(e){if(e.target===pane)close(true)};
 window.addEventListener('keydown',key,true);draw(true);pane.focus();return true
}
function wvLiveNonProgramLabel(row){
 var name=String(row&&row.name||'').replace(/^[|\s]+/,'').trim();
 return /^filmes?\s+e\s+s[eé]ries?\s+sempre\s+atualizad[oa]s?\b/i.test(name)||
  /^(?:aviso\b|comunicado\b|leia antes\b|atenção\b|banner\b|anúncio\b|propaganda\b|informativo\b|teste(?:\s+do\s+provedor)?$)/i.test(name)
}
var wvPortraitCatalogStates=Object.create(null);
function wvTaxPortraitVod(c,valid,kind){
 if(!wvIsMobile()||!v3||!cinemaOnly||!msxCinema||
     /(?:Windows NT|Win32|Win64|Roku|VIDAA)/i.test(navigator.userAgent||''))return false;
 var version=v3.version,auth=token,direct=!!v3.direct,scope=msxVodScope(kind),state=wvPortraitCatalogStates[kind];
 if(!state||state.scope!==scope){
  state=wvPortraitCatalogStates[kind]={scope:scope,hash:'',snapshot:null,groups:null,entries:Object.create(null),state:'syncing',quick:'',category:null}
 }
 var shell=el('div','vodCinema'),sidebar=el('aside','vodCategories'),catList=el('div','liveScroll'),
     main=el('section','vodMain'),header=el('div','vodHeader'),headingBox=el('div','vodHeading'),
     type=kind==='series'?'Séries':'Filmes',heading=el('h1','',type),order=el('select'),displayAt=after,
     focus=vodFocus,chooser=btn('Categorias',pick,'wvParityCategories'),search=btn('Pesquisar',function(){$('searchShortcut').click()},'wvTaxPortraitSearch'),
     status=el('p','caption vodCount','Carregando categorias…'),grid=el('div','grid vodGrid'),nav=el('div','toolbar vodPagination'),tries=0;
 vodFocus='';shell.id='wvTaxPortraitCatalog';
 shell.appendChild(sidebar);sideBarBuild();shell.appendChild(main);
 header.appendChild(headingBox);headingBox.appendChild(el('span','vodEyebrow',type.toUpperCase()));headingBox.appendChild(heading);
 header.appendChild(order);main.appendChild(header);header.appendChild(chooser);header.appendChild(search);
 search.setAttribute('aria-label','Pesquisar títulos');chooser.setAttribute('aria-haspopup','dialog');
 order.setAttribute('aria-label','Ordem da lista');
 [['provider','Ordem da lista'],['az','A–Z'],['za','Z–A'],['recent','Recém adicionados']]
 .forEach(function(option){var node=el('option','',option[1]);node.value=option[0];order.appendChild(node)});
 order.value=vodOrder;order.onchange=function(){vodOrder=order.value;vodFocus='order';resetPage();render()};
 main.appendChild(status);status.setAttribute('role','status');
 main.appendChild(grid);grid.setAttribute('aria-label','Títulos da categoria');main.appendChild(nav);c.appendChild(shell);
 function alive(){return !!(valid()&&shell.isConnected&&scope===msxVodScope(kind)&&wvPortraitCatalogStates[kind]===state)}
 function sideBarBuild(){sidebar.setAttribute('aria-label','Categorias de '+type.toLowerCase());sidebar.appendChild(catList)}
 function personal(name){
  var rows=name==='favorite'?favs:readResume(),seen=Object.create(null);
  if(!rows)return [];
  return Object.keys(rows).map(function(k){return rows[k]}).filter(function(item){
   return item&&item.version===version&&msxFamilyItem(item)&&(item.kind===kind||
      name==='continue'&&kind==='series'&&item.kind==='episode'&&item.series_id)&&
      (name==='favorite'||!item.completed&&item.position>=10&&item.position<item.duration-5)
  }).sort(function(a,b){return name==='continue'?Number(b.updated)-Number(a.updated):0}).map(function(item){
   if(item.kind!=='episode')return item;
   return Object.assign({},item,{kind:'series',id:item.series_id,name:item.seriesName||item.name})
  }).filter(function(item){var key=itemKey(item);if(seen[key])return false;seen[key]=true;return true})
 }
 function labels(){
  return [{id:'continue',label:'Continuar',count:personal('continue').length},
   {id:'favorite',label:'Favoritos',count:personal('favorite').length},
   {id:'recent',label:'Recém adicionados',count:state.snapshot&&state.snapshot.recent},
   {id:'all',label:'Todos',count:state.snapshot&&state.snapshot.total}];
 }
 function pick(){
  if(!alive()||!state.groups)return;
  wvCategoryPicker({id:'wvParityPortraitCats',title:'Categorias do catálogo',closeLabel:'Fechar categorias',host:document.body,
   valid:alive,opener:chooser,focus:function(b){b.focus()},shortcuts:labels(),groups:state.groups.map(function(cat){
    return {id:'group:'+cat.id,label:wvCategoryCaption(cat.name),count:state.snapshot&&state.snapshot.counts[String(cat.id)],category:cat.id}
   }),selected:state.quick||'group:'+state.category,
   readCount:function(row){
    if(row.category!==undefined)return state.snapshot&&state.snapshot.counts[String(row.category)];
    if(row.id==='all')return state.snapshot&&state.snapshot.total;
    if(row.id==='recent')return state.snapshot&&state.snapshot.recent;
    return row.count
   },select:function(row){select(row.category===undefined?null:row.category,row.category===undefined?row.id:'')}
  })
 }
 function select(id,quick){
  if(!alive())return;
  if(id!==null){state.category=id;group=id}
  state.quick=quick;resetPage();render()
 }
 function paintHeader(){
  if(!alive())return;
  var n=wvCategoryCountText(state.snapshot&&state.snapshot.total),suffix=n===''?'':' · '+n+(state.snapshot.total===1?' título':' títulos');
  heading.textContent=type+suffix;
  var selected=state.quick?labels().filter(function(row){return row.id===state.quick})[0]:
   (state.groups||[]).filter(function(cat){return cat.id===state.category}).map(function(cat){
    return {label:wvCategoryCaption(cat.name),count:state.snapshot&&state.snapshot.counts[String(cat.id)]}
   })[0],count=wvCategoryCountText(selected&&selected.count);
  chooser.textContent=selected?selected.label+(count!==''?' · '+count:''):'Categorias';
  headingBox.setAttribute('data-catalog-sync',state.snapshot?'ready':state.state)
 }
 function syncHeader(){
  if(!alive())return;
  var note=headingBox.querySelector('.wvTaxSync');
  if(state.state==='syncing'&&!state.snapshot){
   if(!note)headingBox.appendChild(el('small','wvTaxSync','Sincronizando categorias…'));
  }else if(note)note.remove();
  paintHeader();wvRefreshCategoryPicker('wvParityPortraitCats')
 }
 function rawBrowse(args){
  return boundedCheck('catalog/vod-browse',Object.assign({token:auth,version:version,kind:kind,
   parental_filter:true,artwork_thumbs:true,catalog_counts:true},args),10000)
 }
 function applyCounts(data){
  if(!alive()||!data||data.version!==version)return;
  var hash=data.playlist_revision_hash||version;
  if(state.hash&&state.hash!==hash){state.entries=Object.create(null);state.snapshot=null}
  state.hash=hash;state.state=data.counts_state||'ready';state.snapshot=wvCatalogCountSnapshot(data,state.snapshot);syncHeader()
 }
 function checkCounts(){
  if(!alive()||tries++>=4)return;
  rawBrowse({limit:1,offset:0,order:'az'}).then(function(d){
   applyCounts(d);
   if(alive()&&state.state==='syncing')setTimeout(checkCounts,Math.min(6000,1300*tries))
  }).catch(function(){if(alive()){state.state='unavailable';syncHeader()}})
 }
 function drawCategories(){
  catList.textContent='';state.groups.forEach(function(cat){
   var selected=!state.quick&&state.category===cat.id,b=btn(wvCategoryCaption(cat.name),function(){select(cat.id,'')},'categoryButton'+(selected?' selected':''));
   b.setAttribute('aria-pressed',String(selected));catList.appendChild(b)
  })
 }
 function loadingError(){
  if(!alive())return;
  status.textContent='Catálogo indisponível no momento.';nav.textContent='';
  nav.appendChild(btn('Tentar novamente',function(){render()},'primary'))
 }
 function showPage(data,personalMode){
  if(!alive())return;
  grid.textContent='';nav.textContent='';
  var rows=Array.isArray(data.items)?data.items:[],count=wvCategoryCount(data.total==null?data.count:data.total);
  status.textContent=rows.length?(count===null?'':wvCategoryCountText(count)+(count===1?' título':' títulos')):
   (data.partial_all?'Lista geral indisponível. Escolha uma categoria.':state.quick==='continue'?'Nenhum título em Continuar.':
    state.quick==='favorite'?'Nenhum título em Favoritos.':'Nenhum título nesta categoria.');
  rows.forEach(function(row){
   var item=Object.assign({},row,{direct:direct,version:version,kind:kind,group:row.category_name||row.group||row.category});
   grid.appendChild(tile(item,0,personalMode?{personal:true}:null))
  });
  if(history.length)nav.appendChild(btn('← Anterior',function(){after=history.pop();vodFocus='grid';render()}));
  if(data.next!==null&&data.next!==undefined)nav.appendChild(btn('Próxima página →',function(){history.push(after);after=data.next;vodFocus='grid';render()},'primary'));
  var restore=focus==='order'?order:focus==='grid'?grid.firstElementChild:null;
  if(focus.indexOf('item:')===0){
   var ref=focus.slice(5);restore=Array.prototype.find.call(grid.children,function(row){return row.dataset.itemKey===ref})
  }
  if(restore&&(document.activeElement===document.body||!document.activeElement.isConnected))restore.focus()
 }
 function page(){
  var quick=state.quick;
  if(quick==='continue'||quick==='favorite'){var list=personal(quick);showPage({items:list,total:list.length,next:null},true);return}
  if(!state.groups.length){status.textContent='Nenhuma categoria disponível.';return}
  var key=JSON.stringify([quick,state.category,vodOrder,displayAt]),cached=state.entries[key],request;
  if(cached&&Date.now()-cached.at<180000)showPage(cached.page,false);
  else status.textContent='Carregando conteúdos…';
  if(!quick&&direct)request=directPost('page',{kind:kind,category:state.category,after:displayAt,limit:60,order:vodOrder});
  else request=rawBrowse({category:quick?undefined:state.category,offset:displayAt,limit:60,
                         order:vodOrder==='provider'?'az':vodOrder,recent_only:quick==='recent'});
  request.then(function(d){
   if(!alive()||!d||d.version!==version)return;
   var previousHash=state.hash;
   if(d.categories)applyCounts(d);
   var keys=Object.keys(state.entries);if(keys.length>=8)delete state.entries[keys[0]];
   state.entries[key]={page:d,at:Date.now()};
   var shown=cached&&cached.page,identity=function(item){return [item.id,item.seq,item.category,item.name,item.logo].join('|')};
   var refreshed=d.items||[],previous=shown&&shown.items||[];
   var changed=previousHash&&previousHash!==state.hash||previous.length!==refreshed.length||
    refreshed.some(function(row,n){return identity(row)!==identity(previous[n]||{})});
   // Freshen immediately only when the focused old tile won't be destroyed.
   if(!shown||Date.now()-cached.at>=180000||changed&&!grid.contains(document.activeElement))showPage(d,false)
  }).catch(function(){if(!cached)loadingError()})
 }
 function loaded(groups){
  if(!alive())return;
  state.groups=groups;
  if(!groups.some(function(cat){return cat.id===state.category})){
   var initial=groups.filter(function(cat){return cat.id===group})[0]||groups[0];state.category=initial?initial.id:null
  }
  if(!state.quick&&state.category!==null)group=state.category;
  drawCategories();syncHeader();page()
 }
 if(state.groups)loaded(state.groups);
 else if(direct)directPost('categories',{kind:kind}).then(loaded,loadingError);
 else loaded((v3.groups||[]).filter(function(cat){return cat.kind===kind}).map(function(cat){return {id:cat.category,name:cat.category}}));
 checkCounts();return true
}

/* END CATALOG TAXONOMY UI */
"""

CSS="""
<style>
.wvTaxPicker article{max-height:94vh;max-width:550px;padding:12px 16px;box-sizing:border-box}
.wvTaxPicker article h2{margin:0 0 7px;font-size:20px}
.wvTaxControls,.wvTaxFixed,.wvTaxNav{display:flex;align-items:center;min-width:0}
.wvTaxPicker .wvTaxControls button,.wvTaxPicker .wvTaxNav button{width:auto;flex:none;margin:0 0 0 8px;min-height:34px}
.wvTaxPicker .wvTaxFilter{width:100%;min-height:34px;box-sizing:border-box;margin:0}
.wvTaxPicker .wvTaxFixed{margin:5px 0;flex-wrap:wrap}
.wvTaxPicker .wvTaxFixed .wvTaxChoice{width:auto;margin:2px 6px 2px 0;min-height:33px;padding:4px 9px}
.wvTaxPicker .wvTaxChoice{display:flex;justify-content:space-between;align-items:center;min-height:36px;margin:2px 0;padding:5px 11px}
.wvTaxPicker .wvTaxCount{margin-left:12px;color:#e3d6f5}
.wvTaxPicker .wvTaxFocus{outline:3px solid #ddd0ff;outline-offset:-2px}
.wvTaxPicker .wvTaxNav{justify-content:space-between;padding-top:5px}
.wvTaxPicker .wvTaxNav[hidden]{display:none}
.wvTaxSync{color:#d2bde8;font-size:12px}
body .wvVodCatalog .wvParityCategories{display:inline-block}
@media(max-width:900px) and (orientation:portrait){.wvTaxPicker article{max-height:88vh}.wvTaxPicker .wvTaxChoice{min-height:42px}}
</style>
"""


def apply(html):
    anchor="function msxVodScope(kind){"
    assert html.count(anchor)==1
    return html.replace(anchor,SCRIPT+'\n'+anchor,1).replace('</head>',CSS+'</head>',1)
