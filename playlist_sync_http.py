"""Public sync status contract; never serializes a provider URL or exception."""

_LABELS = {
    'idle': 'Nenhuma lista para sincronizar.',
    'connecting': 'Conectando à lista...',
    'downloading': 'Baixando lista de reprodução...',
    'waiting_rate_limit': 'Provedor ocupado (429). Retomando automaticamente...',
    'indexing_live': 'Organizando Canais Ao Vivo...',
    'indexing_movies': 'Organizando Filmes...',
    'indexing_series': 'Organizando Séries...',
    'finalizing': 'Finalizando catálogo...',
    'ready': 'Catálogo pronto.',
    'error': 'Não foi possível sincronizar a lista.',
}
_ERRORS = {
    'http_401': 'O provedor recusou a autenticação (401). Confira a lista cadastrada.',
    'http_403': 'O provedor negou o acesso à lista (403). Confira o acesso com o administrador.',
    'http_404': 'A lista não foi encontrada no provedor (404). Confira a lista cadastrada.',
    'http_429': 'O provedor limitou os pedidos (429). Aguarde e tente novamente.',
    'timeout': 'O provedor demorou a responder. Tente novamente.',
    'temporary': 'O provedor está temporariamente indisponível. Tente novamente.',
    'unauthorized': 'O provedor recusou o acesso à lista. Confira a configuração.',
    'incomplete': 'A lista chegou incompleta. Tente novamente ou fale com o administrador.',
    'storage': 'Não há espaço para concluir a sincronização. O catálogo anterior foi preservado.',
}
_PROGRESS_STATES = {
    'connecting', 'downloading', 'waiting_rate_limit', 'indexing_live', 'indexing_movies', 'indexing_series', 'finalizing'
}


def status_payload(job, *, revision=None, counts=None):
    """Translate private job details to an allowlisted response for a TV session.

    The published revision, not a client identifier, gates the fast path.
    Do not use previous-revision counts while a different job is in progress.
    """
    if not job:
        state = 'ready' if revision else 'idle'
        job = {}
    else:
        raw = job.get('state')
        if raw in ('error', 'failed'):
            state = 'error'
        elif raw == 'ready':
            state = 'ready' if job.get('ready', True) and (job.get('active_revision') or revision) else 'finalizing'
        elif raw == 'running':
            state = job.get('phase')
            state = {'ingesting': 'downloading', 'validating': 'finalizing'}.get(state, state)
            state = state if state in _PROGRESS_STATES else 'downloading'
        else:
            state = 'connecting'
    published = job.get('active_revision') or revision
    progress = job.get('progress_percent')
    if state == 'ready':
        progress = 100
    elif type(progress) is int:
        progress = max(0, min(progress, 99))
    else:
        progress = None
    raw_counts = (job.get('counts') if state == 'ready' else job.get('processed_counts') or job.get('counts')) if job else counts
    raw_counts = raw_counts if isinstance(raw_counts, dict) else {}
    error_code = job.get('error_code')
    if isinstance(error_code, str) and error_code.startswith('upstream_'):
        error_code = 'http_'+error_code[9:]
    seconds = job.get('retry_after_seconds')
    seconds = seconds if type(seconds) is int and seconds > 0 else None
    label = _LABELS[state]
    if state == 'waiting_rate_limit' and seconds:
        label = f'Provedor ocupado (429). Retomando automaticamente em {seconds}s...'
    error = None
    if state == 'error':
        error = _ERRORS.get(error_code, 'A lista não pôde ser preparada. Tente novamente ou fale com o administrador.')
        if error_code == 'http_429' and seconds:
            error = f'O provedor limitou os pedidos (429). Tente novamente em {seconds}s.'
    return {
        'managed': state != 'idle',
        'state': state,
        'sync_revision': published if state == 'ready' else job.get('target_revision') or job.get('id'),
        'sync_id': job.get('id'),
        'progress': progress,
        'stage_label': label,
        'counts': {field: raw_counts[field] for field in ('live', 'movies', 'series', 'categories')
                   if type(raw_counts.get(field)) is int and raw_counts[field] >= 0},
        'retry_after_seconds': seconds,
        'error_message': error,
    }


def _selected_status(catalog, device):
    # Read the selection and pending application from the same SQLite snapshot
    # as the active catalog. A stale pending job must not hijack a user selection.
    with catalog.store.connect() as db:
        db.execute('BEGIN')
        owner = catalog._selected_owner(db, device)
        if owner is None:
            return None, None, None, {}
        choice = db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?', (device,)).fetchone()
        pending = db.execute(
            """SELECT j.id,j.owner,j.state FROM android_pending_playlist_apply p
               JOIN import_jobs j ON j.id=p.job
               WHERE p.device=? AND p.previous_choice IS ? AND (
                 j.state IN ('queued','running') OR (
                   j.state='failed' AND EXISTS (
                     SELECT 1 FROM catalog_import_errors e JOIN catalog_import_retry r ON r.job=e.job
                     WHERE e.job=j.id AND e.code='upstream_429' AND r.expires>CAST(strftime('%s','now') AS INTEGER)
                   ) AND NOT EXISTS (
                     SELECT 1 FROM import_jobs other WHERE other.owner=j.owner AND
                       (other.created>j.created OR (other.created=j.created AND other.rowid>j.rowid))
                   )
                 )
               ) ORDER BY j.created DESC,j.rowid DESC LIMIT 1""",
            (device, choice[0] if choice else None),
        ).fetchone()
        wanted = pending['owner'] if pending else owner
        if not pending:
            pending = db.execute(
                """SELECT id,owner,state FROM import_jobs WHERE owner=?
                   ORDER BY created DESC,rowid DESC LIMIT 1""", (owner,),
            ).fetchone()
        active = catalog._active(db, owner)
        counts = {}
        retained_revision = None
        if pending and pending['state'] == 'failed' and wanted == owner:
            refresh = db.execute('SELECT revision FROM catalog_import_refresh WHERE job=?',
                                 (pending['id'],)).fetchone()
            retained_revision = refresh['revision'] if refresh else None
        if active and active['mode'] == 'm3u' and (
                not pending or pending['state'] == 'ready' or active['id'] == retained_revision):
            indexed = db.execute(
                """SELECT g.kind,SUM(g.count) AS items,COUNT(*) AS categories
                   FROM catalog_groups g JOIN catalog_active a ON g.version=a.version
                   WHERE a.owner=? GROUP BY g.kind""", (owner,),
            )
            counts = dict.fromkeys(('live', 'movies', 'series', 'categories'), 0)
            for row in indexed:
                field = {'live': 'live', 'movie': 'movies', 'series': 'series'}.get(row['kind'])
                if field:
                    counts[field] += row['items']
                    counts['categories'] += row['categories']
        return wanted, active, dict(pending) if pending else None, counts


def catalog_sync(catalog, device, *, start=False, refresh=False):
    owner, active, found, counts = _selected_status(catalog, device)
    if owner is None:
        return status_payload(None)
    revision = active['id'] if active else None
    job = None
    if found:
        job = catalog.status(owner, found['id'], progress_detail=True)
        if not job:
            return status_payload({'state': 'connecting', 'id': found['id']})
    if job and job['state'] == 'failed':
        if start and not refresh and revision and job.get('error_code') == 'upstream_429' and (
                job.get('refresh_revision') == job.get('active_revision') == revision):
            # A new TV boot may reuse the still-published index for exactly
            # this unchanged source. The refresh flow still sees its failure,
            # and a pending different source cannot masquerade as a refresh.
            if active['mode'] == 'm3u':
                return status_payload(None, revision=revision, counts=counts)
            if active['mode'] == 'xtream':
                existing = catalog.direct.snapshot_summary(owner, revision)
                if existing:
                    return status_payload(None, revision=revision, counts=dict(
                        existing['counts'], movies=existing['counts'].get('movie',0),
                        categories=sum(map(len,existing['categories'].values()))))
        # In particular, a published Xtream snapshot must not permit a
        # refresh click to requeue a just-rate-limited synchronization.
        if job.get('retry_after_seconds'):
            return status_payload(job, revision=revision)
        if start and refresh and job.get('retry_managed_available'):
            try:
                catalog.retry_managed_import(owner, job['id'])
            except ValueError:
                _, _, latest, _ = _selected_status(catalog, device)
                if not latest or latest['state'] not in ('queued', 'running'):
                    return status_payload(job, revision=revision)
            return catalog_sync(catalog, device)
    if active and active['mode'] == 'xtream' and catalog.complete_xtream:
        snapshot = catalog.direct.snapshot_summary(owner, revision)
        if job and job['state'] in ('queued', 'running'):
            return status_payload(job, revision=revision)
        if start and (refresh or (not snapshot and (not job or job['state'] == 'ready'))):
            try:
                catalog.enqueue_xtream_sync(device, owner, revision)
            except ValueError:
                _, _, latest, _ = _selected_status(catalog, device)
                if not latest or latest['state'] not in ('queued', 'running'):
                    raise
            return catalog_sync(catalog, device)
        if snapshot:
            counts = dict(snapshot['counts'], movies=snapshot['counts'].get('movie',0),
                          categories=sum(map(len,snapshot['categories'].values())))
        elif not job or job['state'] != 'failed':
            return status_payload({'id': None, 'state': 'connecting'})
    if start and refresh and (not job or job['state'] not in ('queued', 'running')):
        if job and job['state'] == 'failed':
            return status_payload(job, revision=revision)
        if revision and active['mode'] == 'm3u':
            try:
                catalog.refresh_selected(device, expected_owner=owner, expected_revision=revision)
            except ValueError:
                # A concurrent request may just have queued the same owner.
                _, _, latest, _ = _selected_status(catalog, device)
                if latest and latest['state'] in ('queued', 'running'):
                    return catalog_sync(catalog, device)
                raise
            return catalog_sync(catalog, device)
    if job and job['state'] != 'ready':
        return status_payload(job, revision=revision)
    if job and revision and job.get('published_revision') in (None, revision):
        # Keep the job identity stable across its transition to ready; the
        # active ID changes only when the database promotion commits.
        return status_payload({'id': job['id'], 'state': 'ready', 'active_revision': revision,
                               'counts': job.get('counts') or counts})
    return status_payload(None, revision=revision, counts=counts)


def sync_post(handler, path, body, connect, catalog, financial_blocked, digest):
    import re
    import time

    headers = {'Cache-Control': 'no-store'}
    if catalog is None:
        return handler.send(503, {'error': 'Catálogo indisponível'}, headers=headers)
    if not isinstance(body, dict) or not set(body) <= {'token', 'refresh'}:
        return handler.send(400, {'error': 'Dados de sincronização inválidos'}, headers=headers)
    token = body.get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return handler.send(401, {'error': 'Dispositivo não registrado'}, headers=headers)
    now = int(time.time())
    with connect() as db:
        current = db.execute(
            """SELECT d.code,d.expires,d.blocked,COALESCE(m.archived,0) AS archived
               FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.tokenhash=?""",
            (digest(token),),
        ).fetchone()
        if not current:
            return handler.send(401, {'error': 'Dispositivo não registrado'}, headers=headers)
        code = current['code']
        if current['blocked'] or current['archived'] or current['expires'] <= now or financial_blocked(db, code, now):
            return handler.send(403, {'error': 'Dispositivo sem licença ativa'}, headers=headers)
    start = path.endswith('/start')
    refresh = start and body.get('refresh') is True
    if not handler.rate(('catalog-sync', code), 100, 60):
        return handler.send(429, {'error': 'Aguarde antes de verificar novamente'}, headers={**headers, 'Retry-After': '2'})
    if refresh and not handler.rate(('catalog-sync-refresh', code), 3, 60):
        return handler.send(429, {'error': 'Aguarde antes de atualizar novamente'}, headers={**headers, 'Retry-After': '10'})
    try:
        return handler.send(200, catalog_sync(catalog, code, start=start, refresh=refresh), headers=headers)
    except ValueError:
        return handler.send(200, status_payload({'state': 'failed'}), headers=headers)


def xtream_category(owner, revision, kind, raw, key, snapshot):
    """Resolve only IDs in the authorized, currently selected snapshot."""
    from catalog_store import catalog_category_key

    if key is None:
        return raw
    if not isinstance(key, str) or snapshot is None:
        raise ValueError('Categoria não autorizada')
    categories = snapshot.get('categories', {}).get(kind, {})
    if raw is not None:
        if isinstance(raw, str) and raw in categories and catalog_category_key(owner, revision, kind, raw) == key:
            return raw
    else:
        for ident in categories:
            if catalog_category_key(owner, revision, kind, ident) == key:
                return ident
    raise ValueError('Categoria não autorizada')


def describe_xtream_categories(rows, owner, revision, kind, snapshot):
    from catalog_store import catalog_category_key
    from catalog_taxonomy import category_label, category_order

    indexed = snapshot.get('categories', {}).get(kind, {}) if snapshot else {}
    visible=[]
    for row in rows:
        identifier=row['id']
        count=indexed.get(identifier,{}).get('count')
        if count==0:continue
        label=category_label(row['name']) or row['name']
        item=dict(row,display_name=label)
        if count is not None:
            item.update(cat_key=catalog_category_key(owner,revision,kind,identifier),count=count)
        visible.append(item)
    return sorted(visible,key=lambda row:category_order(row['name'],kind))
