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
    if(context){entry.scope=context.scope;entry.resumePosition=context.resumePosition;entry.historyRecord=context.historyRecord}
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
    if(entry.scope!==undefined&&entry.historyRecord){
      const record=historyRecord(selection.mode,entry.historyRecord);
      if(record&&record.kind===selection.kind&&(selection.mode!=='m3u'||record.seq===selection.seq)&&(selection.mode!=='xtream'||record.category===selection.category))result.historyRecord=record;
    }
    return result;
  }
  function historyRecord(mode,item){
    if(!item)return null;
    const title=(value,max)=>String(value||'').replace(/[{}]/g,'').replace(/\s+/g,' ').trim().slice(0,max);
    const identifier=value=>(typeof value==='string'||typeof value==='number')&&String(value).length>0&&String(value).length<=256&&!String(value).includes('|');
    const name=title(item.name,200);
    if(mode==='m3u'&&item.kind==='movie'&&Number.isSafeInteger(item.seq)&&item.seq>0)return {key:'m|'+item.seq,kind:'movie',seq:item.seq,name};
    if(mode==='xtream'&&identifier(item.category)&&identifier(item.id)){
      const category=String(item.category),id=String(item.id);
      if(item.kind==='movie')return {key:['movie',category,id].join('|'),kind:'movie',category,id,name};
      if(item.kind==='episode'&&identifier(item.series_id)){
        const series_id=String(item.series_id);
        return {key:['episode',category,series_id,id].join('|'),kind:'episode',category,id,series_id,name,series_name:title(item.series_name,120),season:title(item.season,20),episode:title(item.episode,20)};
      }
    }
    return null;
  }
  // Commit only within the captured profile and existing native history keys.
  // Storage is synchronous, but not transactional across independent frames.
  function saveCheckpoint({storage,scope,token,record,getContext,data,now=Date.now}){
    try{
      const ctx=getContext(),parts=JSON.parse(scope);
      if(!ctx||!ctx.active||ctx.scope!==scope||!Array.isArray(parts)||parts.length<4||parts.length>5||ctx.version!==parts[2]||ctx.mode!==parts[3]||storage.getItem(TOKEN)!==token||!token)return false;
      const r=historyRecord(ctx.mode,record);
      if(!r||!data||!Number.isFinite(data.position)||!Number.isFinite(data.duration)||data.duration<=0||data.position<0||data.position>data.duration||(!data.completed&&data.position<10))return false;
      const position=Math.floor(data.position),duration=Math.floor(data.duration),completed=data.completed===true;
      if(completed&&position<duration-1)return false;
      const timestamp=now();if(!Number.isSafeInteger(timestamp)||timestamp<0)return false;
      const hk='wv_native_history_v1',rk='wv_native_recent_v1';
      function update(key,recent){
        const buckets=JSON.parse(storage.getItem(key)||'[]');
        if(!Array.isArray(buckets))throw Error('INVALID_HISTORY');
        const matches=buckets.filter(b=>b&&b.scope===scope);
        if(matches.length>1||matches.some(b=>!Array.isArray(b.rows)))throw Error('INVALID_HISTORY');
        const rows=(matches[0]?.rows||[]).filter(x=>x&&x.key!==r.key);
        if(recent||!completed)rows.unshift({...r,position,duration,...(recent?{completed,updated:timestamp}:{})});
        const rest=buckets.filter(b=>b&&b.scope!==scope);
        if(rows.length)rest.unshift({scope,rows:rows.slice(0,100)});
        const counts=new Map();
        return JSON.stringify(rest.filter(b=>{
          try{const p=JSON.parse(b.scope);if(!Array.isArray(p)||p.length<4||p.length>5)return false;const k=JSON.stringify([p[0],p[4]||'principal']);const n=(counts.get(k)||0)+1;counts.set(k,n);return n<=12}catch(_){return false}
        }));
      }
      // Validate both stores before writing. Never reset malformed history.
      const history=update(hk,false),recent=update(rk,true);
      storage.setItem(hk,history);storage.setItem(rk,recent);
      return true;
    }catch(_){return false}
  }
  // Read only the existing native Continue Watching bucket. Never create a
  // second history store or take a checkpoint from another profile/revision.
  function historyCheckpoint(storage,scope,mode,item){
    let parts,buckets;try{parts=JSON.parse(scope);buckets=JSON.parse(storage.getItem('wv_native_history_v1')||'[]')}catch(_){return 0}
    if(!Array.isArray(parts)||parts.length<4||parts.length>5||parts[3]!==mode||!Array.isArray(buckets)||!item)return 0;
    const record=historyRecord(mode,item);if(!record)return 0;
    const key=record.key;
    const scoped=buckets.filter(b=>b&&b.scope===scope);
    if(scoped.length!==1||!Array.isArray(scoped[0].rows))return 0;
    const bucket=scoped[0];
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
    return prepare(storage,id,selection,now(),{scope,resumePosition:historyCheckpoint(storage,scope,mode,item),historyRecord:historyRecord(mode,item)});
  }
  return Object.freeze({prepare,consume,prepareCatalog,historyCheckpoint,saveCheckpoint});
});
