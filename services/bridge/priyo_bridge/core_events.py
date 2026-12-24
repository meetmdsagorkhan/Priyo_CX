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
only moves past an event once it was handled. Imported history (``imported``) is never acted on.
The first run does not skip to the newest event (D41): it starts a bounded lookback back
(``BACKLOG_DAYS`` / ``BACKLOG_MAX_EVENTS``), so assignments made before the first tick — or
while the background work was down and its saved position was lost — still notify, while
ancient history is not replayed. With a saved position, downtime backlog is simply the
events after it, delivered on the next tick; fixed notification ids make re-ticks no-ops.
"""
import hashlib
import logging
from datetime import timedelta

from sqlalchemy import select

from .db import WorkspaceRecord, utcnow

log = logging.getLogger('priyo.core_events')

CURSOR_ID = 'core-event-cursor'
BATCH = 200
# A2-F-1: one bad event must never stall the pipeline for everyone.
# Events for deleted/merged/missing tickets are skipped outright; any
# other failure is retried on later ticks and dead-lettered after this
# many attempts (permanent-looking 403/404/410/422 failures at once),
# recorded on the cursor record and surfaced via event_pipeline_status.
MAX_EVENT_ATTEMPTS = 3
DEAD_LETTER_KEEP = 50
_PERMANENT_STATUSES = (403, 404, 410, 422)
NOTIFICATION_DAYS = 30
# First-run backlog bound (D41): process at most this much recent history.
BACKLOG_DAYS = 7
BACKLOG_MAX_EVENTS = 2000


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


def _initial_last_id(db, *, now=None):
    """Where the first run starts: a bounded lookback, not the newest event.

    Events older than BACKLOG_DAYS are history and are skipped; within the
    window at most BACKLOG_MAX_EVENTS are replayed (the batch limit then
    drains them over successive ticks). Everything is idempotent, so
    replaying recent events cannot duplicate a notification.
    """
    from .core.models import CoreTicketEvent
    from sqlalchemy import func
    newest = db.scalar(select(func.max(CoreTicketEvent.id))) or 0
    if not newest:
        return 0
    cutoff = (now or utcnow()) - timedelta(days=BACKLOG_DAYS)
    older = db.scalar(select(func.max(CoreTicketEvent.id))
                      .where(CoreTicketEvent.created_at < cutoff)) or 0
    return max(older, newest - BACKLOG_MAX_EVENTS, 0)


def _cursor(db):
    row = db.get(WorkspaceRecord, CURSOR_ID)
    if row is None:
        row = WorkspaceRecord(id=CURSOR_ID, kind='core_event_cursor', group_id=1, ticket_id=None, author_id=1,
                              data={'last_id': _initial_last_id(db)})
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
        with sessions() as db:
            # D41: colleagues hear about a new ticket; the creator does not
            # notify themselves. An owner chosen at creation is told instead.
            if ticket.owner_id and ticket.owner_id > 1 and ticket.owner_id != event.actor_id:
                # If a later assignment event exists it notifies on its own;
                # only notify here when the owner was chosen at creation.
                from .core.models import CoreTicketEvent
                later = db.scalars(select(CoreTicketEvent.id).where(
                    CoreTicketEvent.ticket_id == ticket.id,
                    CoreTicketEvent.id > event.id,
                    CoreTicketEvent.action == 'update',
                    CoreTicketEvent.field == 'owner_id',
                    CoreTicketEvent.new_value == str(ticket.owner_id)).limit(1)).first()
                if later is None:
                    notify(db, recipient_id=ticket.owner_id, ticket_id=ticket.id, group_id=ticket.group_id,
                           kind='assigned', title=f'Assigned to you: {_ticket_title(ticket)}', key=f'created:{event.id}')
                outcome['new_ticket'] = 1
            else:
                outcome['new_ticket'] = tell_new_ticket(db, ticket.id, exclude_id=event.actor_id)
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
    if event.action == 'state' and event.actor_id not in (None, service_id):
        # D41: status change tells the owner (never the actor themselves).
        # A status chosen at creation (before the first message) is covered
        # by the assigned/new-ticket notice; do not notify twice for it.
        from .core.models import CoreTicketEvent
        with sessions() as db:
            creation_time = db.scalars(select(CoreTicketEvent.id).where(
                CoreTicketEvent.ticket_id == ticket.id,
                CoreTicketEvent.id < event.id,
                CoreTicketEvent.action == 'message').limit(1)).first() is None
        if not creation_time and ticket.owner_id and ticket.owner_id > 1 and ticket.owner_id != event.actor_id:
            with sessions() as db:
                notify(db, recipient_id=ticket.owner_id, ticket_id=ticket.id, group_id=ticket.group_id,
                       kind='status_changed',
                       title=f"Status is now {event.new_value}: {_ticket_title(ticket)}", key=event.id)
                db.commit()
    if event.action == 'delivery' and event.new_value in ('failed', 'uncertain', 'bounced'):
        # D41: a failed/uncertain email tells the owner and the sender.
        recipients = set()
        if ticket.owner_id and ticket.owner_id > 1:
            recipients.add(ticket.owner_id)
        try:
            message_id = int(event.old_value)
        except (TypeError, ValueError):
            message_id = None
        with sessions() as db:
            if message_id:
                from .core.models import CoreMessage
                message = db.get(CoreMessage, message_id)
                if message is not None and message.author_id and message.author_id > 1:
                    recipients.add(message.author_id)
            for recipient_id in recipients:
                notify(db, recipient_id=recipient_id, ticket_id=ticket.id, group_id=ticket.group_id,
                       kind='email_failed',
                       title=f"Email {'failed to send' if event.new_value == 'failed' else 'delivery is uncertain'}: {_ticket_title(ticket)}",
                       key=event.id)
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


def tell_new_ticket(db, ticket_id, exclude_id=None):
    """A ticket still without an owner: tell the department's agents (never the creator)."""
    from .core.inboxes import department_agents
    from .core.models import CoreTicket
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None or (ticket.owner_id and ticket.owner_id > 1) or ticket.state in ('closed', 'merged'):
        return 0
    told = 0
    for agent_id, _, _ in department_agents(db, ticket.group_id):
        if agent_id == exclude_id:
            continue
        if notify(db, recipient_id=agent_id, ticket_id=ticket.id, group_id=ticket.group_id, kind='new_ticket',
                  title=f'New ticket: {_ticket_title(ticket)}', key=ticket.id) is not None:
            told += 1
    return told


def _is_permanent(error):
    status = getattr(error, 'status_code', None) or getattr(error, 'status', None)
    return status in _PERMANENT_STATUSES


def process_events(sessions, user, *, limit=BATCH):
    """Handle events after the saved position. Returns counts.

    A2-F-1: an event whose ticket was deleted (recycle bin), merged or
    purged before the tick is skipped — follow-up work for a ticket
    nobody can open must not poison automation/notifications for every
    later ticket. Any other failure is retried on the next ticks and
    dead-lettered after MAX_EVENT_ATTEMPTS (immediately when the error
    is permanent-looking), so the cursor always moves again and the
    failure stays visible on the cursor record / reliability surface
    instead of silently stalling (A2-F-4).
    """
    from .core.models import CoreTicket, CoreTicketEvent
    from .core.service_account import SERVICE_EMAIL
    from .core.models import CoreUser
    with sessions() as db:
        cursor = _cursor(db)
        state = dict(cursor.data or {})
        last = state.get('last_id', 0)
        events = list(db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.id > last).order_by(CoreTicketEvent.id).limit(limit)))
        service = db.scalars(select(CoreUser.id).where(CoreUser.email == SERVICE_EMAIL)).first()
        db.expunge_all()
    attempts = dict(state.get('attempts') or {})
    dead_lettered = list(state.get('dead_lettered') or [])
    last_error = state.get('last_error')
    handled = failed = skipped = newly_dead = 0
    for event in events:
        if event.action == 'imported':
            last = event.id
            continue
        with sessions() as db:
            ticket = db.get(CoreTicket, event.ticket_id)
            if ticket is not None:
                # Outgoing webhooks still hear about the change (incl.
                # the deletion itself); only follow-up work is skipped.
                from .webhooks_out import enqueue_for_event
                enqueue_for_event(db, event, ticket)  # fixed delivery ids: a repeated event queues nothing new
                db.commit()
            db.expunge_all()
        if (ticket is None or ticket.deleted_at is not None or ticket.state == 'merged'
                or (service and event.actor_id == service and event.action != 'update')):
            # Deleted/merged/missing ticket: nothing honest to route,
            # notify or automate. Skip and keep the pipeline moving.
            skipped += 1
            attempts.pop(str(event.id), None)
            last = event.id
            continue
        try:
            _handle(sessions, user, event, ticket, service)
            handled += 1
            attempts.pop(str(event.id), None)
            if last_error and last_error.get('event_id') == event.id:
                last_error = None
        except Exception as error:  # noqa: BLE001 - recorded, retried, then dead-lettered; never a silent stall
            log.exception('core_event_failed event=%s action=%s', event.id, event.action)
            failed += 1
            count = int(attempts.get(str(event.id), 0)) + 1
            last_error = {'event_id': event.id, 'action': event.action, 'ticket_id': event.ticket_id,
                          'attempts': count, 'error': f'{type(error).__name__}: {error}'[:300],
                          'at': utcnow().isoformat()}
            if _is_permanent(error) or count >= MAX_EVENT_ATTEMPTS:
                log.error('core_event_dead_lettered event=%s action=%s attempts=%s',
                          event.id, event.action, count)
                dead_lettered = (dead_lettered + [last_error])[-DEAD_LETTER_KEEP:]
                attempts.pop(str(event.id), None)
                newly_dead += 1
                last = event.id
                continue
            attempts[str(event.id)] = count
            break  # preserve order while a retry is still owed; backlog is visible meanwhile
        last = event.id
    with sessions() as db:
        cursor = db.get(WorkspaceRecord, CURSOR_ID)
        cursor.data = {'last_id': last, 'attempts': attempts,
                       'dead_lettered': dead_lettered, 'last_error': last_error}
        cursor.updated_at = utcnow()
        db.commit()
        from sqlalchemy import func
        backlog = db.scalar(select(func.count()).select_from(CoreTicketEvent)
                            .where(CoreTicketEvent.id > last)) or 0
    return {'events': len(events), 'handled': handled, 'failed': failed, 'skipped': skipped,
            'dead_lettered': newly_dead, 'backlog': backlog, 'last_id': last}


def event_pipeline_status(db):
    """Honest pipeline state for the reliability surface (A2-F-4).

    Backlog = events after the saved cursor; a non-empty backlog with a
    recorded error (or an old oldest event) means automation and
    notifications are behind, which a Lead must be able to see.
    """
    from sqlalchemy import func
    from .core.models import CoreTicketEvent
    row = db.get(WorkspaceRecord, CURSOR_ID)
    state = dict(row.data or {}) if row is not None else {}
    last = state.get('last_id', 0)
    backlog = db.scalar(select(func.count()).select_from(CoreTicketEvent)
                        .where(CoreTicketEvent.id > last)) or 0
    oldest = db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.id > last)
                        .order_by(CoreTicketEvent.id).limit(1)).first()
    oldest_age = None
    if oldest is not None and oldest.created_at is not None:
        oldest_age = max(0.0, (utcnow() - _aware(oldest.created_at)).total_seconds())
    dead = list(state.get('dead_lettered') or [])
    stalled = bool(backlog and (state.get('last_error') or (oldest_age or 0) > 300))
    return {'cursor_last_id': last, 'backlog': backlog,
            'oldest_backlog_age_seconds': None if oldest_age is None else round(oldest_age, 1),
            'stalled': stalled, 'last_error': state.get('last_error'),
            'dead_lettered_count': len(dead), 'dead_lettered': dead[-10:]}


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
