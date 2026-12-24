"""Live updates for the agent desk on the local core: ``GET /cx/desk/stream`` (server-sent events).

The browser keeps one connection open. Every couple of seconds the bridge looks at the core's ticket
history for new rows in departments this agent can read, and at the agent's own new notifications,
and sends a small hint; the desk then re-reads through the normal checked API. No ticket content
travels on the stream, so a hint can never show something the agent may not read.

* ``event: ticket``        ``{"ids": [12, 15]}`` tickets that changed
* ``event: notification``  ``{"count": 2}`` new bell items since the last hint
* a comment line every 20 s keeps proxies from closing an idle connection.

The stream ends after a few minutes; the browser's EventSource reconnects at once, which signs the
agent in again (so a removed department or a signed-out session takes effect within minutes).
Ticket frames carry ``id: <last event id>``; on reconnect the browser
sends it back as ``Last-Event-ID`` and the stream resumes after it, so
changes during a disconnect are hinted, not lost (capped lookback).
Answers 404 unless BRIDGE_CORE_BACKEND=local.
"""
import asyncio
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from .db import WorkspaceRecord, utcnow
from .native import identity

router = APIRouter(prefix='/cx/desk')

POLL_SECONDS = 2.0
KEEPALIVE_SECONDS = 20.0
LIFETIME_SECONDS = 300.0
MAX_IDS = 50


def _start(sessions):
    from .core.models import CoreTicketEvent
    with sessions() as db:
        return db.scalar(select(func.max(CoreTicketEvent.id))) or 0


def _changes(sessions, after, readable, user_id, since):
    """(new last id, changed ticket ids readable by the agent, new notifications for the agent)."""
    from .core.models import CoreTicket, CoreTicketEvent
    with sessions() as db:
        rows = db.execute(select(CoreTicketEvent.id, CoreTicketEvent.ticket_id, CoreTicket.group_id)
                          .join(CoreTicket, CoreTicket.id == CoreTicketEvent.ticket_id)
                          .where(CoreTicketEvent.id > after).order_by(CoreTicketEvent.id).limit(500)).all()
        notes = db.scalar(select(func.count(WorkspaceRecord.id)).where(
            WorkspaceRecord.kind == 'agent_notifications', WorkspaceRecord.author_id == user_id,
            WorkspaceRecord.created_at > since)) or 0
    last = rows[-1].id if rows else after
    ids = list(dict.fromkeys(r.ticket_id for r in rows if r.group_id in readable))[:MAX_IDS]
    return last, ids, notes


def _frame(event, data, event_id=None):
    head = f'id: {event_id}\n' if event_id is not None else ''
    return f'{head}event: {event}\ndata: {json.dumps(data, separators=(",", ":"))}\n\n'


MAX_RESUME_LOOKBACK = 5000


def _resume_after(sessions, last_event_id):
    """Start position: the client's Last-Event-ID when sane, else now.

    A forged or ancient id cannot replay unbounded history: lookback
    is capped, and an id ahead of the table starts from now.
    """
    current = _start(sessions)
    try:
        wanted = int(last_event_id)
    except (TypeError, ValueError):
        return current
    if wanted < 0 or wanted > current:
        return current
    return max(wanted, current - MAX_RESUME_LOOKBACK)


@router.get('/stream')
async def stream(request: Request, user=Depends(identity)):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    sessions = request.app.state.sessions
    poll = POLL_SECONDS
    lifetime = LIFETIME_SECONDS

    resume = request.headers.get('last-event-id')
    async def events():
        last = await asyncio.to_thread(_resume_after, sessions, resume)
        since = utcnow()
        started = quiet = time.monotonic()
        yield 'retry: 3000\n\n'
        while time.monotonic() - started < lifetime:
            if await request.is_disconnected():
                return
            await asyncio.sleep(poll)
            checked_at = utcnow()
            last, ids, notes = await asyncio.to_thread(_changes, sessions, last, readable, user.id, since)
            since = checked_at
            if ids:
                yield _frame('ticket', {'ids': ids}, event_id=last)
                quiet = time.monotonic()
            if notes:
                yield _frame('notification', {'count': notes})
                quiet = time.monotonic()
            if time.monotonic() - quiet >= KEEPALIVE_SECONDS:
                yield ': keep-alive\n\n'
                quiet = time.monotonic()

    return StreamingResponse(events(), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
