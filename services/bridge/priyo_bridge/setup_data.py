"""Setup — Data administration (Increment 26, GAP-MAP §16g).

Sandbox, data backup, Zwitch-style migration (import mapping UI;
test-fake data only — no live import writes), bulk action log, bulk
export jobs and the Setup recycle bin.

Honest boundaries, stated on every response that needs one:
* Sandbox is a *request record* — Priyo has no second environment to
  copy data into. Refresh/reset record the request and its status.
* Backup jobs record schedule + verification status. The real bundle
  tooling is scripts/backup_local_core.sh + scripts/verify_backup.py (operator
  runs); the bridge never shells out to them.
* Migration jobs are preview-only. ``migrations.py`` already refuses
  live imports with 501; this module adds the mapping profiles and job
  records around that preview, and never writes imported records.
* Bulk export creates a job manifest, not a file. Per-customer export
  (privacy.py) and report-page CSV already exist; bulk file generation
  for native objects is not built.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import (
    create_named, get_named, get_singleton, list_kind, purge_record,
    put_singleton, restore_record, soft_delete, update_named, utcnow_iso,
)
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/setup/data')

MIGRATION_SOURCES = ['zendesk', 'crisp', 'csv', 'freshdesk', 'zoho_desk']
MIGRATION_OBJECTS = ['tickets', 'contacts', 'accounts', 'articles', 'products',
                     'calls', 'events', 'tasks']
EXPORT_OBJECTS = ['tickets', 'contacts', 'accounts', 'articles', 'customers']


class MappingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    source: str = Field(pattern='^(zendesk|crisp|csv|freshdesk|zoho_desk)$')
    object: str = Field(pattern='^(tickets|contacts|accounts|articles|products|calls|events|tasks)$')
    field_map: dict = Field(default_factory=dict)


class MigrationJobPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    mapping_id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=2, max_length=80)
    source_rows: int = Field(default=0, ge=0, strict=True)


class BackupPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    kind: str = Field(default='full', pattern='^(full|incremental)$')
    frequency: str = Field(default='weekly', pattern='^(daily|weekly|monthly)$')


class ExportJobPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    object: str = Field(pattern='^(tickets|contacts|accounts|articles|customers)$')
    name: str = Field(min_length=2, max_length=80)
    filters: dict = Field(default_factory=dict)


# --- Sandbox ---------------------------------------------------------------

@router.get('/sandbox')
def get_sandbox(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_sandbox', group_id)
    state = saved['data'] if saved else {'status': 'not_created', 'last_refresh': None, 'note': ''}
    return {**state,
            'note': 'Priyo has no second environment. A sandbox request records the ask; '
                    'provisioning a copy of Priyo Helpdesk + bridge data is an operator job, not an in-app action.'}


@router.post('/sandbox/refresh', dependencies=[Depends(mutation)])
def refresh_sandbox(request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_sandbox', group_id, user,
                              {'status': 'refresh_requested', 'last_refresh': utcnow_iso(),
                               'requested_by': user.id},
                              'setup.sandbox_refresh_requested')
    return saved['data']


@router.post('/sandbox/reset', dependencies=[Depends(mutation)])
def reset_sandbox(request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_sandbox', group_id, user,
                              {'status': 'reset_requested', 'last_refresh': utcnow_iso(),
                               'requested_by': user.id},
                              'setup.sandbox_reset_requested')
    return saved['data']


# --- Data backup ------------------------------------------------------------

@router.get('/backups')
def list_backups(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_backups', group_id),
                'tooling': 'scripts/backup_local_core.sh + scripts/verify_backup.py (operator runs; the bridge never shells out)',
                'restore_drill': 'No restore drill has been completed yet — see the drill record below.'}


@router.post('/backups', status_code=201, dependencies=[Depends(mutation)])
def create_backup(payload: BackupPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data.update({'status': 'scheduled', 'last_run': None, 'last_verified': None,
                     'checksum': None})
        return create_named(db, 'setup_backups', payload.group_id, user, payload.name,
                            data, 'setup.backup_created')


class BackupVerifyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    verified: bool = True
    checksum: str = Field(default='', max_length=128)


@router.post('/backups/{backup_id}/verify', dependencies=[Depends(mutation)])
def verify_backup(backup_id: str, payload: BackupVerifyPayload, request: Request, user=Depends(manager)):
    """Record the outcome of an operator-run verify_backup.py pass.

    The bridge records the result; it does not run the script.
    """
    group_id = payload.group_id
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_backups', backup_id, group_id, user)
        data = dict(row.data or {})
        data.update({'last_verified': utcnow_iso(), 'checksum': payload.checksum or None,
                     'status': 'verified' if payload.verified else 'verify_failed'})
        return update_named(db, 'setup_backups', backup_id, group_id, user,
                            data, 'setup.backup_verified')


@router.get('/backups/restore-drill')
def get_restore_drill(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_restore_drill', group_id)
    return saved['data'] if saved else {'status': 'not_run', 'last_run': None,
                                         'outcome': 'No restore drill has been completed.'}


class RestoreDrillPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    outcome: str = Field(default='passed', pattern='^(passed|failed)$')
    notes: str = Field(default='', max_length=1000)


@router.post('/backups/restore-drill', dependencies=[Depends(mutation)])
def record_restore_drill(payload: RestoreDrillPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_restore_drill', payload.group_id, user,
                              {'status': 'run', 'last_run': utcnow_iso(), 'outcome': payload.outcome,
                               'notes': payload.notes, 'recorded_by': user.id},
                              'setup.restore_drill_recorded')
    return saved['data']


# --- Zwitch-style migration --------------------------------------------------

@router.get('/migration/sources')
def migration_sources(user=Depends(identity)):
    return {'sources': MIGRATION_SOURCES, 'objects': MIGRATION_OBJECTS,
            'note': 'Mapping profiles and preview jobs only. Live import is refused (501) '
                    'until a real import writer exists — see migrations.py.'}


@router.get('/migration/mappings')
def list_mappings(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_migration_mappings', group_id)}


@router.post('/migration/mappings', status_code=201, dependencies=[Depends(mutation)])
def create_mapping(payload: MappingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    for source_field, target in payload.field_map.items():
        if not isinstance(target, str) or not target:
            raise HTTPException(422, f'Field map for "{source_field}" must name a Priyo field.')
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_migration_mappings', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.migration_mapping_created')


@router.put('/migration/mappings/{mapping_id}', dependencies=[Depends(mutation)])
def update_mapping(mapping_id: str, payload: MappingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_migration_mappings', mapping_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.migration_mapping_updated')


@router.post('/migration/mappings/{mapping_id}/delete', dependencies=[Depends(mutation)])
def delete_mapping(mapping_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        jobs = [j for j in list_kind(db, 'setup_migration_jobs', group_id)
                if (j['data'] or {}).get('mapping_id') == mapping_id]
        if jobs:
            raise HTTPException(409, 'This mapping is used by a migration job. Delete the job first.')
        return soft_delete(db, 'setup_migration_mappings', mapping_id, group_id, user,
                           'setup.migration_mapping_deleted')


@router.get('/migration/jobs')
def list_migration_jobs(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_migration_jobs', group_id)}


@router.post('/migration/jobs', status_code=201, dependencies=[Depends(mutation)])
def create_migration_job(payload: MigrationJobPayload, request: Request, user=Depends(manager)):
    """Create a preview-only migration job. Nothing is imported.

    The job records the mapping + source row count and stays in
    ``preview`` status. A real import would need the writer that
    migrations.py deliberately refuses with 501 today.
    """
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        mapping = db.get(WorkspaceRecord, payload.mapping_id)
        if mapping is None or mapping.kind != 'setup_migration_mappings' or mapping.group_id != payload.group_id:
            raise HTTPException(422, 'The mapping profile does not exist in this group.')
        data = payload.model_dump(exclude={'group_id'})
        data.update({'status': 'preview', 'imported_rows': 0, 'errors': [],
                     'mapping_name': (mapping.data or {}).get('name')})
        return create_named(db, 'setup_migration_jobs', payload.group_id, user, payload.name,
                            data, 'setup.migration_job_created')


@router.post('/migration/jobs/{job_id}/delete', dependencies=[Depends(mutation)])
def delete_migration_job(job_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_migration_jobs', job_id, group_id, user, 'setup.migration_job_deleted')


# --- Bulk action log ----------------------------------------------------------

@router.get('/bulk-action-log')
def bulk_action_log(request: Request, group_id: int = Query(gt=0),
                    limit: int = Query(default=30, ge=1, le=100), user=Depends(manager)):
    """Every bulk ticket update, from the tamper-evident audit chain.

    Bulk actions themselves live in bulk_actions.py; this is the log
    view Zoho's Setup page is. Only managers see it.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceAudit)
            .where(WorkspaceAudit.action.like('bulk.%'))
            .order_by(WorkspaceAudit.created_at.desc()).limit(limit)))
    return {'items': [{'id': r.id, 'action': r.action, 'actor_id': r.actor_id,
                       'record_id': r.record_id, 'detail': r.detail,
                       'created_at': timestamp(r.created_at)} for r in rows]}


# --- Bulk export jobs ---------------------------------------------------------

@router.get('/exports')
def list_exports(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_export_jobs', group_id),
                'note': 'Job manifests only — bulk file generation for native objects is not built. '
                        'Per-customer export and report-page CSV already exist.'}


@router.post('/exports', status_code=201, dependencies=[Depends(mutation)])
def create_export(payload: ExportJobPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data.update({'status': 'recorded', 'file_ready': False, 'rows': None, 'file_url': None})
        return create_named(db, 'setup_export_jobs', payload.group_id, user, payload.name,
                            data, 'setup.export_job_created')


@router.post('/exports/{export_id}/delete', dependencies=[Depends(mutation)])
def delete_export(export_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_export_jobs', export_id, group_id, user, 'setup.export_job_deleted')


# --- Recycle bin ---------------------------------------------------------------

SETUP_KINDS = {
    'setup_business_hours', 'setup_holiday_lists', 'setup_products', 'setup_teams',
    'setup_roles', 'setup_profiles', 'setup_data_sharing', 'setup_layouts',
    'setup_fields', 'setup_layout_rules', 'setup_validation_rules',
    'setup_field_dependencies', 'setup_custom_tabs', 'setup_notification_rules',
    'setup_skills', 'setup_email_templates', 'setup_ticket_templates',
    'setup_backups', 'setup_migration_mappings', 'setup_migration_jobs',
    'setup_export_jobs',
}


@router.get('/recycle-bin')
def recycle_bin(request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind.in_(SETUP_KINDS), WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.updated_at.desc()).limit(100)))
    items = []
    for row in rows:
        data = dict(row.data or {})
        if not data.get('_deleted'):
            continue
        items.append({'id': row.id, 'kind': row.kind,
                      'name': data.get('name') or data.get('module') or row.id,
                      'deleted_at': data.get('deleted_at'),
                      'updated_at': timestamp(row.updated_at)})
    return {'items': items}


@router.post('/recycle-bin/{record_id}/restore', dependencies=[Depends(mutation)])
def restore_from_bin(record_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, record_id)
        if row is None or row.kind not in SETUP_KINDS or row.group_id != group_id:
            raise HTTPException(404, 'Record not found in the recycle bin.')
        if not (row.data or {}).get('_deleted'):
            raise HTTPException(409, 'This record is not deleted.')
        return restore_record(db, row, user, 'setup.recycle_restored')


@router.post('/recycle-bin/{record_id}/purge', dependencies=[Depends(mutation)])
def purge_from_bin(record_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, record_id)
        if row is None or row.kind not in SETUP_KINDS or row.group_id != group_id:
            raise HTTPException(404, 'Record not found in the recycle bin.')
        if not (row.data or {}).get('_deleted'):
            raise HTTPException(409, 'Only deleted records can be purged.')
        return purge_record(db, row, user, 'setup.recycle_purged')
