'use strict';
const assert = require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {createContext,runInContext}=require('node:vm');
const adapter=execFileSync(process.env.PYTHON||'python',['-c','from mac_admin_password_page import SCRIPT; print(SCRIPT)'],{encoding:'utf8'});
const id='0011AA2233';
const request='/api/admin/devices/'+id+'/config';
const payload={ui_mode:'performance'};
const original={method:'POST',body:JSON.stringify(payload)};
function fixture(statuses,answer){
 let prompts=0;
 const calls=[];
 const ctx=createContext({
  fetch:async(path,options)=>{
   calls.push({path,options});
   const status=statuses.shift();
   return {status,clone(){return {json:async()=>status===403?{error_code:'mac_password_required',device:id}:{}}}};
  },
  document:{getElementById(){return null}},
  answer,rememberPrompt:()=>prompts++
 });
 runInContext(adapter+'\nwvRequestMacPassword=async()=>{rememberPrompt();return answer};',ctx);
 return {call:(path,opts)=>ctx.wvMacPasswordFetch(path,opts),calls,prompts:()=>prompts,
         optional:body=>ctx.wvReadNewMacPassword(body)};
}

(async()=>{
 let f=fixture([200],null);
 assert.equal((await f.call(request,original)).status,200);
 assert.equal(f.prompts(),0);
 assert.equal(f.optional(payload),payload);
 assert.deepEqual(JSON.parse(f.calls[0].options.body),payload);
 f=fixture([403,200],'Separate fixture password');
 assert.equal((await f.call(request,original)).status,200);
 assert.equal(f.prompts(),1);
 assert.deepEqual(JSON.parse(f.calls[1].options.body),
                  {...payload,mac_passwords:{[id]:'Separate fixture password'}});
 assert.equal(f.calls[1].path,request);
 assert.deepEqual(JSON.parse(original.body),payload,'retain no password in original or idempotency objects');
 f=fixture([403,403],'Invalid fixture password');
 assert.equal((await f.call(request,original)).status,403);
 assert.equal(f.prompts(),1,'a failed proof never loops');
 f=fixture([403],null);
 assert.equal((await f.call(request,original)).status,403);
 assert.equal(f.calls.length,1,'closing the modal must not change state');
 f=fixture([403],null);
 await f.call('/api/admin/devices');
 assert.equal(f.prompts(),0,'GETs do not collect credentials');
 console.log('MAC panel: masked confirmation adapter request and retry contracts passed');
})().catch(error=>{console.error(error);process.exitCode=1});
