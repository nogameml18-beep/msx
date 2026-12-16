/* Experimental bridge to TsTransport; not exposed by a server route. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory;
  else root.createMsxCinemaTsPlayer=factory;
})(typeof self!=='undefined'?self:this,function(engine,host,source){
  'use strict';
  if(!engine||!host||typeof source!=='string'||!source)throw Error('Missing Cinema source');
  var queue=Promise.resolve(),closed=false,opened=false,started=false,failed=false,position=0;
  function stop(){
    if(closed)return Promise.resolve(false);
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
  return {
    init:function(){},
    ready:function(){
      if(started||closed)return queue;
      started=true;
      return enqueue(function(){return engine.open(source).then(function(){
        if(closed)return;
        if(!engine.ready||!Number.isFinite(engine.duration)||engine.duration<=0)throw Error('Unavailable transport');
        opened=true;host.startPlayback();
      })});
    },
    play:function(){return enqueue(function(){if(!opened)throw Error('Not ready');return engine.play()})},
    pause:function(){return enqueue(function(){if(!opened)throw Error('Not ready');return engine.pause()})},
    stop:stop,
    getPosition:confirmed,
    getDuration:function(){return opened&&!closed?engine.duration:0},
    setPosition:function(value){
      return enqueue(function(){
        if(!opened||!Number.isFinite(value)||value<0||value>engine.duration)throw Error('Invalid seek');
        return engine.seek(value).then(function(){
          if(closed)return;
          // TsTransport.seek resolves only after an actual target frame is drawn.
          if(!(engine.drawn>0)||!Number.isFinite(engine.confirmedPosition)
              ||Math.abs(engine.confirmedPosition-value)>1)throw Error('Unconfirmed seek');
          position=engine.confirmedPosition;host.setPosition(position,true);
        });
      });
    },
    getUpdateData:function(){
      if(engine.error&&!closed)fail();
      return {position:confirmed(),duration:opened&&!closed?engine.duration:0,speed:1};
    }
  };
});
