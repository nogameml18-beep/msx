"""Presentation-only parity controls for the existing WhoVision web player."""

STYLE = r"""
<style>
#play:not(.wvLiveMode).cinemaMode:not(.mediaBlocked) .playerbar {
  padding-top:10px;padding-bottom:12px;
  background:linear-gradient(180deg,rgba(10,6,20,.88),rgba(10,6,20,0));
}
#play:not(.wvLiveMode).cinemaMode:not(.mediaBlocked) .premiumTransport {
  padding:24px 5vw 12px;
  background:linear-gradient(180deg,rgba(10,6,20,0),rgba(13,8,25,.91) 80%);
}
#play:not(.wvLiveMode) .transportButtons {
  display:flex;align-items:center;justify-content:center;flex-wrap:nowrap;
}
#play:not(.wvLiveMode) .transportButtons button {min-width:0;flex:0 1 auto}
#play:not(.wvLiveMode) .transportButtons button small {overflow:hidden;text-overflow:ellipsis;max-width:18vw}
#play:not(.wvLiveMode) .transportButtons button span {background:#271839;color:#fff}
#play:not(.wvLiveMode) .transportButtons #mediaToggle span {background:#995ef5;color:#150a22}
#play:not(.wvLiveMode) .transportButtons button:focus span {box-shadow:0 0 0 3px #e4caff;background:#fff;color:#190e24}
#play #mediaSeek {accent-color:#a671ff}
#play #mediaSeek::-webkit-slider-thumb {background:#b98cff}
#play #wvParityFullscreen[hidden]{display:none}
#play #wvParityFullscreen {flex:0 0 auto}
#play #wvLiveOpenTime {pointer-events:none;border:1px solid #7f4dbc;background:#211334;color:#faf5ff;
  max-width:88vw;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:600px) {
  #play:not(.wvLiveMode) .transportButtons > * + *{margin-left:5px}
  #play:not(.wvLiveMode) .transportButtons button span{width:35px;height:35px}
  #play:not(.wvLiveMode) .transportButtons #mediaToggle span{width:42px;height:42px}
}
@media(max-height:480px) {
  #play:not(.wvLiveMode) .transportButtons button{padding:2px 6px}
  #play:not(.wvLiveMode) .transportButtons button span{width:36px;height:36px}
  #play:not(.wvLiveMode) .transportButtons #mediaToggle span{width:44px;height:44px}
}
</style>
"""

SCRIPT = r"""
function wvParityMeasureLive(v,metric,ms){
 var protocols={'HLS nativo':'HLS','HLS.js':'HLS','TS nativo':'MPEG-TS','mpegts.js':'MPEG-TS'};
 var format=Object.prototype.hasOwnProperty.call(protocols,metric.format)?protocols[metric.format]:'HTML5';
 var buffered=Number(metric.bufferAhead),time=Number(ms);
 if(!isFinite(time)||time<0)time=Number(metric.openMs)||0;
 time=Math.max(0,Math.min(time,3600000));
 return 'Primeira imagem em '+(time/1000).toFixed(1).replace('.',',')+'s · '+format+' · Buffer '+
        (metric.bufferAhead==null||!isFinite(buffered)||buffered<0?'—':Math.min(buffered,3600).toFixed(1).replace('.',',')+' s');
}
function wvParityFullscreen(){
 var root=$('play'),target=root.querySelector('.player'),request=target.requestFullscreen||target.webkitRequestFullscreen;
 var exit=document.exitFullscreen||document.webkitExitFullscreen,active=document.fullscreenElement||document.webkitFullscreenElement;
 try{
  var pending=active&&exit?exit.call(document):request?request.call(target):null;
  if(pending&&typeof pending.catch==='function')pending.catch(function(){});
 }catch(ignore){}
}
(function(){
 var b=$('wvParityFullscreen'),target=$('play').querySelector('.player');
 b.hidden=!(target.requestFullscreen||target.webkitRequestFullscreen);
 b.onclick=wvParityFullscreen;
 function refresh(){
  var active=document.fullscreenElement||document.webkitFullscreenElement;
  b.setAttribute('aria-pressed',String(!!active));
  b.textContent=active?'Sair da tela cheia':'Tela cheia';
 }
 document.addEventListener('fullscreenchange',refresh);
 document.addEventListener('webkitfullscreenchange',refresh);
})();
"""


def with_tv_parity_player(html):
    edits = (
        ('</head>', STYLE+'</head>'),
        ('function showLiveOpenTime(ms){clearLiveOpenToast();var n=el(\'div\',\'\',\'Canal aberto em \'+(ms/1000).toFixed(1).replace(\'.\',\',\')+\'s\');',
         SCRIPT+"function showLiveOpenTime(ms,video,info){clearLiveOpenToast();var n=el('div','',wvParityMeasureLive(video,info||{},ms));"),
        ('showLiveOpenTime(Math.max(0,performance.now()-liveStarted));',
         '(sampleBuffer(),showLiveOpenTime(Math.max(0,performance.now()-liveStarted),v,metric));'),
        ('<button id="cinemaToggle" aria-pressed="false">Modo Cinema</button>',
         '<button id="wvParityFullscreen" type="button" aria-pressed="false" hidden>Tela cheia</button><button id="cinemaToggle" aria-pressed="false">Modo Cinema</button>'),
        ("if(/^[a-zA-Z0-9.-]{1,253}$/.test(src.hostname))host=(tvRelayTicket(src.href)?'Relay HTTPS · ':'Direto · ')+src.hostname",
         "host=tvRelayTicket(src.href)?'Relay HTTPS':src.protocol==='https:'?'HTTPS direto':'Local'"),
    )
    for source,target in edits:
        if html.count(source)!=1:
            raise ValueError('WhoVision player parity anchor changed: '+source[:80])
        html=html.replace(source,target,1)
    return html
