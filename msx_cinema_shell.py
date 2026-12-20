"""Opt-in Media Station X shell and native JSON controls, without changing /tv."""
import re

from msx_intent_search import INTENT_JS


EXCLUDED = re.compile(r'\b(?:windows|win32|win64|winnt|uwp|winrt|roku|vidaa)\b', re.I)
CINEMA_PATH = '/msx/cinema'


def excluded(user_agent):
    return bool(EXCLUDED.search(user_agent or ''))


def once(html, old, new):
    if html.count(old) != 1:
        raise ValueError('MSX integration anchor moved: ' + old[:90])
    return html.replace(old, new, 1)


def cinema_movie_polish(html):
    # Mark only this bundle. Keep movie originals (aspect, artwork grant and
    # avatar reuse) and remove numeric prefixes/tokens only from monograms.
    html = once(html, '<title>WhoVision</title>',
                '<title>WhoVision · Media Station X</title><meta name="wvMsxCinemaEnhancements" content="1">')
    html = once(html, "profile:profileId,native_video_url:url,\n  title:title,",
                "profile:profileId,native_video_url:url,edition:'cinema',\n  title:title,")
    return once(html, "  if(!p.length)return '';\n  return (p[0].slice", r"""  if(poster)p=p.filter(function(word){return !/^\d/.test(word)&&!/^(?:hd|fhd|uhd|hdr|h264|h265|avc|hevc|dub|leg)$/i.test(word)});
  if(!p.length)return '';
  return (p[0].slice""")


def cinema_remux_startup(html):
    """Patch only the dedicated MSX HTML bundle, never the Android /tv."""
    html = once(html, " first_segment_empty:'Primeiro segmento vazio',ffmpeg_failed:'FFmpeg encerrou com erro',",
                """ first_segment_empty:'Primeiro segmento vazio',ffmpeg_failed:'FFmpeg encerrou com erro',
 init_segment_invalid:'Segmento de inicialização inválido',first_segment_invalid:'Primeiro segmento inválido',
 ffmpeg_killed:'O processo de vídeo foi interrompido no servidor',ffmpeg_oom:'O servidor não teve memória suficiente para preparar o vídeo',""")
    html = once(html, "  status=status||wvMsxBridge().status;",
                """  var webRemux=wvWebVodEligible();
  status=webRemux?'not_required':status||wvMsxBridge().status;""")
    html = once(html, "'android_native_bridge':wvWebVodEligible()?'web_remux'",
                "'android_native_bridge':webRemux?'web_remux'")
    html = once(html, "   if(r&&r.state==='ready'){begin(session.url", """   if(compat&&r&&r.state==='ready'&&r.package!=='validated'){
    op.poll=setTimeout(function(){pollManifest(session)},400);return
   }
   if(r&&r.state==='ready'){begin(session.url""")
    html = once(html, "if(forceRemux!=='compat'&&forceRemux!=='compat_preflight'&&reason!=='unauthorised'",
                "if(forceRemux!=='compat'&&reason!=='unauthorised'")
    html = once(html, " if(s.compatTried&&(compatible||catalog)){\n  var job=v._wvWebVod;",
                """ if(compatible||catalog){
  var job=v._wvWebVod;
  // In-page playback owns the route. A repeated fatal event from this
  // media epoch must not reopen the source or request another FFmpeg slot.
  if(m.wvVodTerminal)return true;
  m.wvVodTerminal=true;""")
    return once(html, "   'Não foi possível abrir esta versão compatível.'+(parts.length?' '+parts.join(' · '):'');",
                "   'Não foi possível abrir esta versão compatível.';\n  if(parts.length)explanation+=' '+parts.join(' · ');")


NATIVE_EXTRA = r"""
function wvNativeCinemaMode(){
 if(typeof navigator==='undefined'||
  /\b(?:windows|win32|win64|winnt|uwp|winrt|roku|vidaa)\b/i.test([navigator.platform,navigator.userAgent].join(' ')))return false;
 return /(?:^|[?&])mode=json(?:&|$)/.test(location.search||'');
}
if(wvNativeCinemaMode()){
 var wvNativeBundle=/(?:[?&])v=([a-f0-9]{10})(?:&|$)/.exec(location.search||'');
 base+='?'+(wvNativeBundle?'v='+wvNativeBundle[1]+'&':'')+'mode=json';
}
function searchWords(value){return norm(value).replace(/[^a-z0-9]+/g,' ').trim().split(/\s+/).filter(Boolean)}
function wvNativeGuide(ref, cb){
 var i=recalled(ref,'xtream');
 if(!wvNativeCinemaMode()||!direct||!i||i.kind!=='live'){stale(cb);return}
 var back=button('Voltar ao canal',req('xp'+ref)),version=rev;
 var zone='';
 try{zone=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(ignore){}
 xpost('epg',{category:i.category,id:i.id,day:true,timezone:zone,offset_minutes:-new Date().getTimezoneOffset()},function(e,result){
  if(version!==rev){stale(cb);return}
  var a=[back],rows=result&&result.programs,now=Math.floor(Date.now()/1000);
  if(!e&&Array.isArray(rows))rows.filter(function(p){return p&&Number(p.end)>now}).slice(0,12).forEach(function(p){
   var h=new Date(Number(p.start)*1000),time=isNaN(h.getTime())?'':('0'+h.getHours()).slice(-2)+':'+('0'+h.getMinutes()).slice(-2);
   a.push({type:'space',title:(Number(p.start)<=now?'AGORA · ':time+' · ')+detailText(p.title,94)});
  });
  if(a.length===1)a.push({type:'space',title:'Programação indisponível no momento.'});
  cb(root('Programação · '+detailText(i.name,82),a))
 })
}
"""


def with_native_controls(plugin, entry, old_entry):
    """Keep the legacy shell opt-in; playing/error never opens its menu by itself."""
    src = once(plugin, 'function wvModernHost(){', NATIVE_EXTRA+INTENT_JS+'\nfunction wvModernHost(){\n if(wvNativeCinemaMode())return false;')
    src = once(src, 'function launchTV(explicit){\n', 'function launchTV(explicit){\n if(wvNativeCinemaMode()&&!explicit)return;\n')
    src = once(src, "var path='"+old_entry+"'+", "var path=(wvModernHost()?'"+entry+"':'"+old_entry+"')+")
    src = once(src, r"!/^\/tv\?(?:v=", r"!/^\/(?:tv|msx\/cinema)\?(?:v=")
    src = once(src, "if(id==='profiles'){profileEditing=", r"var guide=/^nGuide(\d+)$/.exec(id);if(guide){wvNativeGuide(guide[1],cb);return}if(id==='profiles'){profileEditing=")
    src = once(src, "var q=searchText,version=rev;\nfunction append(rows)", "var q=searchText,version=rev,intent=wvNativeCinemaMode()?wvMsxIntent(q):null,lookup=intent?intent.seed:q;\nfunction append(rows)")
    src = once(src, "function append(rows){rows.forEach(function(i){var k=", "function append(rows){rows.forEach(function(i){if(!wvMsxIntentMatches(i,intent))return;var k=")
    src = once(src, "if(text.trim()){previous.filter(match)", "if(text.trim()&&!(wvNativeCinemaMode()&&wvMsxIntent(text))){previous.filter(match)")
    src = once(src, "xpost('search',{query:q,cursor:searchCursor", "xpost('search',{query:lookup,cursor:searchCursor")
    src = once(src, "version:rev,query:q,after:searchAfter", "version:rev,query:lookup,after:searchAfter")
    src = once(src, "if(match(i))append([Object.assign({_index:k},i)])", "if(intent?searchWords(i.name+' '+(i.group||'')).join(' ').indexOf(lookup)!==-1:match(i))append([Object.assign({_index:k},i)])")
    return once(src, ".concat(favoriteButton(i),laterButton(i))))})})}",
       ".concat(wvNativeCinemaMode()&&i.kind==='live'?[button('Programação',req('nGuide'+remember(i)))]:[],favoriteButton(i),laterButton(i))))})})}")
