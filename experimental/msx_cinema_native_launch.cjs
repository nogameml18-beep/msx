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
  function prepare(storage,id,selection,now=Date.now(),context=null){
    if(!validId(id)||!Number.isSafeInteger(now)||now<0)fail('INVALID_LAUNCH');
    const item=selectionOf(selection);
    const entry={id,expires:now+TTL,selection:item};
    if(context){entry.scope=context.scope;entry.resumePosition=context.resumePosition}
    storage.setItem(KEY,JSON.stringify(entry));
    return id;
  }
  function consume(storage,id,now=Date.now(),scope){
    if(!validId(id)||!Number.isSafeInteger(now)||now<0)fail('INVALID_LAUNCH');
    let entry;try{entry=JSON.parse(storage.getItem(KEY)||'null')}catch(_){fail('INVALID_LAUNCH')}
    if(!entry||entry.id!==id)fail('LAUNCH_NOT_FOUND');
    // Remove before any asynchronous authorization. Never recreate on retry.
    storage.removeItem(KEY);
    if(!Number.isSafeInteger(entry.expires)||entry.expires<=now||entry.expires-now>TTL)fail('LAUNCH_EXPIRED');
    const selection=selectionOf(entry.selection);
    const token=storage.getItem(TOKEN);
    if(typeof token!=='string'||!token||token.length>256)fail('SESSION_REQUIRED');
    if(entry.scope!==undefined&&entry.scope!==scope)fail('CATALOG_CHANGED');
    const result={token,selection};
    if(entry.scope!==undefined&&Number.isFinite(entry.resumePosition)&&entry.resumePosition>=10)result.resumePosition=entry.resumePosition;
    return result;
  }
  // Read only the existing native Continue Watching bucket. Never create a
  // second history store or take a checkpoint from another profile/revision.
  function historyCheckpoint(storage,scope,mode,item){
    let parts,buckets;try{parts=JSON.parse(scope);buckets=JSON.parse(storage.getItem('wv_native_history_v1')||'[]')}catch(_){return 0}
    if(!Array.isArray(parts)||parts.length<4||parts.length>5||parts[3]!==mode||!Array.isArray(buckets)||!item)return 0;
    let key;
    if(mode==='m3u'&&item.kind==='movie'&&Number.isSafeInteger(item.seq)&&item.seq>0)key='m|'+item.seq;
    else if(mode==='xtream'&&item.kind==='movie'&&item.category!==undefined&&item.id!==undefined)key=['movie',item.category,item.id].join('|');
    else if(mode==='xtream'&&item.kind==='episode'&&item.category!==undefined&&item.series_id&&item.id)key=['episode',item.category,item.series_id,item.id].join('|');
    else return 0;
    const bucket=buckets.find(b=>b&&b.scope===scope&&Array.isArray(b.rows));
    const matches=bucket?bucket.rows.filter(r=>r&&r.key===key&&r.kind===item.kind):[];
    if(matches.length!==1)return 0;
    const row=matches[0];
    if(row.completed===true||!Number.isFinite(row.position)||!Number.isFinite(row.duration)||row.position<10||row.position>=row.duration-5)return 0;
    return row.position;
  }
  // Resolve the same catalogue identifiers used by native xplay, but do not
  // authorize playback until the video iframe consumes the one-shot launch.
  const preparing=new WeakSet();
  async function prepareCatalog(options){
    const {storage,id,now=Date.now}=options;
    if(!storage||typeof storage!=='object'||!validId(id)||typeof now!=='function')fail('INVALID_LAUNCH');
    if(preparing.has(storage))fail('LAUNCH_BUSY');
    const time=now();
    if(!Number.isSafeInteger(time)||time<0)fail('INVALID_LAUNCH');
    let previous;
    try{previous=JSON.parse(storage.getItem(KEY)||'null')}catch(_){fail('INVALID_LAUNCH')}
    if(previous&&validId(previous.id)&&Number.isSafeInteger(previous.expires)&&previous.expires>time&&previous.expires-time<=TTL)fail('LAUNCH_BUSY');
    preparing.add(storage);
    try{return await resolveCatalog(options)}finally{preparing.delete(storage)}
  }
  async function resolveCatalog({storage,id,item,getContext,request,now=Date.now}){
    if(!validId(id)||typeof getContext!=='function'||typeof request!=='function'||typeof now!=='function')fail('INVALID_LAUNCH');
    const ctx=getContext();
    if(!ctx||!ctx.active||typeof ctx.scope!=='string'||!ctx.scope||typeof ctx.version!=='string'||!ctx.version)fail('SESSION_REQUIRED');
    const scope=ctx.scope,mode=ctx.mode,version=ctx.version;
    const nativeToken=storage.getItem(TOKEN);
    if(typeof nativeToken!=='string'||!nativeToken||nativeToken.length>256)fail('SESSION_REQUIRED');
    function current(){
      const c=getContext();
      if(!c||!c.active||c.scope!==scope||c.mode!==mode||c.version!==version||storage.getItem(TOKEN)!==nativeToken)fail('CATALOG_CHANGED');
    }
    const identifier=v=>typeof v==='string'&&v.length>0&&v.length<=256;
    const kind=item&&item.kind;
    let selection={mode,kind,version};
    if(mode==='m3u'){
      selection.seq=item&&item.seq;
    }else if(mode==='xtream'&&['movie','episode'].includes(kind)){
      const category=item.category,mediaId=item.id,parentId=kind==='episode'?item.series_id:mediaId;
      if(!identifier(category)||!identifier(mediaId)||!identifier(parentId))fail('INVALID_SELECTION');
      const lookupKind=kind==='episode'?'series':'movie';
      const resolved=await request('resolve',{kind:lookupKind,category,id:parentId});
      current();
      if(!resolved||String(resolved.id)!==parentId||String(resolved.category)!==category||resolved.kind!==lookupKind||typeof resolved.token!=='string'||!resolved.token||resolved.token.length>4096)fail('INVALID_SELECTION');
      let selected=resolved;
      if(kind==='episode'){
        const rows=await request('episodes',{item_token:resolved.token});
        current();
        const matches=Array.isArray(rows)?rows.filter(r=>r&&String(r.id)===mediaId):[];
        if(matches.length!==1)fail('INVALID_SELECTION');
        selected=matches[0];
      }
      selection={...selection,category,itemToken:selected.token};
    }else fail('INVALID_SELECTION');
    current();
    return prepare(storage,id,selection,now(),{scope,resumePosition:historyCheckpoint(storage,scope,mode,item)});
  }
  return Object.freeze({prepare,consume,prepareCatalog,historyCheckpoint});
});
