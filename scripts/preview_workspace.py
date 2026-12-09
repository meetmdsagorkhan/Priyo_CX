#!/usr/bin/env python3
"""Local-only sample workspace. The fake native service is never run as a production service.

The sample data, the fake native service and the seed live in
``priyo_bridge.preview`` so the real bridge can serve the same sample
workspace in-process on Vercel (preview mode). This script is now a
thin local runner: it starts the fake native as its own FastAPI app
on 127.0.0.1:8111 (with the sample live-chat websocket) and the bridge
on 127.0.0.1:8100, exactly as before.
"""
import argparse
import re
import secrets
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/bridge'))
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
import uvicorn
from priyo_bridge.api import create_app
from priyo_bridge.db import connect, utcnow
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings
from priyo_bridge import preview
from priyo_bridge.preview import (
    PREVIEW_CUSTOMER_COOKIE,
    PREVIEW_AGENT_COOKIE,
    PREVIEW_COOKIE_NAME,
    PREVIEW_FILES,
    PREVIEW_MESSAGES,
    PREVIEW_SAVED_REPLIES,
    PREVIEW_TICKETS,
    SAMPLE_FILE,
    dispatch_preview_native,
    scan_sample,
    seed,
)

PEOPLE = preview.PEOPLE
GROUPS = preview.GROUPS
CUSTOMERS = preview.CUSTOMERS
PREVIEW_CUSTOMER_DETAILS = preview.PREVIEW_CUSTOMER_DETAILS

native = FastAPI(docs_url=None, redoc_url=None)


def _adapt(result):
    """Turn a preview dispatcher result into a FastAPI response."""
    if result.raw_body is not None:
        return Response(result.raw_body, status_code=result.status, media_type=result.content_type, headers=result.headers)
    return JSONResponse(result.json_body, status_code=result.status, headers=result.headers)


def _query(request):
    return {key: request.query_params.getlist(key) for key in request.query_params}


@native.get('/help')
def sample_help_center():
    # Real Zammad redirects /help to the primary locale's help root
    # (KnowledgeBase::Public::CategoriesController#forward_root); the
    # bridge reads the primary locale's code from this redirect.
    return _adapt(dispatch_preview_native('GET', 'help', {}, {}, None))


@native.get('/help/en-us', response_class=HTMLResponse)
def sample_help_root():
    return _adapt(dispatch_preview_native('GET', 'help/en-us', {}, {}, None))


@native.get('/api/v1/{path:path}')
def native_api(path: str, request: Request):
    return _adapt(dispatch_preview_native('GET', 'api/v1/' + path, _query(request), dict(request.cookies), None))


@native.post('/api/v1/knowledge_bases/search')
async def sample_public_knowledge(request: Request):
    return _adapt(dispatch_preview_native('POST', 'api/v1/knowledge_bases/search', {}, dict(request.cookies), await request.json()))


@native.get('/help/en-us/1/{id}', response_class=HTMLResponse)
def sample_help_article(id: int):
    return _adapt(dispatch_preview_native('GET', f'help/en-us/1/{id}', {}, {}, None))


@native.post('/api/v1/knowledge_bases/init')
async def sample_knowledge(request: Request):
    return _adapt(dispatch_preview_native('POST', 'api/v1/knowledge_bases/init', {}, dict(request.cookies), await request.json()))


@native.post('/api/v1/users', status_code=201)
async def sample_customer(request: Request):
    return _adapt(dispatch_preview_native('POST', 'api/v1/users', {}, dict(request.cookies), await request.json()))


@native.post('/api/v1/tickets', status_code=201)
async def sample_ticket(request: Request):
    return _adapt(dispatch_preview_native('POST', 'api/v1/tickets', {}, dict(request.cookies), await request.json()))


@native.post('/api/v1/ticket_articles', status_code=201)
async def sample_article(request: Request):
    return _adapt(dispatch_preview_native('POST', 'api/v1/ticket_articles', {}, dict(request.cookies), await request.json()))


@native.put('/api/v1/tickets/{id}')
async def sample_update(id: int, request: Request):
    return _adapt(dispatch_preview_native('PUT', f'api/v1/tickets/{id}', {}, dict(request.cookies), await request.json()))


@native.websocket('/ws')
async def sample_chat(socket: WebSocket):
    if socket.headers.get('origin') not in ('http://127.0.0.1:5173', 'http://localhost:5173'):
        await socket.close(code=1008)
        return
    await socket.accept()
    if socket.cookies.get('priyo_preview') != 'sample-supervisor':
        await sample_visitor(socket)
        return
    active = False
    session = None

    async def emit(event, data):
        await socket.send_json([{'event': event, 'data': data}])

    async def status():
        await emit('chat_status_agent', {'active': active, 'waiting_chat_count': 0 if session else 1, 'active_sessions': [session] if session else []})
    try:
        while True:
            row = await socket.receive_json()
            event, data = row.get('event'), row.get('data', {})
            if event == 'login':
                await emit('app_version', {})
            elif event == 'ping':
                await emit('pong', {})
            elif event == 'chat_status_agent':
                await status()
            elif event == 'chat_agent_state':
                active = data.get('active') is True
                await emit('chat_agent_state', {'active': active, 'state': 'ok'})
            elif event == 'chat_session_start' and active and not session:
                session = {'id': 1, 'session_id': 'synthetic-preview-chat', 'chat_id': 1, 'user_id': 3, 'name': 'Sample website visitor', 'state': 'running', 'messages': [{'id': 1, 'content': 'Hello, I need help checking my account. This is a synthetic visitor.', 'created_by_id': None, 'created_at': utcnow().isoformat()}]}
                await emit('chat_session_start', {'session': session})
            elif event == 'chat_session_message' and session and session['state'] == 'running' and data.get('session_id') == session['session_id']:
                message = {'id': len(session['messages']) + 1, 'content': str(data.get('content', ''))[:4000], 'created_by_id': 3, 'created_at': utcnow().isoformat()}
                session['messages'].append(message)
                await emit('chat_session_message', {'session_id': session['session_id'], 'message': message, 'self_written': True})
            elif event == 'chat_session_close' and session:
                session['state'] = 'closed'
                await emit('chat_session_closed', {'session_id': session['session_id']})
    except WebSocketDisconnect:
        pass


async def sample_visitor(socket: WebSocket):
    session_id = secrets.token_hex(16)
    messages = []

    async def emit(event, data):
        await socket.send_json([{'event': event, 'data': data}])

    try:
        while True:
            row = await socket.receive_json()
            event, data = row.get('event'), row.get('data', {})
            if event == 'ping':
                await emit('pong', {})
            elif event == 'chat_status_customer':
                await emit(event, {'state': 'online'})
            elif event == 'chat_session_init':
                await emit('chat_session_queue', {'session_id': session_id, 'position': 1})
                await emit('chat_session_start', {'session_id': session_id})
            elif event == 'chat_session_message' and data.get('session_id') == session_id:
                for author, content in [(None, str(data.get('content', ''))[:4000]), (3, 'This is a sample reply from Priyo Support.')]:
                    message = {'id': len(messages) + 1, 'created_by_id': author, 'content': content}
                    messages.append(message)
                    await emit(event, {'session_id': session_id, 'message': message, 'self_written': author is None})
    except WebSocketDisconnect:
        pass


class InterruptFirstTicketResponse:
    """Opt-in preview fault: commit one creation, then truncate its HTTP response."""
    def __init__(self, app, path='/cx/desk/tickets'):
        self.app = app
        self.path = path
        self.armed = True

    async def __call__(self, scope, receive, send):
        pattern = re.escape(self.path).replace(r'\{id\}', r'[1-9][0-9]*')
        candidate = scope['type'] == 'http' and scope.get('method') == 'POST' and re.fullmatch(pattern, scope.get('path', '')) is not None
        interrupt = False

        async def intercepted(message):
            nonlocal interrupt
            if candidate and self.armed and message['type'] == 'http.response.start' and message['status'] in (200, 201):
                self.armed = False
                interrupt = True
            if interrupt and message['type'] == 'http.response.body':
                # Headers reached the client, but its JSON body never arrives.
                print(f'PREVIEW FAULT: interrupted one committed response at {self.path}; recover using its receipt.', flush=True)
                raise ConnectionResetError('Opt-in preview response interruption')
            await send(message)

        await self.app(scope, receive, intercepted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interrupt-first-ticket-response', action='store_true', help='Preview only: truncate the first successful ticket creation response after committing it.')
    parser.add_argument('--interrupt-first-customer-response', action='store_true', help='Preview only: truncate the first successful customer creation response after committing it.')
    parser.add_argument('--interrupt-first-message-response', action='store_true', help='Preview only: truncate one committed article response to test locked drafts and receipt recovery.')
    parser.add_argument('--saved-reply-read-delay', type=float, choices=[0, 1, 2, 3, 4, 5], default=0, help='Preview only: delay native reply detail reads by this many seconds for draft-race checks.')
    parser.add_argument('--email-status-fixture', choices=['unconfirmed', 'success', 'fail'], default='unconfirmed', help='Synthetic native email metadata for interface checks; never real delivery.')
    parser.add_argument('--interrupt-first-portal-response', action='store_true', help='Synthetic only: truncate a committed customer reply response.')
    parser.add_argument('--web-conversation-fixture', action='store_true', help='Synthetic only: make sample104 a web request for composer qualification.')
    parser.add_argument('--interrupt-first-portal-creation', action='store_true', help='Synthetic only: truncate a committed customer creation response.')
    args = parser.parse_args()
    if args.web_conversation_fixture:
        next(row for row in PREVIEW_TICKETS if row['id'] == 104)['create_article_type'] = 'web'
        PREVIEW_MESSAGES[104][0]['type'] = 'web'
        PREVIEW_MESSAGES[104].append({'id': 10499, 'ticket_id': 104, 'created_at': utcnow().isoformat(), 'created_by_id': 3, 'from': 'Nadia Rahman', 'type': 'note', 'sender': 'Agent', 'internal': True, 'body': 'Sample private staff-only note — never shown in customer requests.', 'content_type': 'text/plain', 'attachments': [{'id': 1, 'filename': 'sample-private.txt', 'size': len(SAMPLE_FILE)}]})
        preview.PREVIEW_FILES[104, 10499, 1] = SAMPLE_FILE
    PREVIEW_MESSAGES[101][1]['preferences'] = {} if args.email_status_fixture == 'unconfirmed' else {'delivery_status': args.email_status_fixture, 'delivery_retry': 1, 'delivery_status_date': utcnow().isoformat()}
    preview.PREVIEW_REPLY_READ_DELAY = args.saved_reply_read_delay
    with tempfile.TemporaryDirectory(prefix='priyo-preview-') as folder:
        config = Settings(database_url='sqlite:///' + folder + '/sample.db', webhook_secret=secrets.token_hex(32), operator_token=secrets.token_hex(32), zammad_url='http://127.0.0.1:8111', public_origin='http://127.0.0.1:5173', preview=True)
        engine, sessions = connect(config.database_url.get_secret_value())
        migrate(engine)
        seed(sessions)
        app = create_app(config, engine, sessions)
        app.state.attachment_scanner = scan_sample
        stub = uvicorn.Server(uvicorn.Config(native, host='127.0.0.1', port=8111, log_level='warning', access_log=False))
        thread = threading.Thread(target=stub.run, daemon=True)
        thread.start()
        print('LOCAL PREVIEW: sample data only. API :8100, sample native service :8111. No real customer data. Start the Vite workspace on :5173.', flush=True)
        served = app
        if args.interrupt_first_ticket_response:
            served = InterruptFirstTicketResponse(served)
        if args.interrupt_first_customer_response:
            served = InterruptFirstTicketResponse(served, path='/cx/desk/customers')
        if args.interrupt_first_message_response:
            served = InterruptFirstTicketResponse(served, path='/cx/desk/tickets/{id}/messages')
        if args.interrupt_first_portal_creation:
            served = InterruptFirstTicketResponse(served, path='/cx/portal/tickets')
        if args.interrupt_first_portal_response:
            served = InterruptFirstTicketResponse(served, path='/cx/portal/tickets/{id}/messages')
        try:
            uvicorn.run(served, host='127.0.0.1', port=8100, log_level='warning', access_log=False)
        finally:
            stub.should_exit = True
            thread.join(timeout=5)
            engine.dispose()


if __name__ == '__main__':
    main()
