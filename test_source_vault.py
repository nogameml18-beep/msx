import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from source_vault import SourceVault
from catalog_jobs import CatalogJobs

class VaultTests(unittest.TestCase):
    def test_cipher_and_context(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'WV_SOURCE_KEY':base64.urlsafe_b64encode(b'a'*32).decode()}):
            path=Path(tmp)/'db.sqlite'
            v=SourceVault(path)
            value='http://example.invalid/get.php?username=private&password=secret'
            sealed=v.seal(value,'job:a:1')
            self.assertNotIn('secret',sealed)
            self.assertNotEqual(sealed,v.seal(value,'job:a:1'))
            self.assertEqual(SourceVault(path).open(sealed,'job:a:1'),value)
            for ctx in ('job:b:1','direct:a:1'):
                with self.assertRaises(ValueError):v.open(sealed,ctx)
            with patch.dict(os.environ,{'WV_SOURCE_KEY':base64.urlsafe_b64encode(b'b'*32).decode()}):
                with self.assertRaises(ValueError):SourceVault(path).open(sealed,'job:a:1')
    def test_jobs_and_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'db.sqlite'
            j=CatalogJobs(path)
            url='http://example.invalid/get.php?username=private&password=secret'
            job=j.enqueue('device',url)
            with j.store.connect() as db:
                stored=db.execute('SELECT source FROM import_jobs WHERE id=?',(job['id'],)).fetchone()[0]
                self.assertTrue(stored.startswith('enc:v1:'))
                self.assertEqual(j.vault.open(stored,'job:device:'+job['id']),url)
                db.execute("UPDATE import_jobs SET source=? WHERE id=?",(url,job['id']))
                db.execute("INSERT INTO direct_playlists VALUES (?,?,?)",('other','version','{"auth":{"username":"private","password":"secret"}}'))
            j=CatalogJobs(path)
            self.assertEqual(j.direct_source('other')[1]['auth']['password'],'secret')
            with j.store.connect() as db:
                for table in ('direct_playlists','import_jobs'):
                    stored=db.execute('SELECT source FROM '+table).fetchone()[0]
                    self.assertTrue(stored.startswith('enc:v1:'))
                    self.assertNotIn('secret',stored)
            self.assertNotIn('source',j.status('device',job['id']))
if __name__=='__main__':unittest.main()
