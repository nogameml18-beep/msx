"""Opt-in integration stress test with real staging, not a mocked parser."""
import base64
import json
import os
import resource
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from catalog_file_import import UploadBusy, Uploads
from catalog_jobs import CatalogJobs

N = 2_000_001

def blocks():
    data=bytearray(b'#EXTM3U x-tvg-url="https://guide.example.invalid/epg.xml"\n')
    for i in range(N):
        kind=('live','movie','series')[i%3]
        name=('Show %d S01E%02d'%(i//60,(i//3)%20+1)) if kind=='series' else kind+' '+str(i)
        data.extend(f'#EXTINF:-1 group-title="{kind} {i%60}" tvg-logo="https://img.example.invalid/{i}.jpg",{name}\nhttps://example.invalid/{kind}/demo/pass/{i}.{"m3u8" if kind=="live" else "mp4"}\n'.encode())
        if len(data)>=1024*1024:
            yield bytes(data)
            data.clear()
    if data:yield bytes(data)

@unittest.skipUnless(os.environ.get('WV_SCALE_TEST')=='1','opt-in capacity benchmark')
class ScaleCapacityTests(unittest.TestCase):
    def test_native_pipeline_over_two_million(self):
        with tempfile.TemporaryDirectory(prefix='wv-capacity-') as tmp, patch.dict(os.environ,{
            'WV_SOURCE_KEY':base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
            'RAILWAY_SERVICE_ID':'scale-fixture','RAILWAY_VOLUME_MOUNT_PATH':tmp,
            'WV_CATALOG_DISK_MB':'4000','WV_CATALOG_MAX_ITEMS':'3000000',
        }):
            jobs=CatalogJobs(Path(tmp)/'catalog.sqlite3')
            manager=Uploads()
            started=time.monotonic();guides=[];last=[0]
            def save(stream):
                def progress(n):
                    jobs.check_space()
                    if n//250000>last[0]:
                        last[0]=n//250000
                        print('staged',n,'elapsed',round(time.monotonic()-started,1),flush=True)
                result=jobs.store.import_stream('SCALE00001',stream,progress,
                    source_url='https://example.invalid/catalog',epg_sources=guides.extend)
                return dict(result,playlist='SCALE00001')
            try:
                ticket=manager.create('fixture',None,Path(tmp),save,jobs.check_space,
                    unknown=True,streaming=True)['ticket']
                self.assertIsNone(manager.sessions[ticket]['file'])
                offset=0
                for block in blocks():
                    until=time.monotonic()+120
                    while True:
                        try:
                            result=manager.append(ticket,'fixture',offset,block)
                            break
                        except UploadBusy:
                            if time.monotonic()>until:raise
                            time.sleep(.02)
                    offset+=len(block)
                    self.assertEqual(result['received'],offset)
                manager.finish(ticket,'fixture',received=offset)
                until=time.monotonic()+600
                while time.monotonic()<until:
                    state=manager.status(ticket,'fixture')
                    if state['state']!='importing':break
                    time.sleep(.1)
                self.assertEqual(state['state'],'ready',state)
                self.assertEqual(state['count'],N)
                elapsed=time.monotonic()-started
                page_started=time.monotonic()
                summary=jobs.store.summary('SCALE00001')
                self.assertEqual(summary['count'],N)
                self.assertEqual(sum(g['count'] for g in summary['groups']),N)
                self.assertEqual(set(g['kind'] for g in summary['groups']),{'live','movie','series'})
                for kind in ('live','movie','series'):
                    page=jobs.store.page('SCALE00001',kind=kind,limit=36)
                    self.assertEqual(len(page['items']),36)
                    self.assertTrue(page['next'])
                    self.assertTrue(page['items'][0]['logo'].startswith('https://img.example.invalid/'))
                self.assertIn('https://guide.example.invalid/epg.xml',guides)
                print(json.dumps({'items':N,'elapsed_seconds':round(elapsed,2),
                    'wire_bytes':offset,'db_mb':round(Path(jobs.store.path).stat().st_size/1e6,1),
                    'peak_rss_mb':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024),
                    'summary_and_three_pages_ms':round((time.monotonic()-page_started)*1000)}),flush=True)
            finally:
                jobs.close()
