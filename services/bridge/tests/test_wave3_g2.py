"""Wave 3 G2 platform hardening: RBAC, security, concurrency, data,
performance, reliability — separate real sessions on the local core."""
import csv
import io
import time
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.models import (CoreCredential, CoreGroup, CoreGroupMember, CoreMessage,
                                      CoreRole, CoreTicket, CoreUser, CoreUserRole)
from priyo_bridge.core.security import hash_password, password_problem, totp_now
from priyo_bridge.db import WorkspaceRecord, utcnow

from test_core_accounts import ORIGIN, PASSWORD, WRITE, _activate, _admin, _login, core  # noqa: F401

STAFF_PASSWORD = 'staff passphrase 42'
_STAFF_HASH = hash_password(STAFF_PASSWORD)  # one scrypt for all fixture staff


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


def _person(sessions, email, role_ids, groups):
    with sessions() as db:
        user = CoreUser(email=email, firstname=email.split('@')[0].title(), lastname='Test',
                        active=True, extra={})
        db.add(user)
        db.flush()
        db.add(CoreCredential(user_id=user.id, password_hash=_STAFF_HASH))
        for role_id in role_ids:
            db.add(CoreUserRole(user_id=user.id, role_id=role_id))
        for group_id, access in groups.items():
            db.add(CoreGroupMember(group_id=group_id, user_id=user.id, access=access))
        db.commit()
        return user.id


def _client(app, email, sessions=None, user_id=None):
    # Direct session row (sign-in itself is covered by the security
    # tests); avoids a scrypt verify per fixture client.
    from priyo_bridge.core import sessions as core_sessions
    client = TestClient(app, base_url=ORIGIN)
    with sessions() as db:
        token = core_sessions.create_session(db, user_id, mfa_verified=False)
        db.commit()
    client.cookies.set(core_sessions.COOKIE, token)
    return client


@pytest.fixture
def world(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    with sessions() as db:
        db.add(CoreGroup(name='Billing', active=True, email_address=''))
        db.commit()
        billing = db.scalar(select(CoreGroup.id).where(CoreGroup.name == 'Billing'))
    ids = {
        'lead': _person(sessions, 'lead@example.invalid', [4], {1: 'full'}),
        'agent': _person(sessions, 'agent@example.invalid', [2], {1: 'change'}),
        'agent2': _person(sessions, 'agent2@example.invalid', [2], {1: 'change'}),
        'viewer': _person(sessions, 'viewer@example.invalid', [5], {1: 'full'}),
        'outsider_lead': _person(sessions, 'outsider@example.invalid', [4], {billing: 'full'}),
        'customer': _person(sessions, 'customer@example.invalid', [3], {}),
    }
    created = client.post('/cx/desk/tickets', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'title': 'Refund missing', 'body': 'Where is my refund?',
        'group_id': 1, 'customer_id': ids['customer'], 'kind': 'note', 'attachments': []})
    assert created.status_code == 200, created.text
    ticket_id = created.json()['ticket']['id']
    with sessions() as db:
        billing_ticket = CoreTicket(number='99001', title='Billing question', group_id=billing,
                                    owner_id=1, customer_id=ids['customer'], state='open', priority=2,
                                    channel='email', fields={}, search_text='billing question')
        db.add(billing_ticket)
        db.flush()
        billing_ticket_id = billing_ticket.id
        db.commit()
    clients = {name: _client(client.app, None, sessions, ids[name])
               for name in ('lead', 'agent', 'agent2', 'viewer', 'outsider_lead')}
    return client, sessions, ids, ticket_id, billing_ticket_id, billing, clients


# ------------------------------------------------------------------- RBAC

def test_builtin_lead_viewer_roles_seeded(world):
    _, sessions, *_ = world
    with sessions() as db:
        roles = {r.id: r for r in db.scalars(select(CoreRole))}
    assert roles[4].name == 'Lead' and 'admin.role' in roles[4].permissions
    assert 'admin' not in roles[4].permissions and 'admin.user' not in roles[4].permissions
    assert roles[5].name == 'Viewer' and 'ticket.viewer' in roles[5].permissions


def test_rbac_matrix_direct_api(world):
    admin, sessions, ids, ticket_id, billing_ticket, billing, clients = world
    lead, agent, viewer, outsider = (clients['lead'], clients['agent'],
                                     clients['viewer'], clients['outsider_lead'])
    # Viewer reads, every write refused server-side (even with full dept access).
    assert viewer.get('/cx/desk/tickets', params={'view': 'all'}).status_code == 200
    assert viewer.get(f'/cx/desk/tickets/{ticket_id}').status_code == 200
    current = viewer.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']
    assert viewer.put(f'/cx/desk/tickets/{ticket_id}', headers=WRITE,
                      json={'updated_at': current['updated_at'], 'priority_id': 3}).status_code == 403
    assert viewer.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'viewer note'}).status_code == 403
    assert viewer.post('/cx/desk/tickets/bulk', headers=WRITE,
                       json={'ticket_ids': [ticket_id], 'priority_id': 3}).status_code == 403
    assert viewer.post(f'/cx/desk/tickets/{ticket_id}/delete', headers=WRITE, json={}).status_code == 403
    # Presence heartbeat is the one allowed write (viewing signal).
    assert viewer.post(f'/cx/desk/tickets/{ticket_id}/presence', headers=WRITE,
                       json={'mode': 'viewing'}).status_code == 200
    # Export / settings / roles: agent and viewer refused, lead exports but cannot administer.
    for who in (agent, viewer):
        assert who.get('/cx/desk/tickets/export').status_code == 403
        assert who.get('/cx/desk/customer-directory/export').status_code == 403
        assert who.put('/cx/core/settings/user_create_account', headers=WRITE,
                       json={'value': True}).status_code == 403
        assert who.get('/cx/core/roles').status_code == 403
        assert who.get('/cx/desk/admin/reliability').status_code == 403
    assert lead.get('/cx/desk/tickets/export?format=json').status_code == 200
    assert lead.get('/cx/desk/customer-directory/export?format=json').status_code == 200
    assert lead.put('/cx/core/settings/user_create_account', headers=WRITE,
                    json={'value': True}).status_code == 403
    assert lead.get('/cx/core/roles').status_code == 403
    assert admin.get('/cx/core/roles').status_code == 200
    # Delete needs full department access: change-access agent refused, lead (full) allowed on a copy.
    assert agent.post(f'/cx/desk/tickets/{ticket_id}/delete', headers=WRITE, json={}).status_code == 403
    # Department visibility: outsider lead sees only Billing.
    queue = outsider.get('/cx/desk/tickets', params={'view': 'all'}).json()['items']
    assert [row['id'] for row in queue] == [billing_ticket]
    assert outsider.get(f'/cx/desk/tickets/{ticket_id}').status_code in (403, 404)
    exported = outsider.get('/cx/desk/tickets/export?format=json').json()['items']
    assert [row['id'] for row in exported] == [billing_ticket]


def test_custom_role_lifecycle_and_demotion(world):
    admin, sessions, ids, ticket_id, *_rest, clients = world
    created = admin.post('/cx/core/roles', headers=WRITE, json={
        'name': 'Reporter', 'permissions': ['ticket.agent', 'report']})
    assert created.status_code == 201, created.text
    role_id = created.json()['id']
    # Stealth superuser refused; built-ins cannot be edited/deleted.
    assert admin.post('/cx/core/roles', headers=WRITE, json={
        'name': 'Sneaky', 'permissions': ['admin']}).status_code == 422
    assert admin.put('/cx/core/roles/4', headers=WRITE, json={
        'name': 'Lead', 'permissions': ['ticket.agent']}).status_code == 409
    assert admin.post('/cx/core/roles/5/delete', headers=WRITE, json={}).status_code == 409
    # Assign to agent, then demote with explicit empty role_ids: custom role goes too.
    agent_id = ids['agent']
    changed = admin.put(f'/cx/core/staff/{agent_id}', headers=WRITE,
                        json={'role_ids': [role_id], 'departments': {'1': 'change'}})
    assert changed.status_code == 200, changed.text
    assert role_id in [r['id'] for r in changed.json()['roles']]
    assert admin.post(f'/cx/core/roles/{role_id}/delete', headers=WRITE, json={}).status_code == 409
    demoted = admin.put(f'/cx/core/staff/{agent_id}', headers=WRITE,
                        json={'admin': False, 'agent': True, 'role_ids': []})
    assert demoted.status_code == 200
    assert [r['name'] for r in demoted.json()['roles']] == ['Agent']
    assert admin.post(f'/cx/core/roles/{role_id}/delete', headers=WRITE, json={}).status_code == 200


# --------------------------------------------------------------- security

def test_two_factor_recovery_codes_and_admin_reset(world):
    admin, sessions, ids, *_rest, clients = world
    agent = clients['agent']
    setup = agent.post('/cx/auth/mfa/setup', json={}, headers=WRITE)
    secret = setup.json()['secret']
    confirmed = agent.post('/cx/auth/mfa/confirm', json={'code': totp_now(secret)}, headers=WRITE)
    assert confirmed.status_code == 200, confirmed.text
    codes = confirmed.json()['recovery_codes']
    assert len(codes) == 8
    agent.post('/cx/auth/logout', json={}, headers=WRITE)
    # Recovery code signs in once, never twice.
    fresh = TestClient(admin.app, base_url=ORIGIN)
    assert _login(fresh, 'agent@example.invalid', STAFF_PASSWORD, code=codes[0]).status_code == 200
    fresh.post('/cx/auth/logout', json={}, headers=WRITE)
    assert _login(fresh, 'agent@example.invalid', STAFF_PASSWORD, code=codes[0]).status_code == 401
    assert _login(fresh, 'agent@example.invalid', STAFF_PASSWORD, code=codes[1]).status_code == 200
    listing = fresh.get('/cx/auth/sessions').json()
    assert listing['mfa_enabled'] is True and listing['recovery_codes_left'] == 6
    # Admin reset is the lost-device path; sessions end, password alone works again.
    assert admin.post(f"/cx/core/staff/{ids['agent']}/two-step/reset",
                      headers=WRITE, json={}).status_code == 200
    assert fresh.get('/cx/me').status_code == 401
    assert _login(fresh, 'agent@example.invalid', STAFF_PASSWORD).status_code == 200


def test_session_list_revoke_and_login_audit(world):
    admin, sessions, ids, *_rest, clients = world
    lead = clients['lead']
    second = _client(admin.app, None, sessions, ids['lead'])
    listing = lead.get('/cx/auth/sessions').json()
    assert len(listing['items']) >= 2 and listing['idle_timeout_hours'] == 8
    assert lead.post('/cx/auth/sessions/revoke-others', headers=WRITE, json={}).json()['revoked'] >= 1
    assert second.get('/cx/me').status_code == 401
    assert lead.get('/cx/me').status_code == 200
    # Failed then successful sign-ins are audited, without secrets.
    bad = TestClient(admin.app, base_url=ORIGIN)
    assert _login(bad, 'lead@example.invalid', 'wrong password here').status_code == 401
    assert _login(bad, 'lead@example.invalid', STAFF_PASSWORD).status_code == 200
    audit = admin.get('/cx/core/login-audit', params={'user_id': ids['lead']}).json()['items']
    actions = [row['action'] for row in audit]
    assert 'auth.login_failed' in actions and 'auth.login_succeeded' in actions
    assert 'auth.other_sessions_revoked' in actions
    assert clients['agent'].get('/cx/core/login-audit').status_code == 403


def test_password_policy_and_sso_honesty_and_webhook_signature(world):
    admin, *_rest, clients = world
    assert password_problem('password1234', 'x@example.invalid')
    assert password_problem('abcdefghijklmnop', 'x@example.invalid')
    assert password_problem('correct horse battery', 'x@example.invalid') is None
    lead = clients['lead']
    refused = lead.put('/cx/desk/admin/sso-config', headers=WRITE, json={
        'group_id': 1, 'provider': 'saml', 'enabled': True,
        'issuer_url': 'https://idp.example.invalid/saml'})
    assert refused.status_code == 422 and 'not available' in refused.json()['detail']
    saved = lead.put('/cx/desk/admin/sso-config', headers=WRITE, json={
        'group_id': 1, 'provider': 'saml', 'enabled': False,
        'issuer_url': 'https://idp.example.invalid/saml'})
    assert saved.status_code == 200 and saved.json()['available'] is False
    status = lead.get('/cx/desk/admin/security-status?group_id=1').json()
    assert status['sso']['enforcement'] == 'not_available' and status['sso']['available'] is False
    assert admin.post('/webhooks/zammad', content=b'{}',
                      headers={'X-Hub-Signature-256': 'sha256=deadbeef'}).status_code == 401


def test_export_rate_limit(world):
    admin, *_rest, clients = world
    lead = clients['lead']
    statuses = [lead.get('/cx/desk/tickets/export?format=json').status_code for _ in range(31)]
    assert statuses[:30] == [200] * 30 and statuses[30] == 429


# ------------------------------------------------------------ concurrency

def test_two_agents_presence_typing_collision_and_stale_writes(world):
    admin, sessions, ids, ticket_id, *_rest, clients = world
    agent, agent2 = clients['agent'], clients['agent2']
    agent.post(f'/cx/desk/tickets/{ticket_id}/presence', headers=WRITE, json={'mode': 'typing'})
    seen = agent2.get(f'/cx/desk/tickets/{ticket_id}/presence').json()
    assert seen['present'] and seen['present'][0]['typing'] is True
    assert 'also working' in seen['collision_warning']
    # Assignment race: both read the same version, first write wins, second is a 409.
    version = agent.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']['updated_at']
    first = agent.put(f'/cx/desk/tickets/{ticket_id}', headers=WRITE,
                      json={'updated_at': version, 'owner_id': ids['agent']})
    assert first.status_code == 200, first.text
    second = agent2.put(f'/cx/desk/tickets/{ticket_id}', headers=WRITE,
                        json={'updated_at': version, 'owner_id': ids['agent2']})
    assert second.status_code == 409, second.text
    # Bulk with a stale expected version reports a per-ticket conflict, writes nothing.
    bulk = agent2.post('/cx/desk/tickets/bulk', headers=WRITE, json={
        'ticket_ids': [ticket_id], 'priority_id': 1,
        'expected_updated_at': {str(ticket_id): version}})
    assert bulk.status_code == 200, bulk.text
    body = bulk.json()
    assert body['updated'] == [] and body['failed'][0]['code'] == 'ticket_conflict'


# ------------------------------------------------------------------- data

def test_exports_csv_json_correct(world):
    admin, sessions, ids, ticket_id, billing_ticket, billing, clients = world
    lead = clients['lead']
    rows = lead.get('/cx/desk/tickets/export?format=json').json()['items']
    assert [row['id'] for row in rows] == [ticket_id]
    assert rows[0]['title'] == 'Refund missing' and rows[0]['department']
    text = lead.get('/cx/desk/tickets/export?format=csv').text
    parsed = list(csv.DictReader(io.StringIO(text)))
    assert len(parsed) == 1 and parsed[0]['number'] == rows[0]['number']
    customers = lead.get('/cx/desk/customer-directory/export?format=json').json()
    assert any(item['email'] == 'customer@example.invalid' for item in customers['items'])


def test_core_erasure_removes_account_and_tickets(world):
    admin, sessions, ids, ticket_id, billing_ticket, billing, clients = world
    lead, outsider = clients['lead'], clients['outsider_lead']
    made = lead.post('/cx/desk/privacy/erasure-requests', headers=WRITE, json={
        'group_id': 1, 'customer_id': ids['customer'], 'reason': 'Customer asked for erasure'})
    assert made.status_code == 201, made.text
    request_id = made.json()['id']
    # Other department's lead cannot see the request.
    assert outsider.get('/cx/desk/privacy/erasure-requests').json()['items'] == []
    # Requester cannot execute own request (four-eyes).
    assert lead.post(f'/cx/desk/privacy/erasure-requests/{request_id}/execute',
                     headers=WRITE, json={}).status_code == 403
    executed = admin.post(f'/cx/desk/privacy/erasure-requests/{request_id}/execute',
                          headers=WRITE, json={})
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body['native_erasure_required'] is False
    assert body['core_erased']['core_user'] == 1 and body['core_erased']['core_tickets'] == 2
    with sessions() as db:
        assert db.get(CoreUser, ids['customer']) is None
        assert db.scalar(select(func.count()).select_from(CoreTicket)
                         .where(CoreTicket.customer_id == ids['customer'])) == 0
        assert db.scalar(select(func.count()).select_from(CoreMessage)) == 0


def test_retention_dry_run_then_purge(world):
    admin, sessions, ids, ticket_id, *_rest, clients = world
    lead = clients['lead']
    assert lead.put('/cx/desk/privacy/retention', headers=WRITE, json={
        'group_id': 1, 'ticket_retention_days': 30, 'legal_hold': False}).status_code == 200
    with sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        ticket.state, ticket.updated_at = 'closed', utcnow() - timedelta(days=90)
        db.commit()
    dry = lead.post('/cx/desk/privacy/retention/run', headers=WRITE,
                    json={'group_id': 1, 'confirm': False}).json()
    assert dry['due'] == 1 and dry['purged'] == 0 and dry['dry_run'] is True
    done = lead.post('/cx/desk/privacy/retention/run', headers=WRITE,
                     json={'group_id': 1, 'confirm': True}).json()
    assert done['purged'] == 1
    with sessions() as db:
        assert db.get(CoreTicket, ticket_id) is None


def test_audit_log_filter_pagination_export_scope(world):
    admin, sessions, ids, ticket_id, billing_ticket, billing, clients = world
    lead, outsider = clients['lead'], clients['outsider_lead']
    with sessions() as db:
        db.add(WorkspaceRecord(id='a' * 32, kind='setup_roles', group_id=1, author_id=ids['lead'], data={}))
        db.add(WorkspaceRecord(id='b' * 32, kind='setup_roles', group_id=billing,
                               author_id=ids['outsider_lead'], data={}))
        db.flush()
        from priyo_bridge.db import WorkspaceAudit
        db.add(WorkspaceAudit(id='c' * 32, record_id='a' * 32, actor_id=ids['lead'],
                              action='setup.role_created', detail={}))
        db.add(WorkspaceAudit(id='d' * 32, record_id='b' * 32, actor_id=ids['outsider_lead'],
                              action='setup.role_created', detail={}))
        db.commit()
    mine = lead.get('/cx/desk/setup/privacy/audit-log?group_id=1&action=role_created').json()
    assert mine['total'] == 1 and mine['items'][0]['actor_id'] == ids['lead']
    by_actor = lead.get(f"/cx/desk/setup/privacy/audit-log?group_id=1&actor_id={ids['outsider_lead']}").json()
    assert by_actor['total'] == 0  # other department never leaks
    exported = lead.get('/cx/desk/setup/privacy/audit-log/export?group_id=1&format=csv')
    assert exported.status_code == 200 and 'setup.role_created' in exported.text
    assert clients['agent'].get('/cx/desk/setup/privacy/audit-log?group_id=1').status_code == 403


def test_backup_restore_drill(world, tmp_path):
    import sqlite3
    import sys
    sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[3] / 'scripts'))
    from backup_restore_drill import drill
    source = tmp_path / 'drill.sqlite3'
    with sqlite3.connect(source) as db:
        db.execute('CREATE TABLE core_tickets (id INTEGER PRIMARY KEY, title TEXT)')
        db.executemany('INSERT INTO core_tickets VALUES (?, ?)',
                       [(i, f'ticket {i}') for i in range(50)])
        db.execute('CREATE TABLE core_users (id INTEGER PRIMARY KEY)')
        db.executemany('INSERT INTO core_users VALUES (?)', [(i,) for i in range(7)])
    result = drill(source)
    assert result['counts_match'] is True and result['integrity'] == 'ok'
    assert result['per_table'] == {'core_tickets': 50, 'core_users': 7}


# ------------------------------------------------- performance/reliability

def test_queue_search_detail_latency_with_1200_tickets(world):
    admin, sessions, ids, ticket_id, *_rest, clients = world
    with sessions() as db:
        db.add_all([CoreTicket(number=str(50000 + i), title=f'Bulk ticket {i} payment query',
                               group_id=1, owner_id=1, customer_id=ids['customer'], state='open',
                               priority=2, channel='email', fields={},
                               search_text=f'bulk ticket {i} payment query refund')
                    for i in range(1200)])
        db.commit()
    lead = clients['lead']
    timings = {}
    for name, call in [
            ('queue', lambda: lead.get('/cx/desk/tickets', params={'view': 'open'})),
            ('search', lambda: lead.get('/cx/desk/tickets', params={'view': 'all', 'q': 'payment query'})),
            ('detail', lambda: lead.get(f'/cx/desk/tickets/{ticket_id}')),
            ('export_json', lambda: lead.get('/cx/desk/tickets/export?format=json&limit=5000'))]:
        started = time.perf_counter()
        response = call()
        timings[name] = time.perf_counter() - started
        assert response.status_code == 200, (name, response.text[:200])
    print('G2 timings (1200 tickets):', {k: round(v * 1000) for k, v in timings.items()}, 'ms')
    assert all(seconds < 2.0 for seconds in timings.values()), timings


def test_health_depth_reliability_and_stream_resume(world):
    admin, sessions, ids, ticket_id, *_rest, clients = world
    ready = admin.get('/health/ready')
    assert ready.status_code == 200
    body = ready.json()
    assert body['checks']['database'] == 'ok' and body['checks']['worker'] in ('ok', 'stale', 'unknown')
    assert ready.headers.get('x-request-id')
    reliability = clients['lead'].get('/cx/desk/admin/reliability')
    assert reliability.status_code == 200, reliability.text
    data = reliability.json()
    assert 'alerts' in data and 'outbox' in data and data['recent_errors_scope']
    # Stream resume: a sane Last-Event-ID is honoured, garbage/ancient is capped.
    from priyo_bridge.desk_stream import MAX_RESUME_LOOKBACK, _resume_after, _start
    current = _start(sessions)
    assert _resume_after(sessions, str(current)) == current
    assert _resume_after(sessions, 'garbage') == current
    assert _resume_after(sessions, str(current + 999)) == current
    assert _resume_after(sessions, '0') == max(0, current - MAX_RESUME_LOOKBACK)
