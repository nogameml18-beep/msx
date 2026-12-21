'use strict';
const {execFileSync}=require('node:child_process');
if (!process.execArgv.includes('--expose-internals')) {
  const child=require('node:child_process').spawnSync(process.execPath,
    ['--expose-internals',__filename],{stdio:'inherit'});
  process.exit(child.status??1);
}
const acorn=require('internal/deps/acorn/acorn/dist/acorn');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const src=execFileSync('python',['-c','import sync_screen; print(sync_screen.JS)'],{encoding:'utf8'});
assert.doesNotThrow(()=>acorn.parse(src,{ecmaVersion:5}));
const env={window:{setTimeout,clearTimeout},document:{}};
vm.runInNewContext(src,env);
assert.equal(typeof env.window.WvSyncScreen.create,'function');
