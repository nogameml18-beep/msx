"""Bounded Xtream live catalog reuse and provider cooldown tests."""
import contextlib
import io
import json
import unittest
from urllib.parse import parse_qs, urlsplit

import xtream_direct as xt


class XtreamLiveBatchTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        self.scope={'base':'https://example.invalid','auth':{'username':'u','password':'p'},'output':'m3u8'}
        self.adapter=xt.XtreamDirect(self.open)
        self.categories=[{'category_id':str(i),'category_name':'Category '+str(i),'stream_count':1} for i in range(1,50)]
        self.live=[{'category_id':str(i),'stream_id':i,'name':'Canal '+str(i)} for i in range(1,49)]
        self.scoped={'49':[{'category_id':'49','stream_id':99,'name':'Last channel'},
                           {'category_id':'1','stream_id':1,'name':'Cross-category row'}]}
        self.bulk_error=None
        self.scoped_error=None

    @contextlib.contextmanager
    def open(self,url):
        params=parse_qs(urlsplit(url).query)
        action=params['action'][0];category=params.get('category_id',[''])[0]
        self.calls.append((action,category))
        if action=='get_live_categories':data=self.categories
        elif not category:
            if self.bulk_error:raise self.bulk_error
            data=self.live
        else:
            if self.scoped_error:raise self.scoped_error
            data=self.scoped.get(category,[])
        yield io.BytesIO(json.dumps(data).encode())

    def page(self,category,**kw):
        return self.adapter.page('OWNER','version',self.scope,'live',str(category),live_index=True,**kw)

    def test_bulk_reused_for_more_than_forty_categories(self):
        for category in range(1,49):
            data=self.page(category)
            self.assertEqual([x['id'] for x in data['items']],[str(category)])
            self.assertEqual(data['count'],1)
        self.assertEqual(self.calls,[('get_live_categories',''),('get_live_streams','')])
        self.assertEqual([row['id'] for row in self.page(49)['items']],['99'])
        self.assertEqual(self.calls[-1],('get_live_streams','49'))

    def test_default_remains_category_only_for_native_legacy_clients(self):
        result=self.adapter.page('OWNER','version',self.scope,'live','49')
        self.assertEqual([row['id'] for row in result['items']],['99'])
        self.assertNotIn(('get_live_streams',''),self.calls)

    def test_empty_bulk_does_not_fake_empty_selected_category(self):
        self.live=[]
        self.assertEqual(self.page(49)['count'],1)
        self.assertEqual(self.page(49)['count'],1)
        self.assertEqual(self.calls.count(('get_live_streams','')),1)

    def test_cooldown_does_not_bypass_provider_limit_or_query_other_categories(self):
        self.bulk_error=xt.OriginCatalogError(429,37)
        with self.assertRaises(xt.LiveCatalogError) as raised:self.page(1)
        self.assertEqual((raised.exception.status,raised.exception.retry_after),(429,37))
        with self.assertRaises(xt.LiveCatalogError):self.page(49)
        self.assertEqual(self.calls,[('get_live_categories',''),('get_live_streams','')])

    def test_bulk_partial_and_unadvertised_totals_use_authoritative_page(self):
        self.categories[0]['stream_count']=2
        self.categories[1].pop('stream_count')
        self.scoped['1']=[{'category_id':'1','stream_id':81,'name':'A'},
                          {'category_id':'1','stream_id':82,'name':'B'}]
        self.scoped['2']=[{'category_id':'2','stream_id':83,'name':'C'}]
        self.assertEqual(self.page(1)['count'],2)
        self.assertEqual([row['id'] for row in self.page(2)['items']],['83'])
        self.assertIn(('get_live_streams','1'),self.calls)
        self.assertIn(('get_live_streams','2'),self.calls)

    def test_scoped_accepts_single_exact_alias_but_no_ambiguous_membership(self):
        self.categories[-1].pop('stream_count')
        self.scoped['49']=[
            {'category_ids':['49'],'stream_id':'99','name':'Exact alias'},
            {'category_ids':['1','49'],'stream_id':'98','name':'Ambiguous alias'},
            {'category_id':'1','category_ids':['49'],'stream_id':'97','name':'Other primary'},
            {'category_ids':['49','provider'],'stream_id':'96','name':'Malformed alias'},
            {'category_id':'49','stream_id':'','name':'Malformed stream'},
        ]
        self.assertEqual([x['id'] for x in self.page(49)['items']],['99'])

    def test_already_cached_selected_category_works_during_provider_delay(self):
        self.categories[-1].pop('stream_count')
        self.assertEqual(self.page(49)['count'],1)
        self.bulk_error=xt.OriginCatalogError(429,37)
        with self.assertRaises(xt.LiveCatalogError):self.page(1)
        before=list(self.calls)
        self.assertEqual(self.page(49)['count'],1)
        with self.assertRaises(xt.LiveCatalogError):self.page(48)
        self.assertEqual(self.calls,before)
        self.adapter.invalidate('OWNER')
        with self.assertRaises(xt.LiveCatalogError):self.page(49)
        self.assertEqual(self.calls,before)
