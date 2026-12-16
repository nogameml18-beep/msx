/* Bridge only to the temporary loopback HTTP handler in the Python test. */
const assert=require('node:assert/strict');
const http=require('node:http');
const resolve=require('./msx_cinema_ts_session.cjs');
const [port,mode,expected='ok']=process.argv.slice(2);
const origin='https://t.whovision.online';
const token='fixture-device-token';
let calls=0;
function request(url,options){
  const target=new URL(url);
  assert.equal(target.origin,origin);
  assert.ok(!target.search&&!target.hash);
  return new Promise((resolve,reject)=>{
    const req=http.request({hostname:'127.0.0.1',port:Number(port),path:target.pathname,
      method:options.method,headers:{Host:target.host,Origin:origin,...options.headers},timeout:5000},res=>{
      const chunks=[];res.on('data',x=>chunks.push(x));res.on('error',reject);
      res.on('end',()=>{const body=Buffer.concat(chunks);resolve({status:res.statusCode,body,json:async()=>JSON.parse(body)})});
    });
    req.on('timeout',()=>req.destroy(Error('loopback timeout')));req.on('error',reject);
    req.end(options.body);
  });
}
(async()=>{
  const selection=mode==='m3u'?{mode,kind:'movie',seq:5,version:'revision'}:
    {mode,kind:'episode',itemToken:'fixture-item',category:'1',version:'revision'};
  if(expected==='CATALOG_CHANGED')selection.version='stale';
  const args={origin,token:expected==='SESSION_REQUIRED'?'invalid-fixture':token,selection,
    request:(url,opts)=>{calls++;return request(url,opts)}};
  if(expected!=='ok'){
    await assert.rejects(resolve(args),{message:expected});
    assert.equal(calls,1);
    console.log('WV_MSX_REAL_HANDLER_DENIAL PASS '+mode+' '+expected);
    return;
  }
  const session=await resolve(args);
  assert.equal(calls,1);
  assert.equal(session.url,origin+'/api/device/cinema-range.ts');
  let ticket;
  const getSource=session.rangeSource((lib,url,opts)=>{ticket=opts.relayTicket;return url});
  assert.equal(getSource({},session.url),session.url);
  assert.match(ticket,/^[A-Za-z0-9_-]{43}$/);
  assert.ok(!JSON.stringify(session).includes(ticket));
  const reply=await request(session.url,{method:'GET',headers:{Range:'bytes=0-3','X-WV-Media-Grant':ticket}});
  assert.equal(reply.status,206);assert.equal(reply.body.toString(),'test');
  const noGrant=await request(session.url,{method:'GET',headers:{Range:'bytes=0-3'}});
  assert.equal(noGrant.status,403);
  console.log('WV_MSX_REAL_HANDLER_GRANT PASS '+mode);
})().catch(e=>{console.error(e.message);process.exitCode=1});
