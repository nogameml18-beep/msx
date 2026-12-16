"""Real WhoVision handler + JS resolver; temporary DB, mocked provider only."""
import contextlib
import io
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch, MagicMock
import cinema_homologation as h
import cinema_http_transport as media
import server

class NativeSessionBackend(unittest.TestCase):
    def test_both_catalogs(self):
        for mode in ('m3u','xtream'):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def exercise(self,mode):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            grants=media.PilotGrants()
            catalog=MagicMock()
            catalog.selected_owner.return_value='fixture-owner'
            catalog.direct_source.return_value=('revision',{'fixture':True}) if mode=='xtream' else None
            source='http://fixture.invalid/movie/user/fake/1.ts'
            catalog.direct.playback.return_value=source
            catalog.direct.view_ticket_for_play.return_value='fixture-view'
            catalog.store.playback_url.return_value=source
            catalog.store.playback_kind.return_value='movie'
            catalog._active.return_value={'id':'revision','mode':'m3u'}
            env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','WV_HTTP_TS_PILOT':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
            stack.enter_context(patch.dict(os.environ,env))
            stack.enter_context(patch.multiple(server,DB=Path(tmp)/'legacy.sqlite3',RAILWAY=True,PUBLIC='',PUBLIC_ORIGINS={h.SHORT_HOST:h.SHORT_ORIGIN},TS_PILOT=grants,CATALOG_V3=catalog))
            server.init()
            now=int(time.time())
            with server.connect() as db:
                db.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES(?,?,?,?)',
                           ('FIXTURE',server.digest('fixture-device-token'),now+3600,now))
            @contextlib.contextmanager
            def upstream(url,range_header):
                self.assertEqual(url,source)
                self.assertEqual(range_header,'bytes=0-3')
                class Reply(io.BytesIO):
                    def getheaders(self):return [('ETag','"fixture-validator"')]
                yield Reply(b'test'),(0,3,4)
            opened=stack.enter_context(patch.object(media,'open_range',side_effect=upstream))
            listener=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=listener.serve_forever,daemon=True);thread.start()
            stack.callback(listener.server_close);stack.callback(thread.join,2);stack.callback(listener.shutdown)
            script=Path(__file__).with_name('test_msx_cinema_ts_session_backend.cjs')
            def run(expected='ok'):
                subprocess.run(['node',str(script),str(listener.server_port),mode,expected],check=True,timeout=20)
            run()
            opened.assert_called_once()
            # Invalid device, revoked license and stale catalogue must not open a provider.
            run('SESSION_REQUIRED')
            with server.connect() as db:db.execute('UPDATE devices SET blocked=1 WHERE code=?',('FIXTURE',))
            run('LICENSE_DENIED')
            with server.connect() as db:db.execute('UPDATE devices SET blocked=0 WHERE code=?',('FIXTURE',))
            run('CATALOG_CHANGED')
            opened.assert_called_once()
            self.assertEqual(grants.inflight,0)
            with server.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
            print('WV_MSX_NATIVE_SESSION_REAL_HANDLER PASS '+mode,flush=True)

if __name__=='__main__':unittest.main()
