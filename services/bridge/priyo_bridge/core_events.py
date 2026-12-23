"""What happens after something happens, on the local core.

The core writes every ticket change to ``core_ticket_events`` (created, message, state, owner, ...).
This module reads that history from a saved position and does the follow-up work that Zammad
used to start with its own events, all as the built-in automation account
(``core/service_account.py``):

* a ticket that came in by email, messenger or website is routed (``auto_routing``) and its
  automation rules run (``automation.dispatch_event``: ``ticket_created``);
* a customer's new message runs ``ticket_updated`` rules and tells the ticket's owner;
* a ticket given to someone tells that person (unless they took it themselves);
* a snoozed ticket wakes up when its time comes ("pending reminder" → open, owner told;
  "pending close" → closed);
* every change is offered to the department's outgoing webhooks (``webhooks_out``, round 2.9);
* a new ticket nobody owns after routing tells the department's agents who asked for that (round 2.8).

What each agent hears about, and where (bell, email, browser), is their own choice: ``notification_prefs``.

Staff notifications are bridge records (``agent_notifications``) shown in the bell. Every step is
safe to repeat: notifications have fixed ids, routing and rules are idempotent, and the position
only moves past an event once it was handled. Imported history (``imported``) and changes made
before this ran for the first time are never acted on.
"""
import hashlib
import logging
from datetime import timedelta

from sqlalchemy import select

from .db import WorkspaceRecord, utcnow

log = logging.getLogger('priyo.core_events')

CURSOR_ID = 'core-event-cursor'
BATCH = 200
NOTIFICATION_DAYS = 30


def _aware(value):
    from datetime import timezone
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def notify(db, *, recipient_id, ticket_id, group_id, kind, title, key):
    """One bell notification for one agent; the same ``key`` never makes a second one."""
    if not isinstance(recipient_id, int) or recipient_id <= 1:
        return None
    record_id = 'n' + hashlib.sha256(f'{kind}:{key}:{recipient_id}'.encode()).hexdigest()[:31]
    if db.get(WorkspaceRecord, record_id) is not None:
        return None
    from .notification_prefs import queue_email, wants
    bell = wants(db, recipient_id, kind, 'bell')
    email = kind != 'assigned' and wants(db, recipient_id, kind, 'email')
    if not bell and not email:
        return None
    # Without the bell the record is kept hidden, only so a repeated event never emails twice.
    row = WorkspaceRecord(id=record_id, kind='agent_notifications' if bell else 'agent_notifications_muted',
                          group_id=group_id or 1, ticket_id=ticket_id, author_id=recipient_id,
                          data={'type': kind, 'title': title[:300]})
    db.add(row)
    if email:
        reason = queue_email(db, record_id=record_id, recipient_id=recipient_id, ticket_id=ticket_id,
                             group_id=group_id, kind=kind, title=title[:300])
        row.data = {**row.data, 'email': reason or 'queued'}
    return row if bell else None


def _cursor(db):
    row = db.get(WorkspaceRecord, CURSOR_ID)
    if row is None:
        from .core.models import CoreTicketEvent
        from sqlalchemy import func
        start = db.scalar(select(func.max(CoreTicketEvent.id))) or 0  # never replay what happened before
        row = WorkspaceRecord(id=CURSOR_ID, kind='core_event_cursor', group_id=1, ticket_id=None, author_id=1,
                              data={'last_id': start})
        db.add(row)
        db.commit()
    return row


def _ticket_title(ticket):
    return f"#{ticket.number} {ticket.title}"[:200]


def _handle(sessions, user, event, ticket, service_id):
    """Follow-up for one event. Raises only for problems worth retrying."""
    from .auto_routing import maybe_auto_route
    from .automation import dispatch_event
    from .inbox_assignment import auto_assign
    outcome = {}
    if event.action == 'created' and event.actor_id in (None, ticket.customer_id):
        # Came in from outside: email, messenger, website chat, or the customer in the portal.
        outcome['routing'] = maybe_auto_route(sessions, user, ticket.id, trigger='created')
        outcome['inbox'] = auto_assign(sessions, user, ticket.id)  # only when routing left it unassigned
        with sessions() as db:
            outcome['rules'] = dispatch_event(db, user, event='ticket_created', ticket=user.fresh_ticket(ticket.id), actor_id=service_id)
            db.commit()
        with sessions() as db:
            outcome['new_ticket'] = tell_new_ticket(db, ticket.id)
            db.commit()
    elif event.action == 'created' and event.actor_id not in (None, ticket.customer_id, service_id):
        # Opened by staff on the desk: the "When a ticket is created" rules run too (routing keeps the staff's choice).
        with sessions() as db:
            outcome['rules'] = dispatch_event(db, user, event='ticket_created', ticket=user.fresh_ticket(ticket.id), actor_id=service_id)
            db.commit()
    elif event.action == 'message' and event.new_value == 'customer' and event.actor_id in (None, ticket.customer_id):
        with sessions() as db:
            outcome['rules'] = dispatch_event(db, user, event='ticket_updated', ticket=user.fresh_ticket(ticket.id), actor_id=service_id)
            if ticket.owner_id and ticket.owner_id > 1:
                notify(db, recipient_id=ticket.owner_id, ticket_id=ticket.id, group_id=ticket.group_id, kind='customer_reply',
                       title=f'New customer message on {_ticket_title(ticket)}', key=event.id)
            db.commit()
        if not ticket.owner_id or ticket.owner_id <= 1:
            outcome['routing'] = maybe_auto_route(sessions, user, ticket.id, trigger='updated')
            outcome['inbox'] = auto_assign(sessions, user, ticket.id)
    elif event.action == 'update' and event.field == 'owner_id':
        try:
            owner = int(event.new_value)
        except ValueError:
            owner = 0
        if owner > 1 and owner != event.actor_id:
            with sessions() as db:
                notify(db, recipient_id=owner, ticket_id=ticket.id, group_id=ticket.group_id, kind='assigned',
                       title=f'Assigned to you: {_ticket_title(ticket)}', key=event.id)
                db.commit()
    if event.action in ('update', 'state') and event.actor_id not in (None, service_id):
        # A person changed a field: "When a ticket field changes", and "When a ticket is left unassigned" if the owner
        # was removed. Changes the automation account makes are never fed back in, so rules cannot loop. A rule runs
        # once per saved change: the ticket's updated_at is part of automation.idempotency_key, so the events of one save
        # (title and priority together) run it once and a replayed event never runs it twice.
        with sessions() as db:
            fresh = user.fresh_ticket(ticket.id)
            outcome['rules'] = dispatch_event(db, user, event='ticket_field_changed', ticket=fresh, actor_id=service_id,
                                              occurrence=f"change-{fresh.get('updated_at')}")
            if event.field == 'owner_id' and event.new_value in ('', '1'):
                outcome['rules'] += dispatch_event(db, user, event='ticket_unassigned', ticket=fresh, actor_id=service_id,
                                                   occurrence=f"change-{fresh.get('updated_at')}")
            db.commit()
    return outcome


def tell_new_ticket(db, ticket_id):
    """A ticket still without an owner: tell the department's agents who chose to hear about new tickets."""
    from .core.inboxes import department_agents
    from .core.models import CoreTicket
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None or (ticket.owner_id and ticket.owner_id > 1) or ticket.state in ('closed', 'merged'):
        return 0
    told = 0
    for agent_id, _, _ in department_agents(db, ticket.group_id):
        if notify(db, recipient_id=agent_id, ticket_id=ticket.id, group_id=ticket.group_id, kind='new_ticket',
                  title=f'New ticket: {_ticket_title(ticket)}', key=ticket.id) is not None:
            told += 1
    return told


def process_events(sessions, user, *, limit=BATCH):
    """Handle events after the saved position. Returns counts; a failing event is retried next time."""
    from .core.models import CoreTicket, CoreTicketEvent
    from .core.service_account import SERVICE_EMAIL
    from .core.models import CoreUser
    with sessions() as db:
        cursor = _cursor(db)
        last = (cursor.data or {}).get('last_id', 0)
        events = list(db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.id > last).order_by(CoreTicketEvent.id).limit(limit)))
        service = db.scalars(select(CoreUser.id).where(CoreUser.email == SERVICE_EMAIL)).first()
        db.expunge_all()
    handled = failed = 0
    for event in events:
        if event.action == 'imported':
            last = event.id
            continue
        with sessions() as db:
            ticket = db.get(CoreTicket, event.ticket_id)
            if ticket is not None:
                from .webhooks_out import enqueue_for_event
                enqueue_for_event(db, event, ticket)  # fixed delivery ids: a repeated event queues nothing new
                db.commit()
            db.expunge_all()
        if ticket is None or (service and event.actor_id == service and event.action != 'update'):
            last = event.id
            continue
        try:
            _handle(sessions, user, event, ticket, service)
            handled += 1
        except Exception:  # noqa: BLE001 - stop here; the same event is tried again on the next tick
            log.exception('core_event_failed event=%s action=%s', event.id, event.action)
            failed += 1
            break
        last = event.id
    with sessions() as db:
        cursor = db.get(WorkspaceRecord, CURSOR_ID)
        cursor.data = {'last_id': last}
        cursor.updated_at = utcnow()
        db.commit()
    return {'events': len(events), 'handled': handled, 'failed': failed, 'last_id': last}


def wake_snoozed(sessions, user, *, now=None, limit=100):
    """Snoozed tickets whose time has come: reminder → open (owner told), pending close → closed."""
    from .core.models import CoreTicket
    now = now or utcnow()
    with sessions() as db:
        due = list(db.scalars(select(CoreTicket).where(CoreTicket.state.in_(('pending reminder', 'pending close')),
                                                       CoreTicket.pending_until.is_not(None),
                                                       CoreTicket.pending_until <= now).order_by(CoreTicket.pending_until).limit(limit)))
        db.expunge_all()
    woke = closed = failed = 0
    for ticket in due:
        target = 'open' if ticket.state == 'pending reminder' else 'closed'
        response = user.client.put(f'/api/v1/tickets/{ticket.id}', json={'state': target})
        if response.status_code != 200:
            log.warning('snooze_wake_failed ticket=%s status=%s', ticket.id, response.status_code)
            failed += 1
            continue
        if target == 'open':
            woke += 1
            with sessions() as db:
                notify(db, recipient_id=ticket.owner_id, ticket_id=ticket.id, group_id=ticket.group_id, kind='snooze_ended',
                       title=f'Snooze ended: {_ticket_title(ticket)}', key=f'{ticket.id}:{_aware(ticket.pending_until).isoformat()}')
                db.commit()
        else:
            closed += 1
    return {'woke': woke, 'closed': closed, 'failed': failed}


def prune_notifications(sessions, *, now=None):
    now = now or utcnow()
    with sessions() as db:
        old = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind.in_(('agent_notifications', 'agent_notifications_muted')),
                                                       WorkspaceRecord.created_at < now - timedelta(days=NOTIFICATION_DAYS))
                         .limit(500)).all()
        for row in old:
            db.delete(row)
        db.commit()
        return len(old)
