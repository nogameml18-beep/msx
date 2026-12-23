"""MSX-only improvements to the existing live player template."""

_STYLE = """
<style>
#wvLiveChannelDrawer .wvQuickRows.wvMsxVirtualChannels{overflow:hidden;outline:none}
#wvLiveChannelDrawer .wvMsxVirtualChannels .wvQuickChannel{height:48px;min-height:48px;max-height:48px;box-sizing:border-box;margin:0 0 6px}
#wvLiveChannelDrawer .wvMsxVirtualChannels .wvQuickChannel[data-tv-focus=true],
#wvLiveChannelDrawer .wvLiveDrawerHead [data-tv-focus=true]{outline:3px solid #b87aff;outline-color:var(--purple,#b87aff);outline-offset:-3px}

/* MSX: return is a discreet orientation, and EPG/actions fit compactly. */
body.wvUnifiedLive .wvUnifiedShell .livePreview .wvLiveContextAside{min-height:22px;margin-bottom:6px}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside .wvMsxLiveBackHint{
 border:0;background:transparent;color:#beb3d5;font-size:11px;padding:2px 4px;
 border-radius:4px;min-height:22px;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside .wvMsxLiveBackHint:focus,
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside .wvMsxLiveBackHint.tv-focused{
 background:#291840;color:#fff;outline:2px solid #b87aff;outline-offset:0}
body.wvUnifiedLive .wvUnifiedShell .wvLiveContextAside time{
 min-width:0;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.wvUnifiedLive .wvUnifiedShell .wvGradeGuide{margin-top:8px;padding:8px 10px 2px;
 background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.08);
 border-bottom:0;border-radius:8px 8px 0 0}
body.wvUnifiedLive .wvUnifiedShell .wvGradeUnavailable{font-size:12px;margin:4px 0}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNowTitle{font-size:16px;margin:4px 0 6px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNowHeader strong,
body.wvUnifiedLive .wvUnifiedShell .wvGradeHours,
body.wvUnifiedLive .wvUnifiedShell .wvGradeRemaining,
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext h3{font-size:11px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeSynopsis{font-size:12px;margin-top:4px;-webkit-line-clamp:2}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext{margin-top:8px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li{font-size:12px;padding:3px 0}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li time{flex-basis:42px}
body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li small{font-size:11px;margin-left:6px}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions{flex:none;flex-wrap:wrap;margin-top:0;
 padding:6px 10px 8px;background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.08);
 border-top:0;border-radius:0 0 8px 8px}
body.wvUnifiedLive .wvUnifiedShell .wvUnifiedActions button{
 font-size:12px;margin:2px 6px 2px 0;padding:4px 10px;min-height:30px;border-radius:6px}
body.wvUnifiedLive .wvUnifiedShell .channelButton[data-wv-star-focus=true] .wvChannelStar{
 background:#6d28d9;color:white!important;outline:3px solid #b87aff;outline-offset:0}
body.wvUnifiedLive .wvUnifiedShell .channelButton[data-wv-star-focus=true] .wvChannelStar.on{color:#ffd85a!important}
@media(max-height:600px){
 body.wvUnifiedLive .wvUnifiedShell .wvGradeNext li:nth-child(n+2){display:none}
 body.wvUnifiedLive .wvUnifiedShell .wvGradeGuide{padding-top:5px}
}
</style>
"""

_INIT = """
 var virtual=-1,painted=null,drawFrame=0;
 var rowCap=6;
 list.classList.add('wvMsxVirtualChannels');list.tabIndex=0;
 list.setAttribute('role','application');list.setAttribute('aria-label','Lista de canais');
 function measure(){
  var h=list.clientHeight;
  if(h>0)rowCap=Math.max(1,Math.min(16,Math.floor(h/54)));
 }
 function paint(button){
  if(painted)painted.removeAttribute('data-tv-focus');
  painted=button||back;painted.setAttribute('data-tv-focus','true');
  if(painted===back)list.removeAttribute('aria-activedescendant');else list.setAttribute('aria-activedescendant',painted.id);
 }
 function drawVirtual(){
  drawFrame=0;if(!p.isConnected)return;
  if(virtual<0){paint(back);return}
  if(virtual<windowStart||virtual>=windowEnd)listWindow(virtual);
  else paint(list.children[virtual-windowStart])
 }
 function scheduleVirtual(){
  if(!drawFrame)drawFrame=requestAnimationFrame(drawVirtual)
 }
 requestAnimationFrame(function(){
  if(!p.isConnected)return;measure();if(currentData)listWindow(Math.max(0,virtual))
 });
 back.id='wvMsxLiveDrawerBack';
 p._wvActivate=function(){if(!currentData||virtual<0){if(virtual<0)back.click();return}
  var item=liveOsdChannelRef(currentData.groups[virtual]),category=currentData.category;
  closeLiveGuide(true);tuneLiveOsd(item,category,true)
 };
"""


_IDLE_SOURCE = "function wakeCinema(){clearCinemaIdle();if(!cinemaCanHide())return;"
_IDLE_TARGET = "function wakeCinema(){clearCinemaIdle();if(liveControlMode())return;if(!cinemaCanHide())return;"

_ORDER_SOURCE = """  ORDER.forEach(function(id){
   var node=document.getElementById(id);
   if(node&&node.parentNode===actions)actions.appendChild(node);
  });"""
_ORDER_TARGET = """  // Moving the same button each timer tick loses TV focus. Reorder
  // only when the controls actually changed (e.g. newly added Aspecto).
  var wanted=ORDER.map(function(id){return document.getElementById(id)}).filter(function(node){return node&&node.parentNode===actions});
  var current=Array.prototype.filter.call(actions.children,function(node){return wanted.indexOf(node)>=0});
  if(wanted.some(function(node,index){return current[index]!==node})){
   var before=document.activeElement;
   wanted.forEach(function(node){actions.appendChild(node)});
   if(before&&actions.contains(before)&&document.activeElement!==before){try{before.focus({preventScroll:true})}catch(ignore){before.focus()}}
  }"""

def refine_live_controls(html):
    """Explicit MSX control menu remains visible, with stable button ordering."""
    return html.replace(_IDLE_SOURCE, _IDLE_TARGET, 1).replace(_ORDER_SOURCE, _ORDER_TARGET, 1)


_STAR_HELPERS = """
 function paintChannelFavorite(b){
  if(!b||!b._wvGroup||!b._wvStar)return;
  var g=b._wvGroup,item=liveUnifiedItem(g,g.selected,[],true),on=favorite(item);
  b._wvStar.textContent=on?'★':'☆';b._wvStar.classList.toggle('on',on);
  var label=on?'Remover favorito':'Favoritar canal';
  b._wvStar.setAttribute('aria-label',label);
  b._wvStar.setAttribute('aria-pressed',String(on));
  b.setAttribute('aria-label',b.getAttribute('data-wv-star-focus')==='true'?label+' '+g.name:g.name);
 }
 function focusChannelStar(b,on){
  if(!b||!b._wvStar)return;
  if(on)b.setAttribute('data-wv-star-focus','true');else b.removeAttribute('data-wv-star-focus');
  paintChannelFavorite(b)
 }
 function toggleChannelStar(b){
  if(!valid()||!b||!b._wvGroup)return;
  var g=b._wvGroup;
  toggleFav(liveUnifiedItem(g,g.selected,[],true));
  refreshFavorites()
 }
"""


def with_msx_live_performance(html):
    """Patch only the dedicated MSX HTML at composition time."""
    for anchor in (_IDLE_SOURCE, _ORDER_SOURCE):
        if html.count(anchor) != 1:
            raise ValueError('MSX live controls anchor changed: ' + anchor[:80])
    html = refine_live_controls(html)
    html = html.replace('</head>', _STYLE + '</head>', 1)
    edits = (
        ("aside.appendChild(btn('VOLTAR menu',function(){menu(true)}));",
         "var backHint=btn('↶ VOLTAR: menu',function(){menu(true)},'wvMsxLiveBackHint');"
         "backHint.setAttribute('aria-label','Voltar ao menu principal');aside.appendChild(backHint);"),
        ("right.appendChild(schedule);right.appendChild(msg);right.appendChild(actions);",
         "right.appendChild(schedule);right.appendChild(actions);right.appendChild(msg);"),
        ("function refreshFavorites(){updateCounts();",
         _STAR_HELPERS + "function refreshFavorites(){updateCounts();"
         "Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),paintChannelFavorite);"),
        ("toggleFav(selectedRaw);fav.textContent=favorite(selectedRaw)?'★ Favoritado':'★ Favoritar';updateCounts();if(mode==='fav')display(false)",
         "toggleFav(selectedRaw);refreshFavorites()"),
        ("if(!b._wvGroup)return;toggleFav(b._wvGroup.selected);var on=favorite(b._wvGroup.selected);"
         "b._wvStar.textContent=on?'★':'☆';b._wvStar.classList.toggle('on',on)",
         "toggleChannelStar(b)"),
        ("b.addEventListener('focus',function(){if(valid()&&!playing)channelFocus=this})",
         "b.addEventListener('focus',function(){if(valid()&&!playing)channelFocus=this});"
         "b.addEventListener('blur',function(){focusChannelStar(this,false)})"),
        ("if(b._wvStar){var wvFav=favorite(g.selected);b._wvStar.textContent=wvFav?'★':'☆';b._wvStar.classList.toggle('on',wvFav)}",
         "paintChannelFavorite(b);"),
        ("  if(key==='Enter'&&a.tagName==='BUTTON'){\n   if(!e.repeat)a.click();\n   return true\n  }\n  if(!/^Arrow/.test(key))return false;\n  var col=a.closest('.liveCategories,.liveChannels,.livePreview');",
         "  if(key==='Enter'&&a.tagName==='BUTTON'){\n   if(!e.repeat){\n    if(a.getAttribute('data-wv-star-focus')==='true')toggleChannelStar(a);else a.click()\n   }\n   return true\n  }\n  if(!/^Arrow/.test(key))return false;\n  var col=a.closest('.liveCategories,.liveChannels,.livePreview');\n  if(col===middle&&a._wvStar){\n   var starFocused=a.getAttribute('data-wv-star-focus')==='true';\n   if(e.repeat&&(key==='ArrowLeft'||key==='ArrowRight'))return true;\n   if(key==='ArrowRight'&&!starFocused){focusChannelStar(a,true);return true}\n   if(key==='ArrowLeft'&&starFocused){focusChannelStar(a,false);return true}\n   if(starFocused)focusChannelStar(a,false)\n  }"),
        ("var windowStart=0,windowEnd=0,currentData=null,watching=-1;",
         "var windowStart=0,windowEnd=0,currentData=null,watching=-1;" + _INIT),
        ("var data=currentData,size=50;", "var data=currentData,size=rowCap;"),
        ("f.dataset.index=String(n);f.setAttribute('aria-label',label);",
         "f.dataset.index=String(n);f.id='wvMsxLiveVirtual'+n;f.tabIndex=-1;"
         "f.setAttribute('aria-label',label);"),
        ("if(!append){list.scrollTop=0;focusLiveList(selected||list.firstElementChild||back,list)}",
         "paint(selected||list.firstElementChild||back)"),
        ("msg.textContent=data.groups.length?'':'Nenhum canal nesta categoria.';listWindow(Math.max(0,watching))",
         "virtual=data.groups.length?Math.max(0,watching):-1;windowStart=windowEnd=0;"
         "msg.textContent=data.groups.length?'':'Nenhum canal nesta categoria.';scheduleVirtual()"),
        ("""  var a=document.activeElement,index=a&&a.dataset.index!=null?Number(a.dataset.index):-1;
  var next=index<0?(delta>0?windowStart:-1):index+delta;
  if(next===-1){back.focus();return}
  if(next<0||next>=currentData.groups.length)return;
  if(next<windowStart||next>=windowEnd)listWindow(next);
  else focusLiveList(list.children[next-windowStart],list)""",
         """  var next=virtual+delta;
  if(next<-1||next>=currentData.groups.length)return;
  virtual=next;scheduleVirtual()"""),
        ("var wvGuideLoadingTimer=setTimeout(function(){if(p.isConnected&&run===serial)msg.textContent='Carregando canais\u2026'},350);\n"
         "  if(!document.body.classList.contains('wvPhoneDevice'))back.focus();",
         "currentData=null;virtual=-1;windowStart=windowEnd=0;list.textContent='';"
         "msg.textContent='Carregando canais\u2026';paint(back);var wvGuideLoadingTimer=0;"),
        ("render(available);return true\n}\nfunction liveOsdDrawerKey",
         "render(available);try{list.focus({preventScroll:true})}catch(ignore){list.focus()}return true\n}\nfunction liveOsdDrawerKey"),
        ("var targets=[p.querySelector('.wvLiveDrawerHead button')].concat(Array.prototype.slice.call(p.querySelectorAll('.wvQuickChannel')));",
         "if(key==='Enter'){if(!e.repeat)p._wvActivate();return true}\n var targets=[p.querySelector('.wvQuickRows')];"),
        ("[channels,star,guide,last,zoom,quality,reload,diag].forEach",
         """var tracks=liveOsdControl('wvMsxLiveTracks','quality','Áudio e legendas','♪',showMediaTracks);
 tracks.dataset.liveAction='tracks';tracks.hidden=true;
 [channels,star,guide,last,zoom,quality,reload,diag,tracks].forEach"""),
        ("quality._wvValue.textContent=label;quality.setAttribute",
         """var hls=v._wvMediaEngine;
  tracks.hidden=!(hls&&(hls.audioTracks&&hls.audioTracks.length>1||hls.subtitleTracks&&hls.subtitleTracks.length)||
    v.audioTracks&&v.audioTracks.length>1||Array.prototype.some.call(v.textTracks||[],function(t){
      return t.kind==='subtitles'||t.kind==='captions'
    }));
  quality._wvValue.textContent=label;quality.setAttribute"""),
    )
    for source, target in edits:
        if source not in html and source.startswith("var targets=[p.querySelector('.wvLiveDrawerHead"):
            # The companion Ao Vivo PR adds category buttons to this header.
            source = "var targets=focusTargets(p.querySelector('.wvLiveDrawerHead')).concat(Array.prototype.slice.call(p.querySelectorAll('.wvQuickChannel')));"
        if html.count(source) != 1:
            raise ValueError("MSX live template changed: " + source[:90])
        html = html.replace(source, target, 1)
    return html
