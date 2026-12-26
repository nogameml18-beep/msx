import sqlite3,unittest
import credits
NOW=1780000000;CODE='AABBCCDDEE'
class AtivacaoAno(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row;d=self.db
  d.executescript("""CREATE TABLE client_groups(id INTEGER PRIMARY KEY,name TEXT);
  CREATE TABLE reseller_accounts(group_id INTEGER PRIMARY KEY,enabled INTEGER);
  CREATE TABLE devices(code TEXT PRIMARY KEY,name TEXT,expires INTEGER,blocked INTEGER DEFAULT 0);
  CREATE TABLE client_meta(code TEXT PRIMARY KEY,group_id INTEGER,category TEXT,archived INTEGER DEFAULT 0);
  CREATE TABLE claimable_devices(code TEXT PRIMARY KEY);
  INSERT INTO client_groups VALUES(1,'Alpha');INSERT INTO reseller_accounts VALUES(1,1);""")
  credits.init(d)
  d.execute('INSERT INTO devices(code,name,expires) VALUES(?,?,0)',(CODE,'Cliente'))
  d.execute("INSERT INTO client_meta(code,group_id,category) VALUES(?,1,'unclassified')",(CODE,));d.commit()
 def act(self,req,now=NOW):
  with self.db:
   self.db.execute('BEGIN IMMEDIATE')
   return credits.monthly_activate(self.db,dict(code=CODE,request_id=req),'reseller:1',now,1)
 def test_um_ano_sem_empilhar_sem_debito(self):
  r=self.act('ativacao-ano-0000001');self.assertEqual(r['expires'],NOW+365*86400)
  r2=self.act('ativacao-ano-0000002',NOW+86400);self.assertEqual(r2['expires'],NOW+366*86400)  # max(atual, agora+365), sem empilhar +365
  self.assertEqual(self.db.execute('SELECT count(*) FROM monthly_day_events').fetchone()[0],0)
 def test_nao_encurta_validade_maior(self):
  self.db.execute('UPDATE devices SET expires=? WHERE code=?',(NOW+800*86400,CODE));self.db.commit()
  self.assertEqual(self.act('ativacao-ano-0000003')['expires'],NOW+800*86400)
 def test_ui_sem_renovar(self):
  page=open('admin_v2_page.py').read()
  self.assertNotIn('Renovar (+30 dias)',page);self.assertIn('Ativar cliente',page);self.assertIn('macSeg',page)
  self.assertIn('Cliente não tem renovação',open('server.py').read())
if __name__=='__main__':unittest.main()
