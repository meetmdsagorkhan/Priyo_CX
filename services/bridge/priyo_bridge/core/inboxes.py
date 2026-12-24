"""Settings for each way in (round 2.2): one mailbox or one messenger connection is an "inbox".

Each inbox has, all edited in Setup › Channels and all switched off until an administrator turns them on:

* **agents** — who gets this inbox's new conversations when automatic assignment is on
  (empty = everyone who can own tickets in the inbox's department);
* **auto_assign** / **max_open** — give each new conversation to the next agent in turn
  (round robin), skipping agents at ``max_open`` open tickets (0 = no limit), on leave, or
  marked unavailable; department routing rules are tried first and win when they assign;
* **greeting** — an automatic first answer to a new conversation;
* **business hours** (timezone and opening times per weekday) and an **away message** sent
  instead of the greeting outside them.

At most one automatic message is sent per new conversation, and never for automatic mail
(auto-replies, lists, mailer daemons), an import-only mailbox, or a switched-off connection.
It is stored on the ticket as a system message and goes through the outbox like any reply:
queued is not delivered. Stored in ``core_settings`` as ``inbox:<kind>:<id>``; no migration.
"""
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import func, select

from .directory import has_permission, permissions_of
from .models import CoreGroupMember, CoreInboundMail, CoreMessage, CoreSetting, CoreTicket, CoreUser

KINDS = ('mail', 'channel')
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')  # datetime.weekday() order
WORKWEEK = ('sun', 'mon', 'tue', 'wed', 'thu')
TIME = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
OPEN_STATES = ('new', 'open', 'pending reminder')
MAX_TEXT = 2000


def default_hours():
    return {d: ({'open': '09:00', 'close': '18:00'} if d in WORKWEEK else None) for d in DAYS}


DEFAULTS = {
    'agents': [], 'auto_assign': False, 'max_open': 0,
    'greeting_enabled': False, 'greeting': '',
    'hours_enabled': False, 'timezone': 'Asia/Dhaka', 'hours': None,
    'away_enabled': False, 'away_message': '',
}


class InboxError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def key(kind, account_id):
    return f'inbox:{kind}:{account_id}'


def get(db, kind, account_id):
    row = db.get(CoreSetting, key(kind, account_id))
    stored = (row.value or {}).get('value') if row is not None else None
    out = {**DEFAULTS, 'agents': [], 'hours': default_hours()}
    if isinstance(stored, dict):
        out.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return out


def _text(value, label):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise InboxError(f'{label} can have at most {MAX_TEXT} characters.')
    return value.strip()


def _hours(value):
    if not isinstance(value, dict) or set(value) - set(DAYS):
        raise InboxError('Give opening times for the days of the week.')
    out = {}
    for day in DAYS:
        slot = value.get(day)
        if slot is None:
            out[day] = None
            continue
        if not isinstance(slot, dict) or not TIME.match(str(slot.get('open', ''))) or not TIME.match(str(slot.get('close', ''))):
            raise InboxError('Opening times are written as HH:MM, for example 09:00.')
        if slot['open'] >= slot['close']:
            raise InboxError('Each day must close after it opens (for a day open past midnight, split it at 00:00).')
        out[day] = {'open': slot['open'], 'close': slot['close']}
    return out


def clean(given, existing):
    """The settings after applying ``given`` (only the keys it has) to ``existing``. Raises InboxError."""
    if not isinstance(given, dict):
        raise InboxError('Invalid settings.')
    unknown = set(given) - set(DEFAULTS)
    if unknown:
        raise InboxError(f'Unknown setting: {sorted(unknown)[0]}.')
    out = dict(existing)
    for name, value in given.items():
        if name in ('auto_assign', 'greeting_enabled', 'hours_enabled', 'away_enabled'):
            if type(value) is not bool:
                raise InboxError(f'{name} must be on or off.')
            out[name] = value
        elif name == 'agents':
            if not isinstance(value, list) or len(value) > 500 or any(type(v) is not int or v <= 1 for v in value):
                raise InboxError('Choose agents from the list.')
            out[name] = sorted(set(value))
        elif name == 'max_open':
            if type(value) is not int or not 0 <= value <= 500:
                raise InboxError('The open-ticket limit is a number from 0 (no limit) to 500.')
            out[name] = value
        elif name == 'timezone':
            if not isinstance(value, str) or value not in available_timezones():
                raise InboxError('Choose a time zone from the list, for example Asia/Dhaka.')
            out[name] = value
        elif name == 'hours':
            out[name] = _hours(value)
        else:
            out[name] = _text(value, 'The greeting' if name == 'greeting' else 'The away message')
    if out['greeting_enabled'] and not out['greeting']:
        raise InboxError('Write the greeting, or switch it off.')
    if out['away_enabled'] and not out['away_message']:
        raise InboxError('Write the away message, or switch it off.')
    if out['away_enabled'] and not out['hours_enabled']:
        raise InboxError('The away message needs business hours: switch them on, or switch the away message off.')
    if out['hours_enabled'] and not any(out['hours'].values()):
        raise InboxError('Business hours need at least one open day.')
    return out


def put(db, kind, account_id, value):
    row = db.get(CoreSetting, key(kind, account_id))
    if row is None:
        db.add(CoreSetting(key=key(kind, account_id), value={'value': value}))
    else:
        row.value = {'value': value}


def forget(db, kind, account_id):
    for name in (key(kind, account_id), 'rr:' + key(kind, account_id)):
        row = db.get(CoreSetting, name)
        if row is not None:
            db.delete(row)


def is_open(settings, now):
    """Inside business hours (always, when business hours are off)."""
    if not settings.get('hours_enabled'):
        return True
    try:
        local = now.astimezone(ZoneInfo(settings.get('timezone') or 'UTC'))
    except ZoneInfoNotFoundError:
        local = now
    slot = (settings.get('hours') or {}).get(DAYS[local.weekday()])
    if not slot:
        return False
    return slot['open'] <= local.strftime('%H:%M') < slot['close']


def automatic_text(settings, now):
    """('away' | 'greeting', text) for a new conversation now, or (None, None)."""
    if settings.get('hours_enabled') and settings.get('away_enabled') and settings.get('away_message') and not is_open(settings, now):
        return 'away', settings['away_message']
    if settings.get('greeting_enabled') and settings.get('greeting'):
        return 'greeting', settings['greeting']
    return None, None


def inbox_of(db, ticket_id):
    """('mail', account id) or ('channel', account id) a ticket came in through, or (None, None)."""
    mailbox = db.scalar(select(CoreInboundMail.account_id).where(CoreInboundMail.ticket_id == ticket_id)
                        .order_by(CoreInboundMail.id).limit(1))
    if mailbox is not None:
        return 'mail', mailbox
    for preferences in db.scalars(select(CoreMessage.preferences).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'customer')
                                  .order_by(CoreMessage.id).limit(5)):
        account_id = (preferences or {}).get('channel_account_id')
        if type(account_id) is int:
            return 'channel', account_id
    return None, None


def department_agents(db, group_id):
    """Active people who can own tickets in a department: [(id, name, email)], by name."""
    from .service_account import SERVICE_EMAIL
    rows = db.execute(select(CoreUser.id, CoreUser.firstname, CoreUser.lastname, CoreUser.email)
                      .join(CoreGroupMember, CoreGroupMember.user_id == CoreUser.id)
                      .where(CoreGroupMember.group_id == group_id, CoreGroupMember.access.in_(('change', 'full')),
                             CoreUser.active.is_(True), CoreUser.email != SERVICE_EMAIL)).all()
    out = []
    for uid, first, last, email in rows:
        if uid <= 1 or not has_permission(permissions_of(db, uid), 'ticket.agent'):
            continue
        out.append((uid, ' '.join(p for p in (first, last) if p) or email or f'Agent #{uid}', email or ''))
    return sorted(out, key=lambda r: (r[1].casefold(), r[0]))


def open_counts(db, agent_ids):
    if not agent_ids:
        return {}
    return dict(db.execute(select(CoreTicket.owner_id, func.count()).where(CoreTicket.owner_id.in_(list(agent_ids)),
                                                                          CoreTicket.state.in_(OPEN_STATES))
                           .group_by(CoreTicket.owner_id)).all())


def next_in_turn(db, turn_key, agent_ids, max_open=0, caps=None):
    """Round robin: the first agent after the last one given a conversation under ``turn_key``.

    Agents at ``max_open`` open tickets are skipped (0 = no limit), as are agents at their own
    capacity-profile cap in ``caps`` ({agent_id: max_open_tickets}). Returns None when nobody can
    take it; the conversation then stays unassigned and visible in the unassigned queue.
    """
    caps = caps or {}
    counts = open_counts(db, agent_ids) if (max_open or caps) else {}
    pool = sorted(a for a in set(agent_ids)
                  if (not max_open or counts.get(a, 0) < max_open)
                  and (not caps.get(a) or counts.get(a, 0) < caps[a]))
    if not pool:
        return None
    row = db.get(CoreSetting, 'rr:' + turn_key)
    last = (row.value or {}).get('value', 0) if row is not None else 0
    chosen = next((a for a in pool if a > last), pool[0])
    if row is None:
        db.add(CoreSetting(key='rr:' + turn_key, value={'value': chosen}))
    else:
        row.value = {'value': chosen}
    return chosen


def render_values(db, ticket, customer):
    from . import config
    from .reference import setting
    return {'title': ticket.title, 'number': ticket.number, 'product_name': setting(db, 'product_name'),
            'customer_name': ' '.join(p for p in (customer.firstname, customer.lastname) if p)
            or config.get(db, 'mail_customer_fallback_name')}


def now_text(db, kind, account_id, now=None):
    from ..db import utcnow
    return automatic_text(get(db, kind, account_id), now or utcnow())

