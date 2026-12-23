"""Merge two customers (local core only): ``POST /cx/desk/customers/{id}/merge`` {"into": kept_id, "request_id"}.

The customer in the path is merged INTO the kept one (see ``core/contacts.py`` for what moves). Here the bridge's
own per-customer records follow it:

* consent: if only the merged customer had a record, the kept one takes it; if both had one, the stricter of each
  choice wins (a channel stays allowed only if both allowed it), so a merge never re-subscribes anybody;
* survey suppressions: every active one is added to the kept customer;
* follows and favourites move to the kept customer.

A spam flag is not copied: the agent sees it on the old record and decides. Managers only. A repeated request with
the same ``request_id`` answers with the first result.
"""
import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .consent import _consent_id
from .customers import _verified_customer
from .customer_directory import _flag_id, _tombstone
from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .surveys import _suppression_id
from .workspace import audit

router = APIRouter(prefix='/cx/desk')

CONSENT_CHOICES = ('email_updates', 'whatsapp_updates', 'sms_updates', 'proactive_campaigns')


class MergePayload(StrictModel):
    into: int = Field(gt=0, strict=True)
    request_id: UUID


def _record(db, row_id, kind, customer_id, author_id, data):
    now = utcnow()
    row = WorkspaceRecord(id=row_id, kind=kind, group_id=1, ticket_id=customer_id, author_id=author_id, data=data,
                          created_at=now, updated_at=now)
    db.add(row)
    db.flush()
    return row


def _move_bridge_records(db, user, source_id, target_id):
    moved = {'consent': 'none', 'suppressions': 0, 'follows': 0, 'favorites': 0}
    old = db.get(WorkspaceRecord, _consent_id(source_id))
    if old is not None and old.kind == 'customer_consent':
        kept = db.get(WorkspaceRecord, _consent_id(target_id))
        if kept is None:
            _record(db, _consent_id(target_id), 'customer_consent', target_id, user.id, dict(old.data or {}))
            moved['consent'] = 'copied'
        else:
            a, b = dict(kept.data or {}), old.data or {}
            for key in CONSENT_CHOICES:
                if key in a or key in b:
                    a[key] = bool(a.get(key, key == 'email_updates')) and bool(b.get(key, key == 'email_updates'))
            reasons = [r for r in (a.get('suppression_reason'), b.get('suppression_reason')) if r]
            a['suppression_reason'] = ' / '.join(dict.fromkeys(reasons))[:300]
            kept.data = a
            kept.updated_at = utcnow()
            moved['consent'] = 'stricter_kept'
        audit(db, db.get(WorkspaceRecord, _consent_id(target_id)), user, 'consent.merged', {'from_customer_id': source_id})
    for row in db.query(WorkspaceRecord).filter(WorkspaceRecord.kind == 'survey_suppressions',
                                                WorkspaceRecord.ticket_id == source_id).all():
        data = row.data or {}
        if data.get('status') != 'active':
            continue
        sid = _suppression_id(target_id, data.get('channel', 'all'))
        kept = db.get(WorkspaceRecord, sid)
        if kept is None:
            _record(db, sid, 'survey_suppressions', target_id, user.id,
                    {**data, 'customer_id': target_id, 'reason': f"{data.get('reason', '')} (from merged customer #{source_id})"[:300]})
            moved['suppressions'] += 1
        elif (kept.data or {}).get('status') != 'active':
            kept.data = {**(kept.data or {}), 'status': 'active', 'reason': data.get('reason', '')}
            moved['suppressions'] += 1
    for kind, key in (('customer_follows', 'follows'), ('customer_favorites', 'favorites')):
        for row in db.query(WorkspaceRecord).filter(WorkspaceRecord.kind == kind, WorkspaceRecord.ticket_id == source_id).all():
            new_id = _flag_id(kind, row.author_id, target_id)
            if db.get(WorkspaceRecord, new_id) is None:
                _record(db, new_id, kind, target_id, row.author_id, {**(row.data or {}), 'customer_id': target_id})
                moved[key] += 1
            # audit history of the old flag is kept on a tombstone, as when an agent unfollows
            _tombstone(db, user, kind, {'id': row.id, 'customer_id': source_id}, 'customer.flag_merged',
                       {'customer_id': source_id, 'into': target_id})
            db.delete(row)
    from .labels import merge_customer_labels
    moved['labels'] = merge_customer_labels(db, user, source_id, target_id)
    return moved


@router.post('/customers/{customer_id}/merge', dependencies=[Depends(mutation)])
def merge_customer(customer_id: int, payload: MergePayload, request: Request, user=Depends(identity)):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Merging customers is available on Priyo\'s own core only.')
    if not user.manager:
        raise HTTPException(403, 'Merging customers requires a manager.')
    if customer_id == payload.into:
        raise HTTPException(422, 'Choose two different customers.')
    record_id = hashlib.sha256(f'customer-merge:{customer_id}:{payload.into}:{payload.request_id}'.encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        done = db.get(WorkspaceRecord, record_id)
        if done is not None and done.kind == 'customer_merges':
            return {**done.data, 'duplicate': True}
    _verified_customer(user, customer_id)
    _verified_customer(user, payload.into)
    from .core.contacts import ContactError, merge_customers
    with request.app.state.sessions.begin() as db:
        try:
            outcome = merge_customers(db, customer_id, payload.into, user.id)
        except ContactError as exc:
            raise HTTPException(exc.status, exc.message) from None
        outcome['records'] = _move_bridge_records(db, user, customer_id, payload.into)
        row = _record(db, record_id, 'customer_merges', payload.into, user.id, outcome)
        audit(db, row, user, 'customer.merged', {'source_id': customer_id, 'target_id': payload.into})
    return outcome


# ------------------------------------------------------------------ suggestions (round 2.11)

MAX_SUGGESTIONS = 10


def _email_key(email):
    """'r.ina+shop@Gmail.com' and 'rina@gmail.com' agree: dots and +tags ignored in the local part, per domain."""
    if not email or '@' not in email:
        return None
    local, _, domain = email.casefold().rpartition('@')
    local = local.split('+', 1)[0].replace('.', '')
    return (local, domain) if local and domain else None


def _name_key(user):
    name = ' '.join(f'{user.firstname} {user.lastname}'.casefold().split())
    return name if len(name.replace(' ', '')) >= 4 and ' ' in name else None  # a full name, not "Rina" alone


@router.get('/customers/{customer_id}/duplicates')
def duplicate_customers(customer_id: int, request: Request, user=Depends(identity)):
    """Customers who may be the same person: same phone number, same full name, or the same email address apart
    from dots and +tags. Suggestions only; a manager decides and merges. Staff never appear."""
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Duplicate suggestions are available on Priyo\'s own core only.')
    if not user.manager:
        raise HTTPException(403, 'Merging customers requires a manager.')
    _verified_customer(user, customer_id)
    from sqlalchemy import func, or_, select
    from .core.contacts import _country, _customer_only_ids, phone_digits
    from .core.models import CoreTicket, CoreUser
    with request.app.state.sessions() as db:
        me = db.get(CoreUser, customer_id)
        if me is None:
            raise HTTPException(404, 'Not found')
        code = _country(db)
        my_phones = {d for d in (phone_digits(me.phone, code), phone_digits(me.mobile, code)) if d}
        my_name, my_email = _name_key(me), _email_key(me.email)
        clauses = []
        for digits in my_phones:
            clauses += [CoreUser.phone.contains(digits[-4:]), CoreUser.mobile.contains(digits[-4:])]
        if my_name:
            clauses.append(func.lower(CoreUser.firstname) == me.firstname.casefold().strip())
        if my_email:
            clauses.append(CoreUser.email.like(f'%@{my_email[1]}'))
        if not clauses:
            return {'items': []}
        rows = [u for u in db.scalars(select(CoreUser).where(CoreUser.id != me.id, CoreUser.active.is_(True), or_(*clauses)).limit(2000))
                if not (u.extra or {}).get('merged_into')]
        customers = _customer_only_ids(db, [u.id for u in rows])
        found = []
        for other in rows:
            if other.id not in customers:
                continue
            reasons = []
            if my_phones & {d for d in (phone_digits(other.phone, code), phone_digits(other.mobile, code)) if d}:
                reasons.append('phone')
            if my_email and _email_key(other.email) == my_email:
                reasons.append('email')
            if my_name and _name_key(other) == my_name:
                reasons.append('name')
            if reasons:
                found.append((other, reasons))
        found.sort(key=lambda pair: (-len(pair[1]), pair[0].id))
        found = found[:MAX_SUGGESTIONS]
        ids = [u.id for u, _ in found]
        counts = dict(db.execute(select(CoreTicket.customer_id, func.count()).where(CoreTicket.customer_id.in_(ids))
                                 .group_by(CoreTicket.customer_id)).all()) if ids else {}
        return {'items': [{'id': u.id, 'name': f'{u.firstname} {u.lastname}'.strip() or (u.email or f'#{u.id}'), 'email': u.email,
                           'phone': u.phone or u.mobile or None, 'tickets': counts.get(u.id, 0), 'reasons': reasons}
                          for u, reasons in found]}
