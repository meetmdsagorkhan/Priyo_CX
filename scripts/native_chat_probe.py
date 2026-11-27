"""Actual pinned Zammad websocket chat probe, called only by disposable tests."""
import json
import time
from websockets.sync.client import connect


def qualify_chat(base, cookies, run, user_id):
    print('Qualifying native agent/visitor websocket chat…', flush=True)
    # Only synthetic accounts/topics in the owning disposable project are changed.
    fixture = run('exec', '-T', 'rails', 'bundle', 'exec', 'rails', 'runner', f'''
UserInfo.current_user_id = {user_id}
Setting.set('chat', true)
role = Role.find_or_initialize_by(name: 'Synthetic chat agent'); role.permissions = [Permission.find_by!(name: 'chat.agent')]; role.save!
u = User.find({user_id}); u.roles << role unless u.roles.include?(role)
chat = Chat.first!
u.preferences[:chat] = {{ active: {{ chat.id.to_s => 'on' }}, max_windows: 2 }}; u.save!
puts 'PRIYO_CHAT_TOPIC=' + chat.id.to_s
''')
    topic = int(next(line.split('=', 1)[1] for line in fixture.splitlines() if line.startswith('PRIYO_CHAT_TOPIC=')))
    print('Synthetic chat agent/topic configured.', flush=True)
    port = base.rsplit(':', 1)[1]
    url = 'ws://127.0.0.1:' + port + '/ws'
    origin = 'http://localhost:' + port
    cookie = '; '.join(key + '=' + value for key, value in dict(cookies).items())

    def send(ws, event, data=None, **extra):
        ws.send(json.dumps({'event': event, 'data': data or {}, **extra}))

    def receive(ws, event, predicate=lambda data: True):
        end = time.monotonic() + 45
        while time.monotonic() < end:
            rows = json.loads(ws.recv(timeout=max(.1, end - time.monotonic())))
            if not isinstance(rows, list):
                rows = [rows]
            for row in rows:
                if row.get('event') == event and predicate(row.get('data', {})):
                    return row.get('data', {})
                if row.get('event') == 'chat_error':
                    raise AssertionError('Native chat error: ' + str(row.get('data')))
        raise AssertionError('Timed out waiting for native chat event ' + event)

    with connect(url, origin=origin, additional_headers={'Cookie': cookie}, open_timeout=20) as agent, connect(url, origin=origin, open_timeout=20) as visitor:
        send(agent, 'login')
        send(agent, 'chat_agent_state', {'active': True})
        assert receive(agent, 'chat_agent_state')['active'] is True, 'Native agent availability was not acknowledged.'
        print('Native websocket agent authenticated and available.', flush=True)
        send(visitor, 'chat_status_customer', {'chat_id': topic})
        state = receive(visitor, 'chat_status_customer')
        assert state.get('state') in ('online', 'offline', 'queue', 'running'), state
        send(visitor, 'chat_session_init', {'chat_id': topic, 'url': origin + '/synthetic-chat'})
        session_id = receive(visitor, 'chat_session_queue')['session_id']
        send(agent, 'chat_session_start', chat_id=topic)
        session = receive(agent, 'chat_session_start', lambda d: bool(d.get('session')))['session']
        assert session['session_id'] == session_id and session['user_id'] == user_id
        receive(visitor, 'chat_session_start')
        send(visitor, 'chat_session_message', {'session_id': session_id, 'content': 'Synthetic visitor hello — নমুনা'})
        incoming = receive(agent, 'chat_session_message')
        assert incoming['message']['content'] == 'Synthetic visitor hello — নমুনা'
        send(agent, 'chat_session_message', {'session_id': session_id, 'content': 'Synthetic agent reply — স্বাগতম'})
        outgoing = receive(visitor, 'chat_session_message', lambda d: d.get('self_written') is not True)
        assert outgoing['message']['content'] == 'Synthetic agent reply — স্বাগতম'
        receipt = receive(agent, 'chat_session_message', lambda d: d.get('self_written') is True)
        assert receipt['message']['id'] == outgoing['message']['id']
        send(agent, 'chat_status_agent')
        status = receive(agent, 'chat_status_agent', lambda d: any(s.get('session_id') == session_id for s in d.get('active_sessions', [])))
        restored = next(s for s in status['active_sessions'] if s['session_id'] == session_id)
        assert len(restored['messages']) == 2
        with connect(url, origin=origin, open_timeout=20) as returning_visitor:
            send(returning_visitor, 'chat_status_customer', {'chat_id':topic, 'session_id':session_id})
            recovered = receive(returning_visitor, 'chat_status_customer')
            assert recovered['state'] == 'reconnect' and len(recovered['session']) == 2, 'Native visitor history did not recover.'
        send(agent, 'chat_session_close', {'session_id': session_id})
        receive(visitor, 'chat_session_closed')
        send(agent, 'chat_agent_state', {'active': False})
        assert receive(agent, 'chat_agent_state', lambda d: d.get('active') is False)['active'] is False
    print('PASS: native websocket cookie login, visitor queue, agent acceptance, Bengali two-way messages, acknowledgement/history, visitor reconnect and close/offline.', flush=True)
