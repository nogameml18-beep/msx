/* Experimental same-origin launch context. Not an authorization credential. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory();
  else root.WvNativeCinemaLaunch=factory();
})(typeof self!=='undefined'?self:this,function(){
  'use strict';
  const KEY='wv_native_cinema_launch_v1',TOKEN='wv_native_token',TTL=60000;
  const validId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
  function fail(code){throw Error(code)}
  function selectionOf(s){
    if(!s||!['movie','series','episode'].includes(s.kind)||typeof s.version!=='string'||!s.version||s.version.length>256)fail('INVALID_SELECTION');
    const result={mode:s.mode,kind:s.kind,version:s.version};
    if(s.mode==='m3u'&&['movie','series'].includes(s.kind)&&Number.isSafeInteger(s.seq)&&s.seq>=0)result.seq=s.seq;
    else if(s.mode==='xtream'&&['movie','episode'].includes(s.kind)&&typeof s.itemToken==='string'&&s.itemToken&&s.itemToken.length<=4096&&typeof s.category==='string'&&s.category&&s.category.length<=256){result.itemToken=s.itemToken;result.category=s.category}
    else fail('INVALID_SELECTION');
    return result;
  }
  function prepare(storage,id,selection,now=Date.now()){
    if(!validId(id)||!Number.isSafeInteger(now)||now<0)fail('INVALID_LAUNCH');
    const item=selectionOf(selection);
    storage.setItem(KEY,JSON.stringify({id,expires:now+TTL,selection:item}));
    return id;
  }
  function consume(storage,id,now=Date.now()){
    if(!validId(id)||!Number.isSafeInteger(now)||now<0)fail('INVALID_LAUNCH');
    let entry;try{entry=JSON.parse(storage.getItem(KEY)||'null')}catch(_){fail('INVALID_LAUNCH')}
    if(!entry||entry.id!==id)fail('LAUNCH_NOT_FOUND');
    // Remove before any asynchronous authorization. Never recreate on retry.
    storage.removeItem(KEY);
    if(!Number.isSafeInteger(entry.expires)||entry.expires<=now||entry.expires-now>TTL)fail('LAUNCH_EXPIRED');
    const selection=selectionOf(entry.selection);
    const token=storage.getItem(TOKEN);
    if(typeof token!=='string'||!token||token.length>256)fail('SESSION_REQUIRED');
    return {token,selection};
  }
  return Object.freeze({prepare,consume});
});
