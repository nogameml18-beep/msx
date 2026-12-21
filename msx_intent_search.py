"""Opt-in intent filter for the independently served MSX HTML bundle."""

INTENT_JS = r"""
var wvIntentCache=[];
function wvMsxIntent(query){
 var q=searchWords(String(query||'').slice(0,180)).join(' '),i;
 for(i=0;i<wvIntentCache.length;i++)if(wvIntentCache[i][0]===q)return wvIntentCache[i][1];
 var genre=/^(acao|comedia|drama|terror|romance|aventura|animacao|documentario|suspense|ficcao cientifica)(?: |$)/.exec(q),
  age=/\banos (\d{2})\b/.exec(q),quality=/\b(4k|uhd|2160p)\b/.test(q),year=age?Number(age[1]):null,
  rest=genre?q.slice(genre[0].length).replace(/\banos \d{2}\b|\b(?:4k|uhd|2160p)\b/g,'').trim():q,result=null;
 if(genre&&(quality||age)&&!rest&&(year===null||year%10===0)){
  if(year!==null)year+=year>=30?1900:2000;
  var titles={'acao':'Ação','comedia':'Comédia','animacao':'Animação','ficcao cientifica':'Ficção científica'};
  result={seed:genre[1],label:(titles[genre[1]]||genre[1])+(age?' · anos '+age[1]:'')+(quality?' · 4K':''),quality:quality,year:year}
 }
 if(wvIntentCache.length>=24)wvIntentCache.shift();
 wvIntentCache.push([q,result]);return result
}
function wvMsxIntentMatches(item,intent){
 if(!intent)return true;
 if(!item||(item.kind!=='movie'&&item.kind!=='series'))return false;
 var field=searchWords([item.name,item.group,item.category,item.category_name,item.genre,item.quality,item.resolution].join(' ')).join(' '),
  year=Number(item.year||item.release_year)||0,match;
 if(!year){match=/[([]((?:19|20)\d{2})[)\]]/.exec(String(item.name||''));year=match?Number(match[1]):0}
 return (!intent.quality||/\b(?:4k|uhd|2160p)\b/.test(field))&&
   (intent.year===null||year>=intent.year&&year<intent.year+10)
}
"""


def with_msx_intent_search(html):
    """Add filtering to the existing paginated search, not the Android bundle."""
    edits = (
        ("function renderDirectSearch(c,valid){var term=query,",
         INTENT_JS + "function renderDirectSearch(c,valid){var term=query,intent=wvMsxIntent(term),lookup=intent?intent.seed:term,"),
        ("c.appendChild(status);if(!searchWords(term).length)",
         "c.appendChild(status);if(intent){var hint=el('p','caption','Filtro sugerido: '+intent.label);hint.id='wvMsxIntentHint';c.appendChild(hint)}if(!searchWords(term).length)"),
        ("version:revision,query:term,kind:state.kind,cursor:state.cursor,limit:cap",
         "version:revision,query:lookup,kind:state.kind,cursor:state.cursor,limit:cap"),
        ("pageV3(state.kind,'',term,state.cursor||0,cap)", "pageV3(state.kind,'',lookup,state.cursor||0,cap)"),
        ("var k=itemKey(i);if(!seen[k])", "if(!wvMsxIntentMatches(i,intent))return;var k=itemKey(i);if(!seen[k])"),
    )
    for old, new in edits:
        if html.count(old) != 1:
            raise ValueError("MSX search anchor changed: " + old)
        html = html.replace(old, new, 1)
    return html
