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
