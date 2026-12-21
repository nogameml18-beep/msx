const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const html = execFileSync(process.env.WV_PYTHON || 'python',
  ['-c', "import server; print(server.ASSETS['msx-tv.html'])"],
  {encoding:'utf8',maxBuffer:5*1024*1024});
const start=html.indexOf('function homeResumeProviderArt(');
const end=html.indexOf('function homeArtIndex(',start);
assert(start>=0&&end>start);
const runtime=vm.createContext({});
vm.runInContext(html.slice(start,end),runtime);
const backdrop='/api/device/artwork-thumb/'+'A'.repeat(32);
const poster='/api/device/artwork-thumb/'+'B'.repeat(32);
assert.deepEqual(Array.from(runtime.homeResumeProviderArt({
  backdrop_url:backdrop, poster_url:poster, thumb:poster
})),[backdrop,poster]);
assert.deepEqual(Array.from(runtime.homeResumeProviderArt({
  poster_url:'https://origin.invalid:8080/private.jpg?q=never',
  thumb:poster+'?stale=1',backdrop_url:'//other.invalid'+backdrop
})),[]);
assert(html.includes('item.version===rev&&identity&&coverView.art&&coverView.art[identity]'));
assert(html.includes('if(continued&&!deferred)wvSchedulePoster('));
console.log('Continue assistindo: normalized grants are exact, bounded and revision-scoped.');
