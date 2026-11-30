"""Zendesk/Crisp export validation, reconciliation, and integration app governance."""
import hashlib
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class ImportTicket(StrictModel):
    external_id: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=240)
    requester_email: str = Field(min_length=3, max_length=254)
    status: str = Field(min_length=1, max_length=40)
    comment_count: int = Field(ge=0, le=5000)
    attachment_checksums: list[str] = Field(default_factory=list, max_length=50)


class MigrationImportPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    source: Literal['zendesk', 'crisp', 'csv']
    dry_run: bool = True
    records: list[ImportTicket] = Field(min_length=1, max_length=500)


class IntegrationAppPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=100)
    scopes: list[str] = Field(min_length=1, max_length=20)
    enabled: bool = False


@router.post('/migrations/import', status_code=201, dependencies=[Depends(mutation)])
def import_reconciliation(payload: MigrationImportPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if not payload.dry_run:
        raise HTTPException(501, 'Only reconciliation previews are implemented. No records were imported.')
    seen_ids = set()
    duplicates = []
    invalid_emails = []
    total_comments = 0
    total_checksums = 0
    for rec in payload.records:
        if rec.external_id in seen_ids:
            duplicates.append(rec.external_id)
        seen_ids.add(rec.external_id)
        if '@' not in rec.requester_email or '.' not in rec.requester_email.split('@')[-1]:
            invalid_emails.append(rec.external_id)
        total_comments += rec.comment_count
        total_checksums += len(rec.attachment_checksums)

    report = {
        'source': payload.source,
        'dry_run': payload.dry_run,
        'total_records': len(payload.records),
        'unique_records': len(seen_ids),
        'duplicate_ids': duplicates,
        'invalid_email_ids': invalid_emails,
        'total_comments': total_comments,
        'total_attachment_checksums': total_checksums,
        'ready': not duplicates and not invalid_emails,
    }
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='migration_jobs',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=report,
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, **report, 'created_at': timestamp(row.created_at)}


@router.get('/migrations/jobs')
def list_migration_jobs(request: Request, user=Depends(manager)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'migration_jobs', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.get('/integrations/apps')
def list_apps(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'integration_apps', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/integrations/apps', status_code=201, dependencies=[Depends(mutation)])
def register_app(payload: IntegrationAppPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='integration_apps',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/integrations/apps/{app_id}/toggle', dependencies=[Depends(mutation)])
def toggle_app(app_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, app_id)
        if row is None or row.kind != 'integration_apps':
            raise HTTPException(404, 'Integration app not found.')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['enabled'] = not bool(data.get('enabled'))
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='integration.toggled', detail={'enabled': data['enabled']}))
    return {'id': row.id, 'enabled': data['enabled']}
