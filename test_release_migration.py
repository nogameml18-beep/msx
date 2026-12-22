"""Regression test: exact currently deployed revision -> candidate upgrade.
All records and credentials are synthetic; no production DB is opened.
"""
import base64,io,json,os,secrets,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import server
from catalog_jobs import CatalogJobs
from test_catalog_api import fake_open

class MigrationTests(unittest.TestCase):
    def test_preserve_previous_release(self):
        old=Path(os.environ['WV_PREVIOUS_CHECKOUT']).resolve()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            script="""
import io,json,os,time
from pathlib import Path
import server
from catalog_jobs import CatalogJobs
root=Path(os.environ['WV_FIXTURE_DIR'])
server.DB=root/'whovision.sqlite3';server.init()
with server.connect() as c:
    c.execute("INSERT INTO devices(code,tokenhash,name,expires,seen) VALUES(?,?,?,?,?)",('AABBCCDDEE',server.digest('synthetic-device-token'),'Migration fixture',int(time.time())+86400,int(time.time())))
jobs=CatalogJobs(root/'catalog-v3.sqlite3')
owner='AABBCCDDEE'
content=b'#EXTM3U\\n#EXTINF:-1 group-title="Filmes",Film original\\nhttp://example.invalid/movie/fake/secret/1.mp4\\n#EXTINF:-1 group-title="Filmes",Film original\\nhttp://example.invalid/movie/fake/secret/1.mp4\\n'
jobs.store.import_stream(owner,io.BytesIO(content),scope='http://example.invalid:80')
second=jobs.add_playlist(owner,'Second','http://example.invalid/catalog')['playlist']
jobs.store.import_stream(second,io.BytesIO(content),scope='http://example.invalid:80')
jobs.select_playlist(owner,second)
pending=jobs.add_playlist(owner,'Pending','http://example.invalid/catalog')
(root/'expected.json').write_text(json.dumps({'second':second,'pending':pending,'summary':jobs.store.summary(second)}))
jobs.close()
"""
            # Use the same fixture key on both sides when the deployed version
            # already encrypts sources; older versions simply ignore it.
            key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            subprocess.run([sys.executable,'-c',script],cwd=old,env={**os.environ,'WV_FIXTURE_DIR':temp,'WV_SOURCE_KEY':key},check=True)
            expected=json.loads((root/'expected.json').read_text())
            with patch.dict(os.environ,{'WV_SOURCE_KEY':key,'RAILWAY_SERVICE_ID':'fixture'}):
                jobs=CatalogJobs(root/'catalog-v3.sqlite3',opener=fake_open)
                try:
                    owner='AABBCCDDEE';second=expected['second'];pending=expected['pending']
                    self.assertEqual(jobs.selected_owner(owner),second)
                    summary=jobs.store.summary(second)
                    self.assertEqual(summary,expected['summary'])
                    self.assertEqual(jobs.store.summary(owner)['count'],2)
                    page=jobs.store.page(second,version=summary['version'],limit=10)
                    self.assertEqual([x['name'] for x in page['items']],['Film original','Film original'])
                    self.assertEqual(jobs.store.playback_url(second,summary['version'],2),'http://example.invalid/movie/fake/secret/1.mp4')
                    with jobs.store.connect() as db:
                        row=db.execute('SELECT source FROM import_jobs WHERE id=?',(pending['id'],)).fetchone()
                        self.assertTrue(row['source'].startswith('enc:v1:'))
                        self.assertEqual(jobs.vault.open(row['source'],'job:'+pending['playlist']+':'+pending['id']),'http://example.invalid/catalog')
                    self.assertEqual(jobs.status(pending['playlist'],pending['id'])['state'],'queued')
                    with closing(sqlite3.connect(root/'whovision.sqlite3')) as db:
                        row=db.execute('SELECT name,tokenhash,expires FROM devices WHERE code=?',(owner,)).fetchone()
                    self.assertEqual(row[0],'Migration fixture')
                    self.assertEqual(row[1],server.digest('synthetic-device-token'))
                    self.assertGreater(row[2],0)
                    self.assertEqual(len(jobs.playlist_rows(owner)),3)
                finally:jobs.close()
            print('Previous deployed revision migrated with selected list, duplicates, license and queued source preserved')

if __name__=='__main__':unittest.main(verbosity=2)
