const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const start=source.indexOf('function liveUnifiedTry('), end=source.indexOf('function liveUnifiedFull(',start);
assert(start>=0&&end>start);
const attempted=[];
const env=vm.createContext({token:'session',itemKey:row=>row.id,
 liveUnifiedAuthorize:row=>{attempted.push(row.id);return Promise.reject({code:429,liveWait:17000})},
 liveUnifiedRelease:()=>{}});
vm.runInContext(source.slice(start,end),env);
(async()=>{
 const blocked=await new Promise((done,reject)=>{
  env.liveUnifiedTry([{id:1},{id:2}],()=>true,()=>{},()=>reject(Error('unexpected authorization')),done);
 });
 assert.deepEqual(attempted,[1],'a rate limit must not cascade to another quality');
 assert.equal(blocked.code,429);
 assert.equal(blocked.liveWait,17000);
 console.log('Live relay rate limit stops the quality cascade');
})().catch(error=>{console.error(error);process.exitCode=1});
