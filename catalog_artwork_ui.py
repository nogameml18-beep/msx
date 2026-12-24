"""Shared bounded scheduler for authorized artwork in legacy and modern WebViews."""

ARTWORK_QUEUE_SCRIPT = r"""
(function(global){
 'use strict';
 function create(limit){
  limit=Math.max(4,Math.min(8,Math.floor(Number(limit)||6)));
  /* Antes maxPending=72: rolar a grade criava mais capas visíveis
     que a fila e as excedentes eram descartadas sem reativação
     (capa sumida até sair e voltar). 240 absorve a rajada; a
     prioridade continua protegendo o que está na tela. */
  var waiting=[],active=0,scheduled=false,maxPending=240;
  /* Reserva para capa visível: aquecimento (prioridade <=1) nunca
     ocupa os últimos slots do aparelho; capa da tela (prioridade
     >=2) sempre encontra slot livre e passa na frente da fila. */
  var reserve=limit>=8?3:limit>=5?2:1;
  function valid(task){
   try{return !task.valid||!!task.valid();}catch(error){return false;}
  }
  function priority(task){
   try{return Number(typeof task.priority==='function'?task.priority():task.priority)||0;}
   catch(error){return 0;}
  }
  function choose(high){
   var selected=-1,score=high?-Infinity:Infinity;
   for(var i=0;i<waiting.length;i++){
    var rank=priority(waiting[i].task);
    if((high&&rank>score)||(!high&&rank<=score)){selected=i;score=rank;}
   }
   return selected;
  }
  function prune(){
   for(var i=waiting.length-1;i>=0;i--)if(!valid(waiting[i].task))waiting.splice(i,1)[0].done(null);
  }
  function complete(entry,result){
   active--;entry.done(valid(entry.task)?result:null);schedule();
  }
  function begin(entry){
   active++;
   Promise.resolve().then(function(){
    return valid(entry.task)?entry.task.load():null;
   }).then(function(result){complete(entry,result);},function(){complete(entry,null);});
  }
  function schedule(){
   if(scheduled)return;scheduled=true;
   Promise.resolve().then(function(){
    scheduled=false;prune();
    while(active<limit&&waiting.length){
     var next=choose(true);
     if(priority(waiting[next].task)<=1&&active>=limit-reserve)break;
     begin(waiting.splice(next,1)[0]);
    }
   });
  }
  function offer(task){
   if(!task||typeof task.load!=='function'||!valid(task))return Promise.resolve(null);
   return new Promise(function(done){
    prune();
    if(waiting.length>=maxPending){
     var last=choose(false);
     if(last<0||priority(waiting[last].task)>=priority(task)){done(null);return;}
     waiting.splice(last,1)[0].done(null);
    }
    waiting.push({task:task,done:done});schedule();
   });
  }
  // Release one slot per actual image after load/error/timeout (not merely
  // after assigning src). Callers supply cached index/focus priority only.
  function image(img,src,isCurrent,rank,timeout,onTimeout){
   return offer({priority:rank,valid:isCurrent,load:function(){
    return new Promise(function(done){
     var settled=false,timer,actual=src,objectUrl=null,abortArtwork=null;
     if(typeof img._wvArtworkCancel==='function')img._wvArtworkCancel();
     function finish(ok){
      if(settled)return;settled=true;clearTimeout(timer);if(abortArtwork)abortArtwork();
      img.removeEventListener('load',loaded);img.removeEventListener('error',failed);
      if(img._wvArtworkCancel===cancel)img._wvArtworkCancel=null;
      if(objectUrl&&global.URL&&global.URL.revokeObjectURL){var retire=objectUrl;objectUrl=null;setTimeout(function(){global.URL.revokeObjectURL(retire)},0)}
      done(ok);
     }
     function loaded(){finish(img.naturalWidth>0);}
     function failed(){finish(false);}
     function cancel(){finish(false);}
     img._wvArtworkCancel=cancel;
     img.addEventListener('load',loaded);img.addEventListener('error',failed);
     timer=setTimeout(function(){
      if(actual&&img.getAttribute('src')!==actual){finish(false);return;}
      if(img.complete&&img.naturalWidth>0){loaded();return;}
      // A canceled request is not a source failure for a different
      // revision or a recycled poster. Free the slot without notifying it.
      finish(false);img.removeAttribute('src');
      if(valid({valid:isCurrent})&&typeof onTimeout==='function')onTimeout();
     /* Ticket do servidor tem orçamento de 12s: desistir em 4s
        marcava capa real como perdida. Direto continua 4s. */
     },timeout||(src.indexOf('/api/device/artwork-thumb/')===0?14000:4000));
     function setSource(value){
      if(value&&value.url){objectUrl=value.url;actual=objectUrl}else actual=src;
      if(settled||!valid({valid:isCurrent})){if(objectUrl&&global.URL&&global.URL.revokeObjectURL)global.URL.revokeObjectURL(objectUrl);objectUrl=null;finish(false);return}
      img._wvOriginalArtworkSrc=src;img.src=actual;
      if(img.complete&&img.naturalWidth>0)loaded()
     }
     var artwork=global.WvHomeArtworkCache;
     if(artwork&&artwork.resolve&&!img._wvPrivateArtwork){
      actual=null;
      /* Rank>=2 covers category tiles too: first open stores the real
         cover in the scoped Cache API, later opens are instant. */
      Promise.resolve().then(function(){return artwork.resolve(src,function(){return !settled&&valid({valid:isCurrent})},(typeof rank==='function'?Number(rank()):Number(rank))>=2,false,function(abort){abortArtwork=abort},(typeof rank==='function'?Number(rank()):Number(rank))<=1?'warm':'visible')})
       .then(setSource,function(){setSource(null)})
     }else setSource(null);
    });
   }});
  }
  return {offer:offer,image:image};
 }
 /* Concorrência adaptativa: aparelho forte baixa mais capas em
    paralelo; TV antiga fica em 4 e não trava. */
 var cores=0;
 try{cores=Number(global.navigator&&global.navigator.hardwareConcurrency)||0}catch(ignore){}
 global.WvArtworkQueue={create:create,shared:create(cores>=6?8:cores>=4?6:4)};
})(window);
"""


# Installed inside the established catalogue presentation script after the
# shared scheduler asset. Item IDs, auth and list revision come exclusively
# from an already-authorized UI catalogue item.
CATALOG_POSTER_FALLBACK_SCRIPT = r"""
/* BEGIN CATALOG POSTER FALLBACK */
var wvCatalogPosterScope=null;
// Generic catalogue and search cards may enter before their provider grants
// finish warming. Retry only a visible, still-authorized poster, never the
// whole catalogue and never after navigation/profile/playlist change.
function wvRetryCatalogPoster(i,img,node,recover){
 if(!i||!img||!node||typeof recover!=='function'||wvParentalItem(i)||img._wvCatalogRetryTimer)return;
 var attempts=Number(img._wvCatalogRetry)||0;
 if(attempts>=2)return;
 var version=rev,sourceToken=token,device=profileDevice,profile=profileId;
 img._wvCatalogRetryTimer=setTimeout(function(){
  img._wvCatalogRetryTimer=0;
  if(!active||version!==rev||sourceToken!==token||device!==profileDevice||profile!==profileId||
     !wvPosterAttached(img)||!wvPosterAttached(node)||img._wvPosterFlight||img.naturalWidth>0&&img.style.visibility==='visible')return;
  var r=node.getBoundingClientRect(),width=window.innerWidth||document.documentElement.clientWidth,
      height=window.innerHeight||document.documentElement.clientHeight;
  if(r.bottom< -100||r.top>height+120||r.right< -64||r.left>width+64)return;
  img._wvCatalogRetry=attempts+1;node._wvRetryArtwork=true;recover()
 },attempts?14000:1800)
}

function wvCatalogPosterFallback(i,node,providerOnly,rank,heroArtwork){
 var version=rev,sourceToken=token,device=profileDevice,profile=profileId;
 function current(){
  return !!(active&&version&&rev===version&&token===sourceToken&&profileDevice===device&&
        profileId===profile&&(!v3||v3.version===version));
 }
 function connected(n){return !!(n&&(n.isConnected||document.documentElement.contains(n)));}
 var queue=window.WvArtworkQueue&&window.WvArtworkQueue.shared;
 if(!queue||!current()||!i||!connected(node)||['movie','series'].indexOf(i.kind)<0||
    (i.version&&i.version!==version))return Promise.resolve('');
 var req={token:sourceToken,version:version,parental_filter:true,artwork_only:true};
 if(providerOnly)req.provider_artwork=true;
 if(heroArtwork&&!providerOnly)req.hero_artwork=true;
 if(i.direct&&i.id!=null){req.id=String(i.id);req.category=String(i.category==null?'':i.category);}
 else if(i.seq&&i.version===version)req.seq=i.seq;
 else if(wvNativeVodLegacy(i))req.legacy_index=i._wvLegacyIndex;
 else return Promise.resolve('');
 var scope=wvCatalogPosterScope;
 if(!scope||!scope.current())scope=wvCatalogPosterScope={current:current,cache:Object.create(null),keys:[]};
 var path=i.kind==='series'?'msx/series/details':'movie/details',
     key=[i.kind,req.category,req.id,req.seq,req.legacy_index,!!providerOnly,!!heroArtwork].join('|'),
     row=scope.cache[key],now=Date.now(),retry=node._wvRetryArtwork===true;
 if(retry)node._wvRetryArtwork=false;
 if(row&&retry&&row.until!==Infinity)row.until=now-1;
 if(!row||row.until<=now){
  if(row){var at=scope.keys.indexOf(key);if(at>=0)scope.keys.splice(at,1);}
  while(scope.keys.length>=180)delete scope.cache[scope.keys.shift()];
  row=scope.cache[key]={until:Infinity,nodes:[node],rank:Number(rank)||2};
  scope.keys.push(key);
  (function(entry){
   function eligible(){return current()&&entry.nodes.some(connected);}
   entry.promise=queue.offer({valid:eligible,priority:function(){return entry.rank;},load:function(){
    return boundedCheck(path,req,10000);
   }}).then(function(data){
    var src=current()&&data?(heroArtwork?{backdrop:homeArtSize(data.backdrop,'backdrop'),poster:homeArtSize(data.poster,'poster')}:homeArtSize(data.poster,'poster')):'';
    if(heroArtwork&&src&&!src.backdrop&&!src.poster)src='';
    entry.until=Date.now()+(data&&data.artwork_pending?1800:src?360000:data?12000:1800);
    entry.nodes=[];return src;
   });
  })(row);
 }else if(row.until===Infinity){
  if(row.nodes.indexOf(node)<0&&row.nodes.length<24)row.nodes.push(node);
  row.rank=Math.max(row.rank,Number(rank)||2);
 }
 return row.promise.then(function(src){return current()&&connected(node)?src:'';});
}
/* END CATALOG POSTER FALLBACK */
"""
