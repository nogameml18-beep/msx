"""Restart must not make healthy devices wait for retired catalogue cleanup."""
import json
import contextlib
import io
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import urlopen
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from catalog_jobs import CatalogJobs
from test_catalog_store import Synthetic
import server


class CatalogBootRecoveryTests(unittest.TestCase):
    def test_startup_telemetry_reports_phases_without_exception_details(self):
        output=io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(server.startup_step('fixture',lambda:7),7)
            def broken():raise ValueError('secret-provider-password')
            with self.assertRaises(ValueError):server.startup_step('fixture_error',broken)
        events=[json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([(e['stage'],e['state']) for e in events],
                         [('fixture','starting'),('fixture','ready'),
                          ('fixture_error','starting'),('fixture_error','failed')])
        self.assertEqual(events[-1]['exception'],'ValueError')
        self.assertNotIn('secret-provider-password',output.getvalue())

    def test_http_starts_while_retired_catalog_cleanup_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs=CatalogJobs(Path(folder)/'catalog.sqlite3')
            old=jobs.store.import_stream('active',Synthetic(120))['version']
            current=jobs.store.import_stream('active',Synthetic(80))['version']
            stage=jobs.store.import_stream('interrupted',Synthetic(12),stage_only=True)['version']
            entered=threading.Event()
            release=threading.Event()
            booted=threading.Event()
            started=[]
            failures=[]
            called=[]
            original=jobs.store.collect_inactive

            def slow_cleanup(*args,**kwargs):
                called.append(kwargs.copy())
                entered.set()
                if not release.wait(8):
                    raise AssertionError('maintenance test timed out')
                return original(*args,**kwargs)

            def boot():
                try:
                    jobs.start()
                    http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
                    started.append(http)
                    threading.Thread(target=http.serve_forever,daemon=True).start()
                    booted.set()
                except Exception as error:
                    failures.append(error)
                    booted.set()

            thread=threading.Thread(target=boot,daemon=True)
            with patch.object(jobs.store,'collect_inactive',side_effect=slow_cleanup):
                thread.start()
                try:
                    self.assertTrue(entered.wait(3),'maintenance never started')
                    self.assertTrue(booted.wait(1),'unbounded cleanup is blocking the HTTP listener')
                    self.assertFalse(failures)
                    with urlopen('http://127.0.0.1:%s/health'%started[0].server_port,timeout=2) as response:
                        self.assertEqual((response.status,json.load(response)),(200,{'ok':True}))
                    # The recovery transaction completed before anything serves.
                    with jobs.store.connect() as db:
                        self.assertEqual(db.execute('SELECT state FROM catalog_versions WHERE id=?',(stage,)).fetchone()[0],'failed')
                    self.assertEqual(jobs.store.summary('active')['version'],current)
                    self.assertIsNone(jobs.store.playback_url('active',old,1))
                    self.assertIsNotNone(jobs.store.playback_url('active',current,1))
                    self.assertIsNotNone(called[0].get('max_batches'),'background sweep must have a finite batch limit')
                    release.set()
                    deadline=time.monotonic()+5
                    while time.monotonic()<deadline:
                        with jobs.store.connect() as db:
                            remaining=db.execute("SELECT COUNT(*) FROM catalog_versions WHERE id IN (?,?)",(old,stage)).fetchone()[0]
                        if not remaining:break
                        time.sleep(.04)
                    self.assertEqual(remaining,0)
                    self.assertEqual(jobs.store.summary('active')['version'],current)
                finally:
                    release.set()
                    thread.join(4)
                    jobs.close()
                    for http in started:
                        http.shutdown();http.server_close()


if __name__=='__main__':
    unittest.main()
