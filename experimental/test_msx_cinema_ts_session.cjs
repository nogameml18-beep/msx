const assert=require('node:assert/strict');
const resolve=require('./msx_cinema_ts_session.cjs');
(async()=>{
  let checks=0;
  const origin='https://fixture.invalid',token='existing-native-session',grant='A'.repeat(43),
    selection={mode:'m3u',kind:'movie',version:'revision-1',seq:5},url=origin+'/api/device/cinema-range.ts';
  const check=(v,m)=>{assert.ok(v,m);checks++};
  const fixture=(response={status:200,json:async()=>({url,relay_ticket:grant})})=>{
    const calls=[];return {calls,request:async(...args)=>{calls.push(args);return response}};
  };
  async function rejected(options,code){await assert.rejects(resolve(options),{message:code});checks++}
  let f=fixture(),session=await resolve({origin,token,selection,request:f.request});
  check(f.calls.length===1,'only one existing API request');
  check(f.calls[0][0]===origin+'/api/device/catalog/play','M3U endpoint');
  const post=JSON.parse(f.calls[0][1].body);
  check(post.token===token&&post.seq===5&&post.version===selection.version&&post.relay_ts===true,'same device and revision');
  check(!f.calls[0][0].includes(token)&&f.calls[0][1].redirect==='error','no token in URL or redirect');
  check(session.url===url&&!JSON.stringify(session).includes(grant)&&!JSON.stringify(session).includes(token),'no credentials serialized');
  let media;
  const source=session.rangeSource((lib,destination,options)=>{media={destination,options};return 'range'});
  check(source({},url,{blockSize:32768})==='range'&&media.options.relayTicket===grant,'grant passed to existing range source');
  check(media.options.blockSize===32768,'range settings preserved');
  assert.throws(()=>source({},origin+'/other'),{message:'INVALID_MEDIA_DESTINATION'});checks++;
  f=fixture();await resolve({origin,token,request:f.request,selection:{mode:'xtream',kind:'episode',version:'rev',itemToken:'episode-ref',category:'8'}});
  check(f.calls[0][0]===origin+'/api/device/xtream/play','Xtream endpoint');
  const xp=JSON.parse(f.calls[0][1].body);
  check(xp.item_token==='episode-ref'&&xp.category==='8'&&xp.version==='rev','episode authorization');
  for(const [status,code] of [[401,'SESSION_REQUIRED'],[403,'LICENSE_DENIED'],[409,'CATALOG_CHANGED'],[503,'TRANSPORT_UNAVAILABLE']]){
    f=fixture({status});await rejected({origin,token,selection,request:f.request},code);check(f.calls.length===1,'no alternate route');
  }
  for(const value of [{url:'https://provider.invalid/movie/secret/1.ts',relay_ticket:grant},{url,relay_ticket:'bad'},{url:url+'?token=secret',relay_ticket:grant},{url}]){
    f=fixture({status:200,json:async()=>value});await rejected({origin,token,selection,request:f.request},'TS_RELAY_REQUIRED');
  }
  f=fixture();await rejected({origin,token:'',selection,request:f.request},'SESSION_REQUIRED');check(f.calls.length===0,'never register new device');
  for(const invalid of ['http://fixture.invalid','https://fixture.invalid/path','https://user:pass@fixture.invalid']){
    await rejected({origin:invalid,token,selection,request:f.request},'INVALID_ORIGIN');
  }
  await rejected({origin,token,selection:{...selection,kind:'live'},request:f.request},'INVALID_SELECTION');
  await rejected({origin,token,selection:{...selection,seq:-1},request:f.request},'INVALID_SELECTION');
  f=fixture();await rejected({origin,token,selection:{mode:'xtream',kind:'series',version:'rev',itemToken:'parent-ref',category:'8'},request:f.request},'INVALID_SELECTION');check(f.calls.length===0,'parent series cannot authorize playback');
  f=fixture();await rejected({origin,token,selection:{...selection,kind:'episode'},request:f.request},'INVALID_SELECTION');check(f.calls.length===0,'M3U cannot use Xtream episode kind');
  f=fixture();await resolve({origin,token,selection:{...selection,kind:'series'},request:f.request});check(f.calls.length===1,'M3U indexed series remains supported');
  const cancel=new AbortController();cancel.abort();
  await rejected({origin,token,selection,request:f.request,signal:cancel.signal},'CANCELED');
  const late=new AbortController();
  await rejected({origin,token,selection,request:async()=>{late.abort();return {status:200,json:async()=>({url,relay_ticket:grant})}},signal:late.signal},'CANCELED');
  await rejected({origin,token,selection,request:async()=>{throw Error('secret URL')}},'TRANSPORT_UNAVAILABLE');
  await rejected({origin,token,selection,request:async()=>({status:200,json:async()=>{throw Error('bad json')}})},'INVALID_MEDIA_RESPONSE');
  console.log('WV_MSX_NATIVE_TS_SESSION_CONTRACT PASS '+checks+' assertions');
})().catch(e=>{console.error(e);process.exitCode=1});
