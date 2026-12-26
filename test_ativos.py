import sqlite3,sys,types,time
sys.modules.setdefault('provider_registry',types.SimpleNamespace(base_url=lambda u:u))
import credits
def db():
    d=sqlite3.connect(':memory:');d.row_factory=sqlite3.Row
    d.executescript("""CREATE TABLE client_groups(id INTEGER PRIMARY KEY,name TEXT);
    CREATE TABLE reseller_accounts(group_id INTEGER PRIMARY KEY,email TEXT,username TEXT,enabled INTEGER,password_hash TEXT);
    CREATE TABLE devices(code TEXT PRIMARY KEY,name TEXT,expires INTEGER,blocked INTEGER,seen INTEGER);
    CREATE TABLE client_meta(code TEXT PRIMARY KEY,group_id INTEGER,category TEXT,archived INTEGER);
    INSERT INTO client_groups VALUES(1,'Master'),(2,'Gb Player');
    INSERT INTO reseller_accounts VALUES(1,'m@x','master',1,'x'),(2,'g@x','gb',1,'x');""")
    credits.init(d)
    d.execute("INSERT INTO reseller_parents VALUES(2,1)")
    return d
now=int(time.time())
d=db()
# legacy terms table migration: simulate old check by fresh init already new; test ativos math 193x1.75
terms={"unit_cents":175,"min_cents":0,"courtesy":0}
assert credits.ativos_total(193,terms)==33775, credits.ativos_total(193,terms)
assert credits.ativos_total(10,{"unit_cents":175,"min_cents":5000,"courtesy":0})==5000
assert credits.ativos_total(193,{"unit_cents":175,"min_cents":5000,"courtesy":1})==0
assert credits.ativos_total(0,{"unit_cents":175,"min_cents":5000,"courtesy":0})==0
# terms courtesy requires note
try:
    credits.billing_change(d,None,{"action":"terms","group_id":2,"unit_cents":0,"basis":"active_network","due_day":10,"courtesy":True},now);raise SystemExit("courtesy sem nota aceita")
except ValueError as e: assert "Observação obrigatória" in str(e)
credits.billing_change(d,None,{"action":"terms","group_id":2,"unit_cents":175,"basis":"active_network","due_day":10,"min_cents":1000,"courtesy":False,"first_due":"2027-01-10","note":"combinado"},now)
row=credits._terms(d,2)
assert row["due_day"]==10 and row["min_cents"]==1000 and row["first_due"]=="2027-01-10"
assert d.execute("SELECT note FROM reseller_profiles WHERE group_id=2").fetchone()[0]=="combinado"
# tvs status
for i,(exp,cat) in enumerate([(now+86400,'monthly'),(now+3*86400,'monthly'),(now-86400,'monthly'),(now+300*86400,'annual')]):
    d.execute("INSERT INTO devices VALUES(?,?,?,?,?)",(f"C{i}",f"TV{i}",exp,0,now))
    d.execute("INSERT INTO client_meta VALUES(?,?,?,0)",(f"C{i}",2,cat))
st=credits.tvs_status(d,2,now);assert st["cadastradas"]==4 and st["funcionando"]==3 and st["vencem_7d"]==2 and st["vencidas"]==1 and st["pct_em_dia"]==75,st
# due clamp
assert credits.next_billing_due(now,31)[8:] in ("28","29","30","31")
assert credits.advance_billing_due("2027-01-31",31)=="2027-02-28"
# overview dashboard
ov=credits.billing_overview(d,1,time.strftime('%Y-%m',time.gmtime(now)),now,view='receivables')
assert "dashboard" in ov and ov["dashboard"]["tvs_status"]["cadastradas"]>=4
# init idempotent (boot tolerante)
credits.init(d);credits.init(d)
print("test_ativos OK")
# home snapshot (padrao Inicio ativos)
home=credits.home_snapshot(d,1,now)
assert home["tvs"]["cadastradas"]>=4 and "fatura" in home and "precisa" in home
assert len(home["ativacoes_6m"])==6 and home["plano"]["creditos_anuais"] is not None
ov2=credits.billing_overview(d,None,time.strftime('%Y-%m',time.gmtime(now)),now)
assert ov2["dashboard"]["home"]["tvs"]["cadastradas"]>=4
print("test_home OK")
# Regras de ativos: >=12h + usou app; desativada conta; arquivada fora; anual fora
d2=db()
cases=[("A1",now-13*3600,now-3600,'monthly',0,0),("A2",now-3600,now-60,'monthly',0,0),
       ("A3",now-30*3600,None,'monthly',0,0),("A4",now-30*3600,now-3600,'monthly',1,0),
       ("A5",now-30*3600,now-3600,'monthly',0,1),("A6",now-30*3600,now-3600,'annual',0,0),
       ("A7",now-30*3600,now-3600,'trial',0,0)]
for code,reg,used,cat,blocked,arch in cases:
    d2.execute("INSERT INTO devices VALUES(?,?,?,?,?)",(code,code,now-86400,blocked,now))
    d2.execute("INSERT INTO client_meta VALUES(?,?,?,?)",(code,2,cat,arch))
    d2.execute("INSERT INTO billing_device_usage VALUES(?,?,?)",(code,reg,used))
bw=credits.billable_network(d2,2,now)
assert bw["billable"]==2 and bw["registered"]==4,bw  # A1 + A4(desativada); A2<12h, A3 nunca usou fora
# restauracao em ate 30 dias mantem cadastro original; depois de 30d reinicia
credits.archive_billing_device(d2,"A1",now-10*86400);credits.restore_billing_device(d2,"A1",now)
assert d2.execute("SELECT registered_at FROM billing_device_usage WHERE code='A1'").fetchone()[0]==now-13*3600
credits.archive_billing_device(d2,"A1",now-31*86400);credits.restore_billing_device(d2,"A1",now)
assert d2.execute("SELECT registered_at,first_used_at FROM billing_device_usage WHERE code='A1'").fetchone()[:]==(now,None)
print("test_regras_ativos OK")
