import subprocess
import unittest

import server
from msx_intent_search import INTENT_JS, with_msx_intent_search


class MsxIntentSearchTests(unittest.TestCase):
    def test_legacy_bundle_filters_only_explicit_intent(self):
        test = r"""
const assert=require('node:assert/strict');
const {parse}=require('internal/deps/acorn/acorn/dist/acorn');
parse(INTENT_JS,{ecmaVersion:5});
eval('function searchWords(v){return String(v).normalize("NFKD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean)}\n'+INTENT_JS);
const comedy=wvMsxIntent('Comédia anos 90');
assert.equal(comedy.seed,'comedia');
assert.equal(comedy.year,1990);
assert.ok(wvMsxIntentMatches({kind:'movie',name:'Título (1998)'},comedy));
assert.ok(!wvMsxIntentMatches({kind:'movie',name:'Título (2001)'},comedy));
assert.ok(!wvMsxIntentMatches({kind:'movie',name:'1998'},comedy));
const action=wvMsxIntent('Ação 4K');
assert.ok(wvMsxIntentMatches({kind:'movie',name:'Herói',category:'Ação UHD'},action));
assert.ok(!wvMsxIntentMatches({kind:'movie',name:'Herói',category:'Ação HD'},action));
assert.ok(!wvMsxIntentMatches({kind:'live',name:'Ação 4K'},action));
for(const plain of ['Ação','Herói 4K','Comédia anos 90 com ator','ação anos 95'])assert.equal(wvMsxIntent(plain),null);
for(let i=0;i<100;i++)wvMsxIntent(String(i));
assert.equal(wvIntentCache.length,24);
"""
        import json
        subprocess.run(['node', '--expose-internals', '-e',
                        'const INTENT_JS='+json.dumps(INTENT_JS)+';\n'+test],
                       check=True, text=True)

    def test_bundle_changes_only_opted_in_copy(self):
        stock=server.ASSETS['msx-tv.html']
        enhanced=with_msx_intent_search(stock)
        self.assertIn("query:lookup",enhanced)
        self.assertIn("Filtro sugerido:",enhanced)
        self.assertNotIn("wvMsxIntentMatches",server.ASSETS['msx-tv.html'])
