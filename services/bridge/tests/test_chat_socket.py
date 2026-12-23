"""Website live chat on the local core: the /ws socket the support widget and the live-chat screen use.

Covers: off until switched on in Setup; offline without an available agent; queue, accept, messages
both ways (stored as plain text, echoed to the writer only after storing), reconnect with history,
ending by agent or visitor, a waiting chat ended after its visitor left, limits from settings,
same-origin and sign-in checks, and that chat records stay readable by the chat report.
"""
from datetime import datetime, timedelta, timezone

import pytest
from starlette.websockets import WebSocketDisconnect

from priyo_bridge import chat_socket as cs
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.live_chat import CHAT_SESSION_KIND

from test_core_accounts import ORIGIN, WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)
from priyo_bridge.core import auth as core_auth


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(cs, 'POLL_SECONDS', 0.05)
    monkeypatch.setattr(cs, 'IDLE_POLL_SECONDS', 0.05)
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def chat(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    return client, sessions, cookie


def _switch(client, key, value):
    response = client.put('/cx/core/config/' + key, json={'value': value}, headers=WRITE)
    assert response.status_code == 200, response.text


def _agent(client, cookie):
    return client.websocket_connect('/ws', headers={'Origin': ORIGIN, 'Cookie': cookie})


def _visitor(client):
    return client.websocket_connect('/ws', headers={'Origin': ORIGIN})


def _until(ws, event, check=lambda data: True, limit=200):
    for _ in range(limit):
        message = ws.receive_json()
        if message['event'] == event and check(message['data']):
            return message['data']
    raise AssertionError('no ' + event)


def _send(ws, event, **data):
    ws.send_json({'event': event, 'data': data})


def _available(agent):
    _send(agent, 'login')
    _until(agent, 'chat_status_agent')
    _send(agent, 'chat_agent_state', active=True)
    _until(agent, 'chat_agent_state')
    return _until(agent, 'chat_status_agent', lambda d: d.get('active') is True)


def _row(sessions, session_id):
    with sessions() as db:
        return db.get(WorkspaceRecord, session_id).data


def test_off_until_switched_on(chat):
    client, _, cookie = chat
    assert client.get('/cx/desk/live-chat').json() == {'enabled': False, 'websocket_path': '/ws', 'setup': '#setup/channels'}
    with _visitor(client) as visitor:
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        assert _until(visitor, 'chat_status_customer') == {'state': 'chat_disabled'}
        _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
        assert _until(visitor, 'chat_status_customer') == {'state': 'chat_disabled'}
    with _agent(client, cookie) as agent:
        _send(agent, 'login')
        assert _until(agent, 'chat_status_agent') == {'state': 'chat_disabled'}
    _switch(client, 'livechat_enabled', True)
    assert client.get('/cx/desk/live-chat').json()['enabled'] is True


def test_offline_without_an_available_agent(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _visitor(client) as visitor:
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        assert _until(visitor, 'chat_status_customer') == {'state': 'offline'}
        with _agent(client, cookie) as agent:
            _available(agent)
            # The visitor's screen turns online without asking again.
            assert _until(visitor, 'chat_status_customer') == {'state': 'online'}
            # A status change from the operator console keeps the agent's open screen counted.
            assert client.post('/cx/chat/presence', json={'status': 'available'}, headers=WRITE).status_code == 200
            with sessions() as db:
                assert cs.agents_online(db)


def test_queue_accept_messages_and_agent_ends(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _agent(client, cookie) as agent:
        _available(agent)
        with _visitor(client) as visitor:
            _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
            assert _until(visitor, 'chat_status_customer')['state'] == 'online'
            _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN, name='Rina Akter', email='rina@example.invalid')
            queued = _until(visitor, 'chat_session_queue')
            session_id = queued['session_id']
            assert queued['position'] == 1
            assert _until(agent, 'chat_status_agent', lambda d: d.get('waiting_chat_count') == 1)

            # The visitor can write while waiting; stored as plain text, echoed after storing.
            _send(visitor, 'chat_session_message', session_id=session_id, content='My card &lt;1234&gt;<br>is blocked')
            echo = _until(visitor, 'chat_session_message')
            assert echo['self_written'] is True and echo['message']['created_by_id'] is None
            assert _row(sessions, session_id)['messages'][0]['body'] == 'My card <1234>\nis blocked'

            _send(agent, 'chat_session_start')
            started = _until(agent, 'chat_session_start')['session']
            assert started['session_id'] == session_id and started['state'] == 'running'
            assert started['name'] == 'Rina Akter' and started['email'] == 'rina@example.invalid'
            assert started['messages'][0]['content'] == 'My card &lt;1234&gt;<br>is blocked'
            assert _until(visitor, 'chat_session_start') == {'session_id': session_id}

            _send(agent, 'chat_session_message', session_id=session_id, content='Hello Rina, I can help.')
            mine = _until(agent, 'chat_session_message', lambda d: d['self_written'])
            assert mine['message']['created_by_id'] > 0
            seen = _until(visitor, 'chat_session_message', lambda d: d['message']['created_by_id'])
            assert seen['self_written'] is False and seen['message']['content'] == 'Hello Rina, I can help.'

            _send(visitor, 'chat_session_message', session_id=session_id, content='Thank you')
            got = _until(agent, 'chat_session_message', lambda d: not d['self_written'])
            assert got['message']['content'] == 'Thank you'

            _send(agent, 'chat_session_close', session_id=session_id)
            assert _until(visitor, 'chat_session_closed') == {'session_id': session_id}
    data = _row(sessions, session_id)
    assert data['state'] == 'closed' and data['close_reason'] == 'agent_ended' and len(data['messages']) == 3
    assert [m['sender'] for m in data['messages']] == ['visitor', 'agent', 'visitor']
    # The chat report reads the same records.
    report = client.get('/cx/chat/sessions/' + session_id).json()
    assert report['state'] == 'closed' and report['messages_count'] == 3


def test_visitor_reconnects_with_history_and_can_end(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _agent(client, cookie) as agent:
        _available(agent)
        with _visitor(client) as visitor:
            _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
            _until(visitor, 'chat_status_customer')
            _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
            session_id = _until(visitor, 'chat_session_queue')['session_id']
        with _visitor(client) as visitor:  # page reload while waiting
            _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN, session_id=session_id)
            assert _until(visitor, 'chat_status_customer') == {'state': 'queue', 'position': 1, 'session_id': session_id}
            _send(agent, 'chat_session_start')
            _until(agent, 'chat_session_start')
            _send(agent, 'chat_session_message', session_id=session_id, content='Hi')
            _until(visitor, 'chat_session_message')
        with _visitor(client) as visitor:  # reload while chatting: history comes back
            _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN, session_id=session_id)
            back = _until(visitor, 'chat_status_customer')
            assert back['state'] == 'reconnect' and [m['content'] for m in back['session']] == ['Hi']
            _send(visitor, 'chat_session_close', session_id=session_id)
            assert _until(visitor, 'chat_session_closed') == {'session_id': session_id}
        assert _until(agent, 'chat_session_closed') == {'session_id': session_id}
    assert _row(sessions, session_id)['close_reason'] == 'visitor_ended'
    with _visitor(client) as visitor:  # an ended chat is not resumed
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN, session_id=session_id)
        assert _until(visitor, 'chat_status_customer')['state'] in ('online', 'offline')


def test_a_waiting_chat_is_ended_after_the_visitor_left(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    _switch(client, 'livechat_abandon_minutes', 5)
    with _agent(client, cookie) as agent:
        _available(agent)
        ids = []
        for _ in range(2):
            with _visitor(client) as visitor:
                _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
                _until(visitor, 'chat_status_customer')
                _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
                ids.append(_until(visitor, 'chat_session_queue')['session_id'])
        _send(agent, 'chat_session_start')
        accepted = _until(agent, 'chat_session_start')['session']['session_id']
    assert accepted == ids[0]
    later = datetime.now(timezone.utc) + timedelta(minutes=6)
    with sessions() as db:
        assert cs.sweep(db, now=later) == 1
    assert _row(sessions, ids[1])['close_reason'] == 'visitor_left'
    assert _row(sessions, ids[0])['state'] == 'active'  # an accepted chat is never ended automatically
    with sessions() as db:
        assert cs.open_chats(db).keys() == {ids[0]}


def test_limits_come_from_settings(chat):
    client, _, cookie = chat
    _switch(client, 'livechat_enabled', True)
    _switch(client, 'livechat_max_waiting', 1)
    _switch(client, 'livechat_agent_max_chats', 1)
    with _agent(client, cookie) as agent:
        _available(agent)
        with _visitor(client) as first, _visitor(client) as second:
            for visitor in (first, second):
                _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
                assert _until(visitor, 'chat_status_customer')['state'] == 'online'
            _send(first, 'chat_session_init', chat_id=1, url=ORIGIN)
            _until(first, 'chat_session_queue')
            _send(second, 'chat_session_init', chat_id=1, url=ORIGIN)
            assert _until(second, 'chat_status_customer') == {'state': 'no_seats_available'}
            _send(agent, 'chat_session_start')
            _until(agent, 'chat_session_start', lambda d: 'session' in d)
            _send(second, 'chat_session_init', chat_id=1, url=ORIGIN)
            _until(second, 'chat_session_queue')
            _send(agent, 'chat_session_start')
            refused = _until(agent, 'chat_session_start')
            assert refused['state'] == 'failed' and 'most allowed' in refused['message']


def test_only_signed_in_agents_from_this_site(chat):
    client, _, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with client.websocket_connect('/ws', headers={'Origin': ORIGIN}) as anonymous:
        _send(anonymous, 'login')
        assert anonymous.receive_json() == {'event': 'error', 'data': {'state': 'no_auth'}}
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws', headers={'Origin': 'https://evil.example', 'Cookie': cookie}) as other:
            other.receive_json()


def test_a_website_not_on_the_widget_list_gets_no_chat(chat):
    client, _, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _agent(client, cookie) as agent:
        _available(agent)
        with _visitor(client) as visitor:
            _send(visitor, 'chat_status_customer', chat_id=1, url='https://shop.example')
            assert _until(visitor, 'chat_status_customer') == {'state': 'chat_disabled'}
        saved = client.put('/cx/widget/settings', headers=WRITE, json={'version': 0, 'settings': {
            'enabled': True, 'origins': ['https://shop.example']}})
        assert saved.status_code == 200, saved.text
        assert client.get('/cx/widget/config').json()['chat_topic'] == 1
        with _visitor(client) as visitor:
            _send(visitor, 'chat_status_customer', chat_id=1, url='https://shop.example')
            assert _until(visitor, 'chat_status_customer') == {'state': 'online'}


def test_agent_cannot_write_in_another_agents_chat_and_visitor_only_in_its_own(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _agent(client, cookie) as agent, _visitor(client) as visitor, _visitor(client) as stranger:
        _available(agent)
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        _until(visitor, 'chat_status_customer')
        _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
        session_id = _until(visitor, 'chat_session_queue')['session_id']
        # Not accepted yet: the agent cannot write in it.
        _send(agent, 'chat_session_message', session_id=session_id, content='hi')
        assert 'Only the agent' in _until(agent, 'chat_session_message_refused')['message']
        _send(stranger, 'chat_status_customer', chat_id=1, url=ORIGIN)
        _until(stranger, 'chat_status_customer')
        _send(stranger, 'chat_session_message', session_id=session_id, content='hijack')
        assert _until(stranger, 'chat_session_message_refused')['message'] == 'This chat has ended.'
    assert _row(sessions, session_id)['messages'] == []


def test_chats_made_through_the_http_endpoints_are_listed(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    made = client.post('/cx/chat/sessions', json={'visitor_id': 'v-1'})
    assert made.status_code == 201
    with sessions() as db:
        assert made.json()['id'] in cs.open_chats(db)
    with sessions() as db:  # a lost index is rebuilt from the records
        db.get(WorkspaceRecord, cs.INDEX_ID).data = {'open': {}}
        db.commit()
        cs.reconcile(db)
        assert list(cs.open_chats(db)) == [made.json()['id']]
        assert db.get(WorkspaceRecord, made.json()['id']).kind == CHAT_SESSION_KIND


def test_text_conversion():
    assert cs.html_text('a &amp; b<br/>c <b>x</b>') == 'a & b\nc x'
    assert cs.text_html('a < b\nc') == 'a &lt; b<br>c'


def test_a_chat_becomes_a_ticket_for_the_email_the_visitor_gave(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    ids = []
    with _agent(client, cookie) as agent:
        _available(agent)
        for text in ('First question', 'Second question'):
            with _visitor(client) as visitor:
                _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
                _until(visitor, 'chat_status_customer')
                _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN, name='Rina Akter', email='Rina@Example.invalid')
                session_id = _until(visitor, 'chat_session_queue')['session_id']
                _send(visitor, 'chat_session_message', session_id=session_id, content=text)
                _until(visitor, 'chat_session_message')
                _send(agent, 'chat_session_start')
                _until(agent, 'chat_session_start', lambda d: 'session' in d)
                _send(agent, 'chat_session_close', session_id=session_id)
                _until(visitor, 'chat_session_closed')
                ids.append(session_id)
    tickets = []
    for session_id in ids:
        made = client.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', json={'group_id': 1}, headers=WRITE)
        assert made.status_code == 200, made.text
        tickets.append(made.json()['ticket'])
    assert tickets[0]['title'] == 'Live chat with Rina Akter'
    # The second chat finds the customer the first one created, by email, instead of failing on a duplicate.
    assert tickets[0]['customer_id'] == tickets[1]['customer_id']


def test_an_agent_still_sees_their_ended_chats_after_reconnecting(chat):
    client, sessions, cookie = chat
    _switch(client, 'livechat_enabled', True)
    with _agent(client, cookie) as agent, _visitor(client) as visitor:
        _available(agent)
        _send(visitor, 'chat_status_customer', chat_id=1, url=ORIGIN)
        _until(visitor, 'chat_status_customer')
        _send(visitor, 'chat_session_init', chat_id=1, url=ORIGIN)
        session_id = _until(visitor, 'chat_session_queue')['session_id']
        _send(agent, 'chat_session_start')
        _until(agent, 'chat_session_start', lambda d: 'session' in d)
        _send(visitor, 'chat_session_close', session_id=session_id)
        _until(visitor, 'chat_session_closed')
    with _agent(client, cookie) as agent:  # page reload
        _send(agent, 'login')
        listed = _until(agent, 'chat_status_agent')['active_sessions']
        assert [(s['session_id'], s['state']) for s in listed] == [(session_id, 'closed')]
    _switch(client, 'livechat_recent_hours', 1)
    later = datetime.now(timezone.utc) + timedelta(hours=2)
    with sessions() as db:
        assert cs._prune(db, cs.open_chats(db), now=later) == {}
