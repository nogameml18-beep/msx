const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = execFileSync('python', ['-c', 'import server;print(server.ASSETS["msx-tv.html"])'], {encoding:'utf8',maxBuffer:3*1024*1024});
const code = html.slice(html.indexOf('function androidCloudRevision('), html.indexOf('function bootRequest('));
let record = {playlist_revision: 4, catalog_revision:'old'}, refreshes=0;
let clean=[], notices=[], writes=0, requestCount=0;
let ctx=vm.createContext({
 Date, androidNativeMac:'A2:1B:33:77:19:F0', androidMinimal:true, androidCloudReady:false,
 androidCloudPending:null, androidSessionRemembered:'', bootDevice:'ABCDEF0011',
 token:'verified', rev:'old', licenseInfo:{playlist_id:'list'}, active:true, busy:false,
 document:{hidden:false}, refreshHasPlayback:()=>false, tvBackgroundPaused:()=>false,
 bootKey:k=>'bk:'+k, HOME_SNAPSHOT:'wv_home_snapshot_v1:', localRead:()=>({...record}),
 localWrite:(_,value)=>{record={...value};writes++}, wvStorageDrop:(_,key)=>clean.push(key),
 listRefreshState:msg=>notices.push(msg), sync:()=>refreshes++,
 androidPersistedSession(){requestCount++;return Promise.resolve({ok:true})}
});
vm.runInContext(code,ctx);
const d={code:ctx.bootDevice,status:'active',playlist_ready:true,playlist_id:'list',
 native_mac_registered:true, playlist_revision:5, config_revision:11, catalog_revision:'new'};
assert.equal(ctx.androidCloudAccepted({...d,playlist_revision:3},record),false);
assert.equal(ctx.androidCloudAccepted({...d,playlist_ready:false},record),false);
assert.equal(ctx.androidCloudAccepted({...d,playlist_revision:5.1},record),false);
assert.equal(ctx.androidCloudAccepted({...d,playlist_revision:'5'},record),false);
ctx.androidCloudBootstrap(d,record,ctx.token);
assert.equal(record.config_revision,11);
assert.equal(requestCount,1);
ctx.document.hidden=true;
ctx.androidCloudSchedule();
assert.equal(refreshes,0);
ctx.document.hidden=false;
ctx.androidCloudSchedule();
ctx.androidCloudSchedule();
assert.equal(refreshes,1,'the same publication must not queue multiple concurrent updates');
ctx.androidCloudCatalogApplied();
assert.equal(writes,0,'catalog has not actually transitioned');
ctx.rev='new';
ctx.licenseInfo.playlist_id='wrong list';
ctx.androidCloudCatalogApplied();
assert.equal(writes,0);
ctx.licenseInfo.playlist_id='list';
ctx.androidCloudCatalogApplied();
assert.equal(record.playlist_revision,5);
assert.deepEqual(clean,['wv_home_snapshot_v1:ABCDEF0011:old']);
assert.deepEqual(notices,['Lista atualizada automaticamente']);
const schedule=html.slice(html.indexOf('function wvEntrySchedule('),html.indexOf(" document.addEventListener('keydown'",html.indexOf('function wvEntrySchedule(')));
assert.match(schedule,/document.hidden\|\|busy\)return/);
assert.match(schedule,/finally\{wvEntrySchedule\(\)\}/);
assert.match(schedule,/androidNativeMac&&!token\)androidEntryStart\(\);else wvPollFastEntry\(\)/);
assert.match(html.slice(html.indexOf('function wvPollFastEntry('),html.indexOf('function wvEntrySchedule(')),/sync\(false\)/);
assert.match(html,/androidMinimal\?5000:3000/);
assert.match(html,/androidCloudReady&&!entryAwaiting\?90000:14000/);
console.log('Android cloud: revision ordering, no early notification, single update and visibility passed');
