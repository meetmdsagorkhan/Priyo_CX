"""Privacy operations: audited customer data export, retention, dual-approved erasure.

Erasure scope: bridge-held data (consent, CSAT, community, surveys,
custom objects) AND, on the local core (Wave 3, closing the
bridge-only gap), the core account itself: the customer's tickets
with messages/attachments/events, channel contacts, queued mail to
them, sessions/tokens/credential, and finally the user row — verified
by absence before the request is marked executed. Staff accounts are
refused (deactivate staff instead). On the old Zammad backend the
native identity still needs a native admin and the response says so
(``native_erasure_required: true``); it never claims full erasure
there.
"""
import hashlib
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import delete, func, select, update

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
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'erasure_requests',
                   WorkspaceRecord.group_id.in_(readable or {-1}))
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(200)
        ))
    items = [{'id': r.id, 'group_id': r.group_id, **(r.data or {}),
              'created_at': timestamp(r.created_at)} for r in rows]
    if status:
        items = [i for i in items if i.get('status') == status]
    return {'items': items}


def _erase_core_customer(db, customer_id):
    """Erase the local-core account and everything it owns. Returns counts.

    Refuses staff accounts. Tickets cascade to messages, attachments,
    events and tags; attachment files are removed when nothing else
    references them; messages the customer authored on other people's
    tickets are anonymised (author/sender cleared), not deleted, so a
    shared-organisation thread keeps its shape without naming them.
    """
    from .core.directory import has_permission, permissions_of
    from .core.models import (CoreAttachment, CoreChannelContact, CoreFile, CoreMessage, CoreOutbox,
                              CoreTicket, CoreUser)
    target = db.get(CoreUser, customer_id)
    if target is None:
        return {'core_user': 0, 'core_tickets': 0, 'note': 'No core account existed.'}
    permissions = permissions_of(db, customer_id)
    if has_permission(permissions, 'ticket.agent') or has_permission(permissions, 'admin'):
        raise HTTPException(409, 'This is a staff account. Deactivate it in Setup instead of erasing a customer.')
    email = target.email or ''
    ticket_ids = list(db.scalars(select(CoreTicket.id).where(CoreTicket.customer_id == customer_id)))
    message_ids = list(db.scalars(select(CoreMessage.id).where(CoreMessage.ticket_id.in_(ticket_ids or [-1]))))
    shas = list(db.scalars(select(CoreAttachment.sha256).where(
        CoreAttachment.message_id.in_(message_ids or [-1]))))
    if message_ids:
        db.execute(update(CoreOutbox).where(CoreOutbox.message_id.in_(message_ids)).values(message_id=None))
    if ticket_ids:
        db.execute(update(CoreTicket).where(CoreTicket.merged_into_id.in_(ticket_ids)).values(merged_into_id=None))
        db.execute(update(CoreTicket).where(CoreTicket.deleted_by_id == customer_id).values(deleted_by_id=None))
    # Anonymise authorship outside the customer's own tickets.
    anonymised = db.execute(update(CoreMessage).where(CoreMessage.author_id == customer_id,
                                                      CoreMessage.ticket_id.notin_(ticket_ids or [-1]))
                            .values(author_id=None, sender='')).rowcount or 0
    db.execute(update(CoreTicket).where(CoreTicket.owner_id == customer_id).values(owner_id=1))
    contacts = db.execute(delete(CoreChannelContact).where(CoreChannelContact.user_id == customer_id)).rowcount or 0
    queued_mail = 0
    if email:
        queued_mail = db.execute(delete(CoreOutbox).where(CoreOutbox.recipient == email,
                                                          CoreOutbox.state == 'queued')).rowcount or 0
    for ticket_id in ticket_ids:
        ticket = db.get(CoreTicket, ticket_id)
        if ticket is not None:
            db.delete(ticket)  # cascades messages/attachments/events/tags
    db.flush()
    files_removed = 0
    for sha in set(shas):
        still_used = db.scalar(select(func.count()).select_from(CoreAttachment).where(CoreAttachment.sha256 == sha))
        if not still_used:
            db.execute(delete(CoreFile).where(CoreFile.sha256 == sha))
            files_removed += 1
    db.delete(target)  # cascades credential, sessions, tokens, roles, memberships
    db.flush()
    remaining = {
        'core_user': 1 if db.get(CoreUser, customer_id) is not None else 0,
        'core_tickets': db.scalar(select(func.count()).select_from(CoreTicket)
                                  .where(CoreTicket.customer_id == customer_id)) or 0,
        'channel_contacts': db.scalar(select(func.count()).select_from(CoreChannelContact)
                                      .where(CoreChannelContact.user_id == customer_id)) or 0,
    }
    if any(remaining.values()):
        raise HTTPException(409, f'Core erasure verification failed: {remaining}. Nothing was marked erased.')
    return {'core_user': 1, 'core_tickets': len(ticket_ids), 'core_messages': len(message_ids),
            'attachment_files': files_removed, 'channel_contacts': contacts,
            'queued_mail_removed': queued_mail, 'anonymised_messages': anonymised}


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
        core_erased = None
        if request.app.state.config.core_backend == 'local':
            core_erased = _erase_core_customer(db, customer_id)
        data = dict(row.data or {})
        if core_erased is not None:
            data.update({'status': 'executed', 'executed_by': user.id, 'bridge_erased': erased,
                         'core_erased': core_erased, 'native_erasure_required': False,
                         'native_erasure': 'complete',
                         'native_note': 'Core account, tickets and bridge records erased and verified by absence.'})
        else:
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
            'native_erasure': data.get('native_erasure'), 'core_erased': core_erased,
        })
    return {'id': row.id, **row.data, 'created_at': timestamp(row.created_at)}


class RetentionRun(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    confirm: bool = False


@router.post('/retention/run', dependencies=[Depends(mutation)])
def run_retention(payload: RetentionRun, request: Request, user=Depends(manager)):
    """Apply the department retention policy to closed tickets.

    Dry-run by default: returns how many closed tickets are older
    than the policy. With confirm=true (and no legal hold) those
    tickets are purged with their messages. Local core only.
    """
    user.group(payload.group_id, write=True)
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(409, 'Retention execution needs the local core.')
    rid = hashlib.sha256(f'retention:{payload.group_id}'.encode()).hexdigest()[:32]
    from datetime import timedelta
    from .core.models import CoreTicket
    from .core.tickets import purge_ticket
    with request.app.state.sessions.begin() as db:
        policy_row = db.get(WorkspaceRecord, rid)
        if policy_row is None or policy_row.kind != 'retention_policies':
            raise HTTPException(409, 'Set a retention policy for this department first.')
        policy = policy_row.data or {}
        if policy.get('legal_hold'):
            raise HTTPException(409, 'Legal hold is on for this department; retention cannot delete anything.')
        days = int(policy.get('ticket_retention_days') or 0)
        cutoff = utcnow() - timedelta(days=days)
        due = list(db.scalars(select(CoreTicket.id).where(
            CoreTicket.group_id == payload.group_id, CoreTicket.state == 'closed',
            CoreTicket.updated_at < cutoff).limit(5000)))
        purged = 0
        if payload.confirm:
            for ticket_id in due:
                ticket = db.get(CoreTicket, ticket_id)
                if ticket is not None and ticket.deleted_at is None:
                    ticket.deleted_at = utcnow()  # purge only ever runs from the bin
                    db.flush()
                purge_ticket(db, ticket_id)
                purged += 1
            db.add(Operation(id=secrets.token_hex(16), action='privacy.retention_purged',
                             event_id=f'group:{payload.group_id}'))
    return {'group_id': payload.group_id, 'retention_days': days, 'cutoff': timestamp(cutoff),
            'due': len(due), 'purged': purged, 'dry_run': not payload.confirm}
