'use strict';
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const vm=require('node:vm');
const script=execFileSync('python',['-c','from android_ota_ui import SCRIPT; print(SCRIPT)'],{encoding:'utf8'});
const window={};window.top=window;
const c={window,URL,wvMsxHost:false,$:()=>null};vm.createContext(c);vm.runInContext(script,c);
assert.equal(window.WhoVisionServerUpdateUi,true);
const data={available:true,updateAvailable:true,latestVersionCode:11,latestVersionName:'1.1.1',
 apkUrl:'https://github.com/nogameml18-beep/msx/releases/download/android-v1.1.1-b11/WhoVision-AndroidTV-stable.apk',
 sha256:'a'.repeat(64)};
assert.equal(c.wvOtaRelease(data,10).sha,data.sha256);
assert.equal(c.wvOtaRelease({...data,updateAvailable:false},11),null);
assert.equal(c.wvOtaRelease({...data,updateAvailable:false},12),null);
assert.throws(()=>c.wvOtaRelease({...data,available:false},11));
assert.throws(()=>c.wvOtaRelease({...data,apkUrl:'http://example.com/app.apk'},10));
assert.throws(()=>c.wvOtaRelease({...data,apkUrl:'https://user:secret@example.com/app.apk'},10));
assert.throws(()=>c.wvOtaRelease({...data,sha256:'garbled'},10));
window.WhoVisionNative={getAppVersion:()=>({versionCode:10,versionName:'1.1.0',selfUpdateEnabled:true,serverUpdateUi:true})};
assert.equal(c.wvOtaVersion().versionCode,10);
c.wvMsxHost=true;
assert.equal(c.wvOtaVersion(),null);
c.wvMsxHost=false;
let call;
window.WhoVisionNative.downloadAndInstallUpdate=(...args)=>{call=args;return true;};
c.wvOta.release=c.wvOtaRelease(data,10);
c.wvOtaInstall();
assert.deepEqual(call,[data.apkUrl,data.sha256]);
c.wvOtaStatus({detail:{state:'downloading',progress:45}});
assert.equal(c.wvOta.progress,45);
c.wvOtaStatus({detail:{state:'denied'}});
assert.equal(c.wvOta.busy,false);
assert.match(c.wvOta.message,/Permita instalar/);

// A startup check should never launch the installer without an explicit click.
let automatic=[];
c.wvOtaCheck=(code,auto)=>automatic.push([code,auto]);
c.wvOta.busy=false;c.wvOta.installing=false;c.wvOta.release=null;
c.wvOtaAutoStart();
assert.deepEqual(automatic,[[10,true]]);
c.wvOtaAutoStart();
assert.equal(automatic.length,1,'startup verification must not spam');
