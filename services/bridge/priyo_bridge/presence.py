"""Live ticket presence for Priyo CX, Increment 28.

Closes the second half of checklist row 6 (CHECKLIST-VERIFY.md):
post-write collision detection existed (structured 409, advisory
lock, audit — ``ticket_conflicts.py``), but there was no live
presence warning — "grep for ``presence|currently viewing`` finds
no live presence/typing/viewing warning". This is that live half.

How it works
------------
* An agent viewing or editing a ticket heartbeats every 30 seconds
  (``POST /cx/desk/tickets/{id}/presence``). The heartbeat is an
  upsert on a deterministic record id (ticket + agent), so a
  re-heartbeat never duplicates.
* ``GET /cx/desk/tickets/{id}/presence`` lists the *other* agents
  currently on the ticket — name, viewing/editing, and since when.
  Expired heartbeats (older than ``PRESENCE_TTL_SECONDS``) are
  pruned on read, so a closed tab or a crashed browser stops
  showing up within ~90 seconds.
* ``DELETE`` removes the caller's presence when they leave a ticket.

What presence is — and is not
------------------------------
* Best-effort. A missed heartbeat, a slow network or a second
  browser tab can all make the list stale or empty. The UI says
  "also here", never "only you are here".
* A warning, never a block. Presence never stops an agent from
  opening, editing or saving a ticket. The post-write conflict
  detection is still the enforcement: if two agents do save over
  each other, the 409 tells them.
* Presence rows hold agent ids and names only — no message bodies,
  no customer data, no keystrokes.

Datetimes
---------
All comparisons go through ``workspace.timestamp()``: SQLite drops
tzinfo on read-back, so comparing a stored ``updated_at`` with an
aware ``now`` would crash. The heartbeat refreshes ``updated_at``
explicitly, because ``WorkspaceRecord.updated_at`` has no
``onupdate`` — a heartbeat that did not move ``updated_at`` would
look expired immediately.
"""
import hashlib
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import select, update

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

# Heartbeat every 30s from the UI; three missed beats means gone.
PRESENCE_TTL_SECONDS = 90
PRESENCE_MODES = ('viewing', 'editing', 'typing')


def _presence_id(ticket_id, agent_id):
    return hashlib.sha256(
        f'presence:{ticket_id}:{agent_id}'.encode()).hexdigest()[:32]


def _is_live(row, now):
    """True when the heartbeat is still inside its TTL."""
    return timestamp(row.updated_at) + timedelta(seconds=PRESENCE_TTL_SECONDS) > now


def _prune(db, ticket_id, now):
    """Delete expired presence rows for a ticket; return the live ones."""
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'ticket_presence',
               WorkspaceRecord.ticket_id == ticket_id)))
    live = []
    for row in rows:
        if _is_live(row, now):
            live.append(row)
        else:
            db.delete(row)
    return live


def _present(row):
    data = row.data or {}
    return {
        'agent_id': data.get('agent_id'),
        'agent_name': data.get('agent_name') or 'Agent',
        'mode': data.get('mode') or 'viewing',
        'typing': (data.get('mode') == 'typing'),
        'since': timestamp(row.created_at).isoformat().replace('+00:00', 'Z'),
        'last_seen': timestamp(row.updated_at).isoformat().replace('+00:00', 'Z'),
    }


class PresencePayload(StrictModel):
    mode: str = Field(default='viewing', max_length=20)

    @model_validator(mode='after')
    def valid_mode(self):
        if self.mode not in PRESENCE_MODES:
            raise ValueError('mode must be viewing, editing or typing.')
        return self


@router.post('/tickets/{id}/presence', dependencies=[Depends(mutation)])
def heartbeat(id: int, payload: PresencePayload, request: Request, user=Depends(identity)):
    """Record (or refresh) that the caller is on this ticket."""
    checked(user, id)
    # D-T6: a Viewer heartbeat is viewing-only. Typing/editing from a
    # read-only role is downgraded, never stored, so it can never
    # raise a collision warning for working agents.
    mode = 'viewing' if user.read_only else payload.mode
    now = timestamp(utcnow())
    record_id = _presence_id(id, user.id)
    with request.app.state.sessions.begin() as db:
        _prune(db, id, now)
        row = db.get(WorkspaceRecord, record_id)
        if row is None:
            row = WorkspaceRecord(
                id=record_id, kind='ticket_presence', group_id=0,
                ticket_id=id, author_id=user.id,
                data={'agent_id': user.id, 'agent_name': user.name,
                      'mode': mode})
            db.add(row)
            db.flush()
        else:
            # Version-guarded refresh; a concurrent heartbeat from
            # another tab of the same agent re-reads and retries once.
            for _ in range(2):
                claimed = db.execute(
                    update(WorkspaceRecord)
                    .where(WorkspaceRecord.id == record_id,
                           WorkspaceRecord.version == row.version)
                    .values(data={'agent_id': user.id,
                                  'agent_name': user.name,
                                  'mode': mode},
                            version=WorkspaceRecord.version + 1,
                            updated_at=utcnow())
                    .execution_options(synchronize_session=False))
                if claimed.rowcount == 1:
                    break
                db.flush()
                row = db.get(WorkspaceRecord, record_id)
                if row is None:
                    break
            else:
                # Best-effort: the heartbeat is advisory, never an
                # error the agent has to deal with.
                pass
        db.refresh(row)
        others = [_present(r) for r in _prune(db, id, now)
                  if (r.data or {}).get('agent_id') != user.id]
    colliding = [o for o in others if o['mode'] in ('editing', 'typing')]
    return {'ticket_id': id, **_present(row), 'others': others,
            'collision_warning': (f"{colliding[0]['agent_name']} is also working on this ticket."
                                  if colliding else None),
            'expires_in_seconds': PRESENCE_TTL_SECONDS}


@router.get('/tickets/{id}/presence')
def present(id: int, request: Request, user=Depends(identity)):
    """Other agents currently on this ticket (never the caller)."""
    checked(user, id)
    now = timestamp(utcnow())
    with request.app.state.sessions.begin() as db:
        live = _prune(db, id, now)
    others = [_present(row) for row in live
              if (row.data or {}).get('agent_id') != user.id]
    colliding = [o for o in others if o['mode'] in ('editing', 'typing')]
    return {'ticket_id': id, 'present': others,
            'collision_warning': (f"{colliding[0]['agent_name']} is also working on this ticket."
                                  if colliding else None)}


@router.delete('/tickets/{id}/presence', dependencies=[Depends(mutation)])
def leave(id: int, request: Request, user=Depends(identity)):
    """Remove the caller's presence when they leave the ticket."""
    checked(user, id)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _presence_id(id, user.id))
        if row is not None:
            db.delete(row)
    return {'ticket_id': id, 'status': 'left'}
