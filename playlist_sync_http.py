"""Public sync status contract; never serializes a provider URL or exception."""

from contextlib import nullcontext
import sqlite3

from catalog_jobs import is_catalog_storage_pressure
from xtream_sync import lookup_summary
import sub_devices


_LABELS = {
    'idle': 'Nenhuma lista para sincronizar.',
    'connecting': 'Conectando à lista...',
    'xtream_auth': 'Autenticando no provedor...',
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
    'http_406': 'O provedor recusou o formato da requisição (406) em todos os perfis tentados. Tente novamente ou fale com o administrador.',
    'http_429': 'O provedor limitou os pedidos (429). Aguarde e tente novamente.',
    'http_5xx': 'O provedor está temporariamente indisponível (HTTP 5xx).',
    'dns': 'Domínio do provedor inacessível.',
    'ssl': 'Falha no certificado do provedor.',
    'redirect_blocked': 'Redirecionamento inseguro ou não autorizado.',
    'connection': 'Não foi possível conectar ao provedor.',
    'api_unsupported': 'A API Xtream não está disponível para esta lista.',
    'timeout': 'O provedor demorou a responder. Tente novamente.',
    'temporary': 'O provedor está temporariamente indisponível. Tente novamente.',
    'unauthorized': 'O provedor recusou o acesso à lista. Confira a configuração.',
    'invalid_source': 'A URL ou o formato da lista não é válido.',
    'incomplete': 'A lista chegou incompleta. Tente novamente ou fale com o administrador.',
    'storage': 'Não há espaço para concluir a sincronização no servidor.',
    'catalog_capacity': 'A lista excedeu os limites de sincronização do catálogo.',
    'empty_catalog': 'O provedor retornou uma lista vazia. Confira o plano da lista.',
    'catalog_shrink': 'O provedor retornou um catálogo muito menor; o anterior foi preservado.',
    'unsupported_encoding': 'O provedor respondeu em codificação não suportada.',
    'account_inactive': 'A conta no provedor está vencida ou inativa.',
    'provider_unavailable': 'Nenhum servidor do provedor respondeu agora.',
    'host_busy': 'Outra sincronização deste provedor está em andamento.',
    'import_failed': 'Falha interna ao preparar o catálogo. Tente novamente.',
}
_PROGRESS_STATES = {
    'connecting', 'xtream_auth', 'downloading', 'waiting_rate_limit', 'indexing_live', 'indexing_movies', 'indexing_series', 'finalizing'
}


def _safe_counts(value):
    value = value if isinstance(value, dict) else {}
    return {field:value[field] for field in ('live', 'movies', 'series', 'categories')
            if type(value.get(field)) is int and value[field] >= 0}


def status_payload(job, *, revision=None, counts=None, fallback_revision=None, fallback_counts=None, known_revision=None):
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
    error_code = job.get('error_code')
    if isinstance(error_code, str) and error_code.startswith('upstream_'):
        error_code = 'http_'+error_code[9:]
    if state != 'error' or not isinstance(error_code, str) or error_code not in _ERRORS:
        error_code = None
    fallback = state == 'error' and error_code in ('storage','catalog_capacity') and fallback_revision
    seconds = job.get('retry_after_seconds')
    seconds = seconds if type(seconds) is int and seconds > 0 else None
    label = _LABELS[state]
    if state == 'waiting_rate_limit' and seconds:
        label = f'Provedor ocupado (429). Retomando automaticamente em {seconds}s...'
    error_message = (_ERRORS.get(error_code, 'A lista não pôde ser preparada. Tente novamente ou fale com o administrador.')
                     if state == 'error' else None)
    if error_code=='http_429' and seconds:
        error_message = f'O provedor limitou os pedidos (429). Tente novamente em {seconds}s.'
    if fallback:
        error_message += ' A lista anterior está disponível.'
    # Delta por playlist_rev: cliente informa a revisão que já tem em
    # cache; se é a publicada, nada mudou e ele não ressincroniza.
    playlist_rev = published if state == 'ready' else None
    delta = None
    if playlist_rev:
        delta = 'unchanged' if known_revision and known_revision == playlist_rev else 'changed'
    return {
        'managed': state != 'idle',
        'playlist_rev': playlist_rev,
        'delta': delta,
        'state': state,
        'sync_revision': published if state == 'ready' else job.get('target_revision') or job.get('id'),
        'sync_id': job.get('id'),
        'progress': progress,
        'stage_label': label,
        'counts': _safe_counts(raw_counts),
        'retry_after_seconds': seconds,
        'error_code': error_code,
        'error_message': error_message,
        'fallback_revision': fallback_revision if fallback else None,
        'fallback_counts': _safe_counts(fallback_counts) if fallback else {},
    }


def _selected_status(catalog, device, *, for_fallback=False):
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
                     WHERE e.job=j.id AND e.code IN ('storage','catalog_capacity','upstream_429') AND r.expires>CAST(strftime('%s','now') AS INTEGER)
                   ) AND NOT EXISTS (
                     SELECT 1 FROM import_jobs other WHERE other.owner=j.owner AND
                       (other.created>j.created OR (other.created=j.created AND other.rowid>j.rowid))
                   )
                 )
               ) ORDER BY j.created DESC,j.rowid DESC LIMIT 1""",
            (device, choice[0] if choice else None),
        ).fetchone()
        active = catalog._active(db, owner)
        if not pending:
            if not active:
                # A named list may not carry an apply-on-device marker.
                # Use the same owned job selection as activation diagnostics.
                pending = catalog._entry_job(db, device)
            else:
                pending = db.execute(
                    """SELECT id,owner,state FROM import_jobs WHERE owner=?
                       ORDER BY created DESC,rowid DESC LIMIT 1""", (owner,),
                ).fetchone()
        wanted = pending['owner'] if pending else owner
        counts = {}
        retained_revision = None
        if pending and pending['state'] == 'failed' and wanted == owner:
            refresh = db.execute('SELECT revision FROM catalog_import_refresh WHERE job=?',
                                 (pending['id'],)).fetchone()
            retained_revision = refresh['revision'] if refresh else None
        if active and active['mode'] == 'm3u' and (
                for_fallback or not pending or pending['state'] == 'ready' or active['id'] == retained_revision):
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
            if for_fallback and sum(counts[key] for key in ('live','movies','series')) != active['count']:
                counts = {}
        elif active and active['mode'] == 'xtream' and for_fallback:
            # Same SQLite read snapshot as the active owner/revision, without
            # starting a provider request or trusting a client identifier.
            snapshot = lookup_summary(lambda: nullcontext(db), owner, active['id'])
            if snapshot:
                counts = dict(snapshot['counts'], movies=snapshot['counts'].get('movie',0),
                              categories=sum(map(len,snapshot['categories'].values())))
        return wanted, active, dict(pending) if pending else None, counts


def _storage_fallback(catalog, device, *, job_id=None, boot=False):
    try:
        owner, active, pending, counts = _selected_status(catalog, device, for_fallback=True)
    except (sqlite3.Error,OSError):
        return {}  # an unreadable snapshot cannot grant fallback
    if not owner or not active or (job_id and (not pending or pending['id'] != job_id)):
        return {}
    counts = _safe_counts(counts)
    if set(counts) != {'live','movies','series','categories'} or not any(counts.values()):
        return {}
    result = dict(fallback_revision=active['id'], fallback_counts=counts)
    if boot and pending and pending['state'] in ('queued','running','failed'):
        result['background_pending'] = True
    return result


def catalog_sync(catalog, device, *, start=False, refresh=False, cache_first=False, known_revision=None, _selection_retry=False):
    if cache_first and start and not refresh:
        # A pending import can target another list. Use the *selected*
        # published snapshot, not the pending job's owner or target ID.
        # Read selection, revision and completeness in one transaction.
        cached = _storage_fallback(catalog, device, boot=True)
        if cached:
            result = status_payload(None, revision=cached['fallback_revision'], counts=cached['fallback_counts'], known_revision=known_revision)
            if cached.get('background_pending'):
                result['previous_catalog_in_use'] = True
            return result
    if start:
        delay = catalog.unqueued_storage_delay(device)
        if delay:
            return status_payload({'state':'failed','error_code':'storage','retry_after_seconds':delay},
                                  **_storage_fallback(catalog,device))
    owner, active, found, counts = _selected_status(catalog, device)
    if owner is None:
        return status_payload(None)
    revision = active['id'] if active else None
    job = None
    if found:
        job = catalog.status(owner, found['id'], progress_detail=True)
        if not job:
            # The list may have just been deleted or replaced: don't pin a
            # vanished job in a synthetic 'connecting' state.
            return (status_payload(None) if _selection_retry else
                    catalog_sync(catalog, device, _selection_retry=True))
    if job and job['state'] == 'ready' and job.get('active_revision') != revision:
        # Publication may commit after _selected_status has read its snapshot.
        # A named-list apply may also have changed the selected owner. Never
        # report the old revision from that snapshot as the newly ready one.
        # Re-read the current selection and published counts together; bounded
        # retry prevents perpetual recursion on a rapidly changing playlist.
        if not _selection_retry:
            return catalog_sync(catalog, device, known_revision=known_revision, _selection_retry=True)
        return status_payload({'state':'running','phase':'finalizing'})
    if job and job['state'] == 'failed':
        quota=job.get('error_code') in ('storage','catalog_capacity')
        def failed():
            fallback=_storage_fallback(catalog,device,job_id=job['id']) if quota else {}
            return status_payload(job,revision=revision,**fallback)
        if start and not refresh and revision and job.get('error_code') == 'upstream_429' and (
                job.get('refresh_revision') == job.get('active_revision') == revision):
            # A new TV boot may reuse the still-published index for exactly
            # this unchanged source. The refresh flow still sees its failure,
            # and a pending different source cannot masquerade as a refresh.
            if active['mode'] == 'm3u':
                return status_payload(None, revision=revision, counts=counts, known_revision=known_revision)
            if active['mode'] == 'xtream':
                existing = catalog.direct.snapshot_summary(owner, revision)
                if existing:
                    return status_payload(None, revision=revision, known_revision=known_revision, counts=dict(
                        existing['counts'], movies=existing['counts'].get('movie',0),
                        categories=sum(map(len,existing['categories'].values()))))
        # In particular, a published Xtream snapshot must not permit a
        # refresh click to requeue a just-rate-limited synchronization.
        if job.get('retry_after_seconds'):
            return failed()
        if start and refresh and job.get('retry_managed_available'):
            try:
                catalog.retry_managed_import(owner, job['id'])
            except ValueError:
                _, _, latest, _ = _selected_status(catalog, device)
                if not latest or latest['state'] not in ('queued', 'running'):
                    return failed()
            return catalog_sync(catalog, device)
        if (start and refresh and job.get('error_code') == 'storage'
                and catalog.can_refresh_recovered_storage(owner, job['id'], revision)):
            # The sealed retry may have expired during a capacity incident.
            # Rebuild the request only from the exact still-published source.
            try:
                catalog.refresh_selected(device, expected_owner=owner, expected_revision=revision)
            except ValueError:
                _, _, latest, _ = _selected_status(catalog, device)
                if not latest or latest['state'] not in ('queued', 'running'):
                    return failed()
            return catalog_sync(catalog, device)
        if quota:
            return failed()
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
        result = status_payload({'id': job['id'], 'state': 'ready', 'active_revision': revision,
                               'counts': job.get('counts') or counts}, known_revision=known_revision)
        # Próximas aberturas: revisão velha atualiza em fundo sem travar.
        if start and not refresh and catalog.maybe_background_refresh(device, owner, revision):
            result['background_pending'] = True
            result['previous_catalog_in_use'] = True
        return result
    result = status_payload(None, revision=revision, counts=counts, known_revision=known_revision)
    if start and not refresh and revision and catalog.maybe_background_refresh(device, owner, revision):
        result['background_pending'] = True
        result['previous_catalog_in_use'] = True
    return result


def sync_post(handler, path, body, connect, catalog, financial_blocked, digest):
    import re
    import time

    headers = {'Cache-Control': 'no-store'}
    if catalog is None:
        return handler.send(503, {'error': 'Catálogo indisponível'}, headers=headers)
    if not isinstance(body, dict) or not set(body) <= {'token', 'refresh', 'cache_first', 'playlist_rev'}:
        return handler.send(400, {'error': 'Dados de sincronização inválidos'}, headers=headers)
    token = body.get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return handler.send(401, {'error': 'Dispositivo não registrado'}, headers=headers)
    now = int(time.time())
    with connect() as db:
        current = db.execute(
            """SELECT d.code,d.expires,d.blocked,COALESCE(m.archived,0) AS archived
               FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE """+sub_devices.TOKEN_MATCH_D,
            (digest(token),digest(token)),
        ).fetchone()
        if not current:
            return handler.send(401, {'error': 'Dispositivo não registrado'}, headers=headers)
        code = current['code']
        if current['blocked'] or current['archived'] or current['expires'] <= now or financial_blocked(db, code, now):
            return handler.send(403, {'error': 'Dispositivo sem licença ativa'}, headers=headers)
    start = path.endswith('/start')
    refresh = start and body.get('refresh') is True
    with connect() as db:
        if sub_devices.by_tokenhash(db,digest(token)):
            refresh=False
    handler.require_api_rate('sync',code)
    if refresh:
        handler.require_api_rate('sync_refresh')
        handler.require_api_rate('sync_refresh',code)
    try:
        known = body.get('playlist_rev')
        known = known if isinstance(known, str) and 0 < len(known) <= 128 else None
        return handler.send(200, catalog_sync(catalog, code, start=start, refresh=refresh, cache_first=body.get('cache_first') is True, known_revision=known), headers=headers)
    except Exception as error:
        if is_catalog_storage_pressure(error):
            delay=catalog.unqueued_storage_delay(code,failure=True)
            return handler.send(200,status_payload({'state':'failed','error_code':'storage','retry_after_seconds':delay},
                **_storage_fallback(catalog,code)),headers=headers)
        if isinstance(error,ValueError):
            return handler.send(200, status_payload({'state': 'failed'}), headers=headers)
        raise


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

    indexed = snapshot.get('categories', {}).get(kind, {}) if snapshot else {}
    return [dict(row, cat_key=catalog_category_key(owner, revision, kind, row['id']),
                 display_name=row['name'], count=indexed[row['id']]['count'])
            if row['id'] in indexed else row for row in rows]
