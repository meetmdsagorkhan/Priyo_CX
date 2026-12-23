"""Round 2.10 — inbox, team and satisfaction reports (local core).

* ``GET /cx/desk/reports/inboxes?days=30`` — tickets created in the window, per inbox they came in through
  (a mailbox or a messenger/API connection, ``core/inboxes.inbox_of``), else per channel (web form, phone, live
  chat, portal…): how many, still open, closed, average first-response and resolution hours, satisfaction.
* ``GET /cx/desk/reports/teams?days=30`` — the same per team (Setup › People › Teams) for tickets now given to the
  team, plus "No team"; with the team's member count.
* ``GET /cx/desk/reports/satisfaction?days=30`` — ratings given in the window (portal and email ratings alike):
  average, share satisfied (4-5), distribution, per department, per agent (the ticket's owner), per channel, and
  the latest comments.

Only tickets and ratings of departments the agent can read are counted. Ticket rows come from the same ticket
search as the other reports, so the same cap applies (``capped``).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from .db import CustomerSatisfaction, WorkspaceRecord, utcnow
from .native import identity

router = APIRouter(prefix='/cx/desk')

CHANNEL_LABELS = {
    'email': 'Email', 'web': 'Web form', 'phone': 'Phone', 'chat': 'Live chat', 'note': 'Created by an agent',
    'whatsapp message': 'WhatsApp', 'facebook direct-message': 'Messenger', 'instagram direct-message': 'Instagram',
    'telegram personal-message': 'Telegram', 'api message': 'API channel', 'sms': 'SMS',
}


def _local(request):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'These reports need Priyo\'s own core.')


def _readable(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _hours(start, end):
    return (end - start).total_seconds() / 3600 if start and end and end >= start else None


def _avg(values):
    return round(sum(values) / len(values), 1) if values else None


def _window_rows(user, days):
    from .reports_analytics import _fetch_window_tickets, _window
    start_day, end_day = _window(days)
    rows, capped = _fetch_window_tickets(user, start_day, end_day)
    readable = _readable(user)
    rows = [r for r in rows if isinstance(r, dict) and type(r.get('id')) is int and r.get('group_id') in readable]
    return start_day, end_day, rows, capped


def _ratings(db, ticket_ids):
    if not ticket_ids:
        return {}
    return {r.ticket_id: r.rating for r in db.scalars(select(CustomerSatisfaction).where(CustomerSatisfaction.ticket_id.in_(ticket_ids)))}


class _Bucket:
    def __init__(self, **info):
        self.info, self.tickets, self.open, self.closed = info, 0, 0, 0
        self.first, self.resolve, self.ratings = [], [], []

    def add(self, row, rating):
        from .reports_analytics import _parse_native
        self.tickets += 1
        state = (row.get('state') or '').lower()
        created = _parse_native(row.get('created_at'))
        if state in ('closed', 'merged'):
            self.closed += 1
            if (value := _hours(created, _parse_native(row.get('close_at')))) is not None:
                self.resolve.append(value)
        else:
            self.open += 1
        if (value := _hours(created, _parse_native(row.get('first_response_at')))) is not None:
            self.first.append(value)
        if rating is not None:
            self.ratings.append(rating)

    def json(self):
        return {**self.info, 'tickets': self.tickets, 'open': self.open, 'closed': self.closed,
                'avg_first_response_hours': _avg(self.first), 'avg_resolution_hours': _avg(self.resolve),
                'csat_responses': len(self.ratings), 'csat_average': round(sum(self.ratings) / len(self.ratings), 2) if self.ratings else None}


def _envelope(days, start_day, end_day, rows, capped, items, **extra):
    return {'days': days, 'from': start_day.isoformat(), 'to': end_day.isoformat(), 'tickets_in_window': len(rows),
            'items': items, 'capped': capped, 'generated_at': utcnow().isoformat(), **extra}


# ------------------------------------------------------------------ inboxes

def _inboxes(db, ticket_ids):
    """{ticket id: ('mail'|'channel', account id)} in two queries (the same rule as core/inboxes.inbox_of)."""
    from .core.models import CoreInboundMail, CoreMessage
    found = {}
    if not ticket_ids:
        return found
    for ticket_id, account_id in db.execute(select(CoreInboundMail.ticket_id, CoreInboundMail.account_id)
                                            .where(CoreInboundMail.ticket_id.in_(ticket_ids)).order_by(CoreInboundMail.id)):
        found.setdefault(ticket_id, ('mail', account_id))
    for ticket_id, preferences in db.execute(select(CoreMessage.ticket_id, CoreMessage.preferences)
                                             .where(CoreMessage.ticket_id.in_(ticket_ids), CoreMessage.kind == 'customer')
                                             .order_by(CoreMessage.id)):
        account_id = (preferences or {}).get('channel_account_id')
        if ticket_id not in found and type(account_id) is int:
            found[ticket_id] = ('channel', account_id)
    return found


@router.get('/reports/inboxes')
def inbox_report(request: Request, days: int = Query(default=30, ge=1, le=90), user=Depends(identity)):
    _local(request)
    from .core.channels import KINDS
    from .core.models import CoreChannelAccount, CoreMailAccount, CoreTicket
    start_day, end_day, rows, capped = _window_rows(user, days)
    ids = [r['id'] for r in rows]
    with request.app.state.sessions() as db:
        inboxes = _inboxes(db, ids)
        ratings = _ratings(db, ids)
        channels = dict(db.execute(select(CoreTicket.id, CoreTicket.channel).where(CoreTicket.id.in_(ids))).all()) if ids else {}
        mailboxes = {a.id: a for a in db.scalars(select(CoreMailAccount))}
        connections = {a.id: a for a in db.scalars(select(CoreChannelAccount))}
        buckets = {}
        for account in mailboxes.values():  # every inbox shows, even without tickets in the window
            if account.group_id in _readable(user):
                buckets[('mail', account.id)] = _Bucket(key=f'mail:{account.id}', kind='mail', id=account.id, name=account.email,
                                                        channel='Email', active=account.active, group_id=account.group_id)
        for account in connections.values():
            if account.group_id in _readable(user):
                buckets[('channel', account.id)] = _Bucket(key=f'channel:{account.id}', kind='channel', id=account.id,
                                                           name=account.name, channel=KINDS.get(account.channel, {}).get('label', account.channel),
                                                           active=account.active, group_id=account.group_id)
        for row in rows:
            where = inboxes.get(row['id'])
            if where is None or where not in buckets:
                channel = channels.get(row['id']) or 'note'
                where = ('other', channel)
                if where not in buckets:
                    label = CHANNEL_LABELS.get(channel, channel)
                    buckets[where] = _Bucket(key=f'other:{channel}', kind='other', id=None, name=label, channel=label, active=None,
                                             group_id=None)
            buckets[where].add(row, ratings.get(row['id']))
    items = sorted((b.json() for b in buckets.values()), key=lambda i: (-i['tickets'], i['kind'] == 'other', i['name'].casefold()))
    return _envelope(days, start_day, end_day, rows, capped, items)


# ------------------------------------------------------------------ teams

@router.get('/reports/teams')
def team_report(request: Request, days: int = Query(default=30, ge=1, le=90), user=Depends(identity)):
    _local(request)
    from .core.models import CoreGroup
    start_day, end_day, rows, capped = _window_rows(user, days)
    ids = [r['id'] for r in rows]
    readable = _readable(user)
    with request.app.state.sessions() as db:
        ratings = _ratings(db, ids)
        names = dict(db.execute(select(CoreGroup.id, CoreGroup.name)).all())
        teams = [t for t in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'setup_teams'))
                 if not (t.data or {}).get('_deleted') and t.group_id in readable]
        links = {r.ticket_id: r for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ticket_teams',
                                                                                    WorkspaceRecord.ticket_id.in_(ids)))} if ids else {}
    buckets = {t.id: _Bucket(key=t.id, id=t.id, name=(t.data or {}).get('name') or '', group_id=t.group_id,
                             group_name=names.get(t.group_id, ''), members=len((t.data or {}).get('member_ids') or [])) for t in teams}
    nobody = _Bucket(key='none', id=None, name='No team', group_id=None, group_name='', members=None)
    groups_of = {t.id: t.group_id for t in teams}
    for row in rows:
        link = links.get(row['id'])
        team_id = (link.data or {}).get('team_id') if link is not None else None
        # A ticket moved to another department afterwards has no team (inbox_assignment.py).
        bucket = buckets.get(team_id) if team_id in buckets and groups_of[team_id] == row.get('group_id') else nobody
        bucket.add(row, ratings.get(row['id']))
    items = sorted((b.json() for b in buckets.values()), key=lambda i: (-i['tickets'], i['name'].casefold()))
    return _envelope(days, start_day, end_day, rows, capped, items + [nobody.json()])


# ------------------------------------------------------------------ satisfaction

@router.get('/reports/satisfaction')
def satisfaction_report(request: Request, days: int = Query(default=30, ge=1, le=90), user=Depends(identity)):
    _local(request)
    from datetime import datetime, time, timezone

    from .core.models import CoreGroup, CoreTicket, CoreUser
    from .reports_analytics import _window
    start_day, end_day = _window(days)
    start = datetime.combine(start_day, time.min, tzinfo=timezone.utc)
    readable = _readable(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(CustomerSatisfaction).where(CustomerSatisfaction.group_id.in_(readable),
                                                                   CustomerSatisfaction.created_at >= start)
                               .order_by(CustomerSatisfaction.created_at.desc()))) if readable else []
        ids = [r.ticket_id for r in rows]
        tickets = {t.id: t for t in db.scalars(select(CoreTicket).where(CoreTicket.id.in_(ids)))} if ids else {}
        owner_ids = {t.owner_id for t in tickets.values() if t.owner_id and t.owner_id > 1}
        people = {u.id: f'{u.firstname} {u.lastname}'.strip() or (u.email or f'#{u.id}')
                  for u in db.scalars(select(CoreUser).where(CoreUser.id.in_(owner_ids)))} if owner_ids else {}
        names = dict(db.execute(select(CoreGroup.id, CoreGroup.name)).all())

    def summary(ratings):
        total = len(ratings)
        return {'responses': total, 'average': round(sum(ratings) / total, 2) if total else None,
                'satisfied_percent': round(100 * sum(1 for r in ratings if r >= 4) / total, 1) if total else None}

    def grouped(key_of, name_of):
        groups = {}
        for row in rows:
            key = key_of(row)
            groups.setdefault(key, []).append(row.rating)
        return sorted(({'key': key, 'name': name_of(key), **summary(values)} for key, values in groups.items()),
                      key=lambda i: (-i['responses'], str(i['name']).casefold()))

    def owner(row):
        ticket = tickets.get(row.ticket_id)
        return ticket.owner_id if ticket is not None and ticket.owner_id and ticket.owner_id > 1 else None

    def channel(row):
        ticket = tickets.get(row.ticket_id)
        return ticket.channel if ticket is not None else None

    distribution = {str(star): 0 for star in range(1, 6)}
    for row in rows:
        if 1 <= row.rating <= 5:
            distribution[str(row.rating)] += 1
    comments = [{'ticket_id': r.ticket_id, 'number': tickets[r.ticket_id].number if r.ticket_id in tickets else None,
                 'rating': r.rating, 'comment': r.comment, 'agent': people.get(owner(r)), 'created_at': r.created_at.isoformat()}
                for r in rows if r.comment][:50]
    return {'days': days, 'from': start_day.isoformat(), 'to': end_day.isoformat(), **summary([r.rating for r in rows]),
            'distribution': distribution,
            'by_department': grouped(lambda r: r.group_id, lambda key: names.get(key, f'Department {key}')),
            'by_agent': grouped(owner, lambda key: people.get(key, 'Nobody') if key else 'Nobody'),
            'by_channel': grouped(channel, lambda key: CHANNEL_LABELS.get(key, key or 'Unknown')),
            'comments': comments, 'generated_at': utcnow().isoformat()}
