/* Experimental authenticated TS resolver. Not exposed by a route. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory;
  else root.resolveNativeCinemaTs=factory;
})(typeof self!=='undefined'?self:this,async function resolveNativeCinemaTs(options){
  'use strict';
  const {origin,request,token,selection,signal}=options;
  const reject=code=>{throw Error(code)};
  let base;
  try{base=new URL(origin)}catch(_){reject('INVALID_ORIGIN')}
  if(base.protocol!=='https:'||base.origin!==origin||base.username||base.password)reject('INVALID_ORIGIN');
  if(typeof token!=='string'||!token||token.length>256)reject('SESSION_REQUIRED');
  if(typeof request!=='function'||!selection||!['movie','series','episode'].includes(selection.kind)
    ||typeof selection.version!=='string'||!selection.version||selection.version.length>256)reject('INVALID_SELECTION');
  if(signal&&signal.aborted)reject('CANCELED');
  const body={token,version:selection.version,relay_ts:true};
  let endpoint;
  if(selection.mode==='m3u'){
    if(!['movie','series'].includes(selection.kind)||!Number.isSafeInteger(selection.seq)||selection.seq<0)reject('INVALID_SELECTION');
    endpoint='/api/device/catalog/play';body.seq=selection.seq;
  }else if(selection.mode==='xtream'){
    if(!['movie','episode'].includes(selection.kind)||typeof selection.itemToken!=='string'||!selection.itemToken||selection.itemToken.length>4096
      ||typeof selection.category!=='string'||!selection.category||selection.category.length>256)reject('INVALID_SELECTION');
    endpoint='/api/device/xtream/play';body.item_token=selection.itemToken;body.category=selection.category;
  }else reject('INVALID_SELECTION');
  let response;
  try{response=await request(origin+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body),cache:'no-store',credentials:'same-origin',redirect:'error',
    referrerPolicy:'no-referrer',signal})}catch(_){reject(signal&&signal.aborted?'CANCELED':'TRANSPORT_UNAVAILABLE')}
  if(signal&&signal.aborted)reject('CANCELED');
  if(!response||response.status!==200){
    const status=response&&response.status;
    reject(status===401?'SESSION_REQUIRED':status===403?'LICENSE_DENIED':status===409?'CATALOG_CHANGED':'TRANSPORT_UNAVAILABLE');
  }
  let result;
  try{result=await response.json()}catch(_){reject('INVALID_MEDIA_RESPONSE')}
  if(signal&&signal.aborted)reject('CANCELED');
  const expected=origin+'/api/device/cinema-range.ts';
  if(!result||result.url!==expected||typeof result.relay_ticket!=='string'
    ||!/^[A-Za-z0-9_-]{43}$/.test(result.relay_ticket))reject('TS_RELAY_REQUIRED');
  const grant=result.relay_ticket;
  return Object.freeze({url:expected,rangeSource(factory){
    if(typeof factory!=='function')reject('INVALID_RANGE_FACTORY');
    return (lib,url,options={})=>{
      if(url!==expected||signal&&signal.aborted)reject('INVALID_MEDIA_DESTINATION');
      return factory(lib,url,{...options,relayTicket:grant});
    };
  }});
});
