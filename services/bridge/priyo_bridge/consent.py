"""Customer communication consent ledger and suppression preferences."""
import hashlib
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from .customers import _verified_customer, creation_access
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import customer_identity, identity, mutation
from .workspace import timestamp
import secrets

router = APIRouter(prefix='/cx')


class ConsentPayload(StrictModel):
    email_updates: bool = True
    whatsapp_updates: bool = False
    sms_updates: bool = False
    proactive_campaigns: bool = False
    suppression_reason: str = Field(default='', max_length=300)


def _consent_id(customer_id: int) -> str:
    return hashlib.sha256(f'consent:{customer_id}'.encode()).hexdigest()[:32]


def _default_consent():
    return {
        'email_updates': True,
        'whatsapp_updates': False,
        'sms_updates': False,
        'proactive_campaigns': False,
        'suppression_reason': '',
    }


def _read_consent(db, customer_id: int):
    row = db.get(WorkspaceRecord, _consent_id(customer_id))
    if row is None:
        return {**_default_consent(), 'updated_at': None}
    return {**_default_consent(), **(row.data or {}), 'updated_at': timestamp(row.updated_at)}


def _save_consent(db, customer_id: int, actor_id: int, payload: ConsentPayload):
    cid = _consent_id(customer_id)
    data = payload.model_dump()
    now = utcnow()
    row = db.get(WorkspaceRecord, cid)
    if row is None:
        row = WorkspaceRecord(
            id=cid,
            kind='customer_consent',
            group_id=1,
            ticket_id=customer_id,
            author_id=actor_id,
            data=data,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
    else:
        row.data = data
        row.updated_at = now
        row.version += 1
    db.add(WorkspaceAudit(
        id=secrets.token_hex(16),
        record_id=cid,
        actor_id=actor_id,
        action='consent.updated',
        detail={'customer_id': customer_id, 'proactive_campaigns': data['proactive_campaigns']},
    ))
    return {**data, 'updated_at': timestamp(now)}


@router.get('/desk/customers/{id}/consent')
def get_staff_consent(id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, id)
    with request.app.state.sessions() as db:
        return _read_consent(db, id)


@router.put('/desk/customers/{id}/consent', dependencies=[Depends(mutation)])
def put_staff_consent(id: int, payload: ConsentPayload, request: Request, user=Depends(identity)):
    creation_access(user)
    _verified_customer(user, id)
    with request.app.state.sessions.begin() as db:
        return _save_consent(db, id, user.id, payload)


@router.get('/portal/consent')
def get_portal_consent(request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _read_consent(db, user.id)


@router.put('/portal/consent', dependencies=[Depends(mutation)])
def put_portal_consent(payload: ConsentPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        return _save_consent(db, user.id, user.id, payload)
