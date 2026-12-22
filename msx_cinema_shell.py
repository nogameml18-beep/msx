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



# A modest, MSX-only density adjustment. Do not use viewport zoom or a scale
# transform: both would desynchronise measured virtual focus and video bounds.
# The fixed pixel poster sizes remain exact 2:3 on pre-grid WebViews.
def _density_posters(width, spacing, resume):
    return """
 #catalog #content .wvHomeView .rail>.tile,
 #catalog #content .wvPivotTrack>.tile,
 #catalog #content .grid:not(.livegrid) .tile{
  width:%(w)dpx;min-width:%(w)dpx;max-width:%(w)dpx;flex:0 0 %(w)dpx;margin-right:%(g)dpx
 }
 #catalog #content .wvHomeView .rail>.tile .poster,
 #catalog #content .wvPivotTrack .tile .poster,
 #catalog #content .grid:not(.livegrid) .tile .poster{
  width:%(w)dpx!important;min-width:%(w)dpx;max-width:%(w)dpx;
  height:%(h)dpx;min-height:%(h)dpx;max-height:%(h)dpx
 }
 #catalog #content .wvHomeView .continueRail .continueCard{
  width:%(r)dpx;min-width:%(r)dpx;max-width:%(r)dpx;flex:0 0 %(r)dpx
 }
 #catalog #content .wvHomeView .continueRail .continueArt{
  width:%(r)dpx!important;height:%(rh)dpx;min-height:%(rh)dpx;max-height:%(rh)dpx
 }
""" % {'w':width,'h':width*3//2,'g':spacing,'r':resume,'rh':resume*9//16}


COMPACT_DENSITY = r'''<style id="wvMsxCompactDensity">
@media (orientation:landscape) {
 body:not(.entry-mode):not(.wv-screen-touch) .stage>.top #topNav .nav span:last-child{font-size:18px}
 body:not(.entry-mode):not(.wv-screen-touch) .stage>.top #topNav .nav{padding-left:8px;padding-right:8px}
 body.wvHome.wvHomeTrack #content .homeHero h1{font-size:3.85vw}
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) #content .homeHero .wvHeroCommand .heroActions>button{padding-left:13px;padding-right:13px;font-size:14px}
 body.wvHome.wvHomeTrack #catalog #content .wvPivotShelf .sectionHead h2{font-size:16px}
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .name,
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .continueName{font-size:12px}
 .wvVodCatalog .wvVodBrand{font-size:28px}
 .wvVodCatalog .wvVodSidebar button{min-height:31px;font-size:15px;padding-top:3px;padding-bottom:3px}
 .wvVodCatalog .wvVodTitle{font-size:26px}
 #catalog #content .wvVodCard .wvVodPosterFrame{
  width:calc(var(--wv-art-width) * .92);height:calc(var(--wv-art-height) * .92)
 }
 #catalog #content .wvVodCardTitle{font-size:12px}
 .wvUnifiedShell .channelName{font-size:15px}
 .wvUnifiedShell .categoryButton{font-size:14px}
 .wvUnifiedShell .wvChannelProgram,.wvUnifiedShell .wvGradeNext{font-size:12px}
 body.wvUnifiedLive:not(.wv-screen-touch) .wvUnifiedShell .liveChannels .channelButton,
 body.wvUnifiedLive:not(.wv-screen-touch) .wvUnifiedShell .liveCategories .categoryButton{min-height:43px;padding-top:4px;padding-bottom:4px}
 body.wvMsxSeries #detail .wvMsxSeriesTrack #detailTitle{font-size:5.3vh}
 body.wvMsxSeries #detail .wvMsxSeriesTrack #detailSynopsis{font-size:1.9vh}
 body.wvMsxSeries #detail .wvMsxSeriesTrack .heroActions button{min-height:43px;font-size:1.85vh;padding:8px 16px}
 body.wvMsxSeries #detail .wvSeriesCover{width:138px;height:207px}
 body.wvMsxSeries #detail .wvSeriesRelated button{width:140px}
 .wvmd h1{font-size:58px}.wvmd h1.wvmdLongTitle{font-size:42px}
 .wvmd h2{font-size:22px}.wvmd .wvmdSynopsis{font-size:16px}
 .wvmd .wvmdAction{height:40px;font-size:15px;padding-left:16px;padding-right:16px}
 .wvmd .wvmdRelated{width:142px}.wvmd .wvmdPoster{height:213px}
 #detail.wvSeriesDetail #detailTitle{font-size:31px}
 #detail.wvSeriesDetail .detailSynopsis{font-size:15px}
 #detail.wvSeriesDetail .heroActions button{min-height:44px;padding-left:16px;padding-right:16px}
 #detail.wvSeriesDetail .wvParitySeriesPick{flex-basis:142px;width:142px}
 #detail.wvSeriesDetail .wvParitySeriesPoster{width:142px;height:213px}
 #detail.wvSeriesDetail .wvParitySeriesPick strong{max-width:142px}
''' + _density_posters(120,23,208) + r'''
}
@media (orientation:landscape) and (max-height:680px){
 body:not(.entry-mode):not(.wv-screen-touch) .stage>.top #topNav .nav span:last-child{font-size:13px}
 body:not(.entry-mode):not(.wv-screen-touch) .stage>.top #topNav .nav{padding-left:4px;padding-right:4px}
 body.wvHome.wvHomeTrack #catalog #content .wvPivotShelf .sectionHead h2{font-size:16px}
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .name,
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .continueName{font-size:12px}
 .wvVodCatalog .wvVodTitle{font-size:23px}
 .wvVodCatalog .wvVodSidebar button{font-size:13px;min-height:29px}
 .wvUnifiedShell .channelName{font-size:13px}
 .wvUnifiedShell .categoryButton{font-size:12px}
 .wvUnifiedShell .wvChannelProgram{font-size:11px}
 body.wvUnifiedLive:not(.wv-screen-touch) .wvUnifiedShell .liveChannels .channelButton,
 body.wvUnifiedLive:not(.wv-screen-touch) .wvUnifiedShell .liveCategories .categoryButton{min-height:39px}
 body.wvMsxSeries #detail .wvMsxSeriesTrack #detailSynopsis{font-size:13px}
 body.wvMsxSeries #detail .wvMsxSeriesTrack .heroActions button{min-height:36px;font-size:13px}
 body.wvMsxSeries #detail .wvSeriesCover{width:102px;height:153px}
 body.wvMsxSeries #detail .wvSeriesRelated button{width:104px}
 .wvmd h1{font-size:40px}.wvmd h1.wvmdLongTitle{font-size:30px}
 .wvmd h2{font-size:18px}.wvmd .wvmdSynopsis{font-size:13px}
 .wvmd .wvmdAction{height:34px;font-size:13px;padding-left:12px;padding-right:12px}
 .wvmd .wvmdRelated{width:110px}.wvmd .wvmdPoster{height:165px}
 #detail.wvSeriesDetail #detailTitle{font-size:28px}
 #detail.wvSeriesDetail .wvParitySeriesPick{flex-basis:112px;width:112px}
 #detail.wvSeriesDetail .wvParitySeriesPoster{width:112px;height:168px}
 #detail.wvSeriesDetail .wvParitySeriesPick strong{max-width:112px}
''' + _density_posters(84,21,176) + r'''
}
@media (orientation:landscape) and (min-height:760px){
''' + _density_posters(130,24,224) + r'''
}
@media (orientation:landscape) and (min-height:900px){
 .wvVodCatalog .wvVodTitle{font-size:32px}
 .wvVodCatalog .wvVodSidebar button{font-size:17px;min-height:36px}
 #catalog #content .wvVodCardTitle{font-size:16px}
 .wvUnifiedShell .channelName{font-size:19px}
 .wvUnifiedShell .categoryButton{font-size:17px}
 .wvUnifiedShell .wvChannelProgram{font-size:15px}
 body.wvMsxSeries #detail .wvSeriesCover{width:182px;height:273px}
 body.wvMsxSeries #detail .wvSeriesRelated button{width:184px}
 .wvmd h1{font-size:76px}.wvmd h1.wvmdLongTitle{font-size:64px}
 .wvmd h2{font-size:29px}.wvmd .wvmdSynopsis{font-size:21px}
 .wvmd .wvmdAction{height:50px;font-size:19px;padding-left:18px;padding-right:18px}
 .wvmd .wvmdRelated{width:212px}.wvmd .wvmdPoster{height:318px}
''' + _density_posters(160,26,240) + r'''
}
@media (orientation:landscape) and (min-height:1060px){
 body.wvHome.wvHomeTrack #catalog #content .wvPivotShelf .sectionHead h2{font-size:24px}
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .name,
 body.wvHome.wvHomeTrack #catalog #content [data-wv-pivot] .continueName{font-size:17px}
''' + _density_posters(192,28,256) + r'''
}
</style>'''


def cinema_movie_polish(html):
    # Mark only this bundle. Keep movie originals (aspect, artwork grant and
    # avatar reuse) and remove numeric prefixes/tokens only from monograms.
    html = once(html, '<title>WhoVision</title>',
                '<title>WhoVision · Media Station X</title><meta name="wvMsxCinemaEnhancements" content="1">')
    html = once(html, "profile:profileId,native_video_url:url,\n  title:title,",
                "profile:profileId,native_video_url:url,edition:'cinema',\n  title:title,")
    html = once(html, '</head>', COMPACT_DENSITY+'</head>')
    return once(html, "  if(!p.length)return '';\n  return (p[0].slice", r"""  if(poster)p=p.filter(function(word){return !/^\d/.test(word)&&!/^(?:hd|fhd|uhd|hdr|h264|h265|avc|hevc|dub|leg)$/i.test(word)});
  if(!p.length)return '';
  return (p[0].slice""")


def cinema_remux_startup(html):
    """Patch only the dedicated MSX HTML bundle, never the Android /tv."""
    html = once(html, " first_segment_empty:'Primeiro segmento vazio',ffmpeg_failed:'FFmpeg encerrou com erro',",
                """ first_segment_empty:'Primeiro segmento vazio',ffmpeg_failed:'FFmpeg encerrou com erro',
 init_segment_invalid:'Segmento de inicialização inválido',first_segment_invalid:'Primeiro segmento inválido',
 ffmpeg_killed:'O processo de vídeo foi interrompido no servidor',ffmpeg_oom:'O servidor não teve memória suficiente para preparar o vídeo',""")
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
