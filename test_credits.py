import sqlite3
from contextlib import contextmanager
import tempfile
import threading
import unittest
from pathlib import Path
import credits

class CreditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"test.sqlite3"
        with self.connection() as c:
            c.execute("CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)")
            c.execute("CREATE TABLE reseller_accounts(group_id INTEGER PRIMARY KEY, enabled INTEGER)")
            c.executemany("INSERT INTO client_groups VALUES (?,?)",[(1,"A"),(2,"B"),(3,"C")])
            c.executemany("INSERT INTO reseller_accounts VALUES (?,?)",[(1,1),(2,1),(3,0)])
            credits.init(c)
            credits.init(c)
    def tearDown(self):
        self.tmp.cleanup()
    @contextmanager
    def connection(self):
        c=sqlite3.connect(self.path,timeout=5)
        try:
            c.row_factory=sqlite3.Row
            with c:yield c
        finally:c.close()
    def adjust(self,delta,request="request-00000001",group=1,reason="Manual adjustment"):
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            return credits.adjust(c,dict(group_id=group,delta=delta,request_id=request,reason=reason),"admin",100)
    def test_balance_and_replay(self):
        self.assertEqual(self.adjust(10)["balance"],10)
        self.assertTrue(self.adjust(10)["replayed"])
        with self.assertRaises(ValueError):self.adjust(11)
        self.assertEqual(self.adjust(-4,"request-00000002")["balance"],6)
        with self.connection() as c:
            self.assertEqual(len(credits.snapshot(c,1)["entries"]),2)
    def test_invalid_inputs(self):
        for delta in (True,1.5,0,-1,10**12):
            with self.assertRaises(ValueError):self.adjust(delta)
        for group in (0,3,999):
            with self.assertRaises(ValueError):self.adjust(1,group=group)
        with self.assertRaises(ValueError):self.adjust(1,reason=" ")
    def test_isolated_read(self):
        self.adjust(7)
        self.adjust(8,"request-00000002",group=2)
        with self.connection() as c:
            self.assertEqual([x["group_id"] for x in credits.snapshot(c,2)["wallets"]],[2])
            self.assertEqual([x["delta"] for x in credits.snapshot(c,2)["entries"]],[8])
            self.assertEqual(len(credits.snapshot(c)["wallets"]),3)
    def test_concurrent_debits(self):
        self.adjust(1)
        results=[]
        def run(i):
            try:self.adjust(-1,"request-concurrent-"+str(i));results.append("ok")
            except ValueError:results.append("denied")
        threads=[threading.Thread(target=run,args=(i,)) for i in range(2)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertCountEqual(results,["ok","denied"])
        with self.connection() as c:self.assertEqual(credits.balance(c,1),0)

if __name__=="__main__":unittest.main()
