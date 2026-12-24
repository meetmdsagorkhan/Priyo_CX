"""Round 2.7 — one agent status for the whole helpdesk, automatic Away, and status-aware assignment.

The status is the existing per-agent record (kind 'chat_presence', one row per agent) that website chat already
reads: Available / Busy / Break / Offline. This module:

* lets every agent set it from the top bar (``GET|PUT /cx/desk/me/status``);
* takes a heartbeat from every open Priyo tab (``POST /cx/desk/me/heartbeat``, about once a minute, with the seconds
  since the agent last used the page). An Available agent idle for the set minutes, or with no tab open for that
  long, is set Away automatically (stored as Offline with ``auto_away``); using Priyo again puts them back to what
  they had. Background work (``sweep``) catches closed tabs;
* when "Give new tickets only to agents who are Available" is on, adds every agent who is not Available to the
  set automatic assignment skips (``not_available``). Agents who never set a status count as Available, so turning
  the switch on never leaves a department with nobody;
* lists the agents of the departments the viewer can read with status, open tickets and active chats
  (``GET /cx/desk/agent-statuses``) for the live board.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk')

STATUSES = ('available', 'busy', 'break', 'offline')
KIND = 'chat_presence'


def _iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def _parse(text):
    try:
        when = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _row(db, agent_id):
    return db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KIND, WorkspaceRecord.author_id == agent_id)
                      .order_by(WorkspaceRecord.created_at)).first()


def _tunable(db, key):
    from .core import config
    try:
        return config.get(db, key)
    except Exception:  # noqa: BLE001 - settings table missing (Zammad mode): defaults
        return config.BY_KEY[key]['default']


def view(row) -> dict:
    """One availability truth (D25): never-set reads Available everywhere
    (status menu, chat accept, widget) with ``set`` False until the agent
    actually chooses a status. A heartbeat row alone is not a choice."""
    data = (row.data or {}) if row is not None else {}
    status = data.get('status') if row is not None else None
    return {'status': status or 'available',
            'set': bool(data.get('status_set')) if row is not None else False,
            'auto_away': bool(data.get('auto_away')),
            'note': data.get('note', ''), 'last_active_at': data.get('last_active_at'),
            'since': timestamp(row.updated_at) if row is not None else None}


def _write(db, row, user_id, data, actor=None, action='agent.status_set', detail=None):
    if row is None:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind=KIND, group_id=0, ticket_id=None, author_id=user_id, data=data)
        db.add(row)
        db.flush()
    else:
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    if actor is not None:
        audit(db, row, actor, action, detail or {'status': data.get('status')})
    return row


def set_status(db, user, status: str, note: str | None = None):
    row = _row(db, user.id)
    data = dict((row.data or {}) if row is not None else {})
    data.update(status=status, status_set=True, auto_away=False,
                last_active_at=_iso(datetime.now(timezone.utc)))
    data.pop('before_away', None)
    data.pop('away_since', None)
    if note is not None:
        data['note'] = note
    return _write(db, row, user.id, data, user)


def heartbeat(db, user, idle_seconds: int, now=None) -> dict:
    """Record that a Priyo tab is open; set Away when idle too long, or back from Away when used again."""
    now = now or datetime.now(timezone.utc)
    row = _row(db, user.id)
    data = dict((row.data or {}) if row is not None else {'status': 'available'})
    minutes = int(_tunable(db, 'agent_auto_away_minutes') or 0)
    active_at = now - timedelta(seconds=max(0, idle_seconds))
    previous = _parse(data.get('last_active_at'))
    data['last_active_at'] = _iso(max(active_at, previous) if previous else active_at)
    data['tab_seen_at'] = _iso(now)
    changed = None
    # Hysteresis (D45): Away needs the full idle period, returning needs
    # activity within the last minute — a wide band, so hovering at the
    # threshold cannot flap. Auto transitions write no audit row.
    if data.get('auto_away') and idle_seconds < 60:
        data.update(status=data.pop('before_away', 'available'), auto_away=False)
        data.pop('away_since', None)
        changed = 'back'
    elif minutes and data.get('status', 'available') == 'available' and not data.get('auto_away') \
            and idle_seconds >= minutes * 60:
        data.update(before_away='available', status='offline', auto_away=True,
                    away_since=_iso(active_at))
        changed = 'away'
    if row is None and changed is None:
        # Never-set agents stay "never set" (counted as Available); keep only the activity time.
        data.setdefault('status', 'available')
        data.setdefault('status_set', False)
    # Auto transitions are presence noise, not business events: no audit
    # row (manual status choices still audit via set_status).
    row = _write(db, row, user.id, data)
    return {**view(row), 'changed': changed}


def sweep(sessions, now=None) -> dict:
    """Background: Available agents with no tab seen and no activity for the set minutes become Away."""
    now = now or datetime.now(timezone.utc)
    with sessions() as db:
        minutes = int(_tunable(db, 'agent_auto_away_minutes') or 0)
        if not minutes:
            return {'away': 0}
        limit = now - timedelta(minutes=minutes)
        count = 0
        for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KIND)):
            data = dict(row.data or {})
            if data.get('status') != 'available':
                continue
            seen = [t for t in (_parse(data.get('tab_seen_at')), _parse(data.get('socket_seen_at')),
                                _parse(data.get('last_active_at'))) if t]
            if not seen or max(seen) > limit:
                continue  # never seen through a heartbeat (older records), or still around
            data.update(before_away='available', status='offline', auto_away=True,
                        away_since=_iso(max(seen)))
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
            count += 1
        db.commit()
    return {'away': count}


def not_available(db, agent_ids=None) -> set:
    """Agents automatic assignment should skip because of their status (empty when the switch is off)."""
    if not _tunable(db, 'routing_by_status'):
        return set()
    out = set()
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KIND)):
        if agent_ids is not None and row.author_id not in agent_ids:
            continue
        if (row.data or {}).get('status', 'offline') != 'available':
            out.add(row.author_id)
    return out


# ------------------------------------------------------------------ API


class StatusIn(StrictModel):
    status: Literal['available', 'busy', 'break', 'offline']
    note: str | None = Field(default=None, max_length=120)


class HeartbeatIn(StrictModel):
    idle_seconds: int = Field(ge=0, le=7 * 24 * 3600, strict=True)


@router.get('/me/status')
def my_status(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return {**view(_row(db, user.id)), 'routing_by_status': bool(_tunable(db, 'routing_by_status')),
                'auto_away_minutes': int(_tunable(db, 'agent_auto_away_minutes') or 0)}


@router.put('/me/status', dependencies=[Depends(mutation)])
def put_status(payload: StatusIn, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = set_status(db, user, payload.status, payload.note.strip() if payload.note is not None else None)
        return view(row)


@router.post('/me/heartbeat', dependencies=[Depends(mutation)])
def post_heartbeat(payload: HeartbeatIn, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        return heartbeat(db, user, payload.idle_seconds)


@router.get('/agent-statuses')
def agent_statuses(request: Request, user=Depends(identity)):
    """Agents of the departments the viewer can read: status, open tickets, active chats (the live board)."""
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        raise HTTPException(403, 'No department access.')
    if request.app.state.config.core_backend != 'local':
        return {'items': [], 'local_core': False}
    from .chat_ops import _active_chat_counts
    from .core.inboxes import department_agents, open_counts
    with request.app.state.sessions() as db:
        agents: dict[int, dict] = {}
        for group_id in sorted(readable):
            for agent_id, name, _ in department_agents(db, group_id):
                entry = agents.setdefault(agent_id, {'agent_id': agent_id, 'name': name, 'group_ids': []})
                entry['group_ids'].append(group_id)
        counts = open_counts(db, list(agents))
        chats = _active_chat_counts(db)
        rows = {r.author_id: r for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KIND))}
        routing = bool(_tunable(db, 'routing_by_status'))
    items = []
    for agent_id, entry in agents.items():
        items.append({**entry, **view(rows.get(agent_id)), 'open_tickets': int(counts.get(agent_id, 0)),
                      'active_chats': chats.get(agent_id, 0)})
    order = {'available': 0, 'busy': 1, 'break': 2, 'offline': 3}
    items.sort(key=lambda i: (order.get(i['status'], 4), (i['name'] or '').casefold()))
    return {'items': items, 'local_core': True, 'routing_by_status': routing}
