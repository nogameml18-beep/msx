"""Administrator-only operational snapshot, with no external network or write operations."""
import contextlib
import html
import re
import shutil
import sqlite3
import time
from pathlib import Path

def read_database(path, query):
    with contextlib.closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('PRAGMA query_only=ON')
        return db.execute(query).fetchall()

def storage(path):
    try:
        path=Path(path)
        if not path.is_file():return None
        usage=shutil.disk_usage(path.parent)
        size=sum(p.stat().st_size for p in (path,Path(str(path)+'-wal'),Path(str(path)+'-shm')) if p.is_file())
        return {'database_bytes':size,'free_bytes':usage.free,'total_bytes':usage.total,
                'used_percent':round(100*usage.used/usage.total,1) if usage.total else None}
    except OSError:return None

def process_memory(status_path=Path('/proc/self/status')):
    # Linux kernel process counters, not Python allocations or container-wide RAM.
    result={'rss_bytes':None,'peak_rss_bytes':None,'threads':None}
    try:
        with Path(status_path).open('r',encoding='ascii',errors='replace') as source:
            raw=source.read(65536)
    except OSError:return result
    fields={'VmRSS':'rss_bytes','VmHWM':'peak_rss_bytes','Threads':'threads'}
    for line in raw.splitlines():
        key,sep,value=line.partition(':')
        if not sep or key not in fields:continue
        pattern=r'\s*([0-9]{1,18})\s*' if key=='Threads' else r'\s*([0-9]{1,18})\s+kB\s*'
        match=re.fullmatch(pattern,value)
        if match:result[fields[key]]=int(match[1])*(1 if key=='Threads' else 1024)
    return result

def snapshot(db_path,catalog,gate,http_server=None):
    result={'checked_at':int(time.time()),'database':False,'catalog':False,
            'import_worker':'unavailable','queued':None,'running':None,
            'database_storage':storage(db_path),'catalog_storage':None,'xtream_cache':None,
            'http_connections':http_server.connection_stats() if callable(getattr(http_server,'connection_stats',None)) else None,
            'http_bodies':http_server.body_stats() if callable(getattr(http_server,'body_stats',None)) else None,
            'process_memory':process_memory()}
    with gate.lock:
        result['backup_in_progress']=gate.exporting
        result['operations_in_progress']=gate.active
    try:
        read_database(db_path,'SELECT code FROM devices LIMIT 1')
        result['database']=True
    except (OSError,sqlite3.Error):pass
    if catalog is not None:
        result['catalog_storage']=storage(catalog.store.path)
        result['xtream_cache']=catalog.direct.diagnostics()
        worker=catalog.worker
        result['import_worker']='running' if worker and worker.is_alive() else 'not_running'
        try:
            read_database(catalog.store.path,'SELECT owner FROM catalog_active LIMIT 1')
            counts=dict(read_database(catalog.store.path,"SELECT state,count(*) FROM import_jobs WHERE state IN ('queued','running') GROUP BY state"))
            result.update(catalog=True,queued=counts.get('queued',0),running=counts.get('running',0))
        except (OSError,sqlite3.Error):pass
    return result

def render(data):
    def row(label,value):
        return '<div class="row"><span>'+html.escape(label)+'</span><strong>'+html.escape(str(value))+'</strong></div>'
    def size(n):return f'{n/1048576:.1f} MiB'
    def volume(label,value):
        if value is None:return row(label,'Indisponível')
        pct=value['used_percent']
        return '<section><h2>'+html.escape(label)+'</h2>'+row('Banco e arquivos auxiliares',size(value['database_bytes']))+row('Espaço livre no sistema de arquivos',size(value['free_bytes']))+row('Ocupação do sistema de arquivos',str(pct)+'%' if pct is not None else 'Indisponível')+('</section>')
    def cache_section(m):
        if m is None:return '<section><h2>Cache Xtream</h2>'+row('Métricas','Indisponíveis')+'</section>'
        rows=[('Dados brutos armazenados',size(m['cache_bytes'])+' / '+size(m['cache_limit_bytes'])),
              ('Entradas armazenadas',m['cache_entries']),
              ('Reaproveitamento direto',str(m['hit_percent'])+'%' if m['hit_percent'] is not None else 'Sem consultas'),
              ('Consultas atendidas pelo cache',m['hits']),('Consultas novas',m['misses']),
              ('Consultas simultâneas compartilhadas',m['joined']),
              ('Consultas em andamento',str(m['active_fetches'])+' / '+str(m['fetch_limit'])),
              ('Consultas recusadas por limite',m['busy']),('Esperas expiradas',m['timeouts']),
              ('Solicitações compartilhadas em espera',str(m['active_waiters'])+' / '+str(m['waiter_limit'])),
              ('Limite de espera por consulta',m['waiter_limit_per_query']),
              ('Solicitações recusadas por fila cheia',m['waiter_busy']),
              ('Consultas concluídas com sucesso',m['fetch_ok']),('Consultas com falha',m['fetch_error']),
              ('Tempo médio de consulta nova',str(m['fetch_mean_ms'])+' ms' if m['fetch_mean_ms'] is not None else 'Sem consultas concluídas'),
              ('Entradas removidas por espaço',m['evictions']),('Entradas invalidadas',m['invalidations']),
              ('Atualizações em andamento',str(m['active_refreshes'])+' / '+str(m['refresh_limit'])),
              ('Atualizações concluídas',m['refresh_ok']),('Atualizações com falha',m['refresh_error']),
              ('Atualizações recusadas por limite ou duplicidade',m['refresh_busy']),
              ('Tempo do motor desde inicialização',str(m['uptime_seconds'])+' s')]
        return '<section><h2>Cache Xtream</h2>'+''.join(row(label,value) for label,value in rows)+'<p>Contadores acumulados desde a inicialização do processo. O tamanho do cache bruto não representa o consumo total de RAM. O tempo médio inclui consultas novas concluídas com sucesso ou falha, não mede a reprodução.</p></section>'
    def http_section(m):
        if m is None:return ''
        return '<section><h2>Conexões HTTP</h2>'+row('Conexões em atendimento',str(m['active'])+' / '+str(m['limit']))+row('Pico desde a inicialização',m['peak'])+row('Conexões recusadas por saturação',m['rejected'])+'<p>Limite de conexões simultâneas ao processo, não de espectadores. O próprio diagnóstico ocupa uma conexão. Os contadores reiniciam com o serviço; recusas tentam responder HTTP 503.</p></section>'
    def bodies_section(m):
        if m is None:return ''
        return '<section><h2>Corpos HTTP</h2>'+row('Bytes declarados em atendimento',size(m['reserved_bytes'])+' / '+size(m['limit_bytes']))+row('Pico de bytes declarados',size(m['peak_bytes']))+row('Requisições recusadas por orçamento',m['rejected'])+'<p>Reserva mantida até a conclusão da requisição. O orçamento não representa o total de RAM, objetos JSON, catálogos, downloads ou buffers de vídeo.</p></section>'
    def memory_section(m):
        if m is None:return ''
        rows=[('Memória residente do processo (RSS)',size(m['rss_bytes']) if m['rss_bytes'] is not None else 'Indisponível'),
              ('Pico de memória residente (HWM)',size(m['peak_rss_bytes']) if m['peak_rss_bytes'] is not None else 'Indisponível'),
              ('Threads do processo',m['threads'] if m['threads'] is not None else 'Indisponível')]
        return '<section><h2>Memória do processo</h2>'+''.join(row(label,value) for label,value in rows)+'<p>Leitura do kernel Linux no momento da consulta. RSS inclui memória residente compartilhada; não equivale ao consumo total do contêiner, ao limite contratado ou à RAM de cada espectador. O pico corresponde à vida deste processo.</p></section>'
    ready=lambda v:'Leitura disponível' if v else 'Leitura indisponível'
    job={'running':'Em execução','not_running':'Não iniciado ou parado','unavailable':'Indisponível'}[data['import_worker']]
    return '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Diagnóstico</title><style>body{background:#0b0a0f;color:#f6f2fa;font:16px system-ui;max-width:780px;margin:auto;padding:18px;overflow-wrap:anywhere}section{background:#15131b;border:1px solid #362b46;border-radius:12px;padding:16px;margin:14px 0}h1{font-size:25px}h2{font-size:18px}.row{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;border-bottom:1px solid #30283b;padding:10px 0}.links{display:flex;gap:12px;flex-wrap:wrap}a{color:#d6b3ff;padding:8px 0}p{color:#c4b9cf;line-height:1.5}</style></head><body><main><h1>Diagnóstico operacional</h1><p>Consulta somente leitura. Não testa a reprodução nem a conexão com provedores.</p><nav class="links"><a href="/admin">Voltar ao painel</a><a href="/admin/diagnostics">Atualizar diagnóstico</a><a href="/admin/backup">Backup seguro</a></nav><section><h2>Serviços internos</h2>'''+row('Banco administrativo',ready(data['database']))+row('Banco de catálogo',ready(data['catalog']))+row('Processador de importações',job)+row('Importações na fila',data['queued'] if data['queued'] is not None else 'Indisponível')+row('Importações em processamento',data['running'] if data['running'] is not None else 'Indisponível')+row('Captura de backup', 'Em andamento' if data['backup_in_progress'] else 'Sem captura ativa')+row('Operações protegidas em andamento',data['operations_in_progress'])+'</section>'  +memory_section(data.get('process_memory'))+http_section(data.get('http_connections'))+bodies_section(data.get('http_bodies'))+cache_section(data['xtream_cache'])+volume('Armazenamento administrativo',data['database_storage'])+volume('Armazenamento de catálogo',data['catalog_storage'])+'<p>Os dois bancos podem compartilhar o mesmo volume. Não some o espaço livre. A disponibilidade de leitura não comprova a integridade completa dos bancos nem a existência de um backup válido.</p></main></body></html>'
