"""Phase 1 of the lightweight core: accounts and sign-in with no Zammad running.

The bridge's real modules (/cx/me, /cx/groups, /cx/people, /cx/customers)
run unchanged; their Zammad calls are answered by priyo_bridge.core.
"""
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge.api import create_app
from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.admin import create_admin
from priyo_bridge.core.models import CoreOutbox, CoreSession, CoreUser
from priyo_bridge.core.security import hash_password, needs_rehash, totp_now, verify_password, verify_totp
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings

ORIGIN = 'http://127.0.0.1:5173'
WRITE = {'Origin': ORIGIN, 'X-Priyo-Request': '1'}
PASSWORD = 'correct horse battery'


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def core(tmp_path):
    import os
    import secrets
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from conftest import _postgres_admin_engine
    url = os.environ.get('PRIYO_TEST_DATABASE_URL', f'sqlite:///{tmp_path}/core.db')
    admin_engine = schema = None
    if url.startswith('postgresql'):
        schema = 'priyo_core_' + secrets.token_hex(8)
        admin_engine = _postgres_admin_engine(url)
        with admin_engine.begin() as db:
            db.execute(text(f'CREATE SCHEMA {schema}'))
        url = make_url(url).update_query_dict({'options': f'-csearch_path={schema}'}).render_as_string(hide_password=False)
    config = Settings(database_url=url, webhook_secret='w' * 48, operator_token='o' * 48,
                      core_backend='local', core_secret_key='k' * 40, public_origin=ORIGIN)
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    app = create_app(config, engine, sessions)
    # Legacy mailbox save re-runs the IMAP/SMTP handshake server-side
    # (gap-fix final), so tests need fake connectors by default — no
    # test may dial a real mail server. Tests override this to script
    # failures. (Only mail_admin check/save use these connectors.)
    class _FakeSMTP:
        def __call__(self, account, password):
            return self
        def quit(self):
            pass
    class _FakeIMAP:
        def __call__(self, account, password):
            return self
        def select(self, folder, readonly=False):
            return 'OK', [b'0']
        def logout(self):
            pass
    app.state.core_mail_connectors = (_FakeSMTP(), _FakeIMAP())
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, sessions
    engine.dispose()
    if admin_engine:
        with admin_engine.begin() as db:
            db.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin_engine.dispose()


def _admin(sessions, email='admin@priyo.example', agent=True):
    with sessions() as db:
        user, token = create_admin(db, email, 'Nadia Rahman', agent=agent, public_origin=ORIGIN)
        db.commit()
        return user.id, token


def _activate(client, token, password=PASSWORD):
    return client.post('/cx/auth/password/reset', json={'token': token, 'password': password}, headers=WRITE)


def _login(client, email='admin@priyo.example', password=PASSWORD, code=None):
    body = {'email': email, 'password': password}
    if code:
        body['code'] = code
    return client.post('/cx/auth/login', json=body, headers=WRITE)


def test_password_hashing_and_codes():
    stored = hash_password(PASSWORD)
    assert stored.startswith('scrypt$') and PASSWORD not in stored
    assert verify_password(PASSWORD, stored) and not verify_password('wrong password!', stored)
    assert not verify_password(PASSWORD, None) and not needs_rehash(stored)
    secret = 'JBSWY3DPEHPK3PXP'
    now = time.time()
    counter = verify_totp(secret, totp_now(secret, now), at=now)
    assert counter is not None
    assert verify_totp(secret, totp_now(secret, now), at=now, last_counter=counter) is None  # no reuse


def test_first_admin_sets_password_signs_in_and_uses_the_desk(core):
    client, sessions = core
    assert client.get('/cx/status').json()['sign_in'] == 'local'
    _, token = _admin(sessions)
    with sessions() as db:
        mail = db.scalar(select(CoreOutbox))
        assert mail.purpose == 'password_invite' and token in mail.payload['body']  # queued for when email is set up
    assert _activate(client, token, 'short').status_code == 422
    assert _activate(client, token).status_code == 200
    assert _activate(client, token).status_code == 422  # a link works once
    assert client.get('/cx/me').status_code == 401
    signed = _login(client)
    assert signed.status_code == 200 and signed.json()['desk'] is True and signed.json()['mfa_setup_needed'] is True
    cookie = signed.headers['set-cookie']
    assert 'priyo_session=' in cookie and 'HttpOnly' in cookie and 'SameSite=lax' in cookie
    me = client.get('/cx/me')
    assert me.status_code == 200, me.text
    assert me.json()['name'] == 'Nadia Rahman' and me.json()['manager'] is True
    groups = client.get('/cx/groups').json()
    assert [g['name'] for g in groups] == ['Customer support']
    with sessions() as db:
        assert all(len(row.token_hash) == 64 for row in db.scalars(select(CoreSession)))  # only hashes stored
    assert client.post('/cx/auth/logout', json={}, headers=WRITE).status_code == 200
    assert client.get('/cx/me').status_code == 401


def test_agent_creates_and_finds_a_customer_who_cannot_use_the_desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    created = client.post('/cx/desk/customers', json={'request_id': str(uuid.uuid4()), 'firstname': 'Amina', 'lastname': 'Begum',
                                                 'email': 'Amina@Example.invalid', 'phone': '+8801700000000'}, headers=WRITE)
    assert created.status_code in (200, 201), created.text
    found = client.get('/cx/people', params={'q': 'Nadia'})
    assert found.status_code == 200 and [p['name'] for p in found.json()] == ['Nadia Rahman']
    with sessions() as db:
        customer = db.scalar(select(CoreUser).where(CoreUser.email == 'amina@example.invalid'))
        assert customer is not None
        customer_id = customer.id
        invite = core_auth.issue_reset(db, customer, ORIGIN, purpose='invite')
        db.commit()
    client.post('/cx/auth/logout', json={}, headers=WRITE)
    assert _activate(client, invite, 'river garden 2026').status_code == 200
    signed = _login(client, 'amina@example.invalid', 'river garden 2026')
    assert signed.json()['desk'] is False and signed.json()['portal'] is True
    assert client.get('/cx/me').status_code == 403  # the desk is for staff
    assert client.get('/cx/people', params={'q': 'Nadia'}).status_code in (401, 403)
    assert customer_id > 0


def test_wrong_passwords_lock_the_account_and_hide_which_part_was_wrong(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    unknown = _login(client, 'nobody@priyo.example')
    wrong = _login(client, password='not the password')
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()
    for _ in range(4):
        _login(client, password='not the password')
    assert _login(client).status_code == 429  # locked even with the right password
    core_auth._attempts.clear()


def test_two_step_sign_in(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    setup = client.post('/cx/auth/mfa/setup', json={}, headers=WRITE)
    assert setup.status_code == 200 and setup.json()['uri'].startswith('otpauth://totp/')
    secret = setup.json()['secret']
    assert client.post('/cx/auth/mfa/confirm', json={'code': '000000'}, headers=WRITE).status_code == 422
    assert client.post('/cx/auth/mfa/confirm', json={'code': totp_now(secret)}, headers=WRITE).status_code == 200
    client.post('/cx/auth/logout', json={}, headers=WRITE)
    needs = _login(client)
    assert needs.status_code == 401 and needs.json()['detail']['mfa_required'] is True
    # The code used to confirm cannot be used again; the next time step is accepted.
    assert _login(client, code=totp_now(secret, time.time() + 30)).status_code == 200


def test_password_change_signs_out_other_devices(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    other = TestClient(client.app, base_url=ORIGIN)
    _login(other)
    assert other.get('/cx/me').status_code == 200
    changed = client.post('/cx/auth/password/change', json={'current_password': PASSWORD, 'new_password': 'a new long passphrase'}, headers=WRITE)
    assert changed.status_code == 200
    assert client.get('/cx/me').status_code == 200
    assert other.get('/cx/me').status_code == 401


def test_forgot_password_never_reveals_accounts(core):
    client, sessions = core
    _admin(sessions)
    known = client.post('/cx/auth/password/forgot', json={'email': 'admin@priyo.example'}, headers=WRITE)
    unknown = client.post('/cx/auth/password/forgot', json={'email': 'nobody@priyo.example'}, headers=WRITE)
    # No sending mailbox: the same honest refusal for everyone, and nothing queued.
    assert known.status_code == unknown.status_code == 503 and known.json() == unknown.json()
    assert 'no mailbox is set up' in known.json()['detail']
    with sessions() as db:
        purposes = sorted(row.purpose for row in db.scalars(select(CoreOutbox)))
    assert purposes == ['password_invite']


def test_sign_in_routes_are_off_on_zammad(system):
    client = system[0]
    assert client.post('/cx/auth/login', json={'email': 'a@b.c', 'password': 'x'}, headers=WRITE).status_code == 404
    assert client.get('/cx/status').json()['sign_in'] == 'zammad'


def _native(client, cookie=None):
    import httpx
    from priyo_bridge.core.transport import local_transport
    return httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app),
                        headers={'Cookie': cookie} if cookie else {})


def test_access_rules_on_the_account_calls(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    with _native(client) as anonymous:
        assert anonymous.get('/api/v1/users/me').status_code == 401
        assert anonymous.get('/api/v1/users/search', params={'query': 'a'}).status_code == 401
        assert 'session' not in anonymous.get('/api/v1/signshow').json()
        assert anonymous.post('/api/v1/users', json={'email': 'x@y.invalid', 'password': PASSWORD}).status_code == 403  # sign-up closed
    assert _login(client).status_code == 200
    admin_cookie = 'priyo_session=' + client.cookies['priyo_session']
    with _native(client, admin_cookie) as admin:
        customer = admin.post('/api/v1/users', json={'firstname': 'Nabil', 'email': 'nabil@example.invalid'}).json()
        assert customer['role_ids'] == [3]
        agent = admin.post('/api/v1/users', json={'firstname': 'Rafi', 'email': 'rafi@priyo.example', 'role_ids': [2],
                                                 'group_ids': {'1': ['change']}})
        assert agent.status_code == 201 and agent.json()['group_ids'] == {'1': ['change']}
        assert admin.get('/api/v1/users/search', params={'query': 'rafi', 'permissions[]': 'ticket.agent'}).json()[0]['firstname'] == 'Rafi'
        assert admin.get('/api/v1/users/search', params={'permissions[]': 'admin.role'}).json()[0]['email'] == 'admin@priyo.example'
        assert admin.post('/api/v1/users', json={'email': 'NABIL@example.invalid'}).status_code == 422  # duplicate email
    with sessions() as db:
        rafi = db.scalar(select(CoreUser).where(CoreUser.email == 'rafi@priyo.example'))
        link = core_auth.issue_reset(db, rafi, ORIGIN, purpose='invite')
        db.commit()
    agent_client = TestClient(client.app, base_url=ORIGIN)
    assert _activate(client, link, 'blue harbour lantern').status_code == 200
    assert _login(agent_client, 'rafi@priyo.example', 'blue harbour lantern').status_code == 200
    agent_cookie = 'priyo_session=' + agent_client.cookies['priyo_session']
    with _native(client, agent_cookie) as agent:
        assert agent.post('/api/v1/users', json={'email': 'boss@priyo.example', 'role_ids': [1]}).status_code == 403
        assert agent.put(f'/api/v1/users/{customer["id"]}', json={'phone': '+8801800000000'}).json()['phone'] == '+8801800000000'
        assert agent.put('/api/v1/users/1', json={'firstname': 'Hacked'}).status_code == 403  # staff accounts: admins only
        assert agent.put(f'/api/v1/users/{customer["id"]}', json={'role_ids': [1]}).status_code == 403
        assert agent.delete(f'/api/v1/users/{customer["id"]}').status_code == 403
        own = agent.put(f'/api/v1/users/{rafi.id}', json={'firstname': 'Rafiul', 'role_ids': [1], 'active': False}).json()
        assert own['firstname'] == 'Rafiul' and own['role_ids'] == [2] and own['active'] is True
    with _native(client, admin_cookie) as admin:
        assert admin.delete(f'/api/v1/users/{customer["id"]}').status_code == 200


def test_administrator_without_agent_role_is_told_why_the_desk_does_not_open(core):
    client, sessions = core
    _, token = _admin(sessions, agent=False)
    assert _activate(client, token).status_code == 200
    signed_in = _login(client)
    assert signed_in.status_code == 200 and signed_in.json()['desk'] is False  # the password itself is right
    refused = client.get('/cx/me')
    assert refused.status_code == 403 and 'does not have the Agent role' in refused.json()['detail']
