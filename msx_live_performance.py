"""MSX-only improvements to the existing live player template."""

_STYLE = """
<style>
#wvLiveChannelDrawer .wvQuickRows.wvMsxVirtualChannels{overflow:hidden;outline:none}
#wvLiveChannelDrawer .wvMsxVirtualChannels .wvQuickChannel{height:48px;min-height:48px;max-height:48px;box-sizing:border-box;margin:0 0 6px}
#wvLiveChannelDrawer .wvMsxVirtualChannels .wvQuickChannel[data-tv-focus=true],
#wvLiveChannelDrawer .wvLiveDrawerHead [data-tv-focus=true]{outline:3px solid #b87aff;outline-color:var(--purple,#b87aff);outline-offset:-3px}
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

def with_msx_live_performance(html):
    """Patch only the dedicated MSX HTML at composition time."""
    html = html.replace('</head>', _STYLE + '</head>', 1)
    edits = (
        ("var windowStart=0,windowEnd=0,currentData=null,watching=-1;",
         "var windowStart=0,windowEnd=0,currentData=null,watching=-1;" + _INIT),
        ("var data=currentData,size=50;", "var data=currentData,size=rowCap;"),
        ("f.dataset.index=String(n);f.setAttribute('aria-label',label);",
         "f.dataset.index=String(n);f.id='wvMsxLiveVirtual'+n;f.tabIndex=-1;"
         "f.setAttribute('aria-label',label);"),
        ("list.scrollTop=0;focusLiveList(selected||list.firstElementChild||back,list)",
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
        ("currentData=null;list.textContent='';back.focus();",
         "currentData=null;virtual=-1;windowStart=windowEnd=0;list.textContent='';paint(back);"),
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
