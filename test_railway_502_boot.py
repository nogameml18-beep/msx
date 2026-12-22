"""Boot must never hang/crash on catalog maintenance (Railway 502)."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from catalog_jobs import CatalogJobs


class RecoverBootTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.jobs = CatalogJobs(Path(directory.name) / 'catalog.db')

    def test_recover_cleanup_is_bounded(self):
        calls = []
        self.jobs.store.collect_inactive = lambda **kw: calls.append(kw) or 0
        self.jobs.recover()
        self.assertEqual(calls, [{'max_batches': 12, 'batch_size': 1500}])

    def test_recover_cleanup_failure_does_not_block_boot(self):
        def boom(**kw):
            raise sqlite3.OperationalError('database is locked')
        self.jobs.store.collect_inactive = boom
        self.jobs.recover()  # must not raise: HTTP server still has to listen


if __name__ == '__main__':
    unittest.main()
