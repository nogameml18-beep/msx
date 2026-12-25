"""Disk-backed Xtream revisions. A staging collection has no published metadata."""
import codecs
import contextlib
import hashlib
import json
import sqlite3
import time
import weakref

from catalog_limits import budget, check_limit

CHUNK = 64 * 1024
BATCH = 2000
BATCH_BYTES = 2 * 1024 * 1024


class InvalidArray(ValueError):
    pass


class _JsonTextDecoder:
    """UTF-8 com fallback latin-1 por byte e UTF-16 com/sem BOM.

    Provedores Xtream reais respondem JSON em latin-1/UTF-16; decodificação
    estrita derrubava a importação inteira. Estrutura JSON é ASCII, então o
    fallback por byte preserva nomes sem inventar dados.
    """
    def __init__(self):
        self.mode = None
        self.decoder = None
        self.pending = b''
        self.detect = b''
    def feed(self, block, final=False):
        if self.mode is None:
            # BOM/UTF-16 pode chegar fatiado em leituras de 1 byte.
            self.detect += block
            prefixes = (b'\xef\xbb\xbf', b'\xff\xfe', b'\xfe\xff', b'[\x00', b'\x00[')
            if not final and len(self.detect) < 4 and any(
                    prefix.startswith(self.detect) for prefix in prefixes):
                return ''
            block, self.detect = self.detect, b''
            if not block and not final:
                return ''
            if block[:2] in (b'\xff\xfe', b'\xfe\xff'):
                self.mode = 'utf-16'
            elif block[:2] == b'[\x00':
                self.mode = 'utf-16-le'
            elif block[:2] == b'\x00[':
                self.mode = 'utf-16-be'
            else:
                self.mode = 'utf-8'
                if block[:3] == b'\xef\xbb\xbf':
                    block = block[3:]
            if self.mode != 'utf-8':
                self.decoder = codecs.getincrementaldecoder(self.mode)()
        if self.decoder is not None:
            try:
                return self.decoder.decode(block, final=final)
            except UnicodeError:
                raise InvalidArray() from None
        data = self.pending + block
        self.pending = b''
        out = []
        index = 0
        while index < len(data):
            try:
                out.append(data[index:].decode('utf-8'))
                index = len(data)
            except UnicodeDecodeError as error:
                if error.start:
                    out.append(data[index:index+error.start].decode('utf-8'))
                    index += error.start
                    continue
                if error.reason == 'unexpected end of data' and not final and len(data)-index < 4:
                    self.pending = data[index:]
                    break
                out.append(data[index:index+1].decode('latin-1'))
                index += 1
        if final and self.pending:
            out.append(self.pending.decode('latin-1'))
            self.pending = b''
        return ''.join(out)


def iter_objects(stream, response_limit, record_limit):
    """Decode one complete JSON collection, keeping only a record and read-ahead.

    Aceita as formas reais de painéis Xtream: array de objetos, objeto
    indexado por id ({"1": {...}}) e invólucro com array ({"data": [...]}).
    Um elemento escalar ou um registro acima do limite é pulado (yield None,
    contado como descartado por quem ingere) em vez de derrubar a importação
    inteira; a completude continua conferida por contagens/EOF. Require EOF
    even after the closing bracket so HTTP framing, gzip CRCs and trailers
    are checked before a page can be considered complete.
    """
    text = _JsonTextDecoder()
    decode = json.JSONDecoder().raw_decode
    buf, pos, size = '', 0, 0
    # Pilha de contêineres: 'array' ou 'object' (invólucro/indexado).
    stack = []
    state = 'start'  # start|first|record|separator|obj_first|obj_record|obj_colon|obj_value|obj_separator|end
    key = None
    skip = None  # [depth, in_string, escaped] pulando registro gigante
    logged_oversized = False

    def record_bytes(a, b):
        return len(buf[a:b].encode('utf-8', 'surrogatepass'))

    def after_value():
        return 'obj_separator' if stack and stack[-1] == 'object' else 'separator'

    while True:
        block = stream.readline(min(CHUNK, response_limit-size+1))
        size += len(block)
        check_limit('xtream_response_bytes', size, response_limit, 'bytes', stage='xtream')
        buf = buf[pos:] + text.feed(block, final=not block)
        pos = 0
        while pos < len(buf):
            if skip is not None:
                depth, in_string, escaped = skip
                while pos < len(buf):
                    char = buf[pos]; pos += 1
                    if in_string:
                        if escaped: escaped = False
                        elif char == '\\': escaped = True
                        elif char == '"': in_string = False
                    elif char == '"': in_string = True
                    elif char in '{[': depth += 1
                    elif char in '}]':
                        depth -= 1
                        if depth == 0:
                            skip = None
                            state = after_value()
                            yield None
                            break
                else:
                    skip = [depth, in_string, escaped]
                continue
            char = buf[pos]
            if char in ' \t\n\r':
                pos += 1
            elif state == 'start' and char == '[':
                stack.append('array'); pos += 1; state = 'first'
            elif state == 'start' and char == '{':
                stack.append('object'); pos += 1; state = 'obj_first'
            elif char == ']' and state in ('first', 'separator') and stack and stack[-1] == 'array':
                pos += 1; stack.pop()
                state = 'obj_separator' if stack else 'end'
            elif char == '}' and state in ('obj_first', 'obj_separator') and stack and stack[-1] == 'object':
                pos += 1; stack.pop()
                state = 'obj_separator' if stack else 'end'
            elif char == ',' and state == 'separator':
                pos += 1; state = 'record'
            elif char == ',' and state == 'obj_separator':
                pos += 1; state = 'obj_record'
            elif char == ':' and state == 'obj_colon':
                pos += 1; state = 'obj_value'
            elif state in ('obj_first', 'obj_record') and char == '"':
                try:
                    key, end = decode(buf, pos)
                except (json.JSONDecodeError, RecursionError):
                    if record_bytes(pos, len(buf)) > record_limit or not block:
                        raise InvalidArray() from None
                    break
                pos, state = end, 'obj_colon'
            elif state == 'obj_value' and char == '[':
                stack.append('array'); pos += 1; state = 'first'
            elif state in ('first', 'record', 'obj_value'):
                if state == 'obj_value' and isinstance(key, str) and \
                        key.lower() in ('error', 'errors'):
                    raise InvalidArray()
                try:
                    item, end = decode(buf, pos)
                except (json.JSONDecodeError, RecursionError):
                    if record_bytes(pos, len(buf)) > record_limit:
                        if char in '{[':
                            # Registro gigante isolado: pula com scanner
                            # estrutural sem guardar o registro inteiro.
                            if not logged_oversized:
                                logged_oversized = True
                                from catalog_limits import log_limit
                                log_limit('xtream_record_bytes', record_bytes(pos, len(buf)),
                                          record_limit, 'bytes', stage='xtream')
                            skip = [0, False, False]
                            continue
                        raise InvalidArray() from None
                    if not block:
                        raise InvalidArray() from None
                    break
                oversized = record_bytes(pos, end) > record_limit
                if oversized and not logged_oversized:
                    logged_oversized = True
                    from catalog_limits import log_limit
                    log_limit('xtream_record_bytes', record_bytes(pos, end),
                              record_limit, 'bytes', stage='xtream')
                pos = end
                state = after_value()
                # Objeto válido é o registro; escalar/array aninhado ou
                # registro gigante vira descarte contado, nunca fatal.
                yield item if isinstance(item, dict) and not oversized else None
            else:
                raise InvalidArray()
        if not block:
            if state != 'end' or skip is not None:
                raise InvalidArray()
            return


def migrate_index(db):
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_collections(
        id INTEGER PRIMARY KEY, owner TEXT NOT NULL, revision TEXT NOT NULL,
        UNIQUE(owner,revision))""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_entries(
        collection INTEGER NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
        pos INTEGER NOT NULL, ident TEXT NOT NULL, search TEXT NOT NULL,
        added INTEGER NOT NULL, year INTEGER NOT NULL, rating REAL NOT NULL,
        visibility INTEGER NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(collection,kind,category,pos),
        UNIQUE(collection,kind,ident,category)) WITHOUT ROWID""")
    # Lookup de duplicados na ingestão em lote: sem índice explícito o
    # planejador varre a PK inteira a cada bloco de idents (O(n²)).
    db.execute("""CREATE INDEX IF NOT EXISTS xtream_ident_lookup
        ON xtream_entries(collection,kind,ident,category)""")
    db.execute("""CREATE INDEX IF NOT EXISTS xtream_title_order
        ON xtream_entries(collection,kind,search,category,ident,visibility)""")
    db.execute("""CREATE INDEX IF NOT EXISTS xtream_restricted_count ON xtream_entries(collection,kind,category) WHERE visibility=2""")
    db.execute("""CREATE INDEX IF NOT EXISTS xtream_nonfamily_count ON xtream_entries(collection,kind,category) WHERE visibility<>1""")
    db.execute("""CREATE INDEX IF NOT EXISTS xtream_recent_order
        ON xtream_entries(collection,kind,added DESC,visibility) WHERE added>0""")
    # Cache persistente de organização (séries agrupadas): construído uma
    # vez por revisão publicada e reusado nas aberturas seguintes, em vez
    # de varrer/decodificar todos os payloads a cada navegação. Morre com
    # a coleção (trigger abaixo), nunca sobrevive à troca de revisão.
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_organization_cache(
        collection INTEGER NOT NULL, kind TEXT NOT NULL, cat TEXT NOT NULL,
        gkey TEXT NOT NULL, category TEXT NOT NULL, pos INTEGER NOT NULL,
        ident TEXT NOT NULL, search TEXT NOT NULL, added INTEGER NOT NULL,
        year INTEGER NOT NULL, rating REAL NOT NULL,
        visibility INTEGER NOT NULL,
        PRIMARY KEY(collection,kind,cat,gkey)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_organization_years(
        collection INTEGER NOT NULL, kind TEXT NOT NULL, cat TEXT NOT NULL,
        gkey TEXT NOT NULL, year INTEGER NOT NULL,
        PRIMARY KEY(collection,kind,cat,gkey,year)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_organization_meta(
        collection INTEGER NOT NULL, kind TEXT NOT NULL,
        built_at INTEGER NOT NULL, groups_count INTEGER NOT NULL,
        names_hash TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(collection,kind)) WITHOUT ROWID""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS xtream_clear_entries
        AFTER DELETE ON xtream_collections BEGIN
        DELETE FROM xtream_entries WHERE collection=OLD.id;
        DELETE FROM xtream_organization_cache WHERE collection=OLD.id;
        DELETE FROM xtream_organization_years WHERE collection=OLD.id;
        DELETE FROM xtream_organization_meta WHERE collection=OLD.id;
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS xtream_clear_collection
        AFTER DELETE ON xtream_sync_meta BEGIN
        DELETE FROM xtream_collections WHERE owner=OLD.owner AND revision=OLD.revision;
        END""")
    # Bancos já em produção têm o trigger antigo sem o cache: triggers
    # próprios garantem a limpeza também neles.
    db.execute("""CREATE TRIGGER IF NOT EXISTS xtream_clear_organization
        AFTER DELETE ON xtream_collections BEGIN
        DELETE FROM xtream_organization_cache WHERE collection=OLD.id;
        DELETE FROM xtream_organization_years WHERE collection=OLD.id;
        DELETE FROM xtream_organization_meta WHERE collection=OLD.id;
        END""")


    from vod_grouped_index import xtream_schema
    xtream_schema(db)


def discard_unpublished(db, owner, revision):
    db.execute("""DELETE FROM xtream_collections WHERE owner=? AND revision=? AND NOT EXISTS
        (SELECT 1 FROM xtream_sync_meta m WHERE m.owner=? AND m.revision=?)""",
        (owner, revision, owner, revision))


def copy_index(db, source, source_id, owner, revision, guard=None):
    """Copy an authorized revision without holding the payload in Python."""
    target = db.execute('INSERT INTO xtream_collections(owner,revision) VALUES (?,?)',
                        (owner, revision)).lastrowid
    rows = source.execute("""SELECT ?,kind,category,pos,ident,search,added,year,rating,visibility,payload
                             FROM xtream_entries WHERE collection=?""", (target, source_id))
    batch, size = [], 0
    for row in rows:
        batch.append(row)
        size += len(row[-1])
        if len(batch) >= BATCH or size >= BATCH_BYTES:
            db.executemany('INSERT INTO xtream_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)', batch)
            if guard:
                guard(db=db)
            batch, size = [], 0
    if batch:
        db.executemany('INSERT INTO xtream_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)', batch)
        if guard:
            guard(db=db)


def pack(row):
    return json.dumps(row, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()


class Stage:
    """Commit short private batches to the same volume as the active catalog."""

    def __init__(self, db, owner, revision, guard, max_items):
        self.private = db is None
        if self.private:
            # Standalone validation uses SQLite's automatically removed temp file.
            db = sqlite3.connect('')
            self._close = weakref.finalize(self, db.close)
            db.execute('CREATE TABLE xtream_sync_meta(owner,revision)')
            migrate_index(db)
        self.db, self.guard = db, guard
        self.owner, self.revision = owner, revision
        self.max_items = max_items
        self.max_bytes = budget('XTREAM_MAX_STAGED_BYTES')
        self.size = self.total = 0
        self.digest = hashlib.sha256()
        with db:
            self.id = db.execute('INSERT INTO xtream_collections(owner,revision) VALUES (?,?)',
                                 (owner, revision)).lastrowid

    def close(self):
        if self.private:
            self._close()

    def charge(self, payload):
        self.size += len(payload)
        check_limit('xtream_staged_bytes', self.size, self.max_bytes, 'bytes', stage='staging')
        self.digest.update(payload)

    def reset(self, kind, checkpoint, *, category=None):
        sql = 'DELETE FROM xtream_entries WHERE collection=? AND kind=?'
        params = [self.id, kind]
        if category is not None:
            sql += ' AND category=?'
            params.append(category)
        with self.db:
            self.db.execute(sql, params)
        self.size, self.total, digest = checkpoint
        self.digest = digest.copy()

    def checkpoint(self):
        return self.size, self.total, self.digest.copy()

    def write(self, kind, counts, batch):
        # Retorna quantos duplicados divergentes foram descartados (mantém o
        # primeiro); quem ingere soma ao limiar de descartes do tipo.
        # Lote inteiro com consultas indexadas em bloco + executemany: o
        # caminho antigo fazia 2 SELECTs por item (catálogo de 200 mil
        # itens = 400 mil consultas na importação). Semântica idêntica:
        # conta uma vez por tipo, mantém toda associação a categoria,
        # duplicado divergente na mesma categoria é descartado/contado,
        # digest/charge só dos itens realmente gravados, na mesma ordem.
        skipped = 0
        db = self.db
        with db:
            db.execute('BEGIN IMMEDIATE')
            if self.guard:
                self.guard(db)
            # Estado já gravado dos idents deste lote (em blocos p/ o
            # limite de variáveis do SQLite), sem varrer a coleção.
            known_idents = set()
            existing = {}
            idents = list(dict.fromkeys(ident for _c, ident, *_r in batch))
            for offset in range(0, len(idents), 500):
                part = idents[offset:offset+500]
                marks = ','.join('?' for _ in part)
                for ident, category, payload in db.execute(
                        'SELECT ident,category,payload FROM xtream_entries INDEXED BY xtream_ident_lookup '
                        'WHERE collection=? AND kind=? AND ident IN ('+marks+')',
                        (self.id, kind, *part)):
                    known_idents.add(ident)
                    existing[(ident, category)] = payload
            inserts = []
            for category, ident, sort_fields, visibility, payload in batch:
                old = existing.get((ident, category))
                if old is not None:
                    if old != payload:
                        skipped += 1
                    continue
                if ident not in known_idents:
                    known_idents.add(ident)
                    self.total += 1
                    check_limit('xtream_items', self.total, self.max_items, 'items', stage='staging')
                self.charge(payload)
                inserts.append((self.id, kind, category, counts[category], ident,
                                *sort_fields, visibility, payload))
                existing[(ident, category)] = payload
                counts[category] += 1
            if inserts:
                db.executemany('INSERT INTO xtream_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)', inserts)
            if self.guard:
                self.guard(db)
        return skipped


class IndexedRows:
    """Read immutable authorized windows. Recheck ownership on every connection."""

    def __init__(self, connect, owner, revision, collection, kind, category, counts):
        self.connect, self.owner, self.revision = connect, owner, revision
        self.collection, self.kind, self.category = collection, kind, category
        self.counts = counts
        self.count = counts[category] if category is not None else sum(counts.values())

    def __len__(self):
        return self.count

    @contextlib.contextmanager
    def reader(self):
        with self.connect() as db:
            db.execute('BEGIN')
            if not db.execute("""SELECT 1 FROM xtream_collections c JOIN direct_playlists d
                    USING(owner,revision) JOIN xtream_sync_meta m USING(owner,revision)
                    WHERE c.owner=? AND c.revision=? AND c.id=?""",
                    (self.owner, self.revision, self.collection)).fetchone():
                raise ValueError('Lista atualizada; tente novamente')
            yield db

    def family_count(self):
        where='collection=? AND kind=? AND visibility<>1'
        args=[self.collection,self.kind]
        if self.category is not None:where+=' AND category=?';args.append(self.category)
        with self.reader() as db:return self.count-db.execute('SELECT COUNT(*) FROM xtream_entries WHERE '+where,args).fetchone()[0]

    def rows(self, *, ident=None, start=0, limit=None, order='provider', family_only=False):
        where = 'collection=? AND kind=?'
        args = [self.collection, self.kind]
        if self.category is not None:
            where += ' AND category=?'
            args.append(self.category)
        if family_only:where+=' AND visibility=1'
        if ident is not None:
            where += ' AND ident=?'
            args.append(ident)
        sorts = {'provider':'category,pos', 'az':'search,ident', 'za':'search DESC,ident DESC',
                 'recent':'added DESC,ident'}
        if order == 'recent':
            where += ' AND added>=?'
            args.append(int(time.time())-30*86400)
        if order == 'provider' and self.category is not None and not family_only:
            where += ' AND pos>=?'
            args.append(start)
            start = 0
        sql = 'SELECT payload FROM xtream_entries WHERE '+where+' ORDER BY '+sorts[order]
        if limit is not None:
            sql += ' LIMIT ? OFFSET ?'
            args.extend((limit, start))
        with self.reader() as db:
            for row in db.execute(sql, args):
                yield json.loads(row[0])

    def __iter__(self):
        return self.rows()

    def browse(self, names, make_row, category, order, terms, offset, limit, recent_only,
               parental_filter, adult_category_open, release_year, relay_art, now, adult_ids):
        try:
            return self._browse(names,make_row,category,order,terms,offset,limit,recent_only,
                parental_filter,adult_category_open,release_year,relay_art,now,adult_ids)
        except sqlite3.OperationalError as error:
            if 'interrupted' in str(error).lower():
                raise ValueError('Busca demorou demais; refine o termo') from None
            raise
    def _browse(self, names, make_row, category, order, terms, offset, limit, recent_only,
               parental_filter, adult_category_open, release_year, relay_art, now, adult_ids):
        """Filter and sort on disk, then format just the requested VOD cards."""
        if self.kind=='series':
            return self._browse_series_grouped(names,make_row,category,order,terms,offset,limit,
                recent_only,parental_filter,adult_category_open,release_year,relay_art,now,adult_ids)
        args = [self.collection, self.kind]
        base = ' FROM xtream_entries WHERE collection=? AND kind=?'
        # 0 = linear group in a VOD response, 1 = family, 2 = restricted.
        visible = ' AND visibility=1' if parental_filter else ' AND visibility>0'
        where = base
        if category is not None:
            if category not in names:
                raise ValueError('Categoria não autorizada')
            where += ' AND category=?'
            args.append(category)
        if category is None or not adult_category_open or terms or recent_only:
            where += visible
        threshold = now-30*86400
        if recent_only:
            where += ' AND added>=?'
            args.append(threshold)
        if release_year:
            where += ' AND year=?'
            args.append(release_year)
        for term in terms:
            where += ' AND instr(search,?)>0'
            args.append(term)
        alpha = 'search,category,ident'
        order_by = {'az':alpha, 'za':'search DESC,category DESC,ident DESC',
                    'recent':'added DESC,'+alpha, 'rating':'rating DESC,'+alpha,
                    'year':'year DESC,'+alpha}[order]
        with self.reader() as db:
            if terms:
                deadline=time.monotonic()+4.0
                db.set_progress_handler(lambda: 1 if time.monotonic()>=deadline else 0,1000)
            totals = self.counts
            # Count restricted rows using the compact visibility index. Full
            # category totals remain available for an explicitly unlocked group.
            restricted_counts=dict(db.execute('SELECT category,COUNT(*) FROM xtream_entries WHERE collection=? AND kind=? AND visibility=2 GROUP BY category',args[:2])) if parental_filter else {}
            catalog_total = sum(totals.get(k,0)-restricted_counts.get(k,0) for k in names)
            recent = db.execute('SELECT count(*)'+base+visible+' AND added>0 AND added>=?',
                                (*args[:2],threshold)).fetchone()[0]
            if terms or release_year or recent_only:
                total = db.execute('SELECT count(*)'+where,args).fetchone()[0]
            elif category is None:
                total = catalog_total
            elif parental_filter and category in adult_ids and not adult_category_open:
                total = 0
            else:
                total = totals[category]-(restricted_counts.get(category,0) if parental_filter and not adult_category_open else 0)
            window = db.execute('SELECT payload'+where+' ORDER BY '+order_by+' LIMIT ? OFFSET ?',
                                (*args,limit,offset))
            items = []
            for record in window:
                raw = json.loads(record[0])
                group = raw['category_id']
                item = make_row(raw,names,group)
                item = {k:v for k,v in item.items() if k not in ('_search','_series_group') and (relay_art or not k.startswith('_relay_'))}
                if parental_filter:
                    item['adult'] = bool(item.get('adult') or group in adult_ids)
                items.append(item)
        categories = [dict(id=k,name=v,count=totals.get(k,0)) for k,v in names.items()]
        if parental_filter:
            for entry in categories:
                entry['adult'] = entry['id'] in adult_ids
                if not entry['adult'] and not (adult_category_open and entry['id']==category):entry['count']-=restricted_counts.get(entry['id'],0)
        return dict(version=self.revision,categories=categories,catalog_total=catalog_total,
                    recent_total=recent,partial_all=False,total=total,items=items,
                    next=offset+limit if offset+limit<total else None)

    def _ensure_organization_cache(self, names):
        """Agrupamento de séries persistente por revisão publicada.

        Primeira abertura constrói (varredura única, em disco, sem lista
        de payloads em RAM); as seguintes leem o cache indexado. O
        fingerprint das categorias invalida se o escopo mudar, e o
        trigger da coleção apaga o cache junto com a revisão.
        """
        from movie_details import series_group_identity
        names_hash=hashlib.sha256(json.dumps(sorted(names),separators=(',',':')).encode()).hexdigest()
        with self.connect() as db:
            migrate_index(db)
            row=db.execute('SELECT names_hash FROM xtream_organization_meta WHERE collection=? AND kind=?',
                           (self.collection,self.kind)).fetchone()
            if row and row[0]==names_hash:
                return
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("""SELECT 1 FROM xtream_collections c JOIN direct_playlists d
                    USING(owner,revision) JOIN xtream_sync_meta m USING(owner,revision)
                    WHERE c.owner=? AND c.revision=? AND c.id=?""",
                    (self.owner,self.revision,self.collection)).fetchone():
                raise ValueError('Lista atualizada; tente novamente')
            row=db.execute('SELECT names_hash FROM xtream_organization_meta WHERE collection=? AND kind=?',
                           (self.collection,self.kind)).fetchone()
            if row and row[0]==names_hash:
                return
            deadline=time.monotonic()+30.0
            db.set_progress_handler(lambda: 1 if time.monotonic()>=deadline else 0,1000)
            db.execute('DELETE FROM xtream_organization_cache WHERE collection=? AND kind=?',
                       (self.collection,self.kind))
            db.execute('DELETE FROM xtream_organization_years WHERE collection=? AND kind=?',
                       (self.collection,self.kind))
            db.execute('DELETE FROM xtream_organization_meta WHERE collection=? AND kind=?',
                       (self.collection,self.kind))
            insert="""INSERT INTO xtream_organization_cache VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(collection,kind,cat,gkey) DO UPDATE SET
                added=max(added,excluded.added), year=max(year,excluded.year),
                rating=max(rating,excluded.rating),
                search=CASE WHEN instr(search,excluded.search)>0 THEN search
                            ELSE search||' '||excluded.search END"""
            batch=[];year_batch=[]
            rows=db.execute(
                'SELECT category,pos,ident,search,added,year,rating,visibility,payload '
                'FROM xtream_entries WHERE collection=? AND kind=? ORDER BY category,pos',
                (self.collection,self.kind))
            for cat,pos,ident,search,added,year,rating,visibility,payload in rows:
                if visibility==0 or cat not in names:
                    continue
                raw=json.loads(payload)
                grouped=series_group_identity(str(raw.get('name') or ''),raw)
                key=grouped[0] if grouped else 'id:'+str(ident)
                base=(self.collection,self.kind)
                tail=(cat,pos,str(ident),search,added or 0,year or 0,rating or 0,visibility)
                batch.append((*base,cat,key,*tail))
                batch.append((*base,'',key,*tail))
                if year:
                    year_batch.append((*base,cat,key,year))
                    year_batch.append((*base,'',key,year))
                if len(batch)>=2000:
                    db.executemany(insert,batch);batch=[]
                    db.executemany('INSERT OR IGNORE INTO xtream_organization_years VALUES (?,?,?,?,?)',year_batch);year_batch=[]
            if batch:
                db.executemany(insert,batch)
            if year_batch:
                db.executemany('INSERT OR IGNORE INTO xtream_organization_years VALUES (?,?,?,?,?)',year_batch)
            groups=db.execute("SELECT COUNT(*) FROM xtream_organization_cache "
                              "WHERE collection=? AND kind=? AND cat=''",
                              (self.collection,self.kind)).fetchone()[0]
            db.execute('INSERT INTO xtream_organization_meta VALUES (?,?,?,?,?)',
                       (self.collection,self.kind,int(time.time()),groups,names_hash))

    def _browse_series_grouped(self, names, make_row, category, order, terms, offset, limit,
                               recent_only, parental_filter, adult_category_open,
                               release_year, relay_art, now, adult_ids):
        """Séries agrupadas igual ao Android: 1 card por série, em disco.

        Lê o cache persistente de organização da revisão (construído na
        primeira abertura); filtro/ordenação são SQL indexado sobre os
        agregados, sem decodificar payload de episódio a cada navegação.
        """
        if category is not None and category not in names:
            raise ValueError('Categoria não autorizada')
        threshold=now-30*86400
        category_order={key:index for index,key in enumerate(names)}
        try:
            self._ensure_organization_cache(names)
            with self.reader() as db:
                deadline=time.monotonic()+6.0
                db.set_progress_handler(lambda: 1 if time.monotonic()>=deadline else 0,1000)
                base=' FROM xtream_organization_cache WHERE collection=? AND kind=?'
                scope=(self.collection,self.kind)
                counts=dict(db.execute(
                    "SELECT cat,COUNT(*)"+base+" AND cat<>'' GROUP BY cat",scope))
                catalog_total=db.execute(
                    "SELECT COUNT(*)"+base+" AND cat=''"
                    +(" AND visibility=1" if parental_filter else ""),scope).fetchone()[0]
                recent_total=db.execute(
                    "SELECT COUNT(*)"+base+" AND cat='' AND visibility=1 AND added>=?",
                    (*scope,threshold)).fetchone()[0]
                where=[];args=list(scope)
                if category is not None:
                    where.append('cat=?');args.append(category)
                    if parental_filter and not adult_category_open:
                        where.append('visibility=1')
                else:
                    where.append("cat=''")
                    if parental_filter:
                        where.append('visibility=1')
                if recent_only:
                    where.append('added>=?');args.append(threshold)
                if release_year:
                    # Qualquer variante do grupo com o ano casa (semântica
                    # anterior ao cache), não só o representante.
                    where.append('EXISTS (SELECT 1 FROM xtream_organization_years y '
                                 'WHERE y.collection=xtream_organization_cache.collection '
                                 'AND y.kind=xtream_organization_cache.kind '
                                 'AND y.cat=xtream_organization_cache.cat '
                                 'AND y.gkey=xtream_organization_cache.gkey AND y.year=?)')
                    args.append(int(release_year) if str(release_year).isdigit() else -1)
                for term in terms:
                    where.append('instr(search,?)>0');args.append(term)
                clause=' AND '.join(where)
                total=db.execute('SELECT COUNT(*)'+base+' AND '+clause,args).fetchone()[0]
                db.create_function('wv_cat_order',1,lambda key:category_order.get(key,len(category_order)),deterministic=True)
                alpha='search,wv_cat_order(category),ident'
                order_by={'az':alpha,'za':'search DESC,wv_cat_order(category) DESC,ident DESC',
                          'recent':'added DESC,'+alpha,'year':'year DESC,'+alpha,
                          'rating':'rating DESC,'+alpha}[order]
                selected=db.execute(
                    'SELECT category,pos'+base+' AND '+clause
                    +' ORDER BY '+order_by+' LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
                items=[]
                for cat,pos in selected:
                    record=db.execute(
                        'SELECT payload FROM xtream_entries WHERE collection=? AND kind=? AND category=? AND pos=?',
                        (self.collection,self.kind,cat,pos)).fetchone()
                    if not record:
                        continue
                    raw=json.loads(record[0]);raw['category_id']=cat
                    item=make_row(raw,names,cat)
                    if not item:
                        continue
                    item={k:v for k,v in item.items()
                          if k not in ('_search','_series_group') and (relay_art or not k.startswith('_relay_'))}
                    if parental_filter:
                        item['adult']=bool(item.get('adult') or cat in adult_ids)
                    items.append(item)
        except sqlite3.OperationalError as error:
            if 'interrupted' in str(error).lower():
                raise ValueError('Busca demorou demais; refine o termo') from None
            raise
        categories=[dict(id=k,name=v,count=counts.get(k,0)) for k,v in names.items()]
        if parental_filter:
            for entry in categories:
                entry['adult']=entry['id'] in adult_ids
        return dict(version=self.revision,categories=categories,catalog_total=catalog_total,
                    recent_total=recent_total,partial_all=False,total=total,items=items,
                    next=offset+limit if offset+limit<total else None)
