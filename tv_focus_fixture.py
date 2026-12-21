"""Isolate cloud playback data between browser viewport subtests."""
import time

import server


def register_focus_device(self):
    jobs = server.CATALOG_V3
    self.device = self.page.request.post(self.origin+'/api/device/register', data={}).json()
    with server.connect() as db:
        db.execute('UPDATE devices SET expires=? WHERE code=?',
                   (int(time.time())+30*86400, self.device['code']))
    jobs.enqueue(self.device['code'], 'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
    self.assertTrue(jobs.process_one())
    self.revision, _ = jobs.direct_source(self.device['code'])
    self.snapshot_key = f'wv_home_snapshot_v1:{self.device["code"]}:{self.revision}'
