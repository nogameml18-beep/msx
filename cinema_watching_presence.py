"""Heartbeat de reprodução para o Monitoramento do painel.

O cliente (mesmo bundle /tv usado no Android e no /msx/cinema, e também
no snapshot MSX classic) avisa o servidor enquanto algo está tocando:

    POST /api/presence/watching
    Authorization: Bearer <token da sessão do aparelho>
    {"watching": true, "title": "...", "kind": "live|movie|episode|series",
     "episode": "T1 E2 · nome do episódio" ou "", "platform": "web|android|msx",
     "surface": "preview|fullscreen|vod",
     "started_at": <epoch em segundos do início desta reprodução>}

Pausa, parada, fim, troca de perfil/logout e fechamento da página enviam
{"watching": false}. O aviso repete a cada 15s enquanto reproduz; o
servidor deve expirar a presença sozinho (TTL) quando o cliente some sem
avisar (app morto, handoff nativo do MSX que navega para fora da página).

Sem credenciais no corpo: nunca URL, usuário, senha ou token da lista —
só título/tipo/episódio/início/plataforma. Falha é silenciosa por
construção: qualquer erro de rede/servidor é engolido, nada aparece na
tela e a reprodução nunca é tocada (só observamos estado e eventos).

Fontes de estado observadas, sem alterar o player:
- Web/MSX cinema HTML5: `playing` + `chosen` + eventos do <video> para
  tela cheia ao vivo (surface=fullscreen) e VOD (surface=vod). A prévia
  ao vivo encaixada CONTA como assistindo (surface=preview): nela
  `playing` é falso, mas o <video> está tocando o canal selecionado
  (`selectedRaw`, com `chosen` de reserva). Promover prévia -> tela
  cheia do mesmo canal avisa na hora, mantém o started_at e só troca a
  surface; voltar para a prévia idem. Pausar/parar a prévia limpa.
- Android nativo (Media3/legado): captura do item em `nativeTvPlayback`;
  o WebView continua vivo atrás do player nativo e mantém o heartbeat.
  Fecha quando `androidPlayback` some (callback de fechamento do APK)
  ou, no player legado sem callback, quando o foco volta ao WebView.
  Pausa dentro do player nativo não é visível para o JS.
- MSX nativo (VOD via TVX e seleção ao vivo devolvida ao MSX): captura
  em `wvNativeVodLaunch`/`queueNativeSelection`. Se o documento seguir
  vivo atrás do player nativo, o heartbeat continua; se houver
  navegação para fora (handoff), só o aviso inicial sai e o TTL do
  servidor limpa. Retorno ao cinema (foco/tecla após carência) limpa.
"""

SCRIPT = r"""
/* BEGIN WATCHING PRESENCE */
var wvWatchState=null,wvWatchNative=null,wvWatchSending=false,wvWatchPending=null;
var wvWatchClear=null,wvWatchVideo=null,wvWatchKeepaliveNext=false;
function wvWatchText(value,max){
 return typeof value==='string'?value.replace(/\s+/g,' ').trim().slice(0,max||160):''
}
function wvWatchKind(item){
 var kind=item&&item.kind;
 return kind==='live'||kind==='movie'||kind==='episode'||kind==='series'?kind:''
}
function wvWatchTitle(item){
 if(!item)return '';
 return wvWatchText(item.seriesName,160)||wvWatchText(item.name,160)
}
function wvWatchEpisode(item){
 if(!item||item.kind!=='episode')return '';
 var parts=[],season=wvWatchText(String(item.season==null?'':item.season),8),
  episode=wvWatchText(String(item.episode==null?'':item.episode),8),
  name=wvWatchText(item.name,120);
 if(season)parts.push('T'+season);
 if(episode)parts.push('E'+episode);
 var label=parts.join(' ');
 if(name&&name!==wvWatchText(item.seriesName,160))label=label?label+' · '+name:name;
 return label.slice(0,160)
}
function wvWatchKey(item,platform){
 return [platform,wvWatchKind(item),item&&item.series_id||'',item&&item.id||'',
  item&&item.seq||'',wvWatchTitle(item),item&&item.season||'',item&&item.episode||''].join('|')
}
function wvWatchPlatform(){
 try{
  if(typeof wvMsxHost!=='undefined'&&wvMsxHost)return 'msx';
  if(window.WhoVisionNative)return 'android'
 }catch(ignore){}
 return 'web'
}
function wvWatchSend(auth,payload,keepalive,done){
 if(!auth||typeof fetch!=='function'){if(done)done(false);return}
 if(wvWatchSending&&!keepalive){
  wvWatchPending={auth:auth,payload:payload,done:done};return
 }
 wvWatchSending=true;
 var finished=false;
 function finish(ok){
  if(finished)return;finished=true;wvWatchSending=false;
  if(done){try{done(ok)}catch(ignore){}}
  var pending=wvWatchPending;wvWatchPending=null;
  if(pending)wvWatchSend(pending.auth,pending.payload,false,pending.done)
 }
 try{
  var options={method:'POST',cache:'no-store',credentials:'same-origin',
   headers:{Authorization:'Bearer '+auth,'Content-Type':'application/json'},
   body:JSON.stringify(payload)};
  if(keepalive)options.keepalive=true;
  fetch('/api/presence/watching',options).then(function(r){
   finish(!!(r&&r.ok))
  },function(){finish(false)})
 }catch(ignore){finish(false)}
}
function wvWatchSendClear(auth,keepalive){
 if(!auth)return;
 var attempt={auth:auth,tries:0,lastTry:0};
 wvWatchClear=attempt;
 wvWatchClearAttempt(attempt,keepalive)
}
function wvWatchClearAttempt(attempt,keepalive){
 attempt.tries++;attempt.lastTry=Date.now();
 wvWatchSend(attempt.auth,{watching:false},!!keepalive,function(ok){
  if(ok&&wvWatchClear===attempt)wvWatchClear=null
 })
}
function wvWatchCurrent(){
 try{
  if(!active||!token)return null;
  if(wvWatchNative){
   if(wvWatchNative.auth!==token){wvWatchNative=null;return null}
   if(wvWatchNative.media3&&
      (typeof androidPlayback==='undefined'||!androidPlayback)){
    wvWatchNative=null
   }else{
    return {item:wvWatchNative.item,platform:wvWatchNative.platform,
     surface:wvWatchNative.surface||
      (wvWatchKind(wvWatchNative.item)==='live'?'fullscreen':'vod'),
     startedAt:wvWatchNative.startedAt}
   }
  }
  var video=document.getElementById('video');
  if(!video||video.paused||video.ended)return null;
  if(playing&&chosen&&wvWatchTitle(chosen)&&wvWatchKind(chosen)){
   return {item:chosen,platform:wvWatchPlatform(),
    surface:wvWatchKind(chosen)==='live'?'fullscreen':'vod',startedAt:0}
  }
  /* Prévia ao vivo encaixada: playing=false, mas o vídeo está tocando o
     canal selecionado na lista. Conta no Monitoramento como prévia. */
  var previewItem=null;
  try{previewItem=(typeof selectedRaw!=='undefined'&&selectedRaw)||chosen}
  catch(ignore){previewItem=chosen}
  if(previewItem&&wvWatchKind(previewItem)==='live'&&
     wvWatchTitle(previewItem)&&
     (video.readyState===undefined||video.readyState>0)){
   return {item:previewItem,platform:wvWatchPlatform(),
    surface:'preview',startedAt:0}
  }
  return null
 }catch(ignore){return null}
}
function wvWatchPoll(){
 try{
  wvWatchAttachVideo();
  var now=Date.now(),current=wvWatchCurrent();
  if(!current){
   if(wvWatchState){
    var old=wvWatchState;wvWatchState=null;
    wvWatchSendClear(old.auth,false)
   }else if(wvWatchClear&&wvWatchClear.tries<3&&
            now-wvWatchClear.lastTry>=15000){
    wvWatchClearAttempt(wvWatchClear,false)
   }
   return
  }
  var baseKey=wvWatchKey(current.item,current.platform);
  var key=baseKey+'|'+(current.surface||'');
  if(!wvWatchState||wvWatchState.key!==key||wvWatchState.auth!==token){
   if(wvWatchState&&wvWatchState.auth!==token){
    wvWatchSendClear(wvWatchState.auth,false)
   }
   wvWatchClear=null;
   /* Mesmo conteúdo, outra surface (prévia <-> tela cheia): avisa já,
      sem reiniciar o tempo assistindo. */
   var keepStarted=wvWatchState&&wvWatchState.baseKey===baseKey&&
    wvWatchState.auth===token?wvWatchState.startedAt:0;
   wvWatchState={key:key,baseKey:baseKey,auth:token,lastSentAt:0,
    startedAt:keepStarted||current.startedAt||now};
   wvWatchBeat(current,now)
  }else if(now-wvWatchState.lastSentAt>=15000){
   wvWatchBeat(current,now)
  }
 }catch(ignore){}
}
function wvWatchBeat(current,now){
 if(!wvWatchState)return;
 wvWatchState.lastSentAt=now;
 var keepalive=wvWatchKeepaliveNext;wvWatchKeepaliveNext=false;
 wvWatchSend(wvWatchState.auth,{
  watching:true,
  title:wvWatchTitle(current.item),
  kind:wvWatchKind(current.item),
  episode:wvWatchEpisode(current.item),
  platform:current.platform,
  surface:current.surface||
   (wvWatchKind(current.item)==='live'?'fullscreen':'vod'),
  started_at:Math.floor(wvWatchState.startedAt/1000)
 },keepalive,null)
}
function wvWatchAttachVideo(){
 try{
  var video=document.getElementById('video');
  if(!video||video===wvWatchVideo||typeof video.addEventListener!=='function')return;
  wvWatchVideo=video;
  ['play','playing','pause','ended','emptied'].forEach(function(name){
   video.addEventListener(name,function(){wvWatchPoll()})
  })
 }catch(ignore){}
}
function wvWatchMarkNative(item,platform,media3,keepalive,surface){
 try{
  if(!item||!wvWatchTitle(item)||!wvWatchKind(item)||!token)return;
  wvWatchNative={item:item,platform:platform,media3:!!media3,
   surface:surface||(wvWatchKind(item)==='live'?'fullscreen':'vod'),
   launchedAt:Date.now(),startedAt:Date.now(),auth:token};
  if(keepalive)wvWatchKeepaliveNext=true;
  wvWatchPoll()
 }catch(ignore){}
}
function wvWatchNativeReturned(){
 try{
  if(!wvWatchNative||wvWatchNative.media3)return;
  if(Date.now()-wvWatchNative.launchedAt<5000)return;
  if(document.hidden)return;
  wvWatchNative=null;wvWatchPoll()
 }catch(ignore){}
}
try{
 if(typeof nativeTvPlayback==='function'){
  var wvWatchOrigNativeTv=nativeTvPlayback;
  nativeTvPlayback=function(url,title,item){
   var wasPlaying=typeof androidPlayback!=='undefined'&&!!androidPlayback;
   var ok=wvWatchOrigNativeTv.apply(this,arguments);
   if(ok&&!wasPlaying){
    wvWatchMarkNative(item||{name:title},'android',
     typeof androidPlayback!=='undefined'&&!!androidPlayback,false)
   }
   return ok
  }
 }
}catch(ignore){}
try{
 if(typeof wvNativeVodLaunch==='function'){
  var wvWatchOrigNativeVod=wvNativeVodLaunch;
  wvNativeVodLaunch=function(item,hadWeb){
   var ok=wvWatchOrigNativeVod.apply(this,arguments);
   var web=false;
   try{web=typeof wvWebVodEligible==='function'&&!!wvWebVodEligible()}catch(ignore){}
   if(ok&&!web)wvWatchMarkNative(item,'msx',false,false);
   return ok
  }
 }
}catch(ignore){}
try{
 if(typeof queueNativeSelection==='function'){
  var wvWatchOrigQueueNative=queueNativeSelection;
  queueNativeSelection=function(item){
   var ok=wvWatchOrigQueueNative.apply(this,arguments);
   if(ok)wvWatchMarkNative(item,'msx',false,true);
   return ok
  }
 }
}catch(ignore){}
try{
 document.addEventListener('visibilitychange',function(){
  if(!document.hidden)wvWatchNativeReturned()
 });
 document.addEventListener('keydown',wvWatchNativeReturned,true);
 document.addEventListener('pointerdown',wvWatchNativeReturned,true);
 window.addEventListener('focus',wvWatchNativeReturned);
 window.addEventListener('pagehide',function(){
  try{
   if(wvWatchState&&!wvWatchNative){
    var old=wvWatchState;wvWatchState=null;
    wvWatchSend(old.auth,{watching:false},true,null)
   }
  }catch(ignore){}
 });
 setInterval(wvWatchPoll,1000)
}catch(ignore){}
/* END WATCHING PRESENCE */
"""

ANCHOR = "function wvPresenceRequest(s,action){"
MARKER = "/* BEGIN WATCHING PRESENCE */"


def apply(html):
    """Inject the watching-presence heartbeat into a cinema bundle."""
    if MARKER in html:
        return html
    if html.count(ANCHOR) != 1:
        raise ValueError("WhoVision watching presence anchor changed")
    return html.replace(ANCHOR, SCRIPT + ANCHOR, 1)
