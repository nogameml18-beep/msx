'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('msx_series_cinema.py', 'utf8').split('function wvMsxM3uSeriesTitle')[1].split('function wvMsxM3uSeriesOpen')[0];
const parse = vm.runInNewContext('(function wvMsxM3uSeriesTitle'+source+')');
for (const [title, show, season, episode] of [
  ['Amélia S01E03 - HD','amelia',1,3],['Amelia T02E04','amelia',2,4],['Amélia 3x12','amelia',3,12],
]) {
  const row = parse(title);
  assert.equal(row.key,show);
  assert.equal(row.season,season);
  assert.equal(row.episode,episode);
}
assert.equal(parse('Amélia 4K (2024)'),null);
assert.equal(parse('Amélia S00E00'),null);
assert.notEqual(parse('Amélia 2 S01E03').key,parse('Amélia S01E03').key);
