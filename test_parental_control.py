import sqlite3, unittest
import parental_control as pc

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY)')
        self.db.execute("INSERT INTO devices VALUES ('dev')")
        pc.migrate(self.db)
        self.now=1000
        self.binding=('hash','owner','rev',None)
    def action(self,action,**fields):
        return pc.action(self.db,'dev',{'action':action,**fields},self.binding,self.now)
    def test_pin_and_grant_fencing(self):
        self.assertEqual(pc.state(self.db,'dev'),{'configured':False,'enabled':False})
        self.assertEqual(self.action('setup',pin='1234')[0]['enabled'],True)
        record=self.db.execute('SELECT * FROM parental_policy').fetchone()
        self.assertNotIn('1234',record.keys())
        self.assertNotEqual(record['verifier'],'1234')
        self.assertFalse(pc.access(self.db,'dev',None,self.binding,self.now).allowed)
        grant=self.action('unlock',pin='1234')[0]['grant']
        self.assertTrue(pc.access(self.db,'dev',grant,self.binding,self.now).allowed)
        self.assertFalse(pc.access(self.db,'dev',grant,('hash','owner','new',None),self.now).allowed)
        self.assertFalse(pc.access(self.db,'dev',grant,('newhash','owner','rev',None),self.now).allowed)
        self.assertFalse(pc.access(self.db,'dev',grant,('hash','owner','rev',1),self.now).allowed)
        self.assertFalse(pc.access(self.db,'dev',grant,self.binding,self.now+301).allowed)
        self.action('lock')
        self.assertFalse(pc.access(self.db,'dev',grant,self.binding,self.now).allowed)
        self.action('change',pin='1234',new_pin='4567')
        with self.assertRaises(pc.InvalidPin):self.action('disable',pin='1234')
        self.action('disable',pin='4567')
        self.assertTrue(pc.access(self.db,'dev',None,self.binding,self.now).allowed)
        self.assertEqual(pc.state(self.db,'dev'),{'configured':True,'enabled':False})
    def test_rate_limit_persistent(self):
        self.action('setup',pin='1234')
        for _ in range(5):
            with self.assertRaises(pc.InvalidPin):self.action('unlock',pin='0000')
        with self.assertRaises(pc.RateLimited):self.action('unlock',pin='1234')
        self.now+=601
        self.assertTrue(self.action('unlock',pin='1234')[0]['grant'])
if __name__=='__main__':unittest.main()
