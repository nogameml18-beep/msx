/** Laboratory-only device/profile language preference. Stores no credentials, PIDs or provider URLs. Ambiguous or absent language remains off. */
export class SubtitlePreferences {
 constructor(storage,validScope){
  if(!storage||typeof storage.getItem!=='function'||typeof storage.setItem!=='function'||typeof validScope!=='function')throw Error('Invalid subtitle preference store');
  this.storage=storage;this.validScope=validScope;
 }
 key(scope){
  if(!scope||typeof scope.device!=='string'||!scope.device||scope.device.length>256||typeof scope.profile!=='string'||!/^[a-z0-9_-]{1,60}$/.test(scope.profile)||!this.validScope(scope))return null;
  return 'wv_lab_subtitle_v1:'+encodeURIComponent(scope.device)+':'+encodeURIComponent(scope.profile);
 }
 read(scope){
  const key=this.key(scope);if(!key)return null;
  try{
   const p=JSON.parse(this.storage.getItem(key)||'null');
   return p&&p.mode==='off'?{mode:'off'}:p&&p.mode==='language'&&typeof p.language==='string'&&/^[a-z]{3}$/.test(p.language)?{mode:'language',language:p.language}:null;
  }catch{return null;}
 }
 write(scope,track){
  const key=this.key(scope);if(!key)return false;
  if(track!==null&&(track?.kind!=='dvb'||typeof track.language!=='string'||!/^[a-z]{3}$/.test(track.language)||track.language==='und'))return false;
  const p=track===null?{mode:'off'}:{mode:'language',language:track.language};
  try{this.storage.setItem(key,JSON.stringify(p));return true;}catch{return false;}
 }
 choose(scope,tracks){
  const p=this.read(scope);
  if(p?.mode!=='language'||!Array.isArray(tracks))return null;
  const matches=tracks.filter(t=>t?.kind==='dvb'&&t.language===p.language);
  return matches.length===1?matches[0]:null;
 }
}
