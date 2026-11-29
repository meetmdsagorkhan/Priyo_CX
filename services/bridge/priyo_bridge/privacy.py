"""Privacy operations: audited customer data export, retention policy, and dual-approved erasure."""
import hashlib
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, update

from .consent import _read_consent
from .customers import _verified_customer
from .db import CustomerSatisfaction, Operation, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/privacy')


class RetentionPolicy(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    ticket_retention_days: int = Field(ge=30, le=3650, strict=True)
    legal_hold: bool = False


class ErasureRequest(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    customer_id: int = Field(gt=0, strict=True)
    reason: str = Field(min_length=5, max_length=500)


@router.get('/export/{customer_id}')
def export_customer_data(customer_id: int, request: Request, user=Depends(manager)):
    profile = _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        consent = _read_consent(db, customer_id)
        csat = list(db.scalars(select(CustomerSatisfaction).where(CustomerSatisfaction.customer_id == customer_id)))
        topics = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'community_topics', WorkspaceRecord.author_id == customer_id)))
        db.add(Operation(
            id=secrets.token_hex(16),
            action='privacy.exported',
            event_id=f'customer:{customer_id}',
        ))
    return {
        'customer': {'id': profile['id'], 'firstname': profile.get('firstname'), 'lastname': profile.get('lastname'), 'email': profile.get('email')},
        'consent': consent,
        'csat_responses': [{'ticket_id': r.ticket_id, 'rating': r.rating, 'comment': r.comment, 'created_at': timestamp(r.created_at)} for r in csat],
        'community_topics': [{'id': t.id, 'title': (t.data or {}).get('title'), 'created_at': timestamp(t.created_at)} for t in topics],
        'exported_at': timestamp(utcnow()),
    }


@router.put('/retention', dependencies=[Depends(mutation)])
def set_retention(payload: RetentionPolicy, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    rid = hashlib.sha256(f'retention:{payload.group_id}'.encode()).hexdigest()[:32]
    data = payload.model_dump(exclude={'group_id'})
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, rid)
        if row is None:
            row = WorkspaceRecord(id=rid, kind='retention_policies', group_id=payload.group_id, ticket_id=None, author_id=user.id, data=data, created_at=now, updated_at=now)
            db.add(row)
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
    return {'id': rid, 'group_id': payload.group_id, **data}


@router.get('/retention')
def list_retention(request: Request, user=Depends(manager)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'retention_policies', WorkspaceRecord.group_id.in_(readable))))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'updated_at': timestamp(r.updated_at)} for r in rows]}


@router.post('/erasure-requests', status_code=201, dependencies=[Depends(mutation)])
def request_erasure(payload: ErasureRequest, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _verified_customer(user, payload.customer_id)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='erasure_requests',
        group_id=payload.group_id,
        ticket_id=payload.customer_id,
        author_id=user.id,
        data={'customer_id': payload.customer_id, 'reason': payload.reason, 'status': 'pending', 'executed_by': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/erasure-requests/{req_id}/execute', dependencies=[Depends(mutation)])
def execute_erasure(req_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, req_id)
        if row is None or row.kind != 'erasure_requests':
            raise HTTPException(404, 'Erasure request not found.')
        user.group(row.group_id, write=True)
        if row.author_id == user.id:
            raise HTTPException(403, 'A second supervisor must approve and execute erasure.')
        if row.data.get('status') == 'executed':
            raise HTTPException(409, 'Erasure has already been executed.')
        cid = row.data['customer_id']
        db.execute(
            update(CustomerSatisfaction)
            .where(CustomerSatisfaction.customer_id == cid)
            .values(comment='[redacted]')
        )
        data = dict(row.data)
        data['status'] = 'executed'
        data['executed_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='privacy.erasure_executed', detail={'customer_id': cid}))
    return {'id': row.id, 'status': 'executed', 'customer_id': cid}
