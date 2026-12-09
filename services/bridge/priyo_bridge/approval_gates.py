"""Server-side enforcement of approval outcomes on native ticket transitions.

Module 22's open item (Phase 5): an approval can *gate* a ticket
transition — it names the native ``state_id`` it guards
(``gated_state_id`` on the approval record). The bridge, not the UI,
is the enforcement point: every bridge path that changes a ticket's
state (single-ticket change, bulk change, macro) must call
:func:`enforce_transition` before the native PUT and refuse the write
when no approved, unconsumed approval covers that transition.

Rules
-----
* No gating approval for (ticket, state) → allowed.
* A pending gating approval → refused (409, code
  ``approval_required``). The refusal itself is written to an
  append-only ``transition_refusals`` record with an audit row, so a
  refused transition is evidence, not a lost event.
* A rejected gating approval and no approved one → refused.
* An approved, unconsumed gating approval → allowed; the caller must
  pass it to :func:`consume_approval` after the native write is
  verified, so one approval authorises exactly one transition.
* An already-applied approval does not authorise a second transition.

Recording note: the refusal is written and committed in the caller's
already-open session, never in a second session — the caller holds a
read transaction on that connection, and a second connection writing
to the same SQLite database would block on its read lock. The caller
rolls back on the raised exception, which is a no-op after the
refusal commit.

Limits (honest scope): enforcement covers bridge-originated writes
only. A direct Zammad write (native UI/API) bypasses the bridge and
is not gated — native core workflows would be needed for that, and
are out of scope for Phase 5. The refusal audit lives in the bridge
database, not in native Zammad.
"""

from __future__ import annotations

import secrets

from fastapi import HTTPException
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .workspace import save_update


def find_gating_approvals(db, ticket_id: int, state_id: int):
    """Approval records gating this (ticket, state) transition."""
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'approvals',
               WorkspaceRecord.ticket_id == ticket_id)
        .order_by(WorkspaceRecord.created_at.desc())))
    return [r for r in rows
            if isinstance(r.data, dict)
            and r.data.get('gated_state_id') == state_id]


def check_transition(db, *, ticket_id: int, state_id: int):
    """Return (allowed, approval_row_or_None, reason).

    ``allowed`` is False when a gating approval is pending/rejected
    (or an approved one was already consumed). ``approval_row`` is
    the approved, unconsumed approval to consume after a successful
    write, or None.
    """
    gating = find_gating_approvals(db, ticket_id, state_id)
    if not gating:
        return True, None, 'no gating approval'
    for row in gating:
        status = (row.data or {}).get('status')
        if status == 'approved':
            return True, row, 'approved'
    if any((r.data or {}).get('status') == 'pending' for r in gating):
        return False, None, 'pending approval'
    return False, None, 'rejected approval'


def refusal_payload(ticket_id, state_id, approval_id, reason, refusal_id):
    return {
        'code': 'approval_required',
        'message': (
            f'This transition to state {state_id} requires an approved '
            f'approval for ticket {ticket_id} ({reason}). Request approval '
            'before trying again.'),
        'ticket_id': ticket_id,
        'state_id': state_id,
        'approval_id': approval_id,
        'refusal_id': refusal_id,
    }


def refuse_transition(db, *, ticket_id, state_id, actor_id, reason):
    """Record the refusal in the caller's session, commit it, then raise.

    The commit happens before raising so the refusal survives the
    caller's rollback-on-exception. Audit storage must never mask the
    refusal itself: if the audit write fails, the 409 is still raised.
    """
    refusal_id = secrets.token_hex(16)
    gating = find_gating_approvals(db, ticket_id, state_id)
    approval_id = gating[0].id if gating else None
    try:
        row = WorkspaceRecord(
            id=refusal_id, kind='transition_refusals',
            group_id=(gating[0].group_id if gating else 0),
            ticket_id=ticket_id, author_id=actor_id,
            data={'ticket_id': ticket_id, 'state_id': state_id,
                  'approval_id': approval_id, 'reason': reason,
                  'outcome': 'refused'})
        db.add(row)
        db.flush()
        db.add(WorkspaceAudit(
            id=secrets.token_hex(16), record_id=row.id,
            actor_id=actor_id, action='transition.refused',
            detail={'ticket_id': ticket_id, 'state_id': state_id,
                    'approval_id': approval_id, 'reason': reason}))
        db.commit()
    except Exception:
        db.rollback()
    raise HTTPException(
        409, refusal_payload(ticket_id, state_id, approval_id, reason, refusal_id))


def enforce_transition(db, *, ticket_id, state_id, actor_id):
    """Check the gate in an already-open session; refuse if blocked.

    Returns the approved approval row to consume after a verified
    write, or None when no gate applies.
    """
    allowed, approval, reason = check_transition(db, ticket_id=ticket_id, state_id=state_id)
    if allowed:
        return approval
    refuse_transition(db, ticket_id=ticket_id, state_id=state_id,
                      actor_id=actor_id, reason=reason)


def consume_approval(db, row, user):
    """Mark an approved gating approval as applied (one transition only)."""
    data = dict(row.data or {})
    data['status'] = 'applied'
    data['applied_at'] = utcnow().isoformat()
    save_update(db, row, user, row.version, data, 'approval.applied')
