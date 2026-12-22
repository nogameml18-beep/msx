'use strict';
const {readFileSync}=require('node:fs');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const source=readFileSync('server.py','utf8');
const start=source.indexOf('function homeSnapshotStore(');
const end=source.indexOf('function homeSnapshotWrite(',start);
assert(start>=0&&end>start);
const rows=new Map(),now=Date.now(),prefix='wv_home_snapshot_v1:';
const area={get length(){return rows.size},key:i=>[...rows.keys()][i]||null,
  getItem:k=>rows.get(k)||null,removeItem:k=>rows.delete(k)};
const box={HOME_SNAPSHOT:prefix,window:{localStorage:area},
  localWrite:(k,v)=>{rows.set(k,JSON.stringify(v));return true}};
vm.runInNewContext(source.slice(start,end),box);
rows.set('wv_device_token','auth');
rows.set('wv_profiles_v1:valid','profiles');
rows.set('wv_cloud_outbox:valid','outbox');
rows.set(prefix+'older-but-valid',JSON.stringify({schema:2,at:now-90000000}));
rows.set(prefix+'legacy',JSON.stringify({at:now}));
rows.set(prefix+'oversized','X'.repeat(100000));
for(let i=0;i<9;i++)rows.set(prefix+i,JSON.stringify({schema:2,at:now-1000+i}));
assert(box.homeSnapshotStore(prefix+'latest',{schema:2,at:now}));
assert.equal([...rows.keys()].filter(k=>k.startsWith(prefix)).length,3);
assert(rows.has(prefix+'8'));assert(!rows.has(prefix+'0'));
assert(!rows.has(prefix+'legacy'));assert(!rows.has(prefix+'oversized'));
assert.equal(box.homeSnapshotStore(prefix+'huge',{at:now,rows:'x'.repeat(100000)}),false);
assert(!rows.has(prefix+'huge'));
for(const k of [...rows.keys()])if(k.startsWith(prefix))rows.delete(k);
rows.set(prefix+'older-but-valid',JSON.stringify({schema:2,at:now-900000000}));
assert(box.homeSnapshotStore(prefix+'new',{schema:2,at:now}));
assert(rows.has(prefix+'older-but-valid'),'same revision must survive days offline when within bounded LRU');
assert.equal(rows.get('wv_device_token'),'auth');
assert.equal(rows.get('wv_profiles_v1:valid'),'profiles');
assert.equal(rows.get('wv_cloud_outbox:valid'),'outbox');
console.log('Home cache size, LRU and session/profile preservation passed');
// Authorization cannot be inferred from local persistence: exact active
// device/list/revision is required, and replaced/revoked scopes are purged.
const readStart=source.indexOf('function homeSnapshotRead()');
const revokeStart=source.indexOf('function homeSnapshotRevoke(');
const revokeEnd=source.indexOf('function homeMount()',revokeStart);
const authBox={HOME_SNAPSHOT:prefix,window:{localStorage:area},wvEntryStorage:{local:Object.create(null)},
  wvHomeArtworkRetain:()=>{},active:true,v3:{version:'r1'},licenseInfo:{status:'active',revision:'r1',playlist_id:'l1'},
  homeScope:()=> 'device:r1',wvStorageRead:(area,k)=>rows.get(k)||null,
  homeSnapshotItems:x=>x,homeFromSnapshot:x=>x,homeSnapshotHero:x=>x};
vm.runInNewContext(source.slice(readStart,start)+source.slice(revokeStart,revokeEnd),authBox);
const previous={schema:2,owner:'l1',catalogKinds:1,at:now-50*86400000,movie:[{name:'Real title'}],series:[]};
rows.set(prefix+'device:r1',JSON.stringify(previous));rows.set(prefix+'device:r0',JSON.stringify(previous));
assert.equal(authBox.homeSnapshotRead().movie.length,1);
authBox.licenseInfo.playlist_id='different';
assert.equal(authBox.homeSnapshotRead().movie.length,0);
authBox.licenseInfo.playlist_id='l1';authBox.licenseInfo.status='blocked';
assert.equal(authBox.homeSnapshotRead().movie.length,0);
authBox.licenseInfo.status='active';authBox.licenseInfo.revision='r2';
assert.equal(authBox.homeSnapshotRead().movie.length,0);
authBox.homeSnapshotRevoke('device','r1','l1');
assert(rows.has(prefix+'device:r1'));assert(!rows.has(prefix+'device:r0'));
authBox.wvEntryStorage.local[prefix+'device:r1']=JSON.stringify(previous);
authBox.homeSnapshotRevoke('device','','');
assert(!rows.has(prefix+'device:r1'));assert(!authBox.wvEntryStorage.local[prefix+'device:r1']);
assert.equal(rows.get('wv_device_token'),'auth');
console.log('Warm snapshot requires current list authorization; revoked disk and fallback entries purged.');
