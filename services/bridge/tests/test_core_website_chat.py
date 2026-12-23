"""Round 2.5: the website chat widget — away hours, greeting, typing, files, signed visitors, chats filed as
tickets with transcript and missed-reply emails, and the satisfaction email when a ticket is resolved."""
import base64
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from priyo_bridge import chat_followup, chat_socket as cs, csat_email
from priyo_bridge.core import website_chat
from priyo_bridge.core.models import CoreMessage, CoreOutbox, CoreTicket
from priyo_bridge.db import CustomerSatisfaction, WorkspaceRecord

from test_chat_socket import _agent, _send, _switch, _until, _visitor
from test_core_accounts import ORIGIN, WRITE, core  # noqa: F401  (fixture)
from test_core_mail import _file, _fresh_rate_limit, _mail, mailroom  # noqa: F401  (fixtures; the first clears the sign-in limit)

def _available(agent):
    """Signed in and available (also when an earlier connection already made the agent available)."""
    _send(agent, 'login')
    _until(agent, 'chat_status_agent')
    _send(agent, 'chat_agent_state', active=True)
    _until(agent, 'chat_agent_state')


PNG = b'\x89PNG\r\n\x1a\n' + b'\0' * 40


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(cs, 'POLL_SECONDS', 0.05)
    monkeypatch.setattr(cs, 'IDLE_POLL_SECONDS', 0.05)


@pytest.fixture
def room(mailroom):
    client, sessions, native = mailroom
    _switch(client, 'livechat_enabled', True)
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    return client, sessions, native, cookie


def _settings(client, **values):
    return client.put('/cx/core/website-chat', json={'settings': values}, headers=WRITE)


def _start(client, agent, visitor, **details):
    _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
    status = _until(visitor, 'chat_status_customer')
    _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN, **details)
    session_id = _until(visitor, 'chat_session_queue')['session_id']
    _send(agent, 'chat_session_start')
    started = _until(agent, 'chat_session_start', lambda d: 'session' in d)['session']
    _until(visitor, 'chat_session_start')
    return session_id, status, started


def test_settings_away_hours_and_greeting(room):
    client, sessions, _, cookie = room
    assert _settings(client, transcript_email=True).status_code == 422  # needs a department first
    assert _settings(client, identity_enabled=True).status_code == 422  # needs the secret first
    assert _settings(client, ticket_group_id=999).status_code == 422
    saved = _settings(client, greeting_enabled=True, greeting='Hello! We usually answer in a minute.')
    assert saved.status_code == 200, saved.text
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        assert _until(visitor, 'chat_status_customer') == {'state': 'online', 'greeting': 'Hello! We usually answer in a minute.'}
    # Closed all week: the widget says so, with the away message, even with an agent available.
    closed = {d: None for d in ('mon', 'tue', 'wed', 'thu', 'fri', 'sat')} | {'sun': {'open': '00:00', 'close': '00:01'}}
    saved = _settings(client, hours_enabled=True, hours=closed, timezone='Pacific/Kiritimati', away_enabled=True,
                      away_message='We are closed. Leave a request and we will reply tomorrow.')
    assert saved.status_code == 200, saved.text
    with sessions() as db:
        assert website_chat.availability(website_chat.get(db), datetime(2026, 12, 21, 12, tzinfo=timezone.utc))[0] == 'away'
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        status = _until(visitor, 'chat_status_customer')
        assert status == {'state': 'offline', 'away': True, 'message': 'We are closed. Leave a request and we will reply tomorrow.'}
        _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
        assert _until(visitor, 'chat_status_customer')['state'] == 'offline'


def test_typing_both_ways_and_switch(room):
    client, _, _, cookie = room
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        session_id, _, _ = _start(client, agent, visitor)
        _send(visitor, 'chat_session_typing', session_id=session_id, typing=True)
        assert _until(agent, 'chat_session_typing') == {'session_id': session_id, 'typing': True}
        _send(visitor, 'chat_session_message', session_id=session_id, content='Hi')  # sending ends "typing"
        assert _until(agent, 'chat_session_typing') == {'session_id': session_id, 'typing': False}
        _send(agent, 'chat_session_typing', session_id=session_id, typing=True)
        assert _until(visitor, 'chat_session_typing') == {'session_id': session_id, 'typing': True}
        _send(agent, 'chat_session_typing', session_id=session_id, typing=False)
        assert _until(visitor, 'chat_session_typing') == {'session_id': session_id, 'typing': False}
    _switch(client, 'livechat_typing', False)
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        session_id, _, _ = _start(client, agent, visitor)
        with client.app.state.sessions() as db:
            assert cs.set_typing(db, session_id, 'visitor', True) is False


def test_files_need_the_switch_a_scanner_and_matching_content(room):
    client, sessions, _, cookie = room
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        session_id, _, _ = _start(client, agent, visitor)
        body = {'session_id': session_id, 'filename': 'card.png', 'data': base64.b64encode(PNG).decode()}
        assert client.post('/cx/chat/visitor/files', json=body, headers=WRITE).status_code == 409  # switched off
        _switch(client, 'livechat_files', True)
        assert client.post('/cx/chat/visitor/files', json=body, headers=WRITE).status_code == 424  # no scanner: refused
        client.app.state.attachment_scanner = lambda content: None
        try:
            fake = {**body, 'filename': 'card.png', 'data': base64.b64encode(b'not a picture').decode()}
            assert client.post('/cx/chat/visitor/files', json=fake, headers=WRITE).status_code == 422
            sent = client.post('/cx/chat/visitor/files', json=body, headers=WRITE)
            assert sent.status_code == 201, sent.text
            file = sent.json()['message']['file']
            assert file['name'] == 'card.png' and file['path'].startswith(f'/chat/visitor/files/{session_id}/')
            seen = _until(agent, 'chat_session_message', lambda d: 'file' in d['message'])
            agent_path = seen['message']['file']['path']
            assert agent_path.startswith(f'/chat/sessions/{session_id}/files/')
            got = client.get('/cx' + file['path'])
            assert got.status_code == 200 and got.content == PNG and got.headers['x-content-type-options'] == 'nosniff'
            assert client.get('/cx' + agent_path).content == PNG
            assert client.get(f'/cx/chat/visitor/files/{session_id}/nope').status_code == 404
            reply = client.post(f'/cx/chat/sessions/{session_id}/files', headers=WRITE,
                                json={'filename': 'steps.txt', 'data': base64.b64encode('Step 1: open the app'.encode()).decode()})
            assert reply.status_code == 201, reply.text
            # The visitor sees their own file too (sent over HTTP), then the agent's.
            assert _until(visitor, 'chat_session_message', lambda d: d['message'].get('file', {}).get('name') == 'steps.txt')
        finally:
            del client.app.state.attachment_scanner


def test_signed_visitors_are_verified_and_unsigned_ones_are_guests(room):
    client, _, _, cookie = room
    made = client.post('/cx/core/website-chat/identity-secret', json={}, headers=WRITE)
    assert made.status_code == 200 and len(made.json()['secret']) == 64
    secret = made.json()['secret']
    assert 'secret' not in str(client.get('/cx/core/website-chat').json()['settings']).replace('identity_secret_set', '')
    assert _settings(client, identity_enabled=True).status_code == 200
    good = {'identifier': 'user-42', 'hash': website_chat.signature(secret, 'user-42'), 'name': 'Nadia Islam', 'email': 'nadia@example.invalid'}
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        _, _, started = _start(client, agent, visitor, name='Someone Else', identity=good)
        assert started['verified'] is True and started['name'] == 'Nadia Islam' and started['email'] == 'nadia@example.invalid'
    bad = {**good, 'hash': '0' * 64}
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        _, _, started = _start(client, agent, visitor, name='Guest Name', identity=bad)
        assert started['verified'] is False and started['name'] == 'Guest Name' and started['email'] == ''


def _outbox(sessions, purpose):
    with sessions() as db:
        return [(r.recipient, r.state, db.get(CoreMessage, r.message_id).body if r.message_id else '')
                for r in db.scalars(select(CoreOutbox).where(CoreOutbox.purpose == purpose))]


def test_ended_chats_are_filed_with_transcript_and_missed_reply_emails(room):
    client, sessions, native, cookie = room
    assert _settings(client, ticket_group_id=1, transcript_email=True, followup_email=True).status_code == 200
    with _agent(client, cookie) as agent:
        _available(agent)
        # 1: the visitor asks for the transcript while chatting; the agent ends the chat.
        with _visitor(client) as visitor:
            first, _, _ = _start(client, agent, visitor, name='Rina Akter', email='rina@example.invalid')
            _send(visitor, 'chat_session_message', session_id=first, content='My card is blocked')
            _until(visitor, 'chat_session_message')
            _send(agent, 'chat_session_message', session_id=first, content='Unblocked now.')
            _until(agent, 'chat_session_message', lambda d: d['self_written'])
            asked = client.post('/cx/chat/visitor/transcript', json={'session_id': first}, headers=WRITE)
            assert asked.status_code == 200 and asked.json() == {'state': 'requested'}
            assert client.post('/cx/chat/visitor/transcript', json={'session_id': first}, headers=WRITE).json() == {'state': 'already'}
            _send(agent, 'chat_session_close', session_id=first)
            _until(visitor, 'chat_session_closed')
        # 2: the visitor leaves before the agent's reply arrives.
        with _visitor(client) as visitor:
            second, _, _ = _start(client, agent, visitor, name='Karim', email='karim@example.invalid')
            _send(visitor, 'chat_session_message', session_id=second, content='Where is my refund?')
            _until(visitor, 'chat_session_message')
        with sessions() as db:
            row = db.get(WorkspaceRecord, second)
            row.data = {**row.data, 'visitor_seen_at': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()}
            db.commit()
        _send(agent, 'chat_session_message', session_id=second, content='It was sent today.')
        _until(agent, 'chat_session_message', lambda d: d['self_written'] and d['session_id'] == second)
        _send(agent, 'chat_session_close', session_id=second)
        # 3: a visitor who never wrote: nothing to file.
        with _visitor(client) as visitor:
            third, _, _ = _start(client, agent, visitor)
            _send(visitor, 'chat_session_close', session_id=third)
            _until(visitor, 'chat_session_closed')
    assert chat_followup.file_closed(sessions) == {'filed': 2, 'skipped': 1, 'failed': 0}
    assert chat_followup.file_closed(sessions)['filed'] == 0  # once only
    with sessions() as db:
        one = db.get(CoreTicket, db.get(WorkspaceRecord, first).data['filed']['ticket_id'])
        two = db.get(CoreTicket, db.get(WorkspaceRecord, second).data['filed']['ticket_id'])
        assert (one.title, one.channel, one.state, one.owner_id > 1) == ('My card is blocked', 'chat', 'closed', True)
        note = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == one.id, CoreMessage.kind == 'note')).one()
        assert 'My card is blocked' in note.body and 'Unblocked now.' in note.body
        assert db.get(WorkspaceRecord, third).data['filed'] == {'skipped': 'empty', 'at': db.get(WorkspaceRecord, third).data['filed']['at']}
        assert two.customer_id != one.customer_id
    [(to, state, body)] = _outbox(sessions, 'chat_transcript')
    assert (to, state) == ('rina@example.invalid', 'queued') and 'You: My card is blocked' in body and 'Unblocked now.' in body
    [(to, state, body)] = _outbox(sessions, 'chat_followup')
    assert to == 'karim@example.invalid' and 'It was sent today.' in body and 'Where is my refund' not in body
    # The ticket continues by email, and converting the chat again returns the same ticket.
    assert client.get(f'/cx/desk/tickets/{one.id}').json()['can_reply_email'] is True
    again = client.post(f'/cx/chat/sessions/{first}/convert-to-ticket', json={'group_id': 1}, headers=WRITE).json()
    assert again['ticket_id'] == one.id and again['already_converted'] is True
    # Asking for the transcript of chat 2 after filing queues it at once.
    assert client.post('/cx/chat/visitor/transcript', json={'session_id': second}, headers=WRITE).json() == {'state': 'queued'}
    assert len(_outbox(sessions, 'chat_transcript')) == 2


def test_satisfaction_email_once_per_resolved_ticket(room):
    client, sessions, native, _ = room
    [(_, _, ticket_id)] = _file(sessions, _mail())
    [(_, _, by_customer)] = _file(sessions, _mail(sender='Mina <mina@example.invalid>', subject='Other'))
    assert csat_email.send_due(sessions, public_origin=ORIGIN)['off'] is True
    _switch(client, 'csat_email_enabled', True)
    assert csat_email.send_due(sessions, public_origin=ORIGIN) == {'queued': 0, 'skipped': 0}
    assert native.put(f'/api/v1/tickets/{ticket_id}', json={'state': 'closed'}).status_code == 200
    with sessions() as db:  # a ticket the customer closed: no email
        ticket = db.get(CoreTicket, by_customer)
        assert csat_email.queue_for(db, type('T', (), {**{c: getattr(ticket, c) for c in ('id', 'customer_id', 'group_id')}, 'state': 'closed'})(), ticket.customer_id, ORIGIN) == 'closed_by_customer'
    assert csat_email.send_due(sessions, public_origin=ORIGIN) == {'queued': 1, 'skipped': 0}
    [(to, state, body)] = _outbox(sessions, 'csat')
    assert to == 'rahim@example.invalid' and state == 'queued'
    link = next(line for line in body.splitlines() if '/priyo/cx/csat/' in line).strip()
    path = link[len(ORIGIN) + len('/priyo'):]
    page = client.get(path)
    assert page.status_code == 200 and 'How did we do?' in page.text
    with sessions() as db:
        assert db.get(CustomerSatisfaction, ticket_id) is None  # opening the link records nothing
    rated = client.post(path, content='rating=4&comment=Quick+help', headers={'Content-Type': 'application/x-www-form-urlencoded', 'Origin': ORIGIN})
    assert rated.status_code == 200 and 'Good' in rated.text
    with sessions() as db:
        row = db.get(CustomerSatisfaction, ticket_id)
        assert (row.rating, row.comment) == (4, 'Quick help')
    assert 'already saved' in client.post(path, content='rating=1', headers={'Content-Type': 'application/x-www-form-urlencoded'}).text
    assert client.get('/cx/csat/' + 'x' * 32).status_code == 404
    # Reopened and resolved again: no second email.
    native.put(f'/api/v1/tickets/{ticket_id}', json={'state': 'open'})
    native.put(f'/api/v1/tickets/{ticket_id}', json={'state': 'closed'})
    assert csat_email.send_due(sessions, public_origin=ORIGIN)['queued'] == 0
    assert len(_outbox(sessions, 'csat')) == 1
