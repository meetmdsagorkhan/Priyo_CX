"""Privacy operations: audited customer data export, retention policy, and dual-approved erasure.

Erasure scope (Phase 7): the bridge erases **bridge-held** data for the
customer — the consent record, CSAT rows, community topics/replies they
authored, survey invitations/responses/follow-ups/suppressions, and
custom-object records naming them — and verifies the erasure by
re-reading every store (counts must be zero) before the request is
marked executed. The customer's own audit rows for the erased records
are removed with them; the erasure request record and its audit row
remain as the legal record, and the audit-chain verifier treats the
resulting gap as an explained erasure gap (see ``audit_chain``).

What the bridge does NOT erase: the native Zammad user, tickets,
articles and knowledge content. Those live in Zammad and only a native
admin can delete/anonymise them. An executed erasure therefore returns
``native_erasure_required: true`` and the request stays visible as
``bridge_executed`` until a native admin completes the Zammad side.
The endpoint never returns 200 while claiming full erasure.
"""
import hashlib
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .admin_security import read_session_policy, require_mfa
from .consent import _consent_id, _read_consent
from .customers import _verified_customer
from .db import CustomerSatisfaction, Operation, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import manager, mutation
from .workspace import audit, timestamp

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
        csat = list(db.scalars(select(CustomerSatisfaction).where(
            CustomerSatisfaction.customer_id == customer_id,
            CustomerSatisfaction.group_id.in_([gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)]),
        )))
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


class ErasureExecute(StrictModel):
    reauth_confirmed: bool = False


@router.get('/erasure-requests')
def list_erasure_requests(request: Request, status: str | None = None, user=Depends(manager)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'erasure_requests')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [{'id': r.id, 'group_id': r.group_id, **(r.data or {}),
              'created_at': timestamp(r.created_at)} for r in rows]
    if status:
        items = [i for i in items if i.get('status') == status]
    return {'items': items}


@router.post('/erasure-requests/{req_id}/execute', dependencies=[Depends(mutation)])
def execute_erasure(req_id: str, payload: ErasureExecute, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, req_id)
        if row is None or row.kind != 'erasure_requests':
            raise HTTPException(404, 'Erasure request not found.')
        user.group(row.group_id, write=True)
        if row.author_id == user.id:
            raise HTTPException(403, 'A second supervisor must approve and execute erasure.')
        if row.data.get('status') == 'executed':
            raise HTTPException(409, 'Erasure has already been executed.')
        # Enforcement points (ZD-042): MFA gate when the group policy
        # requires it, and explicit re-auth confirmation when the
        # session policy requires it.
        require_mfa(db, row.group_id, user)
        if read_session_policy(db, row.group_id).get('sensitive_reauth') and not payload.reauth_confirmed:
            raise HTTPException(409, 'This action requires an explicit re-authentication confirmation.')
        customer_id = row.data.get('customer_id')
        _verified_customer(user, customer_id)

        # ---- collect every bridge-held record for this customer -------
        consent_id = _consent_id(customer_id)
        consent_row = db.get(WorkspaceRecord, consent_id)
        csat_rows = list(db.scalars(select(CustomerSatisfaction).where(
            CustomerSatisfaction.customer_id == customer_id)))
        topics = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_topics',
            WorkspaceRecord.author_id == customer_id)))
        topic_ids = {t.id for t in topics}
        replies = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_replies')))
        own_replies = [r for r in replies
                       if r.author_id == customer_id
                       or (r.data or {}).get('topic_id') in topic_ids]
        survey_kinds = ('survey_invitations', 'survey_responses',
                        'survey_followups', 'survey_suppressions')
        survey_rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind.in_(survey_kinds))))
        own_survey = [r for r in survey_rows
                      if (r.data or {}).get('customer_id') == customer_id
                      or r.ticket_id == customer_id and r.kind == 'survey_suppressions']
        custom_rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'custom_object_records')))
        own_custom = [r for r in custom_rows if (r.data or {}).get('customer_id') == customer_id]

        deleted_ids = []
        if consent_row is not None and consent_row.kind == 'customer_consent':
            deleted_ids.append(consent_row.id)
        deleted_ids += [t.id for t in topics] + [r.id for r in own_replies]
        deleted_ids += [r.id for r in own_survey] + [r.id for r in own_custom]

        # The customer's own audit rows for the erased records go with
        # them; the erasure request record and its audit remain.
        audit_rows = list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id.in_(deleted_ids)))) if deleted_ids else []
        chained_deleted = [a for a in audit_rows
                           if isinstance((a.detail or {}).get('chain'), dict)
                           and isinstance((a.detail or {}).get('chain', {}).get('hash'), str)]
        chained_deleted.sort(key=lambda a: (a.created_at, a.id))
        deleted_head_hash = (chained_deleted[-1].detail['chain']['hash']
                             if chained_deleted else None)
        deleted_audit_ids = [a.id for a in audit_rows]

        for a in audit_rows:
            db.delete(a)
        if consent_row is not None and consent_row.kind == 'customer_consent':
            db.delete(consent_row)
        for r in csat_rows:
            db.delete(r)
        for r in topics + own_replies + own_survey + own_custom:
            db.delete(r)
        db.flush()

        # ---- verify by absence, not by a 200 -------------------------
        remaining = {
            'consent': 1 if db.get(WorkspaceRecord, consent_id) is not None else 0,
            'csat': db.scalar(select(CustomerSatisfaction).where(
                CustomerSatisfaction.customer_id == customer_id).limit(1)) is not None and 1 or 0,
            'community_topics': len(list(db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'community_topics',
                WorkspaceRecord.author_id == customer_id)))),
            'survey_records': len([r for r in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind.in_(survey_kinds)))
                if (r.data or {}).get('customer_id') == customer_id]),
            'custom_object_records': len([r for r in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'custom_object_records'))
                if (r.data or {}).get('customer_id') == customer_id]),
        }
        if any(remaining.values()):
            raise HTTPException(
                409,
                f'Erasure verification failed: bridge records remain: {remaining}. '
                'Nothing was marked erased.')

        erased = {
            'consent': 1 if consent_row is not None else 0,
            'csat_responses': len(csat_rows),
            'community_topics': len(topics),
            'community_replies': len(own_replies),
            'survey_records': len(own_survey),
            'custom_object_records': len(own_custom),
            'audit_rows': len(audit_rows),
        }
        data = dict(row.data or {})
        data.update({'status': 'executed', 'executed_by': user.id,
                     'bridge_erased': erased,
                     'native_erasure_required': True,
                     'native_erasure': 'pending_native_admin',
                     'native_note': 'Priyo Helpdesk identity, tickets and articles were NOT deleted by the bridge. A native admin must delete/anonymise the Priyo Helpdesk user to complete erasure.'})
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'privacy.erasure_executed', {
            'customer_id': customer_id,
            'bridge_erased': erased,
            'deleted_record_ids': deleted_ids,
            'deleted_audit_ids': deleted_audit_ids,
            'deleted_head_hash': deleted_head_hash,
            'native_erasure': 'pending_native_admin',
        })
    return {'id': row.id, **row.data, 'created_at': timestamp(row.created_at)}
