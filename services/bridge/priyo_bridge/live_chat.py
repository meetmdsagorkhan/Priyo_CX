"""Live-chat backend model (Increment 12): a chat session IS a conversation.

A waiting chat is an unassigned conversation in the unified queue —
not a separate system. The bridge owns only the queue record: session
state, participants, and the message list. The visitor socket, agent
presence and actual message transport remain native Zammad (same-origin
WebSocket, cookie session — see docs/LIVE_CHAT.md). The bridge never
claims a stored agent message was delivered to the visitor: stored
messages carry delivery ``queued`` (the bridge accepted the write),
and only native Zammad can evidence visitor receipt.

Session lifecycle: ``waiting`` -> ``active`` -> ``closed``. Only an
agent with native ``chat.agent`` permission may accept a session or
send as an agent. Closing needs an explicit agent action and is
terminal: no message may be added to a closed session, and there is
no automatic retry or offline write queue.

Frontend contract (for the Increment 10 unified-inbox work):

* ``GET /cx/chat/queue`` — waiting sessions as unified-queue items:
  ``{session_id, channel: 'livechat', state: 'waiting', visitor_id,
  topic_id, created_at, waiting_seconds, messages_count, preview}``.
  The frontend renders these in the same queue as tickets, filtered
  by ``?source=livechat``; selecting one opens the session detail.
* ``GET /cx/chat/sessions/{id}`` — full session with messages.
* ``POST /cx/chat/sessions`` — create a session (visitor entry; the
  production visitor entry remains the native Zammad widget).
* ``POST /cx/chat/sessions/{id}/accept`` — agent accepts (chat.agent).
* ``POST /cx/chat/sessions/{id}/messages`` — append one message.
* ``POST /cx/chat/sessions/{id}/close`` — explicit close.
* ``POST /cx/chat/sessions/{id}/link-ticket`` — link the session to a
  native ticket id for transcript history (records the link only;
  transcript conversion itself stays native).
"""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/chat')

CHAT_SESSION_KIND = 'chat_session'
CHAT_TEXT_MAX_CHARS = 4096
CHAT_MAX_MESSAGES = 500
SESSION_STATES = ('waiting', 'active', 'closed')


class ChatSessionError(Exception):
    """Session state error (wrong state for the requested action)."""


def new_session(visitor_id, topic_id=None, origin=None, now=None):
    """Create a waiting session record. The visitor is identified by an
    opaque visitor token supplied by the caller; the bridge never
    invents a customer identity from it."""
    if not isinstance(visitor_id, str) or not visitor_id.strip() or len(visitor_id) > 120:
        raise ValueError('A chat session needs a visitor id of 1-120 characters.')
    if topic_id is not None and (type(topic_id) is not int or topic_id <= 0):
        raise ValueError('Chat topic id must be a positive integer.')
    moment = now or datetime.now(timezone.utc)
    return {
        'id': secrets.token_hex(16),
        'visitor_id': visitor_id.strip(),
        'topic_id': topic_id,
        'origin': origin,
        'state': 'waiting',
        'agent_id': None,
        'ticket_id': None,
        'messages': [],
        'created_at': moment.isoformat().replace('+00:00', 'Z'),
        'accepted_at': None,
        'closed_at': None,
    }


def accept_session(session, agent_id, now=None):
    """Accept a waiting session. Only a waiting session may be accepted;
    accepting never silently overwrites another agent's session."""
    if session['state'] != 'waiting':
        raise ChatSessionError('Only a waiting chat session can be accepted; this one is %s.' % session['state'])
    if type(agent_id) is not int or agent_id <= 0:
        raise ValueError('Accepting a chat session needs an agent id.')
    moment = now or datetime.now(timezone.utc)
    session = {**session, 'state': 'active', 'agent_id': agent_id,
               'accepted_at': moment.isoformat().replace('+00:00', 'Z')}
    return session


def post_message(session, sender, body, now=None):
    """Append one message. Agent messages need an active session;
    visitor messages are allowed while waiting or active. A closed
    session accepts nothing. Delivery is always ``queued`` — the bridge
    accepted the write; visitor receipt is native Zammad's evidence,
    never claimed here."""
    if session['state'] == 'closed':
        raise ChatSessionError('This chat session is closed. Start a new session instead of writing to a closed one.')
    if sender not in ('visitor', 'agent'):
        raise ValueError("Chat message sender must be 'visitor' or 'agent'.")
    if sender == 'agent' and session['state'] != 'active':
        raise ChatSessionError('An agent can only message an accepted (active) chat session.')
    if not isinstance(body, str) or not body.strip() or len(body) > CHAT_TEXT_MAX_CHARS:
        raise ValueError('Chat text must be 1-4096 characters.')
    if len(session['messages']) >= CHAT_MAX_MESSAGES:
        raise ChatSessionError('This chat session reached %d messages. Close it and link it to a ticket.' % CHAT_MAX_MESSAGES)
    moment = now or datetime.now(timezone.utc)
    message = {'id': secrets.token_hex(8), 'sender': sender, 'body': body,
               'created_at': moment.isoformat().replace('+00:00', 'Z'),
               'delivery': {'status': 'queued'}}
    return {**session, 'messages': [*session['messages'], message]}


def close_session(session, agent_id, now=None):
    """Explicit close. Closing is terminal and needs an agent id; it is
    never automatic and never retries anything."""
    if session['state'] == 'closed':
        raise ChatSessionError('This chat session is already closed.')
    if type(agent_id) is not int or agent_id <= 0:
        raise ValueError('Closing a chat session needs an agent id.')
    moment = now or datetime.now(timezone.utc)
    return {**session, 'state': 'closed',
            'closed_at': moment.isoformat().replace('+00:00', 'Z'),
            'closed_by': agent_id}


def link_ticket(session, ticket_id):
    """Record the native ticket this session's transcript belongs to.
    Records the link only; transcript conversion stays native."""
    if type(ticket_id) is not int or ticket_id <= 0:
        raise ValueError('Linking a chat session needs a native ticket id.')
    return {**session, 'ticket_id': ticket_id}


def waiting_seconds(session, now=None):
    moment = now or datetime.now(timezone.utc)
    created = datetime.fromisoformat(session['created_at'].replace('Z', '+00:00'))
    return max(0, int((moment - created).total_seconds()))


def session_to_queue_item(session, now=None):
    """A waiting session as a unified-queue item. Waiting chats are
    unassigned conversations: same shape family as a ticket row, with
    ``channel: 'livechat'`` and no owner."""
    messages = session['messages']
    preview = messages[-1]['body'][:120] if messages else ''
    return {
        'session_id': session['id'],
        'kind': 'chat_session',
        'channel': 'livechat',
        'state': session['state'],
        'visitor_id': session['visitor_id'],
        'topic_id': session['topic_id'],
        'owner_id': session['agent_id'],
        'ticket_id': session['ticket_id'],
        'created_at': session['created_at'],
        'waiting_seconds': waiting_seconds(session, now) if session['state'] == 'waiting' else 0,
        'messages_count': len(messages),
        'preview': preview,
    }


def session_view(session):
    return {**session, 'messages_count': len(session['messages'])}


def _load(db, session_id):
    row = db.get(WorkspaceRecord, session_id)
    if row is None or row.kind != CHAT_SESSION_KIND:
        raise HTTPException(404, 'Chat session not found.')
    return row


def _save(db, row, session, author_id):
    row.data = session
    row.author_id = author_id
    row.ticket_id = session['ticket_id']
    from .chat_socket import _index_put
    _index_put(db, session)  # keep the live-chat socket's list of open chats current
    db.commit()
    return row


def _require_chat_agent(user):
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Accepting and messaging in live chat needs native chat.agent permission.')
    return user


class ChatSessionCreate(StrictModel):
    visitor_id: str = Field(min_length=1, max_length=120)
    topic_id: int | None = Field(default=None, gt=0)
    origin: str | None = Field(default=None, max_length=255)


class ChatMessageCreate(StrictModel):
    sender: str = Field(pattern='^(visitor|agent)$')
    body: str = Field(min_length=1, max_length=CHAT_TEXT_MAX_CHARS)
    # Outbound safety guard override (agent messages only).
    guard_override: bool = False


class ChatTicketLink(StrictModel):
    ticket_id: int = Field(gt=0, strict=True)


@router.post('/sessions', status_code=201)
def create_session(payload: ChatSessionCreate, request: Request):
    try:
        session = new_session(payload.visitor_id, payload.topic_id, payload.origin)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with request.app.state.sessions() as db:
        db.add(WorkspaceRecord(id=session['id'], kind=CHAT_SESSION_KIND, group_id=0,
                               ticket_id=None, author_id=0, data=session))
        db.flush()
        from .chat_socket import _index_put
        _index_put(db, session)
        db.commit()
    return session_view(session)


@router.get('/queue')
def waiting_queue(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == CHAT_SESSION_KIND)))
    waiting = [session_to_queue_item(row.data) for row in rows if row.data.get('state') == 'waiting']
    waiting.sort(key=lambda item: item['created_at'])
    return {'items': waiting, 'count': len(waiting)}


@router.get('/sessions/{session_id}')
def get_session(session_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _load(db, session_id)
    return session_view(row.data)


@router.get('/tickets/{ticket_id}/session')
def get_session_for_ticket(ticket_id: int, request: Request, user=Depends(identity)):
    """The live-chat session linked to a ticket, for the ticket composer.

    A session is linked either directly (``link-ticket`` records the
    ticket id on the session row) or by conversion (a
    ``chat_conversions`` row carries both ids). The most recent
    non-closed session wins, so a re-opened chat answers from the
    ticket instead of a stale closed one. 404 when nothing is linked —
    the composer then says so honestly instead of inventing a reply
    path.
    """
    user.ticket(ticket_id)  # the transcript is the ticket's: only someone who may read the ticket sees it
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CHAT_SESSION_KIND,
            WorkspaceRecord.ticket_id == ticket_id)))
        if rows:
            rows.sort(key=lambda row: (row.data or {}).get('created_at') or '',
                      reverse=True)
            rows.sort(key=lambda row: (row.data or {}).get('state') == 'closed')
            return session_view(rows[0].data)
        conversions = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_conversions')))
        for conversion in conversions:
            data = conversion.data or {}
            if data.get('ticket_id') == ticket_id and data.get('session_id'):
                row = db.get(WorkspaceRecord, data['session_id'])
                if row is not None and row.kind == CHAT_SESSION_KIND:
                    return session_view(row.data)
    raise HTTPException(404, 'No live chat session is linked to this ticket.')


@router.post('/sessions/{session_id}/accept', dependencies=[Depends(mutation)])
def accept(session_id: str, request: Request, user=Depends(identity)):
    _require_chat_agent(user)
    with request.app.state.sessions() as db:
        row = _load(db, session_id)
        try:
            updated = accept_session(row.data, user.id)
        except ChatSessionError as error:
            raise HTTPException(409, str(error)) from None
        _save(db, row, updated, user.id)
    return session_view(updated)


@router.post('/sessions/{session_id}/messages', status_code=201, dependencies=[Depends(mutation)])
def add_message(session_id: str, payload: ChatMessageCreate, request: Request, user=Depends(identity)):
    if payload.sender == 'agent':
        _require_chat_agent(user)
    with request.app.state.sessions() as db:
        row = _load(db, session_id)
        if payload.sender == 'agent':
            from .outbound_guard import enforce
            enforce(db, user, payload.body, payload.guard_override,
                    (row.data or {}).get('ticket_id'), 'chat')
        try:
            updated = post_message(row.data, payload.sender, payload.body)
        except ChatSessionError as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        _save(db, row, updated, user.id)
    return {'session_id': updated['id'], 'state': updated['state'],
            'message': updated['messages'][-1], 'messages_count': len(updated['messages'])}


@router.post('/sessions/{session_id}/close', dependencies=[Depends(mutation)])
def close(session_id: str, request: Request, user=Depends(identity)):
    _require_chat_agent(user)
    with request.app.state.sessions() as db:
        row = _load(db, session_id)
        try:
            updated = close_session(row.data, user.id)
        except ChatSessionError as error:
            raise HTTPException(409, str(error)) from None
        _save(db, row, updated, user.id)
    return session_view(updated)


@router.post('/sessions/{session_id}/link-ticket', dependencies=[Depends(mutation)])
def link(session_id: str, payload: ChatTicketLink, request: Request, user=Depends(identity)):
    _require_chat_agent(user)
    user.ticket(payload.ticket_id)
    with request.app.state.sessions() as db:
        row = _load(db, session_id)
        updated = link_ticket(row.data, payload.ticket_id)
        _save(db, row, updated, user.id)
    return session_view(updated)
