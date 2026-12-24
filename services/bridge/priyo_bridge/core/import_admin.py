"""Setup › Import for the local core: copy Zendesk history in (administrators only).

* ``GET  /cx/core/imports``                 the Zendesk source (one), its settings and progress
* ``PUT  /cx/core/imports/zendesk``         save address, sign-in email, API token and choices
* ``POST /cx/core/imports/{id}/check``      sign in to Zendesk (read-only) and list its groups
* ``POST /cx/core/imports/{id}/start``      start, resume or catch up now
* ``POST /cx/core/imports/{id}/pause``
* ``POST /cx/core/imports/{id}/retry``      try failed tickets again
* ``GET  /cx/core/imports/{id}/failures``   tickets that could not be imported, with the reason

Answers 404 unless BRIDGE_CORE_BACKEND=local. The API token goes in once, is stored encrypted and is never
returned. Nothing here writes to Zendesk or contacts a customer; the worker does the importing.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
from ..native import mutation
from . import zendesk
from .mail_admin import _admin, _key
from .models import CoreImportLink, CoreImportSource

router = APIRouter(prefix='/cx/core/imports')


class ZendeskIn(BaseModel):
    model_config = {'extra': 'forbid'}
    url: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    token: str | None = Field(default=None, max_length=200)  # None or '' keeps the stored one
    start_date: str | None = Field(default=None, max_length=10)
    default_group_id: int | None = None
    group_map: dict[str, int | None] | None = None
    private_notes: bool | None = None
    attachments: bool | None = None
    follow_changes: bool | None = None
    follow_minutes: int | None = None


def _source(db, source_id):
    source = db.get(CoreImportSource, source_id)
    if source is None:
        raise HTTPException(404, 'Not found')
    return source


def _zendesk(db):
    return db.scalars(select(CoreImportSource).where(CoreImportSource.kind == 'zendesk').order_by(CoreImportSource.id)).first()


@router.get('')
def imports(request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        source = _zendesk(db)
        return {'zendesk': zendesk.source_json(db, source) if source else None, 'secret_key_configured': bool(_key(config))}


@router.put('/zendesk', dependencies=[Depends(mutation)])
def save_zendesk(body: ZendeskIn, request: Request):
    config = _admin(request)
    key = _key(config)
    if body.token and not key:
        raise HTTPException(409, 'This server has no secret key (BRIDGE_CORE_SECRET_KEY), so the API token cannot be stored.')
    with request.app.state.sessions() as db:
        source = _zendesk(db)
        if source is None:
            source = CoreImportSource(kind='zendesk', name='Zendesk', settings={}, cursors={}, counts={}, last_check={})
            db.add(source)
        if source.state == 'running' and source.locked_until is not None:
            raise HTTPException(409, 'Pause the import before changing its settings.')
        changes = body.model_dump(exclude_none=True, exclude={'token'})
        try:
            settings = zendesk.clean_settings(db, changes, source.settings)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        started = source.id is not None and db.scalars(select(CoreImportLink.id).where(CoreImportLink.source_id == source.id)
                                                       .limit(1)).first() is not None
        if started and settings.get('url') != (source.settings or {}).get('url'):
            raise HTTPException(409, 'This import has already copied records from another Zendesk address. It cannot be pointed elsewhere.')
        if started and settings.get('start_date') != (source.settings or {}).get('start_date'):
            raise HTTPException(409, 'The start date cannot change after the import has begun.')
        source.settings = settings
        if body.token:
            zendesk.set_token(source, key, body.token.strip())
            source.last_check = {}
        source.updated_at = utcnow()
        db.commit()
        return zendesk.source_json(db, source)


@router.post('/{source_id}/check', dependencies=[Depends(mutation)])
def check(source_id: int, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        if not (source.settings or {}).get('url') or not (source.settings or {}).get('email') or not source.secret:
            raise HTTPException(422, 'Enter the Zendesk address, sign-in email and API token first.')
        try:
            result = zendesk.check(db, source, _key(config))
        except zendesk.ImportError_ as error:
            result = {'ok': False, 'error': str(error), 'checked_at': zendesk._iso(utcnow())}
        except Exception:
            result = {'ok': False, 'error': 'The saved API token cannot be read with this server\'s key. Enter it again.',
                      'checked_at': zendesk._iso(utcnow())}
        source.last_check = result
        db.commit()
        return result


@router.post('/{source_id}/start', dependencies=[Depends(mutation)])
def start(source_id: int, request: Request):
    config = _admin(request)
    if not _key(config):
        raise HTTPException(409, 'This server has no secret key (BRIDGE_CORE_SECRET_KEY).')
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        gaps = zendesk.missing(source)
        if gaps:
            raise HTTPException(422, 'Enter these first: ' + ', '.join(gaps) + '.')
        if not (source.last_check or {}).get('ok'):
            raise HTTPException(422, 'Check the connection first.')
        if source.state != 'running':
            if source.state in ('done', 'failed', 'draft'):
                source.phase = 'organizations'
                cursors = dict(source.cursors or {})
                cursors.pop('tickets_end', None)
                source.cursors = cursors
            source.state = 'running'
            source.started_at = source.started_at or utcnow()
        source.next_run_at = None
        source.last_error = ''
        source.updated_at = utcnow()
        db.commit()
        return zendesk.source_json(db, source)


@router.post('/{source_id}/pause', dependencies=[Depends(mutation)])
def pause(source_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        if source.state == 'running' or source.state == 'done':
            # 'done' with catch-up on: pausing stops looking for changes too.
            source.state = 'paused'
            source.next_run_at = None
            source.updated_at = utcnow()
            db.commit()
        return zendesk.source_json(db, source)


@router.post('/{source_id}/retry', dependencies=[Depends(mutation)])
def retry(source_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        rows = db.scalars(select(CoreImportLink).where(CoreImportLink.source_id == source.id, CoreImportLink.kind == 'ticket',
                                                       CoreImportLink.state == 'failed')).all()
        for link in rows:
            link.state, link.attempts = 'pending', 0
        if rows:
            counts = dict(source.counts or {})
            counts['failed'] = max(0, counts.get('failed', 0) - len(rows))
            source.counts = counts
            if source.state == 'done':  # the export was read to the end; only these tickets are left
                source.state, source.phase, source.next_run_at = 'running', 'tickets', None
                source.cursors = {**(source.cursors or {}), 'tickets_end': True}
            # Paused or stopped: they are picked up when the import is resumed.
        db.commit()
        return {'retrying': len(rows), **zendesk.source_json(db, source)}


@router.get('/{source_id}/failures')
def failures(source_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        rows = db.scalars(select(CoreImportLink).where(CoreImportLink.source_id == source.id, CoreImportLink.state == 'failed')
                          .order_by(CoreImportLink.id).limit(200)).all()
        return {'items': [{'kind': r.kind, 'zendesk_id': r.external_id,
                           'subject': str(((r.detail or {}).get('ticket') or {}).get('subject') or '')[:200],
                           'reason': (r.detail or {}).get('reason', ''), 'attempts': r.attempts} for r in rows]}


class CrispDryRunIn(BaseModel):
    model_config = {'extra': 'forbid'}
    conversations: list[dict] = Field(default_factory=list, max_length=1000)
    people: list[dict] = Field(default_factory=list, max_length=1000)
    users: list[dict] = Field(default_factory=list, max_length=1000)


@router.post('/crisp/dry-run', dependencies=[Depends(mutation)])
def crisp_dry_run(body: CrispDryRunIn, request: Request):
    """Mapping preview for a Crisp export; writes nothing."""
    _admin(request)
    return zendesk.crisp_dry_run(body.model_dump())


@router.post('/{source_id}/dry-run', dependencies=[Depends(mutation)])
def dry_run(source_id: int, request: Request):
    """Mapping preview with reconciling counts; writes nothing anywhere."""
    config = _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        gaps = zendesk.missing(source)
        if gaps:
            raise HTTPException(422, 'Enter these first: ' + ', '.join(gaps) + '.')
        try:
            return zendesk.dry_run(db, source, _key(config))
        except zendesk.ImportError_ as error:
            raise HTTPException(422, str(error)) from None


@router.post('/{source_id}/rollback', dependencies=[Depends(mutation)])
def rollback(source_id: int, request: Request):
    """Remove everything this import created locally (pause first)."""
    _admin(request)
    with request.app.state.sessions() as db:
        source = _source(db, source_id)
        try:
            removed = zendesk.rollback(db, source)
        except zendesk.ImportError_ as error:
            raise HTTPException(409, str(error)) from None
        db.commit()
        return {'removed': removed, **zendesk.source_json(db, source)}

