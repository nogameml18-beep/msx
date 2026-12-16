/* Experimental bridge to TsTransport; not exposed by a server route. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory;
  else root.createMsxCinemaTsPlayer=factory;
})(typeof self!=='undefined'?self:this,function(engine,host,source,gain,options){
  'use strict';
  options=options||{};
  if(!engine||!host||typeof source!=='string'||!source)throw Error('Missing Cinema source');
  var queue=Promise.resolve(),closed=false,opened=false,started=false,failed=false,position=0,volume=100,muted=false,ended=false,seeking=false,lastCheckpoint='';
  function applyVolume(){if(gain&&gain.gain)gain.gain.value=muted?0:volume/100}
  function stop(){
    if(closed)return Promise.resolve(false);
    checkpoint(ended);
    closed=true;opened=false;
    try{return Promise.resolve(engine.close()).catch(function(){return false})}
    catch(e){return Promise.resolve(false)}
  }
  function fail(){
    if(closed||failed)return;
    failed=true;opened=false;
    try{host.error('Não foi possível reproduzir no Cinema. Nenhum outro motor será usado.',false,true)}
    finally{stop()}
  }
  function enqueue(work){
    if(closed||failed)return Promise.resolve(false);
    queue=queue.then(function(){
      if(closed||failed)return false;
      return Promise.resolve(work()).then(function(){return !closed&&!failed});
    }).catch(function(){fail();return false});
    return queue;
  }
  function confirmed(){
    if(opened&&!closed&&!failed&&engine.drawn>0&&Number.isFinite(engine.confirmedPosition)
        &&engine.confirmedPosition>=0&&engine.confirmedPosition<=engine.duration)
      position=engine.confirmedPosition;
    return position;
  }
  // Synchronous callback so the confirmed checkpoint can be committed before
  // the host unloads the iframe. A failed history write must not break playback.
  function checkpoint(complete){
    if(typeof options.onCheckpoint!=='function'||!opened||closed||failed||seeking||engine.error||!(engine.drawn>0))return;
    var p=engine.confirmedPosition,d=engine.duration;
    if(!Number.isFinite(p)||!Number.isFinite(d)||d<=0||p<0||p>d||(!complete&&p<10))return;
    var data={position:Math.floor(p),duration:Math.floor(d),completed:complete===true};
    var key=[data.position,data.duration,data.completed].join('|');
    if(key===lastCheckpoint)return;
    try{if(options.onCheckpoint(data)!==false)lastCheckpoint=key}catch(_){}
  }
  return {
    init:function(){},
    ready:function(){
      if(started||closed)return queue;
      started=true;
      return enqueue(function(){return engine.open(source).then(function(){
        if(closed)return;
        if(!engine.ready||!Number.isFinite(engine.duration)||engine.duration<=0)throw Error('Unavailable transport');
        opened=true;
        // An explicit, scoped checkpoint from the caller is optional. Never
        // advertise a restored position until the actual target frame is drawn.
        var initial=options.resumePosition;
        if(!Number.isFinite(initial)||initial<10||initial>=engine.duration-5){host.startPlayback();return}
        var previousDraws=engine.drawn;
        seeking=true;
        return engine.seek(initial).then(function(){
          seeking=false;
          if(closed)return;
          if(!(engine.drawn>previousDraws)||!Number.isFinite(engine.confirmedPosition)||Math.abs(engine.confirmedPosition-initial)>1)throw Error('Unconfirmed resume');
          position=engine.confirmedPosition;
          host.startPlayback();
          host.setPosition(position,true);
        });
      })});
    },
    play:function(){return enqueue(function(){if(!opened)throw Error('Not ready');if(!ended)return engine.play()})},
    pause:function(){return enqueue(function(){if(!opened)throw Error('Not ready');return Promise.resolve(engine.pause()).then(function(){checkpoint(ended)})})},
    stop:stop,
    getPosition:confirmed,
    getDuration:function(){return opened&&!closed?engine.duration:0},
    setPosition:function(value){
      return enqueue(function(){
        if(!opened||!Number.isFinite(value)||value<0||value>engine.duration)throw Error('Invalid seek');
        if(ended)return;
        var previousDraws=engine.drawn;
        seeking=true;
        return engine.seek(value).then(function(){
          seeking=false;
          if(closed)return;
          // TsTransport.seek resolves only after an actual target frame is drawn.
          if(!(engine.drawn>previousDraws)||!Number.isFinite(engine.confirmedPosition)
              ||Math.abs(engine.confirmedPosition-value)>1)throw Error('Unconfirmed seek');
          position=engine.confirmedPosition;
          // The host may remove the iframe without dispatching stop. Persist
          // a confirmed seek before acknowledging it, never its requested target.
          checkpoint(false);
          host.setPosition(position,true);
        });
      });
    },
    setVolume:function(value){if(Number.isFinite(value)){volume=Math.max(0,Math.min(100,value));applyVolume()}},
    getVolume:function(){return volume},
    setMuted:function(value){if(typeof value==='boolean'){muted=value;applyVolume()}},
    isMuted:function(){return muted},
    getSpeed:function(){return 1},
    setSpeed:function(value){if(value!==1&&typeof host.setSpeed==='function')host.setSpeed(1,true)},
    getUpdateData:function(){
      if(engine.error&&!closed)fail();
      var data={position:confirmed(),duration:opened&&!closed?engine.duration:0,speed:1};
      // The real transport releases its session at natural EOF and records the full duration.
      // A paused near-end seek retains a decoder session; never report completion for that.
      if(opened&&!closed&&!failed&&!ended&&engine.paused===true&&engine.session===null
          &&engine.drawn>0&&engine.position===engine.duration&&data.duration>0
          &&data.position>=data.duration-1&&typeof host.setEnded==='function'){
        ended=true;checkpoint(true);host.setEnded(true,true);
      }
      return data;
    }
  };
});
