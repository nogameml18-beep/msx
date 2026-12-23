"""Embedded, responsive VOD categories for the shared Cinema HTML only.

Leave native MSX JSON, legacy desktop snapshot and the specialized remote-TV
catalogue (including its constant-size poster viewport) unchanged.
"""
CSS = r"""<style>
/* The category rack is part of the page, not an Android select/dialog. */
#content .wvPremiumCategoryPanel{
 min-width:0;max-width:100%;padding:12px;border:1px solid #342746;
 border-radius:15px;background:#15111d;box-sizing:border-box;margin:0 0 14px
}
#content .wvPremiumCategoryHead{display:flex;align-items:center;justify-content:space-between;margin:0 0 9px;min-width:0}
#content .wvPremiumCategoryHead h2{font-size:16px;margin:0;letter-spacing:.02em;color:#f7f2ff}
#content .wvPremiumCategoryCount{font-size:12px;color:#c5a9e5;white-space:nowrap;margin-left:8px}
#content .wvPremiumCategoryFilter{display:flex;align-items:center;margin:0 0 8px;min-width:0}
#content .wvPremiumCategoryFilter .categoryFilter{
 flex:1;min-width:0;width:100%;min-height:42px;padding:9px 10px;margin:0;
 border:1px solid #49365f;background:#0d0a15;border-radius:9px;color:#fff;font-size:14px
}
#content .wvPremiumCategoryClear{
 width:44px;min-height:42px;margin-left:6px;padding:4px;border-radius:9px;
 background:#24182f;border:1px solid #49365f;color:#e3ccff;font-size:20px;line-height:1
}
#content .wvPremiumCategorySelected{margin:0 0 9px;font-size:12px;color:#b9aac9;line-height:1.35;overflow-wrap:break-word;word-break:break-word}
#content .wvPremiumCategorySelected strong{color:#e8d7ff;font-weight:700}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows{
 display:block;min-width:0;width:100%;height:auto;max-height:calc(100vh - 220px);
 overflow:auto;overflow-x:hidden;overscroll-behavior:contain;scrollbar-width:thin;
 scrollbar-color:#76539a #17101e;padding:3px 4px;margin:0;box-sizing:border-box
}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows::-webkit-scrollbar{display:block;width:5px;height:5px}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows::-webkit-scrollbar-thumb{background:#76539a;border-radius:4px}
#content .wvPremiumCategoryRows .wvPremiumCategoryButton{
 display:flex;align-items:center;justify-content:space-between;box-sizing:border-box;
 min-width:0;width:100%;min-height:44px;margin:0 0 6px;padding:8px 10px;text-align:left;
 color:#f0e8fa;background:#1d1728;border:1px solid #38294c;border-radius:9px;
 white-space:normal;line-height:1.3;font-size:13px;font-weight:600
}
#content .wvPremiumCategoryButton .wvPremiumCategoryName{
 flex:1 1 auto;min-width:0;overflow-wrap:break-word;word-break:break-word;white-space:normal
}
#content .wvPremiumCategoryButton .wvPremiumCategoryBadge{
 flex:0 0 auto;font-size:11px;font-weight:500;color:#c7b6de;margin-left:7px;
 background:#2d2140;border-radius:6px;padding:3px 5px;white-space:nowrap
}
#content .wvPremiumCategoryButton.selected,#content .wvPremiumCategoryButton[aria-pressed="true"]{
 background:#382252;border-color:#a777e6;color:#fff
}
#content .wvPremiumCategoryButton.selected .wvPremiumCategoryBadge{background:#5a377c;color:#f1e4ff}
#content .wvPremiumCategoryButton:focus,#content .wvPremiumCategoryFilter input:focus{
 outline:2px solid #e0c4ff;outline-offset:1px
}
#content .wvPremiumBrowse{display:grid;grid-template-columns:minmax(176px,23%) minmax(0,1fr);grid-gap:14px;align-items:start;width:100%;min-width:0}
#content .wvPremiumCatalogMain{min-width:0;max-width:100%;width:100%}
#content .wvPremiumCategoryPanel[hidden]{display:none!important}
#content .wvPremiumCategoryRows .wvPremiumCategoryEmpty{font-size:13px;padding:7px;line-height:1.4;color:#c5adce}
@media(max-width:900px) and (orientation:portrait){
 body #content .wvPremiumBrowse,body #content .vodCinema{grid-template-columns:minmax(0,1fr);grid-gap:10px}
 body #content .wvPremiumCategoryPanel,body.wv-mobile-portrait #content .wvPremiumCategoryPanel{padding:10px;margin:0 0 8px;background:#15111d;border:1px solid #342746}
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{
  display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-gap:6px;max-height:228px;
  margin:0;width:100%;height:auto;min-height:0;overflow-y:auto;overflow-x:hidden;padding:3px 5px
 }
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows > * + *,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows > * + *{margin:0}
 body #content .wvPremiumCategoryRows .wvPremiumCategoryButton,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows .wvPremiumCategoryButton{
  width:100%;min-width:0;min-height:46px;margin:0;padding:7px 8px;border-radius:10px;white-space:normal;font-size:13px
 }
 body #content .wvPremiumCategoryFilter .categoryFilter{font-size:16px;min-height:44px}
 body #content .wvPremiumCategoryFilter .wvPremiumCategoryClear{min-height:44px}
}
@media(max-width:359px) and (orientation:portrait){
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{grid-template-columns:minmax(0,1fr);max-height:198px}
}
@media(max-height:480px) and (orientation:landscape){
 #content .wvPremiumBrowse,#content .vodCinema{grid-template-columns:minmax(142px,27%) minmax(0,1fr);grid-gap:10px}
 #content .wvPremiumCategoryPanel{padding:8px}
 #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{max-height:44vh}
}
</style>"""

HELPER = r"""
// All category data remains revision/profile bound. No pseudo-category for a
// manual page change; batches are rendered automatically for huge lists.
var wvPremiumCategoryMemory=Object.create(null);
function wvPremiumTouchCatalog(){
 return !wvMsxHost&&typeof matchMedia==='function'&&
 !/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\bAFT\w*)/i.test(navigator.userAgent||'')&&
 matchMedia('(pointer: coarse)').matches
}
function wvPremiumCategoryName(raw,kind){
 var label=String(raw||'Sem categoria'),pattern=kind==='movie'?/^\s*FILMES?\s*[|:]\s*/i:kind==='series'?/^\s*S[ÉE]RIES?\s*[|:]\s*/i:null;
 return (pattern?label.replace(pattern,''):label)||label
}
function wvPremiumCategoryPanel(kind,rows,selected,pick,valid){
 var scope=[token,rev,profileDevice,profileId,current].join('|'),state=wvPremiumCategoryMemory[current];
 if(!state||state.scope!==scope)state=wvPremiumCategoryMemory[current]={scope:scope,term:'',scroll:0};
 var panel=el('aside','vodCategories wvPremiumCategoryPanel'),head=el('div','wvPremiumCategoryHead'),count=el('span','wvPremiumCategoryCount',''),
  filterBar=el('div','wvPremiumCategoryFilter'),field=el('input','search categoryFilter'),clear=btn('×',function(){field.value='';update();field.focus()},'wvPremiumCategoryClear'),
  chosen=el('p','wvPremiumCategorySelected'),list=el('div','liveScroll wvPremiumCategoryRows'),drawEpoch=0,restorePending=false,focusAfter=false;
 panel.setAttribute('aria-label','Categorias do catálogo');
 head.appendChild(el('h2','','Categorias'));head.appendChild(count);panel.appendChild(head);
 count.setAttribute('aria-live','polite');
 field.value=state.term;field.placeholder='Filtrar categorias';field.setAttribute('aria-label','Filtrar categorias');
 clear.setAttribute('aria-label','Limpar filtro de categorias');clear.hidden=!field.value;
 filterBar.appendChild(field);filterBar.appendChild(clear);panel.appendChild(filterBar);panel.appendChild(chosen);
 list.setAttribute('role','group');list.setAttribute('aria-label','Categorias disponíveis');panel.appendChild(list);
 list.addEventListener('scroll',function(){if(!restorePending)state.scroll=list.scrollTop});
 function marked(){for(var n=0;n<rows.length;n++)if(String(rows[n].id)===String(selected))return rows[n];return null}
 function draw(restore){
  var epoch=++drawEpoch,needle=field.value.trim(),matches=rows.filter(function(row){
   return !needle||titleMatches(row.name,needle)||titleMatches(wvPremiumCategoryName(row.name,kind),needle)
  }),activeRow=marked(),realTotal=rows.filter(function(row){return row.id!==''}).length,realVisible=matches.filter(function(row){return row.id!==''}).length;
  clear.hidden=!field.value;
  count.textContent=(realVisible===realTotal?realTotal.toLocaleString('pt-BR'):(realVisible.toLocaleString('pt-BR')+' de '+realTotal.toLocaleString('pt-BR')))+' '+(realTotal===1?'categoria':'categorias');
  chosen.textContent='Selecionada: ';chosen.appendChild(el('strong','',activeRow?wvPremiumCategoryName(activeRow.name,kind):'Todas as categorias'));
  list.textContent='';restorePending=restore;var position=0,previousScroll=restore?state.scroll:0;
  function batch(){
   if(epoch!==drawEpoch||!valid())return;
   var fragment=document.createDocumentFragment(),end=Math.min(position+100,matches.length);
   for(;position<end;position++){
    var row=matches[position];
    (function(row){
     var on=String(row.id)===String(selected),b=btn('',function(){
      if(!valid())return;state.scroll=list.scrollTop;pick(row)
     },'categoryButton wvPremiumCategoryButton'+(on?' selected':''));
     b.setAttribute('aria-pressed',String(on));b.dataset.category=String(row.id);
     if(row.cat_key)b.dataset.categoryKey=row.cat_key;
     b.appendChild(el('span','wvPremiumCategoryName',(row.adult?'🔒 ':'')+wvPremiumCategoryName(row.name,kind)));
     if(typeof row.count==='number'&&isFinite(row.count)&&row.count>=0)b.appendChild(el('small','wvPremiumCategoryBadge',row.count.toLocaleString('pt-BR')));
     fragment.appendChild(b);
    })(row)
   }
   list.appendChild(fragment);
   if(restorePending)list.scrollTop=previousScroll;
   if(focusAfter&&list.querySelector('.selected')){
    var target=list.querySelector('.selected');focusAfter=false;remoteFocus(target);
   }
   if(position<matches.length)setTimeout(batch,0);else if(restorePending)setTimeout(function(){if(epoch===drawEpoch&&valid()){list.scrollTop=previousScroll;restorePending=false}},0)
  }
  if(!matches.length){list.appendChild(el('p','wvPremiumCategoryEmpty','Nenhuma categoria encontrada.'));restorePending=false}
  else batch()
 }
 function update(){
  if(!valid()||state.term===field.value)return;
  state.term=field.value;state.scroll=0;draw(false);list.scrollTop=0
 }
 field.oninput=field.onchange=update;field.addEventListener('compositionend',update);
 field.addEventListener('keyup',function(e){if(!e.isComposing&&e.keyCode!==229)update()});
 field.addEventListener('keydown',function(e){
  if(e.isComposing||e.keyCode===229)return;
  var key=normalizedRemoteKey(e);if(key==='Enter'||key==='ArrowDown'){
   e.preventDefault();e.stopPropagation();if(!e.repeat&&valid()){update();var target=list.querySelector('.categoryButton');if(usableFocus(target))remoteFocus(target)}
  }
 });
 panel._wvSetCategories=function(next,value){rows=next||[];selected=value;draw(true)};
 panel._wvFocusCategory=function(){
  var target=list.querySelector('.selected')||list.querySelector('.categoryButton');
  if(target)remoteFocus(target);else focusAfter=true
 };
 draw(true);return panel
}
"""

DIRECT = r"""
function vodCinema(c,valid,kind){
 var shell=el('div','vodCinema'),main=el('section','vodMain'),heading=el('h1','',kind==='series'?'Séries':'Filmes'),focus=vodFocus;vodFocus='';
 var header=el('div','vodHeader'),headingBox=el('div','vodHeading');
 headingBox.appendChild(el('span','vodEyebrow',kind==='series'?'SÉRIES':'FILMES'));headingBox.appendChild(heading);header.appendChild(headingBox);
 var order=el('select');order.setAttribute('aria-label','Ordem da lista');
 [['provider','Ordem da lista'],['az','A–Z'],['za','Z–A'],['recent','Recém-adicionados · 30 dias']].forEach(function(p){var o=el('option','',p[1]);o.value=p[0];order.appendChild(o)});
 order.value=vodOrder;order.onchange=function(){vodOrder=order.value;vodFocus='order';resetPage();render()};header.appendChild(order);main.appendChild(header);
 var msg=el('p','caption vodCount','Carregando categorias…');msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');main.appendChild(msg);
 var grid=el('div','grid vodGrid');grid.setAttribute('aria-label','Títulos da categoria');main.appendChild(grid);
 var controls=el('div','toolbar vodPagination');main.appendChild(controls);shell.appendChild(main);c.appendChild(shell);
 function restore(target){if(!valid()||!target)return;var focused=document.activeElement;if(focused===document.body||focused===c||!focused||!focused.isConnected)target.focus()}
 if(focus==='order')restore(order);
 directPost('categories',{kind:kind,category_keys:true}).then(function(cats){
  if(!valid())return;
  if(!cats.length){msg.textContent='Nenhuma categoria disponível.';return}
  cats.forEach(function(cat){cat.adult=wvParentalItem(cat)||msxRestrictedLabel(cat.name)});
  if(!cats.some(function(x){return x.id===group&&(!x.adult||wvParentalCanOpen())})){
   var family=cats.filter(function(x){return !x.adult})[0];group=family?family.id:''
  }
  var panel=wvPremiumCategoryPanel(kind,cats,group,function(cat){
   function select(){if(wvBackEnabled())wvBackFilter=current;group=cat.id;vodFocus='category';resetPage();render()}
   if(cat.adult)wvParentalRequire(select,valid);else select()
  },valid);
  shell.insertBefore(panel,main);
  if(focus==='category'&&!document.body.classList.contains('wv-screen-touch'))panel._wvFocusCategory();
  var cat=cats.filter(function(x){return x.id===group})[0];
  if(!cat){msg.textContent='Escolha uma categoria.';return}
  heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+wvPremiumCategoryName(cat.name,kind);msg.textContent='Carregando conteúdos…';
  var params={kind:kind,category:group,after:after,limit:60,order:vodOrder,parental_filter:true,adult_category:!!cat.adult,artwork_thumbs:true};
  if(cat.cat_key)params.cat_key=cat.cat_key;
  return directPost('page',params).then(function(d){
   if(!valid())return;msg.textContent=d.items.length?(after+1).toLocaleString('pt-BR')+'–'+(after+d.items.length).toLocaleString('pt-BR')+' de '+d.count.toLocaleString('pt-BR')+' títulos':(vodOrder==='recent'?'Nenhum título com data de inclusão válida nos últimos 30 dias nesta categoria.':'Nenhum título nesta categoria.');
   d.items.forEach(function(i){i.direct=true;i.adult=cat.adult||i.adult===true;i.version=d.version;i.group=cat.name;grid.appendChild(tile(i))});
   if(history.length)controls.appendChild(btn('← Anterior',function(){after=history.pop();vodFocus='grid';render()}));
   if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;vodFocus='grid';render()},'primary'));
   if(focus==='grid')restore(grid.querySelector('.tile')||order);
   else if(focus.indexOf('item:')===0){var key=focus.slice(5),target=Array.prototype.find.call(grid.querySelectorAll('.tile'),function(b){return b.dataset.itemKey===key});restore(target||grid.querySelector('.tile')||order)}
  })
 }).catch(function(e){if(valid()){msg.textContent='Não foi possível carregar: '+e.message;controls.appendChild(btn('Tentar novamente',function(){vodFocus='grid';render()},'primary'))}})
}
"""

M3U = r"""
var names=Object.create(null),categoryRows=[],total=0,hasVOD=kind==='movie'||kind==='series',premiumFocus=vodFocus;vodFocus='';
groups.forEach(function(g){
 var row=names[g.category];
 if(!row){row=names[g.category]={id:g.category,name:g.category,count:0,cat_key:g.cat_key,adult:!!g.adult||msxRestrictedLabel(g.category)};categoryRows.push(row)}
 row.count+=Number(g.count)||0;if(!row.adult)total+=Number(g.count)||0
});
if(group&&!Object.prototype.hasOwnProperty.call(names,group))group='';
categoryRows.unshift({id:'',name:'Todas as categorias',count:total});
var panel=wvPremiumCategoryPanel(kind,categoryRows,group,function(row){
 function select(){if(wvBackEnabled())wvBackFilter=row.id?current:'';group=row.id;vodFocus='category';resetPage();render()}
 if(row.adult)wvParentalRequire(select,valid);else select()
},valid),catalogMain=c;
if(hasVOD&&!query){
 var shell=el('div','wvPremiumBrowse'),catalogBody=el('section','wvPremiumCatalogMain');
 shell.appendChild(panel);shell.appendChild(catalogBody);c.appendChild(shell);catalogMain=catalogBody;
}else c.appendChild(panel);
if(premiumFocus==='category'&&!document.body.classList.contains('wv-screen-touch'))panel._wvFocusCategory();
loading=el('p','caption','Carregando página...');loading.setAttribute('role','status');catalogMain.appendChild(loading);
"""

def apply(html):
    def replace(old,new):
        nonlocal html
        if html.count(old)!=1:
            raise ValueError('Premium categories anchor changed: '+old[:90])
        html=html.replace(old,new,1)
    def span(start,end,new):
        nonlocal html
        if html.count(start)!=1:
            raise ValueError('Premium categories start changed: '+start)
        a=html.index(start)
        b=html.index(end,a+len(start))
        html=html[:a]+new+html[b:]
    replace('</head>',CSS+'</head>')
    # Insert the panel constructor before callers, replacing direct-mode modal.
    span('function vodCinema(c,valid,kind){','var livePreview=null,livePreviewSerial=',HELPER+DIRECT)
    # The virtual TV browser is optimized for remotes. Coarse-pointer phones
    # and tablets keep the touch catalogue in landscape as well.
    replace("!document.body.classList.contains('wv-screen-touch')&&(current==='movie'||current==='series')){mountMsxVod",
            "!document.body.classList.contains('wv-screen-touch')&&!wvPremiumTouchCatalog()&&(current==='movie'||current==='series')){mountMsxVod")
    # M3U catalog: use the provider-declared raw name and optional stable key.
    span("var bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');var names=Object.create(null);groups.forEach", "pageV3(kind,group,query,after,60).then(function(d){", M3U)
    # Keep item pagination (not category pagination) and artwork behavior.
    a=html.index('pageV3(kind,group,query,after,60).then(function(d){',html.index('function renderV3(returnLive){'))
    b=html.index('var mediaRequests=new Set()',a)
    body=html[a:b]
    body=body.replace("var g=el('div','grid'+(kind==='live'?' livegrid':''));","var g=el('div','grid'+(kind==='live'?' livegrid':hasVOD?' vodGrid':''));")
    body=body.replace('c.appendChild(g);','catalogMain.appendChild(g);').replace('c.appendChild(controls);','catalogMain.appendChild(controls);').replace("c.appendChild(el('p','empty'","catalogMain.appendChild(el('p','empty'")
    html=html[:a]+body+html[b:]
    replace("if(kind)args.kind=kind;if(category)args.category=category;if(q)args.query=q;if(msxCinema){",
            "if(kind)args.kind=kind;if(category){args.category=category;if(v3.groups&&kind){var found=v3.groups.filter(function(g){return g.kind===kind&&g.category===category})[0];if(found&&found.cat_key)args.cat_key=found.cat_key}}if(q)args.query=q;if(msxCinema){")
    # Legacy paged catalogue uses the same embedded list without invented counts.
    replace("var bar=el('div','toolbar'),select=el('select'),state=el('p','caption','Carregando página…'),grid=el('div','grid'+(kind==='live'?' livegrid':'')),buttons=el('div','toolbar');\n state.setAttribute('role','status');select.setAttribute('aria-label','Categoria');bar.appendChild(select);",
            "var state=el('p','caption','Carregando página…'),grid=el('div','grid'+(kind==='live'?' livegrid':' vodGrid')),buttons=el('div','toolbar');\n state.setAttribute('role','status');var bar=wvPremiumCategoryPanel(kind,[],category,function(row){if(valid()){group=row.id;resetPage();render()}},valid);")
    span(" function option(name,value){var row=el('option','',name);row.value=value;select.appendChild(row)}\n function drawCategories(rows){"," var args={category:category,query:term.slice(0,180),sport:section==='sport',",
         """ function drawCategories(rows){
  var choices=[{id:'',name:'Todas as categorias'}];
  (rows||[]).forEach(function(row){if(row)choices.push({id:row,name:row})});
  if(category&&(!rows||rows.indexOf(category)<0))choices.push({id:category,name:category});
  bar._wvSetCategories(choices,category);bar.hidden=!!term||section==='fav'||choices.length<2
 }
 drawCategories(cached);
""")
    # The older non-unified Live fallback can still use the shared category list,
    # without introducing ghost entries for page navigation.
    span('function categoryWindow(list,rows,append){','function liveCinema(c,valid,returnLive){',
         "function categoryWindow(list,rows,append){list.textContent='';rows.forEach(append)}\n")
    return html
