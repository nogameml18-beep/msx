"""Use only actual provider/catalog metadata in the series detail rails."""

CSS = r"""
<style>
#detail.wvSeriesDetail .wvParitySeriesCast,#detail.wvSeriesDetail .wvParitySeriesSuggested{margin:18px 0;color:#fff}
#detail.wvSeriesDetail .wvParitySeriesCast h3,#detail.wvSeriesDetail .wvParitySeriesSuggested h3{margin-bottom:10px}
#detail.wvSeriesDetail .wvParitySeriesCast ul,#detail.wvSeriesDetail .wvParitySeriesRail{display:flex;padding:0;overflow:auto;list-style:none}
#detail.wvSeriesDetail .wvParitySeriesCast li{flex:0 0 auto;margin-right:8px;padding:7px 11px;background:#261b38;border-radius:7px}
#detail.wvSeriesDetail .wvParitySeriesPick{flex:0 0 104px;padding:5px;width:104px;margin-right:9px;background:#22142f;text-align:left}
#detail.wvSeriesDetail .wvParitySeriesPoster{display:block;width:90px;height:135px;position:relative;overflow:hidden;background:#362347;border-radius:6px}
#detail.wvSeriesDetail .wvParitySeriesPoster img{display:block;position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover}
#detail.wvSeriesDetail .wvParitySeriesPick strong{display:block;max-width:90px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
#detail.wvSeriesDetail .wvParitySeriesPick:focus{outline:3px solid #dbbaff;outline-offset:-3px}
</style>
"""

JS = r"""
var wvParitySeriesStack=[],wvParitySeriesLayerOpened=false;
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
function wvParitySeriesOpen(i,valid){
 ['wvParitySeriesCast','wvParitySeriesSuggested'].forEach(function(id){var node=$(id);if(node)node.remove()});
 if(!wvParitySeriesLayerOpened)wvParitySeriesStack=[];
 wvParitySeriesLayerOpened=false;
 if(!i||i.kind!=='series'||!i.version||i.category==null||!valid())return;
 if(typeof wvMsxSeriesAllowed==='function'&&wvMsxSeriesAllowed(i))return;
 var args={token:token,version:rev,kind:'series',category:i.category,limit:12,parental_filter:true},
     scope=wvMovieScope();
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
   },'wvParitySeriesPick'),art=el('span','wvParitySeriesPoster',title.slice(0,1));
   b.setAttribute('aria-label',title);if(cover)art.appendChild(coverImage(cover,true));
   b.appendChild(art);b.appendChild(el('strong','',title));rail.appendChild(b);return rail.children.length>=7
  });
  if(rail.children.length)$('detailSynopsis').parentNode.appendChild(section)
 }).catch(function(){})
}
function wvParitySeriesBack(){
 var prev=wvParitySeriesStack.pop();
 if(!prev||prev.scope!==wvMovieScope()){wvParitySeriesStack=[];return false}
 wvParitySeriesLayerOpened=true;details(prev.item);return true
}
"""


def with_tv_parity_series(html):
    edits=(
        ('</head>',CSS+'</head>'),
        ('function details(i){if(wvMovieOpen(i,false))',JS+'\nfunction details(i){if(wvMovieOpen(i,false))'),
        ("show('detail',true);$('detailPlay').focus();if(i.direct",
         "show('detail',true);$('detailPlay').focus();wvParitySeriesOpen(i,detailCurrent);if(i.direct"),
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
