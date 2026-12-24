"""Website live chat over a WebSocket at ``/ws``, for the local core (``BRIDGE_CORE_BACKEND=local``).

Zammad used to carry the visitor widget's chat. On Priyo's own core this module does it, speaking the
same small set of events the two existing clients already use (``VisitorChat.tsx`` for visitors in the
support widget, ``LiveChatClient.ts`` for agents in the live-chat screen), so neither needed a new
transport. Chats are the bridge's own chat records (``live_chat.py``): the chat report, ratings and
chat-to-ticket conversion read the same rows.

Rules kept from the native chat:

* An agent connection is the agent's own signed-in cookie session, checked again every two minutes,
  and needs ``chat.agent``. Visitors are anonymous: the random chat id kept in the widget's tab is the
  only key to a conversation.
* Only same-origin connections are accepted (the widget runs in an iframe served from this host).
* A message is echoed back to its writer (``self_written``) only after it was stored. Nothing is
  resent automatically; a refused agent message says why and is not stored.
* An accepted chat is ended only by its agent or its visitor. A waiting chat nobody accepted is
  ended when the visitor has been gone for the configured time.

Every limit is a setting (``core/config.py``, Setup › Channels › Website chat); website chat is off
until an administrator switches it on.

Several bridge processes can serve sockets: state lives in the database, connections re-read it
every two seconds, and a write in this process wakes this process's connections at once. A small
index row (``chat-live-index``) lists the chats that are not closed (and, for their agent, chats ended in the
last hours), so polling never scans history.
"""
import asyncio
import html
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import anyio
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .core import config as tunables
from .db import WorkspaceRecord, utcnow
from .live_chat import (CHAT_MAX_MESSAGES, CHAT_SESSION_KIND, CHAT_TEXT_MAX_CHARS, ChatSessionError, accept_session,
                        new_session, post_message)

router = APIRouter()

INDEX_ID = 'chat-live-index'
INDEX_KIND = 'chat_live_index'
CHAT_ID = 1  # the protocol's topic number; the local core has one website chat
POLL_SECONDS = 2.0
IDLE_POLL_SECONDS = 10.0
SEEN_EVERY = 30.0
SEEN_FRESH = timedelta(seconds=95)
REAUTH_SECONDS = 120.0
SWEEP_SECONDS = 30.0
MAX_FRAME = 20000
VISITOR_BURST = 30  # messages per minute per visitor connection
TYPING_FOR = timedelta(seconds=6)  # "typing…" shows this long after the last keystroke signal
TYPING_WRITE_EVERY = 2.5  # seconds between stored typing signals from one connection
EMAIL = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$')


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def _parse(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None


def html_text(content):
    """The clients send HTML-escaped text with <br>; store plain text."""
    text = re.sub(r'<br\s*/?>', '\n', str(content), flags=re.I)
    return html.unescape(re.sub(r'<[^>]*>', '', text)).replace('\r\n', '\n').strip()


def text_html(body):
    return html.escape(body, quote=False).replace('\n', '<br>')


def wire_message(message, session, side='agent'):
    agent = message.get('agent_id') or session.get('agent_id')
    wire = {'id': message['id'], 'content': text_html(message.get('body') or ''),
            'created_by_id': agent if message.get('sender') == 'agent' else None, 'created_at': message.get('created_at')}
    file = message.get('file')
    if isinstance(file, dict):
        path = (f"/chat/visitor/files/{session['id']}/{file['id']}" if side == 'visitor'
                else f"/chat/sessions/{session['id']}/files/{file['id']}")
        wire['file'] = {'name': file.get('name'), 'type': file.get('type'), 'size': file.get('size'), 'path': path}
    return wire


def agent_session(session):
    state = session.get('state')
    return {'id': session['id'], 'session_id': session['id'], 'chat_id': CHAT_ID, 'user_id': session.get('agent_id'),
            'name': session.get('visitor_name') or '', 'email': session.get('visitor_email') or '',
            'url': session.get('origin') or '', 'state': 'running' if state == 'active' else state,
            'verified': bool(session.get('verified')), 'identifier': session.get('visitor_identifier') or '',
            'messages': [wire_message(m, session) for m in session.get('messages') or []]}


# ------------------------------------------------------------------ database (synchronous; run in a thread)

def chat_settings(db):
    return {key: tunables.get(db, 'livechat_' + key) for key in
            ('enabled', 'max_waiting', 'agent_max_chats', 'abandon_minutes', 'max_visitor_connections', 'recent_hours',
             'typing', 'files', 'file_max_mb')}


def _index(db, lock=False):
    statement = select(WorkspaceRecord).where(WorkspaceRecord.id == INDEX_ID)
    row = db.scalars(statement.with_for_update() if lock else statement).first()
    if row is None:
        try:
            with db.begin_nested():
                db.add(WorkspaceRecord(id=INDEX_ID, kind=INDEX_KIND, group_id=0, ticket_id=None, author_id=0,
                                       data={'open': _scan(db)}))
        except IntegrityError:
            pass
        row = db.scalars(statement.with_for_update() if lock else statement).first()
    return row


def _scan(db):
    """Chats that are not closed, and chats ended recently, from the chat records themselves."""
    found = {}
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == CHAT_SESSION_KIND)):
        data = row.data if isinstance(row.data, dict) else {}
        if data.get('state') in ('waiting', 'active', 'closed'):
            found[row.id] = _entry(data)
    return _prune(db, found)


def _entry(session):
    entry = {'state': session['state'], 'created_at': session.get('created_at'), 'agent_id': session.get('agent_id')}
    if session['state'] == 'closed':
        entry['closed_at'] = session.get('closed_at')
    return entry


def _prune(db, chats, now=None):
    """Ended chats stay listed (for their agent) for the configured hours, then leave the index."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=tunables.get(db, 'livechat_recent_hours'))
    kept = {}
    for sid, entry in chats.items():
        if entry.get('state') == 'closed':
            ended = _parse(entry.get('closed_at') or '')
            if ended is None or ended < cutoff or not entry.get('agent_id'):
                continue
        kept[sid] = entry
    return kept


def open_chats(db):
    row = _index(db)
    return dict((row.data or {}).get('open') or {})


def _index_put(db, session):
    row = _index(db, lock=True)
    chats = dict((row.data or {}).get('open') or {})
    if session.get('state') in ('waiting', 'active', 'closed'):
        chats[session['id']] = _entry(session)
    else:
        chats.pop(session['id'], None)
    row.data = {'open': _prune(db, chats)}
    row.version += 1
    row.updated_at = utcnow()


def reconcile(db):
    """Rebuild the index from the chat records (chats changed through the HTTP endpoints, or a lost update)."""
    row = _index(db, lock=True)
    fresh = _scan(db)
    if (row.data or {}).get('open') != fresh:
        row.data = {'open': fresh}
        row.version += 1
        row.updated_at = utcnow()
    db.commit()


def _lock(db, session_id):
    return db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.id == session_id,
                                                     WorkspaceRecord.kind == CHAT_SESSION_KIND).with_for_update()).first()


def _load(db, session_id):
    row = db.get(WorkspaceRecord, session_id)
    return row.data if row is not None and row.kind == CHAT_SESSION_KIND and isinstance(row.data, dict) else None


def _store(db, row, session, author_id):
    row.data = session
    row.author_id = author_id or 0
    row.ticket_id = session.get('ticket_id')
    row.version += 1
    row.updated_at = utcnow()


def waiting_list(chats):
    return sorted((sid for sid, entry in chats.items() if entry.get('state') == 'waiting'),
                  key=lambda sid: (chats[sid].get('created_at') or '', sid))


def position(chats, session_id):
    queue = waiting_list(chats)
    return queue.index(session_id) + 1 if session_id in queue else 0


def _presence(db, agent_id):
    return next((r for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'chat_presence'))
                 if r.author_id == agent_id), None)


def agents_online(db, now=None):
    """Agents who are available and have the live-chat screen open (seen in the last 95 seconds)."""
    now = now or datetime.now(timezone.utc)
    online = []
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'chat_presence')):
        data = row.data or {}
        seen = _parse(data.get('socket_seen_at')) if data.get('socket_seen_at') else None
        if data.get('status') == 'available' and seen and now - seen <= SEEN_FRESH:
            online.append(row.author_id)
    return online


def set_presence(db, user, active):
    from .chat_ops import _audit
    row = _presence(db, user.id)
    status = 'available' if active else 'offline'
    # One record (D25): keep the other keys (note, heartbeat/activity
    # times, auto-away state) and mark the choice as set, exactly as the
    # REST presence/status writes do.
    data = {**((row.data or {}) if row is not None else {}), 'status': status,
            'status_set': True, 'socket_seen_at': _iso(datetime.now(timezone.utc))}
    data.setdefault('note', '')
    if row is None:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_presence', group_id=0, ticket_id=None,
                              author_id=user.id, data=data)
        db.add(row)
        db.flush()
    else:
        data['note'] = (row.data or {}).get('note', '')
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    _audit(db, row, user, 'chat.presence_set', {'status': status, 'via': 'live_chat_screen'})
    db.commit()
    return status


def agent_seen(db, agent_id):
    row = _presence(db, agent_id)
    if row is not None:
        row.data = {**(row.data or {}), 'socket_seen_at': _iso(datetime.now(timezone.utc))}
        db.commit()


def visitor_status(db, open_connections, allowed):
    """What a visitor without a chat sees: online, offline, or chat_disabled."""
    from .core import website_chat
    settings = chat_settings(db)
    if not settings['enabled'] or not allowed:
        return {'state': 'chat_disabled'}
    inbox = website_chat.get(db)
    when, away_text = website_chat.availability(inbox, datetime.now(timezone.utc))
    if when == 'away':
        return {'state': 'offline', 'away': True, **({'message': away_text} if away_text else {})}
    if open_connections > settings['max_visitor_connections']:
        return {'state': 'offline'}
    if not agents_online(db):
        return {'state': 'offline'}
    if len(waiting_list(open_chats(db))) >= settings['max_waiting']:
        return {'state': 'no_seats_available'}
    out = {'state': 'online', **({'files': True} if settings['files'] else {})}
    if inbox.get('greeting_enabled') and inbox.get('greeting'):
        out['greeting'] = inbox['greeting'][:500]
    if inbox.get('transcript_email') and inbox.get('ticket_group_id') is not None:
        out['transcript'] = True
    return out


def start_chat(db, url, name, email, open_connections, allowed, identity=None, master_key=''):
    status = visitor_status(db, open_connections, allowed)
    if status['state'] != 'online':
        return None, status
    session = new_session('visitor-' + secrets.token_hex(8), None, url or None)
    session.update({'visitor_name': name, 'visitor_email': email, 'visitor_seen_at': session['created_at']})
    identity = identity if isinstance(identity, dict) else {}
    identifier = str(identity.get('identifier') or '')[:200]
    if identifier:
        from .core import website_chat
        ok = website_chat.verified(db, master_key, identifier, str(identity.get('hash') or ''))
        session.update({'visitor_identifier': identifier, 'verified': ok})
        if ok:
            # A signed visitor's details come from the website, which knows who they are.
            given_name = str(identity.get('name') or '').strip()[:120]
            given_email = str(identity.get('email') or '').strip()[:200]
            if given_name:
                session['visitor_name'] = given_name
            if given_email and EMAIL.match(given_email):
                session['visitor_email'] = given_email
    db.add(WorkspaceRecord(id=session['id'], kind=CHAT_SESSION_KIND, group_id=0, ticket_id=None, author_id=0,
                           data=session))
    db.flush()
    _index_put(db, session)
    db.commit()
    return session, None


def visitor_write(db, session_id, body):
    row = _lock(db, session_id)
    if row is None:
        db.rollback()
        return None, 'This chat was not found.'
    try:
        session = post_message(row.data, 'visitor', body)
    except (ChatSessionError, ValueError) as error:
        db.rollback()
        return None, str(error)
    session['visitor_seen_at'] = _iso(datetime.now(timezone.utc))
    session['visitor_typing_until'] = None
    _store(db, row, session, 0)
    db.commit()
    return session, None


def visitor_end(db, session_id):
    row = _lock(db, session_id)
    if row is None or row.data.get('state') == 'closed':
        db.rollback()
        return None
    session = {**row.data, 'state': 'closed', 'closed_at': _iso(datetime.now(timezone.utc)), 'closed_by': None,
               'close_reason': 'visitor_ended'}
    _store(db, row, session, 0)
    _index_put(db, session)
    db.commit()
    return session


def visitor_seen(db, session_id):
    row = _lock(db, session_id)
    if row is None or row.data.get('state') == 'closed':
        db.rollback()
        return
    _store(db, row, {**row.data, 'visitor_seen_at': _iso(datetime.now(timezone.utc))}, row.author_id)
    db.commit()


def accept_next(db, user):
    settings = chat_settings(db)
    if not settings['enabled']:
        return None, 'Website chat is switched off.'
    presence = _presence(db, user.id)
    if presence is None or (presence.data or {}).get('status') != 'available':
        return None, 'Turn on availability before accepting a chat.'
    # Lock order everywhere: the chat row first, then the index row (no deadlock between writers).
    chats = open_chats(db)
    mine = sum(1 for entry in chats.values() if entry.get('state') == 'active' and entry.get('agent_id') == user.id)
    if mine >= settings['agent_max_chats']:
        db.rollback()
        return None, f'You already have {mine} chats open, the most allowed at once.'
    for session_id in waiting_list(chats):
        row = _lock(db, session_id)
        if row is None or row.data.get('state') != 'waiting':
            continue
        session = accept_session(row.data, user.id)
        _store(db, row, session, user.id)
        _index_put(db, session)
        db.commit()
        return session, None
    db.rollback()
    return None, 'There is no waiting chat right now.'


def agent_write(db, user, session_id, body):
    row = _lock(db, session_id)
    if row is None:
        db.rollback()
        return None, 'This chat was not found.'
    if row.data.get('agent_id') != user.id:
        db.rollback()
        return None, 'Only the agent who accepted this chat can write in it.'
    from .outbound_guard import enforce
    try:
        enforce(db, user, body, False, row.data.get('ticket_id'), 'chat')
    except HTTPException as error:
        db.rollback()
        detail = error.detail if isinstance(error.detail, dict) else {'message': str(error.detail)}
        return None, detail.get('message') or 'This message was not sent.'
    try:
        session = post_message(row.data, 'agent', body)
    except (ChatSessionError, ValueError) as error:
        db.rollback()
        return None, str(error)
    session['messages'][-1]['agent_id'] = user.id
    session['agent_typing_until'] = None
    _store(db, row, session, user.id)
    db.commit()
    return session, None


def set_typing(db, session_id, side, typing, user_id=None):
    """Record that the visitor or the chat's agent is typing (or stopped). False when not allowed or not open."""
    if not chat_settings(db)['typing']:
        db.rollback()
        return False
    row = _lock(db, session_id)
    if row is None or row.data.get('state') not in ('waiting', 'active') or (side == 'agent' and row.data.get('agent_id') != user_id):
        db.rollback()
        return False
    until = _iso(datetime.now(timezone.utc) + TYPING_FOR) if typing else None
    _store(db, row, {**row.data, side + '_typing_until': until}, user_id or row.author_id)
    db.commit()
    return True


def is_typing(session, side, now=None):
    value = session.get(side + '_typing_until')
    until = _parse(value) if value else None
    return bool(until and (now or datetime.now(timezone.utc)) < until and session.get('state') in ('waiting', 'active'))


def agent_end(db, user, session_id):
    row = _lock(db, session_id)
    if row is None or row.data.get('state') == 'closed':
        db.rollback()
        return None
    if row.data.get('agent_id') != user.id and not user.manager:
        db.rollback()
        return None
    session = {**row.data, 'state': 'closed', 'closed_at': _iso(datetime.now(timezone.utc)), 'closed_by': user.id,
               'close_reason': 'agent_ended'}
    _store(db, row, session, user.id)
    _index_put(db, session)
    db.commit()
    return session


def sweep(db, now=None):
    """End waiting chats whose visitor left more than the configured minutes ago. Returns how many."""
    now = now or datetime.now(timezone.utc)
    limit = timedelta(minutes=chat_settings(db)['abandon_minutes'])
    ended = 0
    for session_id in waiting_list(open_chats(db)):
        row = _lock(db, session_id)
        data = row.data if row is not None else None
        seen = _parse((data or {}).get('visitor_seen_at') or (data or {}).get('created_at') or '')
        if data is None or data.get('state') != 'waiting' or seen is None or now - seen < limit:
            db.rollback()
            continue
        session = {**data, 'state': 'closed', 'closed_at': _iso(now), 'closed_by': None, 'close_reason': 'visitor_left'}
        _store(db, row, session, 0)
        _index_put(db, session)
        db.commit()
        ended += 1
    return ended


def agent_view(db, user, extra_ids):
    settings = chat_settings(db)
    chats = open_chats(db)
    presence = _presence(db, user.id)
    ids = [sid for sid, entry in chats.items() if entry.get('state') in ('active', 'closed') and entry.get('agent_id') == user.id]
    ids += [sid for sid in extra_ids if sid not in ids]
    sessions = [s for s in (_load(db, sid) for sid in ids) if s is not None]
    sessions.sort(key=lambda s: s.get('created_at') or '')
    return {'enabled': settings['enabled'], 'active': (presence.data or {}).get('status') == 'available' if presence else False,
            'waiting': len(waiting_list(chats)), 'sessions': sessions, 'typing': bool(settings['typing'])}


def visitor_allowed(db, url, public_origin):
    """The widget's website must be one of the support widget's allowed origins (or this host itself)."""
    from .widget import SETTINGS_ID, WidgetSettings, website_origin
    try:
        origin = website_origin(url) if url else ''
    except ValueError:
        return False
    if origin and origin == public_origin:
        return True
    row = db.get(WorkspaceRecord, SETTINGS_ID)
    if row is None:
        return False
    try:
        widget = WidgetSettings.model_validate(row.data)
    except ValueError:
        return False
    return widget.enabled and origin in widget.origins


# ------------------------------------------------------------------ connections

class Hub:
    """Wakes this process's connections after a write, counts visitor connections, and runs the sweep."""

    def __init__(self):
        self.listeners = set()
        self.visitors = 0
        self.last_sweep = 0.0
        self.sweeping = False

    def notify(self):
        for event in list(self.listeners):
            event.set()


def _hub(app):
    hub = getattr(app.state, 'chat_hub', None)
    if hub is None:
        hub = app.state.chat_hub = Hub()
    return hub


def _origin_ok(websocket):
    config = websocket.app.state.config
    origin = websocket.headers.get('origin', '')
    if origin == config.public_origin:
        return True
    if config.preview:
        from urllib.parse import urlsplit
        parsed = urlsplit(origin) if origin else None
        return bool(parsed and parsed.scheme in ('http', 'https') and parsed.netloc == websocket.headers.get('host', ''))
    return False


def _authenticate(websocket):
    from .native import _session_identity
    if not websocket.headers.get('cookie'):
        return None
    flow = _session_identity(websocket, 'ticket.agent')
    try:
        user = next(flow)
    except HTTPException:
        return None
    finally:
        flow.close()
    return user if 'chat.agent' in user.permissions else None


class Connection:
    def __init__(self, websocket):
        self.ws = websocket
        self.app = websocket.app
        self.hub = _hub(self.app)
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()
        self.busy = asyncio.Lock()  # one event or one refresh at a time: what was sent stays consistent
        self.closed = False

    async def db(self, work, *args):
        def run():
            with self.app.state.sessions() as db:
                return work(db, *args)
        return await run_in_threadpool(run)

    async def send(self, event, data=None):
        async with self.lock:
            if self.closed:
                raise WebSocketDisconnect(1006)
            try:
                await self.ws.send_json({'event': event, 'data': data or {}})
            except Exception:  # the visitor or agent went away mid-send
                self.closed = True
                raise WebSocketDisconnect(1006) from None

    async def maybe_sweep(self):
        hub = self.hub
        if hub.sweeping or time.monotonic() - hub.last_sweep < SWEEP_SECONDS:
            return
        hub.sweeping, hub.last_sweep = True, time.monotonic()
        try:
            ended = await self.db(sweep)
            await self.db(reconcile)
            if ended:
                hub.notify()
        finally:
            hub.sweeping = False


class AgentConnection(Connection):
    def __init__(self, websocket, user):
        super().__init__(websocket)
        self.user = user
        self.known = {}  # session id -> (state, set of message ids)
        self.signature = None
        self.peer_typing = {}  # session id -> the visitor is shown as typing
        self.typing_written = {}  # session id -> monotonic time of the last stored signal

    async def status(self, force=False):
        # Chats this screen already shows stay in the list (ended ones too) until the agent reconnects.
        view = await self.db(agent_view, self.user, list(self.known))
        signature = (view['enabled'], view['active'], view['waiting'],
                     tuple((s['id'], s['state']) for s in view['sessions']))
        if not view['enabled']:
            if force or signature != self.signature:
                self.signature = signature
                await self.send('chat_status_agent', {'state': 'chat_disabled'})
            return
        for session in view['sessions']:
            seen = self.known.get(session['id'])
            if seen is None:
                continue
            for message in session.get('messages') or []:
                if message['id'] not in seen[1]:
                    seen[1].add(message['id'])
                    await self.send('chat_session_message', {'session_id': session['id'],
                                                             'message': wire_message(message, session), 'self_written': False})
            if session['state'] == 'closed' and seen[0] != 'closed':
                await self.send('chat_session_closed', {'session_id': session['id']})
            typing = view['typing'] and is_typing(session, 'visitor')
            if typing != self.peer_typing.get(session['id'], False):
                self.peer_typing[session['id']] = typing
                await self.send('chat_session_typing', {'session_id': session['id'], 'typing': typing})
        if force or signature != self.signature:
            self.signature = signature
            await self.send('chat_status_agent', {'active': view['active'], 'waiting_chat_count': view['waiting'],
                                                   'active_sessions': [agent_session(s) for s in view['sessions']]})
        for session in view['sessions']:
            self.known[session['id']] = (session['state'], {m['id'] for m in session.get('messages') or []})

    async def handle(self, event, data):
        if event == 'ping':
            await self.send('pong')
        elif event in ('login', 'chat_status_agent'):
            await self.status(force=True)
        elif event == 'chat_agent_state':
            await self.db(set_presence, self.user, data.get('active') is True)
            await self.send('chat_agent_state', {'state': 'ok', 'active': data.get('active') is True})
            self.hub.notify()
        elif event == 'chat_session_start':
            session, problem = await self.db(accept_next, self.user)
            if session is None:
                await self.send('chat_session_start', {'state': 'failed', 'message': problem})
                return
            self.known[session['id']] = (session['state'], {m['id'] for m in session['messages']})
            await self.send('chat_session_start', {'session': agent_session(session)})
            self.hub.notify()
        elif event == 'chat_session_message':
            session_id, body = str(data.get('session_id') or ''), html_text(data.get('content') or '')
            session, problem = await self.db(agent_write, self.user, session_id, body)
            if session is None:
                await self.send('chat_session_message_refused', {'session_id': session_id, 'message': problem})
                return
            message = session['messages'][-1]
            self.typing_written.pop(session_id, None)
            self.known.setdefault(session_id, (session['state'], set()))[1].add(message['id'])
            await self.send('chat_session_message', {'session_id': session_id, 'message': wire_message(message, session),
                                                     'self_written': True})
            self.hub.notify()
        elif event == 'chat_session_typing':
            session_id, typing = str(data.get('session_id') or ''), data.get('typing') is not False
            last = self.typing_written.get(session_id)
            if (typing and last is not None and time.monotonic() - last < TYPING_WRITE_EVERY) or (not typing and last is None):
                return
            if await self.db(set_typing, session_id, 'agent', typing, self.user.id):
                if typing:
                    self.typing_written[session_id] = time.monotonic()
                else:
                    self.typing_written.pop(session_id, None)
                self.hub.notify()
        elif event == 'chat_session_close':
            session = await self.db(agent_end, self.user, str(data.get('session_id') or ''))
            if session is not None:
                self.hub.notify()
            await self.status(force=True)

    async def tick(self, elapsed):
        await self.status()
        if elapsed['seen'] >= SEEN_EVERY:
            elapsed['seen'] = 0
            await self.db(agent_seen, self.user.id)
        if elapsed['auth'] >= REAUTH_SECONDS:
            elapsed['auth'] = 0
            if await run_in_threadpool(_authenticate, self.ws) is None:
                await self.send('error', {'state': 'no_auth'})
                raise WebSocketDisconnect(1008)
        await self.maybe_sweep()


class VisitorConnection(Connection):
    def __init__(self, websocket):
        super().__init__(websocket)
        self.session_id = None
        self.state = None
        self.position = None
        self.known = set()
        self.url = ''
        self.allowed = False
        self.last_status = None
        self.recent = []
        self.peer_typing = False
        self.typing_written = None

    def bind(self, session):
        self.session_id, self.state = session['id'], session['state']
        self.known = {m['id'] for m in session.get('messages') or []}

    async def status_for(self, session_id=None):
        def read(db):
            session = _load(db, session_id) if session_id else None
            chats = open_chats(db)
            status = None if session and session.get('state') != 'closed' else visitor_status(db, self.hub.visitors, self.allowed)
            return session, chats, status
        return await self.db(read)

    async def handle(self, event, data):
        if event == 'ping':
            await self.send('pong')
        elif event == 'chat_status_customer':
            self.url = str(data.get('url') or '')[:500]
            self.allowed = await self.db(visitor_allowed, self.url, self.app.state.config.public_origin)
            asked = data.get('session_id') if isinstance(data.get('session_id'), str) else None
            session, chats, status = await self.status_for(asked if self.allowed else None)
            if session is not None and session.get('state') != 'closed':
                self.bind(session)
                if session['state'] == 'waiting':
                    self.position = position(chats, session['id'])
                    await self.send('chat_status_customer', {'state': 'queue', 'position': self.position,
                                                             'session_id': session['id']})
                else:
                    await self.send('chat_status_customer', {'state': 'reconnect', 'session_id': session['id'],
                                                             'session': [wire_message(m, session, 'visitor') for m in session['messages']]})
                await self.db(visitor_seen, session['id'])
                return
            self.last_status = status['state']
            await self.send('chat_status_customer', status)
        elif event == 'chat_session_init':
            if not self.url and data.get('url'):
                self.url = str(data.get('url'))[:500]
                self.allowed = await self.db(visitor_allowed, self.url, self.app.state.config.public_origin)
            if self.session_id:
                await self.send('chat_session_queue', {'session_id': self.session_id, 'position': self.position or 0})
                return
            name = str(data.get('name') or '').strip()[:120]
            email = str(data.get('email') or '').strip()[:200]
            if email and not EMAIL.match(email):
                await self.send('chat_status_customer', {'state': 'invalid_email'})
                return
            key = self.app.state.config.core_secret_key
            session, status = await self.db(start_chat, self.url, name, email, self.hub.visitors, self.allowed,
                                            data.get('identity'), key.get_secret_value() if key else '')
            if session is None:
                self.last_status = status['state']
                await self.send('chat_status_customer', status)
                return
            self.bind(session)
            chats = await self.db(open_chats)
            self.position = position(chats, session['id'])
            await self.send('chat_session_queue', {'session_id': session['id'], 'position': self.position})
            self.hub.notify()
        elif event == 'chat_session_message':
            if not self.session_id or data.get('session_id') != self.session_id:
                await self.send('chat_session_message_refused', {'session_id': data.get('session_id'),
                                                                 'message': 'This chat has ended.'})
                return
            now = time.monotonic()
            self.recent = [t for t in self.recent if now - t < 60] + [now]
            if len(self.recent) > VISITOR_BURST:
                raise WebSocketDisconnect(1008)
            session, problem = await self.db(visitor_write, self.session_id, html_text(data.get('content') or ''))
            if session is None:
                await self.send('chat_session_message_refused', {'session_id': self.session_id, 'message': problem})
                return
            message = session['messages'][-1]
            self.typing_written = None
            self.known.add(message['id'])
            await self.send('chat_session_message', {'session_id': self.session_id,
                                                     'message': wire_message(message, session, 'visitor'), 'self_written': True})
            self.hub.notify()
        elif event == 'chat_session_typing':
            if not self.session_id or data.get('session_id') != self.session_id:
                return
            typing = data.get('typing') is not False
            last = self.typing_written
            if (typing and last is not None and time.monotonic() - last < TYPING_WRITE_EVERY) or (not typing and last is None):
                return
            if await self.db(set_typing, self.session_id, 'visitor', typing):
                self.typing_written = time.monotonic() if typing else None
                self.hub.notify()
        elif event == 'chat_session_close':
            if self.session_id and data.get('session_id') == self.session_id:
                if await self.db(visitor_end, self.session_id) is not None:
                    self.hub.notify()
                await self.send('chat_session_closed', {'session_id': self.session_id})
                self.session_id, self.state = None, 'closed'

    async def tick(self, elapsed):
        if self.session_id:
            session, chats, _ = await self.status_for(self.session_id)
            if session is None:
                return
            for message in session.get('messages') or []:
                if message['id'] not in self.known:
                    self.known.add(message['id'])
                    await self.send('chat_session_message', {'session_id': self.session_id,
                                                             'message': wire_message(message, session, 'visitor'),
                                                             'self_written': False})
            typing = is_typing(session, 'agent')
            if typing != self.peer_typing:
                self.peer_typing = typing
                await self.send('chat_session_typing', {'session_id': self.session_id, 'typing': typing})
            if session['state'] == 'active' and self.state == 'waiting':
                await self.send('chat_session_start', {'session_id': self.session_id})
            elif session['state'] == 'waiting':
                place = position(chats, self.session_id)
                if place != self.position:
                    self.position = place
                    await self.send('chat_session_queue', {'session_id': self.session_id, 'position': place})
            elif session['state'] == 'closed':
                await self.send('chat_session_closed', {'session_id': self.session_id})
                self.session_id = None
            self.state = session['state']
            if self.session_id and elapsed['seen'] >= SEEN_EVERY:
                elapsed['seen'] = 0
                await self.db(visitor_seen, self.session_id)
        elif self.last_status is not None and elapsed['status'] >= IDLE_POLL_SECONDS:
            elapsed['status'] = 0
            _, _, status = await self.status_for(None)
            if status['state'] != self.last_status:
                self.last_status = status['state']
                await self.send('chat_status_customer', status)
        await self.maybe_sweep()


async def _receive(connection):
    while True:
        raw = await connection.ws.receive_text()
        if len(raw) > MAX_FRAME:
            raise WebSocketDisconnect(1009)
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        for item in payload if isinstance(payload, list) else [payload]:
            if isinstance(item, dict) and isinstance(item.get('event'), str):
                data = item.get('data') if isinstance(item.get('data'), dict) else {}
                async with connection.busy:
                    await connection.handle(item['event'], data)


async def _push(connection):
    elapsed = {'seen': 0.0, 'auth': 0.0, 'status': 0.0}
    while True:
        started = time.monotonic()
        try:
            await asyncio.wait_for(connection.wake.wait(), timeout=POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
        connection.wake.clear()
        spent = time.monotonic() - started
        for key in elapsed:
            elapsed[key] += spent
        async with connection.busy:
            await connection.tick(elapsed)


async def _first_event(websocket):
    raw = await asyncio.wait_for(websocket.receive_text(), timeout=30)
    if len(raw) > MAX_FRAME:
        raise WebSocketDisconnect(1009)
    payload = json.loads(raw)
    items = payload if isinstance(payload, list) else [payload]
    return [i for i in items if isinstance(i, dict) and isinstance(i.get('event'), str)]


@router.websocket('/ws')
async def chat_socket(websocket: WebSocket):
    config = websocket.app.state.config
    if config.core_backend != 'local' or not _origin_ok(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    connection = None
    hub = _hub(websocket.app)
    try:
        try:
            first = await _first_event(websocket)
        except (asyncio.TimeoutError, ValueError):
            await websocket.close(code=1008)
            return
        if not first:
            await websocket.close(code=1008)
            return
        if first[0]['event'] == 'login' or first[0]['event'].startswith('chat_status_agent'):
            user = await run_in_threadpool(_authenticate, websocket)
            if user is None:
                await websocket.send_json({'event': 'error', 'data': {'state': 'no_auth'}})
                await websocket.close(code=1008)
                return
            connection = AgentConnection(websocket, user)
            await connection.db(agent_seen, user.id)
        else:
            connection = VisitorConnection(websocket)
            hub.visitors += 1
        hub.listeners.add(connection.wake)
        for item in first:
            await connection.handle(item['event'], item.get('data') if isinstance(item.get('data'), dict) else {})
        stopped = []

        async def run(loop, group):
            try:
                await loop(connection)
            except WebSocketDisconnect as stop:
                stopped.append(stop)
            finally:
                group.cancel_scope.cancel()  # when either loop ends, the other stops too

        async with anyio.create_task_group() as group:
            group.start_soon(run, _receive, group)
            group.start_soon(run, _push, group)
        if stopped:
            raise stopped[0]
    except WebSocketDisconnect as stop:
        if connection is not None and stop.code in (1008, 1009):
            connection.closed = True
            try:
                await websocket.close(code=stop.code)
            except RuntimeError:
                pass
    finally:
        if connection is not None:
            connection.closed = True
            hub.listeners.discard(connection.wake)
            if isinstance(connection, VisitorConnection):
                hub.visitors -= 1


__all__ = ['router', 'html_text', 'text_html', 'sweep', 'reconcile', 'agents_online', 'CHAT_MAX_MESSAGES',
           'CHAT_TEXT_MAX_CHARS']
