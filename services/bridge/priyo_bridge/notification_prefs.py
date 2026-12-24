"""Round 2.8 — what each agent wants to hear about, and where.

Kinds of ticket notification (made by ``core_events`` and by @mentions in ``inbox``):
assigned, mention, customer_reply, snooze_ended and new_ticket (a new ticket nobody owns in one of the
agent's departments). Ways: ``bell`` (the notification centre), ``email`` and ``browser`` (a pop-up from an
open Priyo tab; needs the bell, because the tab learns about new items from it).

Emails go through the outbox like every other mail, from the ticket department's mailbox, with fixed
request ids so a repeated event never sends twice. They contain the ticket number and subject, never customer
message text. Assignment emails keep their own helpdesk switch (``email_notify_owner``, sent at once by
``core/tickets.py``); the others need ``notify_email`` (off by default) in Setup › Channels › Advanced.
"""
from fastapi import APIRouter, Depends, Request
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation

router = APIRouter(prefix='/cx/desk')

KINDS = {
    'assigned': 'A ticket is assigned to me',
    'mention': 'Someone mentions me in a private note',
    'customer_reply': 'A customer writes on a ticket I own',
    'snooze_ended': 'A snoozed ticket I own wakes up',
    'new_ticket': 'A new ticket nobody owns arrives in my department',
    'status_changed': 'Someone changes the status of a ticket I own',
    'email_failed': 'An email on a ticket I own fails to send',
    'sla_warning': 'A ticket I own is about to miss its SLA',
    'sla_breach': 'A ticket I own has missed its SLA',
}
WAYS = ('bell', 'email', 'browser')
DEFAULTS = {
    'assigned': {'bell': True, 'email': True, 'browser': True},
    'mention': {'bell': True, 'email': True, 'browser': True},
    'customer_reply': {'bell': True, 'email': False, 'browser': True},
    'snooze_ended': {'bell': True, 'email': False, 'browser': True},
    # Fresh-workspace defaults (D41): the bell is on, so a new team is
    # never silent; email stays opt-in.
    'new_ticket': {'bell': True, 'email': False, 'browser': True},
    'status_changed': {'bell': True, 'email': False, 'browser': True},
    'email_failed': {'bell': True, 'email': False, 'browser': True},
    'sla_warning': {'bell': True, 'email': False, 'browser': True},
    'sla_breach': {'bell': True, 'email': True, 'browser': True},
}


def _id(user_id):
    return f'notif-pref-{user_id}'


def preferences(db, user_id):
    """{kind: {bell, email, browser}} with defaults filled in."""
    row = db.get(WorkspaceRecord, _id(user_id))
    stored = (row.data or {}) if row is not None else {}
    out = {}
    for kind, default in DEFAULTS.items():
        given = stored.get(kind) if isinstance(stored.get(kind), dict) else {}
        out[kind] = {way: bool(given.get(way, default[way])) for way in WAYS}
        if not out[kind]['bell']:
            out[kind]['browser'] = False
    return out


def wants(db, user_id, kind, way):
    if kind not in DEFAULTS:
        return way == 'bell'
    return preferences(db, user_id)[kind][way]


def email_switch(db, kind):
    """(on, why not) for the helpdesk-wide switch that governs this kind's emails."""
    from .core import config
    from .core.reference import setting
    if kind == 'assigned':
        on = bool(setting(db, 'email_notify_owner'))
        return on, '' if on else 'Assignment emails are switched off for the helpdesk (Setup › General).'
    on = bool(config.get(db, 'notify_email'))
    return on, '' if on else 'Notification emails are switched off for the helpdesk (Setup › Channels › Advanced › Agent notifications).'


def ticket_link(db, ticket_id):
    from .core import config
    base = (config.get(db, 'notify_link_base') or '').strip().rstrip('/')
    if not base.startswith('https://') or not ticket_id:
        return ''
    return f'{base}/priyo/workspace/#tickets?ticket={ticket_id}'


def queue_email(db, *, record_id, recipient_id, ticket_id, group_id, kind, title):
    """Queue one notification email when the agent wants it and the helpdesk allows it. Returns the reason if not."""
    from .core.mail import has_sender
    from .core.models import CoreOutbox, CoreUser
    if kind == 'assigned':
        return 'assignment emails are sent by the ticket change itself'
    if not wants(db, recipient_id, kind, 'email'):
        return 'not wanted'
    on, why = email_switch(db, kind)
    if not on:
        return why
    person = db.get(CoreUser, recipient_id)
    if person is None or not person.active or not person.email:
        return 'agent has no email address'
    if not has_sender(db, group_id):
        return 'department has no sending mailbox'
    request_id = f'notify:{record_id}'
    if db.query(CoreOutbox.id).filter(CoreOutbox.request_id == request_id).first() is not None:
        return 'already queued'
    link = ticket_link(db, ticket_id)
    body = (f'{title}\n\n' + (f'Open it: {link}\n\n' if link else 'Open the helpdesk to read it.\n\n')
            + 'You get this email because of your notification settings in Priyo Helpdesk '
              '(Setup › Personal › Notifications). It contains no customer message text.')
    db.add(CoreOutbox(request_id=request_id, message_id=None, purpose='notification', recipient=person.email,
                      payload={'subject': f'Priyo Helpdesk: {title}'[:200], 'body': body}, state='queued'))
    return ''


class WayChoice(StrictModel):
    bell: bool = True
    email: bool = False
    browser: bool = False


class PreferencesIn(StrictModel):
    preferences: dict[str, WayChoice] = Field(default_factory=dict, max_length=len(KINDS))


def _view(db, user):
    prefs = preferences(db, user.id)
    kinds = []
    for kind, label in KINDS.items():
        on, why = email_switch(db, kind)
        kinds.append({'key': kind, 'label': label, **prefs[kind], 'email_available': on, 'email_why_not': why})
    email = ''
    try:
        from .core.models import CoreUser
        person = db.get(CoreUser, user.id)
        email = (person.email or '') if person is not None else ''
    except Exception:  # noqa: BLE001 - Zammad mode has no core users; the address is then unknown
        email = ''
    return {'kinds': kinds, 'email_address': email}


@router.get('/me/notification-preferences')
def get_preferences(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _view(db, user)


@router.put('/me/notification-preferences', dependencies=[Depends(mutation)])
def put_preferences(payload: PreferencesIn, request: Request, user=Depends(identity)):
    from fastapi import HTTPException
    unknown = set(payload.preferences) - set(KINDS)
    if unknown:
        raise HTTPException(422, f'Unknown notification: {sorted(unknown)[0]}.')
    with request.app.state.sessions.begin() as db:
        current = preferences(db, user.id)
        for kind, choice in payload.preferences.items():
            current[kind] = {'bell': choice.bell, 'email': choice.email, 'browser': choice.browser and choice.bell}
        row = db.get(WorkspaceRecord, _id(user.id))
        if row is None:
            db.add(WorkspaceRecord(id=_id(user.id), kind='notification_prefs', group_id=1, ticket_id=None,
                                   author_id=user.id, data=current))
        else:
            row.data = current
            row.updated_at = utcnow()
    with request.app.state.sessions() as db:
        return _view(db, user)
