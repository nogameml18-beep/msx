const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const js = execFileSync('python',['-c','import credits_page;print(credits_page.DEVICE_IDENTIFIER_JS)'],{encoding:'utf8'});
const context=vm.createContext({});
vm.runInContext(js,context);
const mac='06:D5:D4:BB:50:70';
for(const value of [mac,'06:d5:d4:bb:50:70',' 06-d5-d4-bb-50-70 ','06d5d4bb5070',' 06 d5 d4 bb 50 70 ']){
 assert.equal(context.normalizeCode(value),mac);
}
assert.equal(context.normalizeCode(' \t 0010abcde0 '),'0010ABCDE0');
assert.equal(context.normalizeCode(' 00:12:34:56:78:90 '),'00:12:34:56:78:90');
assert.equal(context.normalizeCode('ff:aa:aa:00:00:00'),'FF:AA:AA:00:00:00');
for(const invalid of ['','12345678','06:D5:D4:BB:50:7G','06:D5:D4:BB:50:770','0-6d:5-d4bb:5070']){
 assert.equal(context.normalizeCode(invalid),'');
}
const row={code:'AABBCCDDEE',mac:'02:AA:BB:CC:DD:EE',native_mac:mac};
for(const id of ['aabbccddee','02aabbccddee','06-d5-d4-bb-50-70']){
 assert.equal(context.findPanelDevice([row],id),row);
}
assert.equal(context.findPanelDevice([row],'06:D5:D4:BB:50:71'),undefined);
console.log('Portal: normalização de MAC, código da TV e alias Android validada');
