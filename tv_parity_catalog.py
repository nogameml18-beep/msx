"""Catalog and detail presentation for the WhoVision web cinema."""
CSS="""<style>
.wvParityCatalogTotal{margin:2px 0 5px;color:#ded3eb;font-size:14px}
.wvParityCategories{display:none}
.wvParityCategoryDialog{position:fixed;z-index:11000;top:0;right:0;bottom:0;left:0;background:#100b18;display:flex;align-items:center;justify-content:center}
.wvParityCategoryDialog article{width:90%;max-width:460px;max-height:75vh;padding:16px;border-radius:14px;background:#1a1325;border:1px solid #593982;display:flex;flex-direction:column}
.wvParityCategoryRows{min-height:0;overflow:auto}
.wvParityCategoryDialog button{display:block;min-height:44px;margin:5px 0;width:100%;text-align:left}
.wvParityCategoryDialog [aria-pressed=true]{border-color:#c094ff;background:#442568}
.wvmd .wvParityListLabel{margin-left:6px}
.wvmd .wvmdActions .wvmdLater{width:auto;padding:0 10px}
.wvmd .wvmdLater.wvmdFocused:after{display:none}
@media(max-width:900px) and (orientation:portrait) and (pointer:coarse){
body.wv-mobile-portrait .wvParityCategories{display:inline-block;min-height:44px}
.wvmd.wvmdTouch .wvmdActions{flex-wrap:wrap}
}
</style>"""
MODAL=r"""
 function closeParityCategories(){
  return wvCategoryPickerClose('wvParityCategoryDialog',true)
 }
 function openParityCategories(){
  if(!valid())return;
  var list=[],fixed=[];
  buttons.forEach(function(source){
   var key=source.dataset.vodCategory;if(key==='search')return;
   var entry={id:key,label:source._wvName.textContent,count:source._wvCount._wvCatalogNumber,source:source};
   if(key==='all'||key==='continue'||key==='favorite'||key==='recent')fixed.push(entry);
   else if(key.indexOf('group:')===0)list.push(entry)
  });
  wvCategoryPicker({id:'wvParityCategoryDialog',title:'Categorias do catálogo',closeLabel:'Fechar categorias',host:document.body,
   shortcuts:fixed,groups:list,selected:selected,opener:parityChooser,valid:valid,focus:focus,
   readCount:function(data){return data.source._wvCount._wvCatalogNumber},
   select:function(data){focus(data.source);enterCategory(data.source)}});
 }
"""


def apply(html):
    patches = (
      ('</head>',CSS+'</head>'),
      (' copy.appendChild(title);copy.appendChild(facts);copy.appendChild(synopsis);',""" var parityCount=el('p','wvParityCatalogTotal'),parityChooser=btn('Categorias',openParityCategories,'wvParityCategories');
 parityChooser.setAttribute('aria-haspopup','dialog');parityChooser.id='wvVodCategoryChooser';
 copy.appendChild(title);copy.appendChild(parityCount);copy.appendChild(facts);copy.appendChild(synopsis);tools.appendChild(parityChooser);"""),
      ('  measureSoon()\n }\n function updateCategoryIndex',"""  var marked=byCategory[selected]||byCategory.all;
  parityCount.textContent=(kind==='series'?'Séries':'Filmes')+(catalogTotal==null?'':' · '+wvCategoryCountText(catalogTotal)+(catalogTotal===1?' título':' títulos'));
  parityCount.classList.toggle('wvTaxSync',catalogTotal==null&&countsState==='syncing');
  if(catalogTotal==null&&countsState==='syncing')parityCount.textContent+=' · Sincronizando categorias…';
  parityChooser.textContent=marked?marked._wvName.textContent+(marked._wvCount.textContent?' · '+marked._wvCount.textContent:''):'Categorias';
  wvRefreshCategoryPicker('wvParityCategoryDialog');measureSoon()
 }
 function updateCategoryIndex"""),
      (' function openSearch(opener){\n  if(!valid()',MODAL+'\n function openSearch(opener){\n  if(!valid()'),
      ('  tabSuspended=true;stopWatching();cancelDetails();','  closeParityCategories();tabSuspended=true;stopWatching();cancelDetails();'),
      ("var laterLabel=opt.later?'Remover de Assistir mais tarde':'Assistir mais tarde';","var laterLabel=opt.later?'Remover de Assistir mais tarde':'Assistir mais tarde';var listLabel=laterButton.querySelector('.wvParityListLabel');if(listLabel)listLabel.textContent=opt.later?'Na minha lista':'Minha lista';"),
      ("var msg=el('p','caption vodCount','Carregando categorias…');",
       """var portraitCats=btn('Categorias',function(){
 if(!valid()||$('wvParityPortraitCats'))return;
 var modal=el('section','wvParityCategoryDialog'),box=el('article'),menu=el('div','wvParityCategoryRows');
 modal.id='wvParityPortraitCats';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-label','Categorias do catálogo');
 function close(){window.removeEventListener('keydown',backKey,true);modal.remove();if(valid())portraitCats.focus()}
 function backKey(e){if(!modal.isConnected){window.removeEventListener('keydown',backKey,true);return}
  var key=normalizedRemoteKey(e);if(key==='Escape'||key==='Backspace'||key==='BrowserBack'){e.preventDefault();e.stopImmediatePropagation();close()}}
 box.appendChild(el('h2','','Categorias'));box.appendChild(btn('Fechar categorias',close));box.appendChild(menu);
 Array.prototype.forEach.call(catList.querySelectorAll('.categoryButton'),function(source){
  var b=btn(source.textContent,function(){close();source.click()});
  b.setAttribute('aria-pressed',source.getAttribute('aria-pressed'));menu.appendChild(b)
 });
 modal.onclick=function(e){if(e.target===modal)close()};
 modal.appendChild(box);shell.appendChild(modal);window.addEventListener('keydown',backKey,true);
 (menu.querySelector('[aria-pressed=true]')||box.querySelector('button')).focus()
 },'wvParityCategories');portraitCats.setAttribute('aria-haspopup','dialog');header.appendChild(portraitCats);
 var msg=el('p','caption vodCount','Carregando categorias…');"""),
      ("heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+cat.name;msg.textContent=",
       "heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+cat.name;portraitCats.textContent=wvCategoryCaption(cat.name);msg.textContent="),
      ("var checkpoint=cinemaOnly&&i.kind==='movie'?readResume()",
       """var oldSeriesFacts=$('wvParitySeriesFacts');if(oldSeriesFacts)oldSeriesFacts.remove();
 if(i.kind==='series'){
  var seriesFacts=btn('Detalhes',function(){
   var synopsis=$('detailSynopsis');if(!synopsis)return;
   synopsis.tabIndex=-1;synopsis.focus();synopsis.scrollIntoView(false)
  });
  seriesFacts.id='wvParitySeriesFacts';$('detailPlay').parentNode.appendChild(seriesFacts)
 }
 var checkpoint=cinemaOnly&&i.kind==='movie'?readResume()"""),
      ("$('detailLater').textContent=laterHas(i)?'Remover de Assistir mais tarde':'＋ Assistir mais tarde';$('detailTitle')",
       "$('detailLater').textContent=laterHas(i)?'Na minha lista':'＋ Minha lista';$('detailTitle')"),
      ('    if(laterButton)add(laterButton,bookmark());',"""    if(laterButton){add(laterButton,bookmark());add(laterButton,node('span','wvParityListLabel','Minha lista'));}
    button(actions,aRow,'Detalhes','wvmdAction',function(){
      var fact=rows.filter(function(r){return r.key==='category'||r.key==='actor'})[0]||aRow;
      if(fact&&fact.items.length){set(fact.items[0]);if(touch)fact.anchor.scrollIntoView(false);}
    },'wvParityMovieFacts');"""),
    )
    for old,new in patches:
      if html.count(old)!=1:raise ValueError('Catalog parity anchor changed: '+old[:90])
      html=html.replace(old,new,1)
    return html
