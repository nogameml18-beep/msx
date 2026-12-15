import assert from 'node:assert/strict';
import {createTsRangeSource} from './experimental/ts_range_source.mjs';
globalThis.location=new URL('https://test.example.invalid/tv');
const ticket='A'.repeat(43);
class CustomSource{constructor(config){this.config=config}}
const lib={CustomSource},route='https://test.example.invalid/api/device/cinema-range.ts';
const requests=[];
globalThis.fetch=async(url,options)=>{
    requests.push({url,headers:options.headers,redirect:options.redirect});
    return new Response(new Uint8Array([1]),{status:206,headers:{'Content-Range':'bytes 0-0/1','Content-Length':'1'}});
};
for(const url of ['https://other.example.invalid/api/device/cinema-range.ts',route+'?x=1',route+'#x','https://test.example.invalid/movie.ts','http://test.example.invalid/api/device/cinema-range.ts']){
    assert.throws(()=>createTsRangeSource(lib,url,{relayTicket:ticket}));
}
assert.throws(()=>createTsRangeSource(lib,route));
assert.throws(()=>createTsRangeSource(lib,route,{relayTicket:'bad'}));
assert.equal(requests.length,0);
let media=createTsRangeSource(lib,route,{relayTicket:ticket});
assert.equal(await media.source.config.getSize(),1);
assert.equal(requests[0].headers['X-WV-Media-Grant'],ticket);
assert.equal(requests[0].headers.Range,'bytes=0-0');
assert.equal(requests[0].redirect,'error');
assert.equal(requests[0].url,route);
media.source.config.dispose();
media=createTsRangeSource(lib,'https://upstream.example.invalid/movie.ts');
assert.equal(await media.source.config.getSize(),1);
assert.equal(requests[1].headers['X-WV-Media-Grant'],undefined);
media.source.config.dispose();
console.log('WV_TS_RELAY_CLIENT PASS');

// Once a range fails, already queued reads must not contact the failed origin.
// A fresh authorized source has independent state and may recover normally.
{
    const size=1024*1024, block=131072, calls=[];
    let failed=true;
    globalThis.fetch=async(url,options)=>{
        const range=options.headers.Range;calls.push(range);
        const [,a,b]=/^bytes=(\d+)-(\d+)$/.exec(range),start=Number(a),end=Number(b);
        if(start===block&&failed)return new Response(null,{status:503});
        return new Response(new Uint8Array(end-start+1),{status:206,headers:{'Content-Range':'bytes '+start+'-'+end+'/'+size,'Content-Length':String(end-start+1)}});
    };
    const old=createTsRangeSource(lib,route,{relayTicket:ticket});
    assert.equal(await old.source.config.getSize(),size);
    const reads=await Promise.allSettled([old.source.config.read(block,block+1),old.source.config.read(block*2,block*2+1),old.source.config.read(block*3,block*3+1)]);
    assert.ok(reads.every(r=>r.status==='rejected'));
    assert.equal(reads[0].reason,reads[1].reason);
    assert.equal(reads[1].reason,reads[2].reason);
    assert.deepEqual(calls,['bytes=0-0','bytes=131072-262143']);
    await assert.rejects(old.source.config.getSize());
    await assert.rejects(old.source.config.read(0,1));
    assert.equal(old.received.activeReads,0);assert.deepEqual(old.cachedRanges(),[]);
    old.source.config.dispose();
    failed=false;
    const fresh=createTsRangeSource(lib,route,{relayTicket:ticket});
    assert.equal(await fresh.source.config.getSize(),size);
    assert.equal((await fresh.source.config.read(block,block+1)).length,1);
    assert.equal(calls.length,4);fresh.source.config.dispose();
    console.log('WV_TS_RANGE_FAIL_FAST_QUEUE PASS');
}

/* Unsupported initial range contract is permanent; transient HTTP failures
   remain eligible for the existing bounded reauthorization path. */
{
 const cases=[{status:200,headers:{'Content-Length':'1'},permanent:true},{status:206,headers:{'Content-Range':'bytes 0-0/*','Content-Length':'1'},permanent:true},{status:503,headers:{},permanent:false}];
 for(const test of cases){
  let calls=0;
  globalThis.fetch=async()=>{calls++;return new Response(new Uint8Array([1]),{status:test.status,headers:test.headers})};
  const candidate=createTsRangeSource(lib,'https://upstream.example.invalid/movie.ts');
  await assert.rejects(candidate.source.config.getSize(),e=>test.permanent?e.name==='TsCapabilityError'&&e.code==='RANGE_UNAVAILABLE':e.name!=='TsCapabilityError');
  await assert.rejects(candidate.source.config.getSize());assert.equal(calls,1);
  candidate.source.config.dispose();
 }
 console.log('WV_TS_RANGE_CAPABILITY_CLASSIFICATION PASS');
}
