"""One customer across channels: phone matching for messenger senders, and merging two customers.

Matching is deliberately narrow: a WhatsApp sender joins an existing customer only when exactly one active
customer (customer role only, never staff, never a merged record) has that number. Anything less certain makes a
new customer, which an agent can merge later.

Merging moves the source customer's tickets and messenger identities to the kept customer, fills the kept
customer's empty fields, moves portal sign-in when the kept customer has none, and leaves the source inactive with
``extra.merged_into``. Every moved ticket gets a history row, so the change is visible and live desks refresh.
Message authors are not rewritten: who wrote a message stays as it was.
"""
import re

from sqlalchemy import delete, or_, select, update

from ..db import utcnow
from . import config
from .models import (CoreChannelContact, CoreCredential, CoreImportLink, CoreResetToken, CoreSession, CoreTicket,
                     CoreTicketEvent, CoreUser, CoreUserRole)
from .reference import ROLE_CUSTOMER


class ContactError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def phone_digits(value, country_code=None):
    """Digits a number is compared by: '+880 1712-345678', '00880…' and (with code 880) '01712…' all agree."""
    digits = re.sub(r'\D', '', value or '')
    if digits.startswith('00'):
        digits = digits[2:]
    elif country_code and digits.startswith('0'):
        digits = country_code + digits[1:]
    return digits if len(digits) >= 8 else ''


def _country(db):
    code = config.get(db, 'contacts_country_code')
    return None if code == 'none' else code


def _customer_only_ids(db, ids):
    """Of these user ids, those whose only role is customer."""
    if not ids:
        return set()
    roles = {}
    for user_id, role_id in db.execute(select(CoreUserRole.user_id, CoreUserRole.role_id).where(CoreUserRole.user_id.in_(ids))):
        roles.setdefault(user_id, set()).add(role_id)
    return {uid for uid, r in roles.items() if r == {ROLE_CUSTOMER}}


def customer_by_phone(db, number):
    """The one active customer with this number, or None (no match, or more than one)."""
    if not config.get(db, 'contacts_match_phone'):
        return None
    code = _country(db)
    wanted = phone_digits(number, code)
    if not wanted:
        return None
    tail = wanted[-7:]  # narrow in SQL, then compare exactly
    rows = db.scalars(select(CoreUser).where(CoreUser.active.is_(True), or_(CoreUser.phone.contains(tail[-4:]),
                                                                              CoreUser.mobile.contains(tail[-4:])))).all()
    hits = [u for u in rows if not (u.extra or {}).get('merged_into')
            and wanted in (phone_digits(u.phone, code), phone_digits(u.mobile, code))]
    hits = [u for u in hits if u.id in _customer_only_ids(db, [u.id for u in hits])]
    return hits[0] if len(hits) == 1 else None


def current(db, user):
    """The customer a (possibly merged) record now belongs to: follows ``merged_into`` (at most 5 steps)."""
    for _ in range(5):
        into = (user.extra or {}).get('merged_into') if user is not None else None
        nxt = db.get(CoreUser, into) if type(into) is int else None
        if nxt is None:
            return user
        user = nxt
    return user


FILLABLE = ('firstname', 'lastname', 'phone', 'mobile', 'timezone', 'organization_id')


def merge_customers(db, source_id, target_id, actor_id):
    """Merge customer ``source_id`` into ``target_id``; returns what moved. Raises ContactError."""
    if source_id == target_id:
        raise ContactError(422, 'Choose two different customers.')
    source, target = db.get(CoreUser, source_id), db.get(CoreUser, target_id)
    if source is None or target is None:
        raise ContactError(404, 'Customer not found.')
    if _customer_only_ids(db, [source_id, target_id]) != {source_id, target_id}:
        raise ContactError(422, 'Only customers can be merged. Staff accounts are never merged.')
    for row, which in ((source, 'merged'), (target, 'kept')):
        if (row.extra or {}).get('merged_into') or not row.active:
            raise ContactError(409, f'The customer to be {which} is inactive or was already merged.')
    now = utcnow()
    tickets = db.scalars(select(CoreTicket).where(CoreTicket.customer_id == source_id).with_for_update()).all()
    for ticket in tickets:
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=actor_id, action='update', field='customer_id',
                               old_value=str(source_id), new_value=str(target_id)))
        ticket.customer_id = target_id
        ticket.updated_at = now
    contacts = db.execute(update(CoreChannelContact).where(CoreChannelContact.user_id == source_id)
                          .values(user_id=target_id)).rowcount
    filled = []
    if source.email and target.email:  # the merged address stays on the merged record; mail from it follows merged_into
        extra_emails = sorted(set((target.extra or {}).get('other_emails') or []) | {source.email})
        target.extra = {**(target.extra or {}), 'other_emails': extra_emails}
    if source.email and not target.email:
        email, source.email = source.email, None
        db.flush()
        target.email = email
        filled.append('email')
    for field in FILLABLE:
        if not getattr(target, field) and getattr(source, field):
            setattr(target, field, getattr(source, field))
            filled.append(field)
    if source.note:
        target.note = (target.note + '\n\n' if target.note else '') + f'From merged customer #{source_id}:\n{source.note}'
    target.vip = target.vip or source.vip
    extra = dict(target.extra or {})
    for key, value in (source.extra or {}).items():
        extra.setdefault(key, value)
    source_extra = source.extra or {}
    extra['merged_from'] = sorted(set(extra.get('merged_from') or []) | set(source_extra.get('merged_from') or []) | {source_id})
    if source_extra.get('other_emails'):
        extra['other_emails'] = sorted(set(extra.get('other_emails') or []) | set(source_extra['other_emails']))
    target.extra = extra
    target.updated_at = now
    # Portal sign-in: the kept customer takes the merged one's password only if it has none of its own.
    moved_sign_in = False
    credential = db.get(CoreCredential, source_id)
    if credential is not None and credential.password_hash and db.get(CoreCredential, target_id) is None and target.email:
        # Moved whole, so two-step sign-in stays on if the merged customer had it.
        db.execute(update(CoreCredential).where(CoreCredential.user_id == source_id).values(user_id=target_id))
        db.expire(credential)
        moved_sign_in = True
    db.execute(delete(CoreCredential).where(CoreCredential.user_id == source_id))
    db.execute(delete(CoreSession).where(CoreSession.user_id == source_id))
    db.execute(delete(CoreResetToken).where(CoreResetToken.user_id == source_id))
    db.execute(update(CoreImportLink).where(CoreImportLink.kind == 'user', CoreImportLink.local_id == source_id)
               .values(local_id=target_id))
    source.active = False
    source.extra = {**(source.extra or {}), 'merged_into': target_id, 'merged_at': now.isoformat(), 'merged_by': actor_id}
    source.updated_at = now
    db.flush()
    return {'source_id': source_id, 'target_id': target_id, 'tickets_moved': len(tickets),
            'messenger_identities_moved': contacts, 'fields_filled': filled, 'sign_in_moved': moved_sign_in}
