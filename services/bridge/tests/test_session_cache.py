"""The verified-session cache: one sign-in check per session per few seconds, never shared between sessions."""
import collections

import httpx
import pytest

from priyo_bridge import native


@pytest.fixture
def counted(system, monkeypatch):
    monkeypatch.setattr(native, 'SESSION_CACHE_SECONDS', 20)
    client, config, *_ = system
    calls = collections.Counter()
    roles = {'7': [2], '8': [2], '9': [3]}

    def handler(request):
        cookie = request.headers.get('cookie', '')
        uid = next((n for n in roles if f'desk_user={n}' in cookie), None)
        if uid is None:
            return httpx.Response(401)
        path = request.url.path
        calls[path if not path.startswith('/api/v1/roles/') else 'roles'] += 1
        if path == '/api/v1/users/me':
            return httpx.Response(200, headers={'CSRF-TOKEN': f'csrf-{uid}'}, json={
                'id': int(uid), 'active': True, 'firstname': f'User{uid}', 'role_ids': roles[uid],
                'group_ids': {'1': ['full']}})
        if path == '/api/v1/roles/2':
            return httpx.Response(200, json={'id': 2, 'active': True, 'permissions': ['ticket.agent']})
        if path == '/api/v1/roles/3':
            return httpx.Response(200, json={'id': 3, 'active': True, 'permissions': ['ticket.customer']})
        if path == '/api/v1/groups':
            calls['csrf ' + request.headers.get('x-csrf-token', '')] += 1
            return httpx.Response(200, json=[{'id': 1, 'name': 'Support', 'active': True}])
        return httpx.Response(404)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, calls


def test_a_session_is_checked_once_and_keeps_its_csrf_token(counted):
    client, calls = counted
    client.cookies.set('desk_user', '7')
    for _ in range(5):
        assert client.get('/cx/groups').status_code == 200
    assert calls['/api/v1/users/me'] == 1 and calls['roles'] == 1
    assert calls['csrf csrf-7'] == 5


def test_sessions_never_share_an_entry(counted):
    client, calls = counted
    client.cookies.set('desk_user', '7')
    assert client.get('/cx/me').json()['id'] == 7
    client.cookies.clear()
    client.cookies.set('desk_user', '8')
    assert client.get('/cx/me').json()['id'] == 8
    assert calls['/api/v1/users/me'] == 2


def test_a_customer_session_never_passes_the_agent_gate_from_the_cache(counted):
    client, _ = counted
    client.cookies.set('desk_user', '9')
    assert client.get('/cx/groups').status_code == 403
    assert client.get('/cx/groups').status_code == 403


def test_an_entry_expires(counted, monkeypatch):
    client, calls = counted
    client.cookies.set('desk_user', '7')
    client.get('/cx/groups')
    clock = native.time.monotonic() + native.SESSION_CACHE_SECONDS + 1
    monkeypatch.setattr(native.time, 'monotonic', lambda: clock)
    client.get('/cx/groups')
    assert calls['/api/v1/users/me'] == 2
