"""Native ticket conflict handling for Priyo CX, Increment 1.

Honest scope, read this before changing it
--------------------------------------------
Zammad 7.3.0 has no observed compare-and-swap, ``If-Match``/``ETag`` or
version parameter on its ticket REST update, and the bridge timestamp
precheck is not atomic with the native PUT. Nothing in this module
creates atomicity against a direct Zammad write, a second bridge
replica that does not share this database, or a write that lands
between the bridge's final re-read and its PUT.

What this module *does* provide, and what the tests prove:

1. A normalised instant comparison, so ``2026-11-25T14:00:00Z`` and
   ``2026-11-25T14:00:00+00:00`` are the same instant instead of a
   spurious conflict.
2. A fresh re-read immediately before the PUT (bypassing the
   per-request ticket cache), after the eligibility re-check, so a
   change that landed while the agent was editing is caught.
3. A post-write re-read that verifies every field the PUT was asked
   to set. If the re-read disagrees, the write is reported as a
   conflict instead of a silent success. No automatic retry and no
   automatic revert: a revert PUT could itself race and overwrite a
   newer change.
4. A structured 409 payload (``code: "ticket_conflict"``) carrying
   the current server values, so the workspace can show the agent
   what changed instead of a bare error string.
5. An append-only audit row for every conflict, so a conflict is
   evidence, not a lost event.
6. Serialisation of bridge-originated writes *per ticket*:
   a PostgreSQL advisory lock (same pattern as
   ``workspace.shift_available``) for deployments sharing one
   database, plus a process-local lock for SQLite/dev. The
   process-local lock does not protect against other processes.

``updated_at`` is deliberately never forwarded to Zammad. It is a
precheck value only, never a CAS token.
"""

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from .db import TicketConflictAudit

# Distinct advisory-lock namespace from workspace shifts (6200000000 + id).
ADVISORY_KEY_BASE = 6300000000

_locks_guard = threading.Lock()
_locks: dict[int, threading.Lock] = {}


def normalize_updated_at(value):
    """Return a canonical UTC instant string, or the stripped input.

    Unparseable values fall back to the raw stripped string so the
    comparison degrades to the previous exact-string behaviour
    instead of raising on a native timestamp format we have not seen.
    """
    if not isinstance(value, str):
        return ''
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def same_instant(expected, current):
    """True when two native timestamps denote the same instant."""
    if not isinstance(expected, str) or not isinstance(current, str):
        return False
    return normalize_updated_at(expected) == normalize_updated_at(current)


def current_values(ticket):
    """The server values the workspace needs to show a conflict."""
    if not isinstance(ticket, dict):
        return {}
    return {
        key: ticket.get(key)
        for key in (
            'id', 'number', 'title', 'group_id', 'owner_id', 'customer_id',
            'state_id', 'priority_id', 'state', 'priority', 'group',
            'owner', 'updated_at',
        )
    }


def human_time(value):
    """A readable UTC time for a conflict panel, or '' when unparseable."""
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return ''
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime('%d %b %Y, %H:%M UTC')


# Ticket-event field names -> the change-payload field they touch.
EVENT_FIELD = {'state': 'state_id', 'priority_id': 'priority_id', 'owner_id': 'owner_id',
               'group_id': 'group_id', 'customer_id': 'customer_id', 'title': 'title'}


def assess_stale_change(events, *, actor_id, attempted_fields, system_actor_ids=()):
    """Decide whether a stale ``updated_at`` is a real conflict (D36).

    ``events`` are the ticket events recorded after the caller's
    snapshot: dicts with ``actor_id``, ``field`` and ``created_at``.
    Returns ``(exempt, info)``. Exempt when every intervening change
    was the caller's own (or the system's/automation's), or when none
    of them touched a field the caller is now changing — a note, a
    customer reply or an unrelated field edit must never produce the
    "someone else changed this ticket" banner. Otherwise ``info``
    names who changed which of the attempted fields, and when.
    """
    attempted = set(attempted_fields or ())
    system = {None, 1, *system_actor_ids}
    blockers = []
    for event in events or ():
        field = EVENT_FIELD.get(event.get('field'))
        if field is None or field not in attempted:
            continue
        if event.get('actor_id') == actor_id or event.get('actor_id') in system:
            continue
        blockers.append((field, event))
    if not blockers:
        return True, {}
    fields = sorted({field for field, _ in blockers})
    latest = max((event for _, event in blockers),
                 key=lambda event: str(event.get('created_at') or ''))
    return False, {'changed_by_id': latest.get('actor_id'), 'changed_fields': fields,
                   'changed_at': str(latest.get('created_at') or '') or None}


def already_in_desired_state(attempted, current, overlay=None, current_overlay=None):
    """True when every attempted value already equals the current one.

    Re-sending a change that already landed (own earlier write, double
    click, retry after a lost response) is a success, not a conflict.
    """
    if not attempted and not overlay:
        return False
    for field, value in (attempted or {}).items():
        if field == 'pending_time':
            if not same_instant(str(value), str((current or {}).get('pending_time') or '')):
                return False
        elif (current or {}).get(field) != value:
            return False
    for field, value in (overlay or {}).items():
        if (current_overlay or {}).get(field) != value:
            return False
    return True


def conflict_payload(expected_updated_at, current, attempted, outcome, info=None):
    info = info or {}
    changed_at = info.get('changed_at') or (current or {}).get('updated_at')
    return {
        'code': 'ticket_conflict',
        'message': (
            'This ticket changed while you were working. '
            'Refresh before saving your changes.'
            if outcome == 'precheck_conflict'
            else 'The ticket changed while your update was being saved. '
            'Check the current values before trying again.'
        ),
        'expected_updated_at': expected_updated_at,
        'current': current_values(current),
        'attempted': dict(attempted or {}),
        'outcome': outcome,
        'changed_by': info.get('changed_by'),
        'changed_by_id': info.get('changed_by_id'),
        'changed_fields': info.get('changed_fields') or sorted(attempted or {}),
        'changed_at': changed_at,
        'changed_at_human': human_time(changed_at),
    }


def record_conflict(sessions, *, ticket_id, actor_id, expected_updated_at,
                    current, attempted, outcome):
    """Append one audit row. Never stores message bodies or customer data."""
    with sessions() as db:
        db.add(TicketConflictAudit(
            id=str(uuid4()),
            ticket_id=int(ticket_id),
            actor_id=int(actor_id),
            expected_updated_at=str(expected_updated_at or '')[:60],
            current_updated_at=str((current or {}).get('updated_at') or '')[:60],
            attempted=dict(attempted or {}),
            current=dict(current_values(current)),
            outcome=str(outcome)[:40],
        ))
        db.commit()


def raise_conflict(sessions, *, ticket_id, actor_id, expected_updated_at,
                   current, attempted, outcome, info=None):
    """Record the conflict, then raise the structured 409.

    Recording happens before raising so the audit row survives the
    exception. Callers must not retry automatically after this.
    """
    try:
        record_conflict(
            sessions, ticket_id=ticket_id, actor_id=actor_id,
            expected_updated_at=expected_updated_at, current=current,
            attempted=attempted, outcome=outcome,
        )
    except Exception:
        # Audit storage must never mask the conflict itself, and must
        # never turn a conflict into a 503. The conflict is the answer.
        pass
    raise HTTPException(
        409,
        conflict_payload(expected_updated_at, current, attempted, outcome, info),
    )


@contextmanager
def ticket_write_lock(ticket_id):
    """Serialise bridge writes for one ticket within this process.

    Single-process only. PostgreSQL deployments also take the
    advisory lock in :func:`acquire_bridge_lock`; that is what
    serialises across bridge replicas sharing one database.
    """
    with _locks_guard:
        lock = _locks.setdefault(int(ticket_id), threading.Lock())
    lock.acquire()
    try:
        yield
    finally:
        lock.release()


def acquire_bridge_lock(db, ticket_id):
    """Take the per-ticket PostgreSQL advisory lock, if applicable.

    No-op on SQLite/dev databases, where the process-local lock in
    :func:`ticket_write_lock` is the only serialisation. The lock is
    released when the caller's transaction commits or rolls back, so
    callers must hold the same session across the guarded write.
    """
    if db.bind.dialect.name == 'postgresql':
        db.execute(
            text('SELECT pg_advisory_xact_lock(:key)'),
            {'key': ADVISORY_KEY_BASE + int(ticket_id)},
        )


def post_write_mismatches(attempted, after):
    """Field names whose re-read value differs from what was requested."""
    if not isinstance(after, dict):
        return list(attempted)
    def same(field, value):
        if field == 'pending_time':  # a time comes back in another spelling of the same instant
            from datetime import datetime
            try:
                parse = lambda v: datetime.fromisoformat(str(v).replace('Z', '+00:00'))  # noqa: E731
                return parse(after.get(field)) == parse(value)
            except (TypeError, ValueError):
                return False
        return after.get(field) == value
    return [field for field, value in attempted.items() if not same(field, value)]
