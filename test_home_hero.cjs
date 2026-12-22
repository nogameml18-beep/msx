const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
function functionSource(start,next){
 const a=source.indexOf(start),b=source.indexOf(next,a);
 assert.ok(a>=0&&b>a,start);
 return source.slice(a,b);
}
const ctx={window:{innerWidth:1280},URL,wvLegacyWebOs:false,navigator:{userAgent:'Chrome/120.0 Android TV'}};
vm.runInNewContext(functionSource('function homeArtUrl(value)','function homeIdentity(i)')+
 functionSource('function homeArtSize(value,role,keepFormat)','function homeHeroArtwork('),ctx);
const size=ctx.homeArtSize;
assert.equal(size('https://image.tmdb.org/t/p/original/a.jpg','poster'),'https://image.tmdb.org/t/p/w342/a.jpg');
assert.equal(size('https://image.tmdb.org/t/p/original/a.jpg','backdrop'),'https://image.tmdb.org/t/p/w1280/a.jpg');
ctx.window.innerWidth=1920;
assert.equal(size('https://image.tmdb.org/t/p/w342/a.jpg','poster'),'https://image.tmdb.org/t/p/w342/a.jpg');
ctx.window.innerWidth=725;
assert.equal(size('https://image.tmdb.org/t/p/w1280/a.jpg','backdrop'),'https://image.tmdb.org/t/p/w780/a.jpg');
assert.equal(size('https://image.tmdb.org/t/p/original/a.jpg?signature=x','poster'),'');
assert.equal(size('https://image.tmdb.org/t/p/w185/a.jpg?signature=x','poster'),'https://image.tmdb.org/t/p/w185/a.jpg?signature=x');
for(const url of ['https://image.tmdb.org.example.com/t/p/original/a.jpg','https://other.example.com/t/p/original/a.jpg','https://image.tmdb.org:444/t/p/original/a.jpg'])assert.equal(size(url,'poster'),url);
assert.equal(size('http://image.tmdb.org/t/p/original/a.jpg','poster'),'');
assert.equal(size('https://a:b@image.tmdb.org/t/p/original/a.jpg','poster'),'');
ctx.window.innerWidth=1920;
ctx.navigator.userAgent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/53.0 MSX';
assert.equal(size('https://image.tmdb.org/t/p/original/a.jpg','poster'),'https://image.tmdb.org/t/p/w185/a.jpg');
assert.equal(size('https://image.tmdb.org/t/p/original/a.webp','backdrop'),'https://image.tmdb.org/t/p/w780/a.jpg');
ctx.navigator.userAgent='Mozilla/5.0 (SMART-TV; Linux; Tizen 3.0) Chrome/47.0';
assert.equal(size('https://image.tmdb.org/t/p/original/a.avif','backdrop'),'https://image.tmdb.org/t/p/w780/a.jpg');
ctx.navigator.userAgent='Mozilla/5.0 Chrome/120.0 Android TV';
ctx.wvLegacyWebOs=true;
assert.equal(size('https://image.tmdb.org/t/p/w342/a.webp','poster'),'https://image.tmdb.org/t/p/w185/a.jpg');
assert.equal(size('https://image.tmdb.org/t/p/w342/a.avif','poster',true),'https://image.tmdb.org/t/p/w185/a.avif');
assert.equal(size('https://image.tmdb.org/t/p/w185/a.webp?signature=x','poster'),'https://image.tmdb.org/t/p/w185/a.webp?signature=x');
console.log('Home artwork sizes, JPEG fallback and URL scope verified');
