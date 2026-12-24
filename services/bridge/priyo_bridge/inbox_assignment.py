"""Inbox settings and teams as assignees (round 2.2).

Inbox settings (local core only, administrators):

* ``GET /cx/core/inboxes`` — every mailbox and messenger connection with its settings
  (``core/inboxes.py``) and the agents who could be chosen for it.
* ``PUT /cx/core/inboxes/{mail|channel}/{id}`` ``{"settings": {...}}`` — change some of them.

Automatic assignment (``auto_assign``) runs in the background loop after department routing
(``core_events``): a new or unassigned conversation from an inbox with automatic assignment on
goes to the next agent in turn among the inbox's agents who can own tickets in its department,
are not on leave, not marked unavailable for routing and under the inbox's open-ticket limit.
Nobody available: it stays unassigned (visible in the unassigned queue), never forced on someone.

Teams (``setup_teams`` records, Setup › People): a team belongs to one department and has
members. ``POST /cx/desk/tickets/{id}/team`` gives a ticket to a team: the ticket moves to the
team's department, keeps its owner if that person is a team member, otherwise goes to the next
member in turn when the team assigns automatically, otherwise is left unassigned for the team.
``GET`` reads the ticket's team. A ticket moved to another department afterwards has no team.
"""
import hashlib
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .workspace import audit, timestamp

log = logging.getLogger('priyo.inbox_assignment')

admin_router = APIRouter(prefix='/cx/core')
router = APIRouter(prefix='/cx/desk')


# ------------------------------------------------------------------ shared


def unavailable_agents(db, group_id, now=None):
    """Agents on leave now, marked unavailable for routing (Setup › capacity, leave), or not Available by status."""
    now = now or utcnow()
    out = set()
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind.in_(('agent_capacity', 'agent_leave')),
                                                         WorkspaceRecord.group_id == group_id)):
        data = row.data or {}
        agent = data.get('agent_id')
        if not isinstance(agent, int):
            continue
        if row.kind == 'agent_capacity' and data.get('available_for_routing', True) is False:
            out.add(agent)
        elif row.kind == 'agent_leave':
            try:
                if datetime.fromisoformat(data['starts_at']) <= now <= datetime.fromisoformat(data['ends_at']):
                    out.add(agent)
            except (KeyError, TypeError, ValueError):
                continue
    from .agent_status import not_available  # round 2.7: Busy / Break / Offline / Away, when the switch is on
    return out | not_available(db)


def _local(request):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')


# ------------------------------------------------------------------ inbox settings (administrators)


class InboxSettingsIn(StrictModel):
    settings: dict


def _inbox_rows(db):
    from .core.models import CoreChannelAccount, CoreGroup, CoreMailAccount
    from .core.channels import KINDS
    groups = {g.id: g.name for g in db.scalars(select(CoreGroup))}
    rows = []
    for m in db.scalars(select(CoreMailAccount).order_by(CoreMailAccount.id)):
        rows.append({'kind': 'mail', 'id': m.id, 'name': m.display_name or m.email, 'address': m.email, 'channel': 'email',
                     'label': 'Email', 'group_id': m.group_id, 'group_name': groups.get(m.group_id, ''), 'active': m.active,
                     'sends': m.mode == 'live'})
    for c in db.scalars(select(CoreChannelAccount).order_by(CoreChannelAccount.channel, CoreChannelAccount.id)):
        rows.append({'kind': 'channel', 'id': c.id, 'name': c.name, 'address': '', 'channel': c.channel,
                     'label': KINDS[c.channel]['label'], 'group_id': c.group_id, 'group_name': groups.get(c.group_id, ''),
                     'active': c.active, 'sends': True})
    return rows


def _account(db, kind, account_id):
    from .core.models import CoreChannelAccount, CoreMailAccount
    model = {'mail': CoreMailAccount, 'channel': CoreChannelAccount}.get(kind)
    account = db.get(model, account_id) if model else None
    if account is None:
        raise HTTPException(404, 'Not found')
    return account


@admin_router.get('/inboxes')
def list_inboxes(request: Request):
    from .core import inboxes
    from .core.mail_admin import _admin
    from zoneinfo import available_timezones
    _admin(request)
    with request.app.state.sessions() as db:
        agents_by_group = {}
        items = []
        for row in _inbox_rows(db):
            if row['group_id'] not in agents_by_group:
                agents_by_group[row['group_id']] = [{'id': a, 'name': n, 'email': e} for a, n, e in inboxes.department_agents(db, row['group_id'])]
            items.append({**row, 'settings': inboxes.get(db, row['kind'], row['id']), 'agents_available': agents_by_group[row['group_id']]})
    return {'items': items, 'days': list(inboxes.DAYS), 'timezones': sorted(available_timezones())}


@admin_router.put('/inboxes/{kind}/{account_id}', dependencies=[Depends(mutation)])
def update_inbox(kind: str, account_id: int, body: InboxSettingsIn, request: Request):
    from .core import inboxes
    from .core.mail_admin import _admin
    _admin(request)
    with request.app.state.sessions() as db:
        account = _account(db, kind, account_id)
        try:
            value = inboxes.clean(body.settings, inboxes.get(db, kind, account.id))
        except inboxes.InboxError as error:
            raise HTTPException(error.status, str(error)) from None
        allowed = {a for a, _, _ in inboxes.department_agents(db, account.group_id)}
        if 'agents' in body.settings and set(value['agents']) - allowed:
            raise HTTPException(422, 'Some chosen agents cannot own tickets in this connection\'s department.')
        inboxes.put(db, kind, account.id, value)
        db.commit()
        log.info('inbox_settings_saved kind=%s id=%s', kind, account.id)
        return {'settings': value}


def auto_assign(sessions, user, ticket_id):
    """Give an unassigned conversation to the next agent in turn for its inbox. Never raises.

    Runs as the automation account (``user``), after department routing had its chance.
    Race-safe (Wave 3): pool, capacity caps, the round-robin counter and the claim itself are
    one transaction, and the claim is a conditional UPDATE that only lands while the ticket is
    still unassigned — two ticks racing the same ticket cannot both assign it, and the counter
    never advances for a claim that lost. The owner-change event written here is what notifies
    the agent on the next event pass; a routing allocation + audit row record why.
    """
    from sqlalchemy import update as sa_update

    from .core import inboxes
    from .core.models import CoreTicket, CoreTicketEvent
    try:
        with sessions() as db:
            ticket = db.get(CoreTicket, ticket_id)
            if ticket is None or (ticket.owner_id or 1) > 1 or ticket.state in ('closed', 'merged', 'pending close'):
                return {'attempted': False, 'reason': 'not_unassigned'}
            kind, account_id = inboxes.inbox_of(db, ticket.id)
            if kind is None:
                return {'attempted': False, 'reason': 'no_inbox'}
            settings = inboxes.get(db, kind, account_id)
            if not settings['auto_assign']:
                return {'attempted': False, 'reason': 'off'}
            pool = [a for a, _, _ in inboxes.department_agents(db, ticket.group_id)]
            if settings['agents']:
                pool = [a for a in pool if a in set(settings['agents'])]
            away = unavailable_agents(db, ticket.group_id)
            pool = [a for a in pool if a not in away]
            caps = {}
            for row in db.scalars(select(WorkspaceRecord).where(
                    WorkspaceRecord.kind == 'agent_capacity', WorkspaceRecord.group_id == ticket.group_id)):
                data = row.data or {}
                if isinstance(data.get('agent_id'), int) and isinstance(data.get('max_open_tickets'), int):
                    caps[data['agent_id']] = data['max_open_tickets']
            agent = inboxes.next_in_turn(db, f'{kind}:{account_id}', pool, settings['max_open'], caps=caps)
            if agent is None:
                db.rollback()  # counter untouched: nobody took it
                return {'attempted': True, 'applied': False, 'reason': 'nobody_available'}
            claimed = db.execute(sa_update(CoreTicket).where(
                CoreTicket.id == ticket_id, CoreTicket.owner_id <= 1,
                CoreTicket.state.notin_(('closed', 'merged', 'pending close')),
            ).values(owner_id=agent, updated_at=utcnow()).execution_options(synchronize_session=False))
            if claimed.rowcount != 1:
                db.rollback()
                return {'attempted': True, 'applied': False, 'reason': 'already_assigned'}
            db.add(CoreTicketEvent(ticket_id=ticket_id, actor_id=getattr(user, 'id', None), action='update',
                                   field='owner_id', old_value='1', new_value=str(agent)))
            allocation = WorkspaceRecord(
                id=hashlib.sha256(f'inbox-assign:{ticket_id}:{agent}:{utcnow().isoformat()}'.encode()).hexdigest()[:32],
                kind='routing_allocations', group_id=ticket.group_id, ticket_id=ticket_id,
                author_id=getattr(user, 'id', 1) or 1,
                data={'rule_id': None, 'rule_name': f'Inbox {kind}:{account_id}', 'mode': 'round_robin',
                      'outcome': 'assigned', 'owner_id': agent, 'trigger': 'inbox',
                      'max_open': settings['max_open'], 'capacity_cap': caps.get(agent)})
            db.add(allocation)
            db.flush()
            audit(db, allocation, user, 'routing.assigned',
                  {'owner_id': agent, 'inbox': f'{kind}:{account_id}', 'mode': 'round_robin'})
            db.commit()
        return {'attempted': True, 'applied': True, 'owner_id': agent, 'inbox': f'{kind}:{account_id}'}
    except Exception as exc:  # noqa: BLE001 - assignment must never stop the event loop
        log.exception('inbox_auto_assign_failed ticket=%s', ticket_id)
        return {'attempted': True, 'applied': False, 'error': str(exc)[:200]}


# ------------------------------------------------------------------ teams as assignees


class TicketTeamIn(StrictModel):
    team_id: str | None = Field(default=None, max_length=32)


def _team_link_id(ticket_id):
    return hashlib.sha256(f'ticket-team:{ticket_id}'.encode()).hexdigest()[:32]


def _team_json(row, group_names=None):
    data = row.data or {}
    return {'id': row.id, 'name': data.get('name') or '', 'group_id': row.group_id,
            'group_name': (group_names or {}).get(row.group_id, ''), 'member_ids': list(data.get('member_ids') or []),
            'auto_assign': bool(data.get('auto_assign'))}


def _readable(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _live_team(db, team_id):
    row = db.get(WorkspaceRecord, team_id) if team_id else None
    if row is None or row.kind != 'setup_teams' or (row.data or {}).get('_deleted'):
        return None
    return row


@router.get('/teams')
def list_teams(request: Request, user=Depends(identity)):
    readable = _readable(user)
    with request.app.state.sessions() as db:
        rows = [r for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'setup_teams',
                                                                     WorkspaceRecord.group_id.in_(readable)))
                if not (r.data or {}).get('_deleted')]
        names = _department_names(request, db)
        items = sorted((_team_json(r, names) for r in rows), key=lambda t: (t['group_name'].casefold(), t['name'].casefold()))
    return {'items': items}


def _department_names(request, db):
    if request.app.state.config.core_backend == 'local':
        from .core.models import CoreGroup
        return {g.id: g.name for g in db.scalars(select(CoreGroup))}
    return {}


def _ticket(user, ticket_id, write=False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


@router.get('/tickets/{ticket_id}/team')
def ticket_team(ticket_id: int, request: Request, user=Depends(identity)):
    ticket = _ticket(user, ticket_id)
    with request.app.state.sessions() as db:
        link = db.get(WorkspaceRecord, _team_link_id(ticket_id))
        team = _live_team(db, (link.data or {}).get('team_id')) if link is not None else None
        if team is None or team.group_id != ticket.get('group_id'):
            return {'team': None}
        return {'team': _team_json(team, _department_names(request, db)), 'assigned_at': timestamp(link.updated_at)}


def _eligible(request, user, db, group_id):
    if request.app.state.config.core_backend == 'local':
        from .core.inboxes import department_agents
        return [a for a, _, _ in department_agents(db, group_id)]
    from .sla_routing import _eligible_owners
    return [a for a in _eligible_owners(user, group_id) if isinstance(a, int) and a > 1]


def _next_member(db, team_id, pool):
    """Round robin over team members (bridge counter record)."""
    if not pool:
        return None
    counter_id = hashlib.sha256(f'team-turn:{team_id}'.encode()).hexdigest()[:32]
    row = db.get(WorkspaceRecord, counter_id)
    last = (row.data or {}).get('last', 0) if row is not None else 0
    chosen = next((a for a in sorted(pool) if a > last), min(pool))
    if row is None:
        db.add(WorkspaceRecord(id=counter_id, kind='team_turns', group_id=1, ticket_id=None, author_id=1, data={'last': chosen}))
    else:
        row.data = {'last': chosen}
        row.updated_at = utcnow()
        row.version += 1
    return chosen


@router.post('/tickets/{ticket_id}/team', dependencies=[Depends(mutation)])
def give_to_team(ticket_id: int, body: TicketTeamIn, request: Request, user=Depends(identity)):
    ticket = _ticket(user, ticket_id, write=True)
    sessions = request.app.state.sessions
    if body.team_id is None:
        with sessions.begin() as db:
            link = db.get(WorkspaceRecord, _team_link_id(ticket_id))
            if link is not None:
                link.data = {**(link.data or {}), 'team_id': None}
                link.updated_at = utcnow()
                link.version += 1
                audit(db, link, user, 'ticket.team_cleared', {'ticket_id': ticket_id})
        return {'team': None, 'owner_id': ticket.get('owner_id')}
    with sessions() as db:
        team = _live_team(db, body.team_id)
        if team is None or team.group_id not in _readable(user):
            raise HTTPException(404, 'Team not found.')
        group_id, team_id = team.group_id, team.id
        from .setup_common import get_singleton
        switch = get_singleton(db, 'setup_team_assignment', group_id)
        if switch and (switch.get('data') or {}).get('enabled') is False:
            raise HTTPException(409, 'Team assignment is switched off for this department (Setup › People).')
        members = [m for m in (team.data or {}).get('member_ids') or [] if isinstance(m, int)]
        eligible = set(_eligible(request, user, db, group_id))
        members_ok = [m for m in members if m in eligible]
        owner = ticket.get('owner_id') or 1
        if owner not in members_ok:
            owner = 1
            if (team.data or {}).get('auto_assign'):
                away = unavailable_agents(db, group_id)
                owner = _next_member(db, team_id, [m for m in members_ok if m not in away]) or 1
                db.commit()
        team_name = (team.data or {}).get('name') or ''
    changes = {}
    if ticket.get('group_id') != group_id:
        changes['group_id'] = group_id
    if owner != (ticket.get('owner_id') or 1):
        changes['owner_id'] = owner
    if changes:
        response = user.client.put(f'/api/v1/tickets/{ticket_id}', json=changes)
        if response.status_code != 200:
            detail = ''
            try:
                detail = response.json().get('error') or ''
            except ValueError:
                pass
            raise HTTPException(response.status_code if response.status_code in (403, 404, 409, 422) else 502,
                                detail or 'The ticket could not be given to the team.')
    with sessions.begin() as db:
        link_id = _team_link_id(ticket_id)
        link = db.get(WorkspaceRecord, link_id)
        data = {'team_id': team_id, 'team_name': team_name, 'by': user.id}
        if link is None:
            link = WorkspaceRecord(id=link_id, kind='ticket_teams', group_id=group_id, ticket_id=ticket_id, author_id=user.id, data=data)
            db.add(link)
            db.flush()
        else:
            link.data, link.group_id, link.updated_at = data, group_id, utcnow()
            link.version += 1
        audit(db, link, user, 'ticket.team_assigned', {'ticket_id': ticket_id, 'team_id': team_id, 'owner_id': owner,
                                                       'moved_department': 'group_id' in changes})
    return {'team': {'id': team_id, 'name': team_name, 'group_id': group_id}, 'owner_id': owner,
            'moved_department': 'group_id' in changes}
