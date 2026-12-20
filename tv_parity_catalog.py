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
  var modal=$('wvParityCategoryDialog');if(!modal)return;
  window.removeEventListener('keydown',modal._wvKey,true);modal.remove();if(valid())focus(parityChooser)
 }
 function openParityCategories(){
  if(!valid()||$('wvParityCategoryDialog'))return;
  var modal=el('section','wvParityCategoryDialog'),box=el('article'),menu=el('div','wvParityCategoryRows');
  modal.id='wvParityCategoryDialog';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-label','Categorias do catálogo');
  var back=btn('Fechar categorias',closeParityCategories),initial=back,choices=[back];
  box.appendChild(el('h2','','Categorias'));box.appendChild(back);box.appendChild(menu);
  buttons.forEach(function(source){
   var key=source.dataset.vodCategory;if(key!=='all'&&key.indexOf('group:')!==0)return;
   var n=source._wvCount.textContent;
   var b=btn(source._wvName.textContent+(n?' · '+n:''),function(){closeParityCategories();source.click()});
   b.setAttribute('aria-pressed',String(key===selected));if(key===selected)initial=b;choices.push(b);menu.appendChild(b)
  });
  modal._wvKey=function(e){
   var key=normalizedRemoteKey(e),n=choices.indexOf(document.activeElement);
   if(key==='Escape'||key==='BrowserBack'||key==='Backspace'){e.preventDefault();e.stopImmediatePropagation();closeParityCategories();return}
   if(key==='Tab'||key==='ArrowUp'||key==='ArrowDown'){e.preventDefault();e.stopImmediatePropagation();choices[(Math.max(0,n)+(key==='ArrowUp'||key==='Tab'&&e.shiftKey?choices.length-1:1))%choices.length].focus()}
  };
  modal.appendChild(box);document.body.appendChild(modal);window.addEventListener('keydown',modal._wvKey,true);initial.focus()
 }
"""

def apply(html):
    patches = (
      ('</head>',CSS+'</head>'),
      (' copy.appendChild(title);copy.appendChild(facts);copy.appendChild(synopsis);',""" var parityCount=el('p','wvParityCatalogTotal'),parityChooser=btn('Categorias',openParityCategories,'wvParityCategories');
 parityChooser.setAttribute('aria-haspopup','dialog');
 copy.appendChild(title);copy.appendChild(parityCount);copy.appendChild(facts);copy.appendChild(synopsis);tools.appendChild(parityChooser);"""),
      ('  measureSoon()\n }\n function updateCategoryIndex',"""  var marked=byCategory[selected]||byCategory.all;
  parityCount.textContent=catalogTotal==null?'':Number(catalogTotal).toLocaleString('pt-BR')+' títulos no catálogo';
  parityChooser.textContent=marked?marked._wvName.textContent+(marked._wvCount.textContent?' · '+marked._wvCount.textContent:''):'Categorias';
  measureSoon()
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
       "heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+cat.name;portraitCats.textContent=cat.name+' · '+cats.length.toLocaleString('pt-BR')+' categorias';msg.textContent="),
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
