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
#play #wvLiveOpenTime {position:absolute;top:calc(env(safe-area-inset-top,0px) + 8px);right:max(8px,env(safe-area-inset-right,0px));z-index:30;pointer-events:none;border:1px solid #7f4dbc;background:#211334;color:#faf5ff;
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

body #settingsModal.wvVodOptionsModal:not(.hidden){
 position:fixed!important;top:0!important;right:0!important;bottom:0!important;left:0!important;
 display:flex!important;align-items:center!important;justify-content:center!important;
 padding:12px!important;overflow:auto!important;box-sizing:border-box!important;background:rgba(4,5,12,.88)!important}
body #settingsModal.wvVodOptionsModal #settingsModalBody{
 position:relative!important;display:flex!important;flex-direction:column!important;width:440px!important;max-width:100%!important;min-width:0!important;
 max-height:90vh!important;min-height:0!important;padding:16px!important;overflow:auto!important;
 box-sizing:border-box!important;background:#15111f;border:1px solid #4b3968;transform:none!important}
body #settingsModal.wvVodOptionsModal #settingsModalBody h2{font-size:22px;margin:0 0 12px}
body #settingsModal.wvVodOptionsModal #settingsModalBody button{
 flex:0 0 auto;text-align:left;white-space:normal;min-height:42px;margin:0 0 6px!important;padding:8px 12px}
body #settingsModal.wvVodOptionsModal #settingsModalBody button:last-child{margin:0!important;text-align:center}
/* Compact VOD chrome: the video remains the primary surface. Live stays untouched. */
body #play:not(.wvLiveMode) #mediaMore{display:flex}
body #play.wvLiveMode #mediaMore{display:none!important}
body #play:not(.wvLiveMode):not(.mediaBlocked) .playerbar{
 display:flex!important;align-items:center;flex-wrap:nowrap!important;padding:12px 4vw!important;
 background:linear-gradient(180deg,rgba(5,6,13,.94),rgba(5,6,13,.45) 65%,transparent)!important}
body #play:not(.wvLiveMode) .playerbar #playTitle{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;
 white-space:nowrap;font-size:22px!important;font-weight:600;margin:0 12px}
body #play:not(.wvLiveMode) .playerbar #back,body #play:not(.wvLiveMode) .playerbar #playFav{
 flex:0 0 auto;background:rgba(20,16,32,.85);border:1px solid #51416c;border-radius:10px;padding:9px 12px}
body #play:not(.wvLiveMode):not(.mediaBlocked) .playerbar #wvParityFullscreen,
body #play:not(.wvLiveMode):not(.mediaBlocked) .playerbar .sleepLabel,
body #play:not(.wvLiveMode):not(.mediaBlocked) .playerbar #cinemaToggle,
body #play:not(.wvLiveMode):not(.mediaBlocked) #mediaFit,
body #play:not(.wvLiveMode):not(.mediaBlocked) #mediaTracks,
body #play:not(.wvLiveMode):not(.mediaBlocked) #playDiagnostics{display:none!important}
body #play:not(.wvLiveMode).cinemaMode:not(.mediaBlocked) .premiumTransport{
 padding:24px 5vw 10px!important;background:linear-gradient(transparent,rgba(6,7,15,.7) 20%,#06070f 95%)!important}
body #play:not(.wvLiveMode) .transportButtons{margin-top:4px!important;align-items:center;flex-wrap:nowrap}
body #play:not(.wvLiveMode) .transportButtons button{padding:3px 7px;min-width:50px;border-radius:10px}
body #play:not(.wvLiveMode) .transportButtons > * + *{margin-left:8px}
body #play:not(.wvLiveMode) .transportButtons button span{display:flex;align-items:center;justify-content:center;
 width:40px;height:40px;border-radius:22px;font-size:21px;background:#21172e}
body #play:not(.wvLiveMode) .transportButtons #mediaToggle span{width:48px;height:48px;background:#b986ff;color:#160b25}
body #play:not(.wvLiveMode) .transportButtons button small{font-size:11px;white-space:nowrap;max-width:none;margin-top:3px}
body #play:not(.wvLiveMode) .transportButtons button:focus,body #play:not(.wvLiveMode) .transportButtons button.tv-focused{
 outline:4px solid #cb9aff!important;outline-offset:-3px!important;box-shadow:none!important;background:transparent!important}
body #play:not(.wvLiveMode) .transportButtons button:focus span{box-shadow:none!important}
body #play:not(.wvLiveMode) #mediaSeek:focus,body #play:not(.wvLiveMode) #mediaSeek.tv-focused{
 outline:4px solid #cb9aff!important;outline-offset:1px!important;box-shadow:none!important}
body #play:not(.wvLiveMode).wvVodLoading .premiumTransport{visibility:hidden!important;pointer-events:none!important}
body #play:not(.wvLiveMode).wvVodLoading .playerbar #playFav,
body #play:not(.wvLiveMode).wvVodLoading .playerbar #playTitle{visibility:hidden!important}
body #play:not(.wvLiveMode) .wvFullLoading{
 background:radial-gradient(ellipse at 50% 38%,#211432 0%,#0b0b16 50%,#06070c 85%)!important;
 color:#f6f2ff}
body #play:not(.wvLiveMode) .wvFullLoading .wvLoadingBrand{font-size:32px}
body #play:not(.wvLiveMode) .wvFullLoading .wvLoadingTitle{font-size:20px;max-width:80%;font-weight:600}
body #play:not(.wvLiveMode) .wvFullLoading .wvLoadingStatus{font-size:13px;color:#c6b9dc}
body #play:not(.wvLiveMode) .wvFullLoading .wvLoadingSpinner{width:26px;height:26px;border-color:#3c2b55;border-top-color:#bc8cff}
@media(max-width:600px){
 body #play:not(.wvLiveMode) .playerbar{padding:8px 3vw!important}
 body #play:not(.wvLiveMode) .playerbar #playTitle{font-size:16px!important;margin:0 7px}
 body #play:not(.wvLiveMode) .playerbar #back,body #play:not(.wvLiveMode) .playerbar #playFav{padding:8px;font-size:12px}
 body #play:not(.wvLiveMode) .transportButtons > * + *{margin-left:3px}
 body #play:not(.wvLiveMode) .transportButtons button {padding:3px 5px;min-width:48px}
 body #play:not(.wvLiveMode) .transportButtons button span{width:35px;height:35px;font-size:19px}
 body #play:not(.wvLiveMode) .transportButtons #mediaToggle span{width:43px;height:43px}
}
@media(max-height:560px){
 body #play:not(.wvLiveMode).cinemaMode:not(.mediaBlocked) .premiumTransport{padding:14px 4vw 6px!important}
 body #play:not(.wvLiveMode) .playerbar{padding:6px 4vw!important}
 body #play:not(.wvLiveMode) .playerbar #playTitle{font-size:18px!important}
}
</style>
"""

SCRIPT = r"""

function wvVodPlayerOptions(){
 if(!playing||!chosen||chosen.kind==='live')return;
 clearCinemaIdle();
 var fullscreen=document.fullscreenElement||document.webkitFullscreenElement,exit=document.exitFullscreen||document.webkitExitFullscreen;
 if(fullscreen&&exit){try{var pending=exit.call(document);if(pending&&pending.then){pending.then(wvVodPlayerOptions,function(){});return}}catch(ignore){}}
 settingsModal('Opções de reprodução',function(c){
  c.appendChild(btn('Áudio e legendas',showMediaTracks));
  var fit=btn('Tela: '+$('mediaFit').lastElementChild.textContent,function(){
   $('mediaFit').click();fit.textContent='Tela: '+$('mediaFit').lastElementChild.textContent;
  });c.appendChild(fit);
  if(!$('wvParityFullscreen').hidden)c.appendChild(btn($('wvParityFullscreen').textContent,function(){
   closeSettings();$('wvParityFullscreen').click()
  }));
  var choices=[0,15,30,60,90],label=function(){var n=Number($('sleepSelect').value);return 'Temporizador: '+(n?n+' min':'Desativado')};
  var timer=btn(label(),function(){var n=Number($('sleepSelect').value),next=choices[(choices.indexOf(n)+1)%choices.length];if(next)setSleep(next);else clearSleep();timer.textContent=label()});
  c.appendChild(timer);
  c.appendChild(btn('Informações técnicas',technicalSettings));
 });
 $('settingsModal').classList.add('wvVodOptionsModal');
}
$('mediaMore').onclick=wvVodPlayerOptions;
function wvParityMeasureLive(v,metric,ms){
 var protocols={'HLS nativo':'HLS','HLS.js':'HLS','TS nativo':'MPEG-TS','mpegts.js':'MPEG-TS'};
 var format=Object.prototype.hasOwnProperty.call(protocols,metric.format)?protocols[metric.format]:'HTML5';
 var buffered=Math.max(Number(metric.bufferAhead)||0,Number(metric.reserveAhead)||0,Number(metric.maxBufferAhead)||0),time=Number(ms);
 try{var t=v.currentTime,r=v.buffered;for(var n=0;n<r.length;n++){if(r.start(n)<=t+.35&&r.end(n)>=t)buffered=Math.max(buffered,r.end(n)-t)}}catch(e){}
 if(!isFinite(time)||time<0)time=Number(metric.openMs)||0;
 time=Math.max(0,Math.min(time,3600000));
 return 'Primeira imagem em '+(time/1000).toFixed(1).replace('.',',')+'s · '+format+' · Buffer '+
        (!isFinite(buffered)||buffered<=0?'—':Math.min(buffered,3600).toFixed(1).replace('.',',')+' s');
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
        ('<button id="playDiagnostics" aria-label="Diagnóstico">', '<button id="mediaMore" type="button" aria-label="Opções de reprodução"><span aria-hidden="true">⋯</span><small>Opções</small></button><button id="playDiagnostics" aria-label="Diagnóstico">'),
        ('</head>', STYLE+'</head>'),
        ('function showLiveOpenTime(ms){clearLiveOpenToast();var n=el(\'div\',\'\',\'Canal aberto em \'+(ms/1000).toFixed(1).replace(\'.\',\',\')+\'s\');',
         SCRIPT+"function showLiveOpenTime(ms,video,info){clearLiveOpenToast();var n=el('div','',wvParityMeasureLive(video,info||{},ms));"),
        ('showLiveOpenTime(Math.max(0,performance.now()-liveStarted));',
         '(sampleBuffer(),showLiveOpenTime(metric.firstFrameMs!=null?metric.firstFrameMs:Math.max(0,performance.now()-liveStarted),v,metric));'),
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
