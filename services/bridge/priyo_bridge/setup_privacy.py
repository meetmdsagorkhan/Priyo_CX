"""Setup — Privacy & security (Increment 26, GAP-MAP §16k).

Data subject requests (intake + workflow), read-receipt settings,
audit-log admin view, attachments control, trusted domains, email
recipients, PII anonymization and the global allowlist/blocklist.

Already HAVE elsewhere — not rebuilt, linked instead:
* Masking & redaction: admin_security.py GET/PUT /masking-policy.
* SSO / MFA / session policy: admin_security.py (Priyo is ahead of
  Zoho here). The frontend links to those pages, this module does not
  duplicate their endpoints.
* Audit-log tamper verification: admin_security.py GET /audit-log/verify.
* Erasure execution: privacy.py erasure-requests (bridge-held data,
  dual-approved). A DSR of type ``erasure`` links to that request id;
  this module manages the request, it does not re-implement erasure.
* Per-customer export: privacy.py GET /export/{customer_id}.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import (
    DOMAIN_RE, create_named, days_until, get_named, get_singleton,
    list_kind, put_singleton, soft_delete, update_named, utcnow_iso,
)
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/setup/privacy')

DSR_TYPES = {'access', 'rectification', 'portability', 'erasure'}
DSR_STATUSES = {'received', 'in_review', 'approved', 'executed', 'rejected'}
DSR_TRANSITIONS = {
    'received': {'in_review', 'rejected'},
    'in_review': {'approved', 'rejected'},
    'approved': {'executed', 'rejected'},
    'executed': set(),
    'rejected': set(),
}


class DsrPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    type: str = Field(pattern='^(access|rectification|portability|erasure)$')
    customer_id: int = Field(gt=0, strict=True)
    requested_by: str = Field(min_length=2, max_length=120)
    reason: str = Field(min_length=5, max_length=500)
    linked_erasure_request_id: str = Field(default='', max_length=32)


class AttachmentsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    max_size_mb: int = Field(default=10, ge=1, le=100, strict=True)
    allowed_extensions: list[str] = Field(default_factory=list, max_length=100)
    blocked_extensions: list[str] = Field(default_factory=list, max_length=100)
    scan_required: bool = True
    quarantine_on_fail: bool = True


class TrustedDomainPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    domain: str = Field(min_length=3, max_length=253)
    purpose: str = Field(default='widget', pattern='^(widget|portal|api)$')
    active: bool = True


class EmailRecipientPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    pattern: str = Field(min_length=3, max_length=253)
    list: str = Field(default='allow', pattern='^(allow|block)$')
    scope: str = Field(default='outbound', pattern='^(outbound|inbound)$')
    reason: str = Field(default='', max_length=300)
    active: bool = True


class AnonymizationPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    fields: list[str] = Field(default_factory=list, max_length=50)
    method: str = Field(default='mask', pattern='^(mask|hash|delete)$')
    apply_to_backups: bool = False


class AllowBlockPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    type: str = Field(default='block', pattern='^(allow|block)$')
    kind: str = Field(default='email', pattern='^(email|domain|ip|user)$')
    value: str = Field(min_length=2, max_length=253)
    reason: str = Field(default='', max_length=300)
    active: bool = True


class ReadReceiptsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    email: bool = True
    whatsapp: bool = True
    messenger: bool = False
    sms: bool = False
    show_in_timeline: bool = True


# --- Data subject requests ---------------------------------------------------

@router.get('/dsr')
def list_dsr(request: Request, group_id: int = Query(gt=0),
             status: str = Query(default=''), user=Depends(identity)):
    user.group(group_id)
    if status and status not in DSR_STATUSES:
        raise HTTPException(422, 'Unknown DSR status.')
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_dsr', group_id)
    if status:
        items = [i for i in items if (i['data'] or {}).get('status') == status]
    return {'items': items}


@router.post('/dsr', status_code=201, dependencies=[Depends(mutation)])
def create_dsr(payload: DsrPayload, request: Request, user=Depends(manager)):
    """Intake a data subject request. Due 30 days after receipt.

    Erasure requests link to the privacy module's erasure request
    (POST /cx/desk/privacy/erasure-requests) — create that first and
    pass its id as linked_erasure_request_id.
    """
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        if payload.linked_erasure_request_id:
            linked = db.get(WorkspaceRecord, payload.linked_erasure_request_id)
            if linked is None or linked.kind != 'erasure_requests':
                raise HTTPException(422, 'The linked erasure request does not exist.')
        data = payload.model_dump(exclude={'group_id'})
        created = utcnow()
        data.update({'status': 'received', 'created_at': timestamp(created).isoformat(),
                     'due_at': timestamp(created + timedelta(days=30)).isoformat()})
        return create_named(db, 'setup_dsr', payload.group_id, user,
                            f"{payload.type}-{payload.customer_id}-{timestamp(created).strftime('%Y%m%d%H%M%S')}",
                            data, 'setup.dsr_created', unique_name=False)


class DsrTransitionPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    status: str = Field(pattern='^(received|in_review|approved|executed|rejected)$')
    note: str = Field(default='', max_length=500)


@router.post('/dsr/{dsr_id}/transition', dependencies=[Depends(mutation)])
def transition_dsr(dsr_id: str, payload: DsrTransitionPayload, request: Request, user=Depends(manager)):
    group_id = payload.group_id
    status = payload.status
    note = payload.note
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_dsr', dsr_id, group_id, user)
        current = (row.data or {}).get('status', 'received')
        if status not in DSR_TRANSITIONS.get(current, set()):
            raise HTTPException(409, f'Cannot move a DSR from {current} to {status}.')
        if status == 'executed' and (row.data or {}).get('type') == 'erasure':
            linked_id = (row.data or {}).get('linked_erasure_request_id')
            if not linked_id:
                raise HTTPException(409, 'Link the privacy-module erasure request before marking executed.')
            linked = db.get(WorkspaceRecord, linked_id)
            if linked is None or (linked.data or {}).get('status') != 'executed':
                raise HTTPException(409, 'The linked erasure request has not executed yet.')
        data = dict(row.data or {})
        data['status'] = status
        data['last_note'] = note
        data['days_left'] = days_until(data['due_at'][:10]) if data.get('due_at') else None
        return update_named(db, 'setup_dsr', dsr_id, group_id, user, data, 'setup.dsr_transitioned')


@router.post('/dsr/{dsr_id}/delete', dependencies=[Depends(mutation)])
def delete_dsr(dsr_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_dsr', dsr_id, group_id, user, 'setup.dsr_deleted')


# --- Read receipts ------------------------------------------------------------

@router.get('/read-receipts')
def get_read_receipts(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_read_receipts', group_id)
    return saved['data'] if saved else {
        'email': True, 'whatsapp': True, 'messenger': False, 'sms': False,
        'show_in_timeline': True,
        'note': 'Delivery/read status is reconciled per message (delivery.py) and shown in the ticket timeline.'}


@router.put('/read-receipts', dependencies=[Depends(mutation)])
def put_read_receipts(payload: ReadReceiptsPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_read_receipts', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.read_receipts_updated')
    return saved['data']


# --- Audit log (admin view; verification lives in admin_security) ---------------

PRESENCE_ACTIONS = ('agent.status_auto_away', 'agent.status_back',
                    'agent.status_set', 'chat.presence_set')
AUDIT_LABELS = {
    'agent.status_auto_away': 'Went away (automatic)',
    'agent.status_back': 'Came back from away',
    'agent.status_set': 'Changed status',
    'chat.presence_set': 'Changed chat availability',
    'schedule.ran': 'Automation schedule ran',
    'sla_policy.created': 'SLA policy created',
}


def audit_label(action):
    if action in AUDIT_LABELS:
        return AUDIT_LABELS[action]
    words = action.replace('.', ' ').replace('_', ' ').strip()
    return words[:1].upper() + words[1:] if words else 'Change'


def _audit_query(user, group_id, action, actor_id, q, since, until, include_presence):
    """Audit rows scoped to departments the manager can read.

    Rows join their workspace record for the department; a manager of
    one department never sees another department's audit trail.
    Records already erased keep no row here (the erasure audit row
    itself lives on the erasure request record, in its department).
    """
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if group_id not in readable:
        raise HTTPException(403, 'You do not have access to this support group.')
    query = (select(WorkspaceAudit)
             .join(WorkspaceRecord, WorkspaceRecord.id == WorkspaceAudit.record_id)
             .where(WorkspaceRecord.group_id.in_(readable))
             .order_by(WorkspaceAudit.created_at.desc(), WorkspaceAudit.id.desc()))
    from .like_escape import like_contains
    if action:
        query = query.where(WorkspaceAudit.action.like(like_contains(action), escape='\\'))
    elif not include_presence:
        query = query.where(WorkspaceAudit.action.notin_(PRESENCE_ACTIONS))
    if actor_id is not None:
        query = query.where(WorkspaceAudit.actor_id == actor_id)
    if q:
        query = query.where(WorkspaceAudit.action.like(like_contains(q), escape='\\')
                            | WorkspaceAudit.record_id.like(like_contains(q), escape='\\'))
    if since:
        query = query.where(WorkspaceAudit.created_at >= since)
    if until:
        query = query.where(WorkspaceAudit.created_at <= until)
    return query


def _audit_item(r):
    return {'id': r.id, 'action': r.action, 'label': audit_label(r.action),
            'category': 'presence' if r.action in PRESENCE_ACTIONS else 'change',
            'actor_id': r.actor_id, 'record_id': r.record_id,
            'created_at': timestamp(r.created_at)}


@router.get('/audit-log')
def privacy_audit_log(request: Request, group_id: int = Query(gt=0),
                      action: str = Query(default='', max_length=60),
                      actor_id: int | None = None,
                      q: str = Query(default='', max_length=80),
                      since: str = Query(default='', max_length=40),
                      until: str = Query(default='', max_length=40),
                      include_presence: bool = False,
                      limit: int = Query(default=30, ge=1, le=100),
                      offset: int = Query(default=0, ge=0, le=100000),
                      user=Depends(manager)):
    """Human-readable audit entries for departments you can read.

    Filter by action text, actor_id, free text q, since/until
    (ISO dates); page with limit/offset. Presence noise is collapsed
    out unless include_presence=true (D45).
    """
    from datetime import datetime, timezone
    def parse(value):
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            raise HTTPException(422, 'Use ISO dates for since/until.') from None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    query = _audit_query(user, group_id, action, actor_id, q, parse(since), parse(until), include_presence)
    with request.app.state.sessions() as db:
        from sqlalchemy import func
        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = list(db.scalars(query.limit(limit).offset(offset)))
    return {'items': [_audit_item(r) for r in rows], 'total': total,
            'limit': limit, 'offset': offset,
            'verify': 'GET /cx/desk/admin/audit-log/verify (tamper-evident chain verification)'}


@router.get('/audit-log/export')
def privacy_audit_log_export(request: Request, group_id: int = Query(gt=0),
                             format: str = Query(default='csv', pattern='^(csv|json)$'),
                             action: str = Query(default='', max_length=60),
                             actor_id: int | None = None,
                             q: str = Query(default='', max_length=80),
                             include_presence: bool = False,
                             user=Depends(manager)):
    """Export the filtered audit trail (manager only, max 5000 rows)."""
    query = _audit_query(user, group_id, action, actor_id, q, None, None, include_presence)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(query.limit(5000)))
    items = [_audit_item(r) for r in rows]
    if format == 'json':
        return {'items': items, 'count': len(items)}
    import csv as csv_module
    import io
    from fastapi import Response
    buffer = io.StringIO()
    writer = csv_module.writer(buffer)
    from .csv_safe import safe_csv_row
    writer.writerow(['id', 'action', 'label', 'actor_id', 'record_id', 'created_at'])
    for item in items:
        writer.writerow(safe_csv_row([item['id'], item['action'], item['label'], item['actor_id'],
                                      item['record_id'], item['created_at']]))
    return Response(content=buffer.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="priyo-audit-log.csv"'})


@router.get('/usage-alerts')
def usage_alerts(request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceAudit)
            .where(WorkspaceAudit.action.like('%limit%'))
            .order_by(WorkspaceAudit.created_at.desc()).limit(20)))
    return {'items': [{'id': r.id, 'action': r.action, 'created_at': timestamp(r.created_at)}
                      for r in rows],
            'thresholds': {'api_daily_credits': 5000, 'alert_levels': [1, 2]},
            'note': 'API usage metering itself is not built (see developer space). '
                    'This page lists limit-related audit entries only.'}


# --- Attachments control ---------------------------------------------------------

@router.get('/attachments-control')
def get_attachments_control(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_attachments_control', group_id)
    return saved['data'] if saved else {
        'max_size_mb': 10, 'allowed_extensions': [], 'blocked_extensions': ['exe', 'bat', 'scr'],
        'scan_required': True, 'quarantine_on_fail': True,
        'note': 'Scanning is enforced by the ingress scan gate. This policy is the admin '
                'record; the gate does not read it yet — wiring it is a follow-up.'}


@router.put('/attachments-control', dependencies=[Depends(mutation)])
def put_attachments_control(payload: AttachmentsPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    clean = lambda values: sorted({v.strip().lower().lstrip('.') for v in values if v.strip()})
    allowed, blocked = clean(payload.allowed_extensions), clean(payload.blocked_extensions)
    if set(allowed) & set(blocked):
        raise HTTPException(422, 'An extension cannot be both allowed and blocked.')
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['allowed_extensions'] = allowed
        data['blocked_extensions'] = blocked
        saved = put_singleton(db, 'setup_attachments_control', payload.group_id, user,
                              data, 'setup.attachments_control_updated')
    return saved['data']


# --- Trusted domains --------------------------------------------------------------

@router.get('/trusted-domains')
def list_trusted_domains(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_trusted_domains', group_id)}


@router.post('/trusted-domains', status_code=201, dependencies=[Depends(mutation)])
def create_trusted_domain(payload: TrustedDomainPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if not DOMAIN_RE.fullmatch(payload.domain):
        raise HTTPException(422, 'Use a valid domain (e.g. support.priyo.com).')
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_trusted_domains', payload.group_id, user, payload.domain,
                            payload.model_dump(exclude={'group_id'}), 'setup.trusted_domain_created')


@router.post('/trusted-domains/{domain_id}/delete', dependencies=[Depends(mutation)])
def delete_trusted_domain(domain_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_trusted_domains', domain_id, group_id, user, 'setup.trusted_domain_deleted')


# --- Email recipients ----------------------------------------------------------------

@router.get('/email-recipients')
def list_email_recipients(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_email_recipients', group_id)}


@router.post('/email-recipients', status_code=201, dependencies=[Depends(mutation)])
def create_email_recipient(payload: EmailRecipientPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    pattern = payload.pattern.strip()
    if '@' in pattern:
        if pattern.startswith('@'):
            domain = pattern[1:]
            if not DOMAIN_RE.fullmatch(domain):
                raise HTTPException(422, 'Use a valid email address or @domain.')
        elif '@' not in pattern[1:] and '.' in pattern.split('@', 1)[1]:
            pass
        else:
            raise HTTPException(422, 'Use a valid email address or @domain.')
    elif not DOMAIN_RE.fullmatch(pattern):
        raise HTTPException(422, 'Use a valid email address, @domain or domain.')
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['pattern'] = pattern
        return create_named(db, 'setup_email_recipients', payload.group_id, user, pattern,
                            data, 'setup.email_recipient_created')


@router.post('/email-recipients/{recipient_id}/delete', dependencies=[Depends(mutation)])
def delete_email_recipient(recipient_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_email_recipients', recipient_id, group_id, user, 'setup.email_recipient_deleted')


# --- PII anonymization ------------------------------------------------------------------

@router.get('/anonymization')
def get_anonymization(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_anonymization', group_id)
        jobs = list_kind(db, 'setup_anonymization_jobs', group_id)
    policy = saved['data'] if saved else {'fields': [], 'method': 'mask', 'apply_to_backups': False}
    return {'policy': policy, 'jobs': jobs,
            'note': 'Anonymization runs per customer through the erasure flow (privacy.py). '
                    'Priyo Helpdesk records still need a native admin.'}


@router.put('/anonymization', dependencies=[Depends(mutation)])
def put_anonymization(payload: AnonymizationPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_anonymization', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.anonymization_updated')
    return saved['data']


class AnonymizationJobPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    customer_ids: list[int] = Field(min_length=1, max_length=100)


@router.post('/anonymization/jobs', status_code=201, dependencies=[Depends(mutation)])
def create_anonymization_job(payload: AnonymizationJobPayload, request: Request, user=Depends(manager)):
    """Record a bulk-anonymize job. The job is a work list, not an
    execution: each customer is anonymized through the erasure flow
    and the job is updated per customer by the operator."""
    group_id = payload.group_id
    user.group(group_id, write=True)
    ids = sorted({cid for cid in payload.customer_ids if isinstance(cid, int) and cid > 0})
    if not ids:
        raise HTTPException(422, 'Give 1–100 customer ids.')
    with request.app.state.sessions.begin() as db:
        data = {'customer_ids': ids, 'status': 'recorded', 'done': [], 'failed': [],
                'created_at': utcnow_iso()}
        return create_named(db, 'setup_anonymization_jobs', group_id, user,
                            f"anonymize-{len(ids)}-{timestamp(utcnow()).strftime('%Y%m%d%H%M%S')}",
                            data, 'setup.anonymization_job_created', unique_name=False)


# --- Allowlist / blocklist ----------------------------------------------------------------

@router.get('/allow-block')
def list_allow_block(request: Request, group_id: int = Query(gt=0),
                     type: str = Query(default=''), user=Depends(identity)):
    user.group(group_id)
    if type and type not in ('allow', 'block'):
        raise HTTPException(422, 'type must be allow or block.')
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_allow_block', group_id)
    if type:
        items = [i for i in items if (i['data'] or {}).get('type') == type]
    return {'items': items}


@router.post('/allow-block', status_code=201, dependencies=[Depends(mutation)])
def create_allow_block(payload: AllowBlockPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    value = payload.value.strip()
    if payload.kind == 'domain' and not DOMAIN_RE.fullmatch(value):
        raise HTTPException(422, 'Use a valid domain.')
    if payload.kind == 'email' and ('@' not in value or '.' not in value.split('@', 1)[1]):
        raise HTTPException(422, 'Use a valid email address.')
    if payload.kind == 'ip':
        import ipaddress
        try:
            ipaddress.ip_address(value)
        except ValueError:
            raise HTTPException(422, 'Use a valid IP address.')
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['value'] = value
        return create_named(db, 'setup_allow_block', payload.group_id, user,
                            f"{payload.type}:{payload.kind}:{value}", data,
                            'setup.allow_block_created')


@router.post('/allow-block/{entry_id}/delete', dependencies=[Depends(mutation)])
def delete_allow_block(entry_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_allow_block', entry_id, group_id, user, 'setup.allow_block_deleted')
