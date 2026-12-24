"""Increment 28 — SLA enforcement sweep, auto-routing on ticket events,
live presence, custom portal registration/recovery.

Local-only tests against the native-API test double in test_inbox.py
plus a delegating wrapper for the paths the double does not answer:
unauthenticated native signup / password-reset (portal account) and
the created-ticket read/write (auto-routing on create).

Named evidence per test:
* test_compute_ticket_sla_* — the extracted evaluation matches the
  on-read endpoint exactly, at fixed instants (breach, near-breach,
  deadline arithmetic, waiting-customer update clock).
* test_sla_sweep_* — breach escalations are recorded once, re-runs
  dedup, a supervisor resolve sticks, run records exist.
* test_auto_route_* — create/update hooks route unassigned tickets,
  skip assigned ones, respect an explicit unassign, sweep catches up.
* test_presence_* — heartbeat/leave, self-exclusion, expiry pruning.
* test_portal_* — registration + verification, recovery + reset,
  honest mail gating (fix2 A2-D-11), rate limit, native-disabled 409.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from priyo_bridge.sla_enforcement import _decide_actions
from priyo_bridge.sla_routing import compute_ticket_sla
from test_inbox import desk  # noqa: F401

# Dhaka = UTC+06:00. Wed 2026-11-25 09:00 Dhaka == 03:00 UTC.
WED_0900_DHAKA = '2026-11-25T03:00:00Z'


def _dt(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


@pytest.fixture
def inc28(desk):
    client, headers, state, as_user, sessions, engine = desk
    state['created_ticket'] = None
    state['signup_posts'] = []
    state['reset_posts'] = []
    state['signup_enabled'] = True
    state['reset_fail'] = False
    original = client.app.state.native_transport.handler

    def handler(request):
        cookie = request.headers.get('cookie', '')
        uid = next((n for n in (3, 7, 8, 9) if f'desk_user={n}' in cookie), None)
        path = request.url.path
        if uid is None:
            # Unauthenticated native account paths (portal registration
            # and recovery use a bare client, no user session).
            if path == '/api/v1/signshow':
                return httpx.Response(200, json={'config': {
                    'user_show_password_login': True,
                    'user_create_account': state['signup_enabled'],
                    'user_lost_password': True}})
            if path == '/api/v1/users' and request.method == 'POST':
                data = json.loads(request.content)
                state['signup_posts'].append(data)
                return httpx.Response(201, json={**data, 'id': 301})
            if path == '/api/v1/users/password_reset' and request.method == 'POST':
                data = json.loads(request.content)
                state['reset_posts'].append(data)
                if state['reset_fail']:
                    return httpx.Response(503, json={'error': 'unavailable'})
                return httpx.Response(200, json={})
            return httpx.Response(401)
        if path == '/api/v1/tickets' and request.method == 'POST':
            data = json.loads(request.content)
            state['created'].append(data)
            state['created_ticket'] = {
                **state['ticket'], **data, 'id': 201, 'number': '100201',
                'owner_id': 1, 'owner': 'Unassigned',
                'created_at': '2026-11-25T13:00:00Z',
                'updated_at': '2026-11-25T14:00:00Z'}
            return httpx.Response(201, json=state['created_ticket'])
        if path == '/api/v1/tickets/201':
            if state['created_ticket'] is None:
                return httpx.Response(404)
            if request.method == 'PUT':
                data = json.loads(request.content)
                state['created_ticket'].update(data)
                state['created_ticket']['updated_at'] = '2026-11-25T14:00:01Z'
            return httpx.Response(200, json=state['created_ticket'])
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _sla_policy(client, headers, **extra):
    payload = {'group_id': 1, 'name': 'Inc28 SLA',
               'first_response_minutes': 30, 'resolution_minutes': 240,
               'warn_percent': 80}
    payload.update(extra)
    response = client.post('/cx/desk/sla-policies', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _routing_rule(client, headers, **extra):
    payload = {'group_id': 1, 'name': 'Inc28 routing', 'keyword': '',
               'priority_id': None, 'target_owner_id': None,
               'set_priority_id': None, 'active': True,
               'mode': 'round_robin', 'required_skills': [],
               'fallback_owner_id': None}
    payload.update(extra)
    response = client.post('/cx/desk/routing-rules', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _capacity(sessions, agent_id, skills, max_open, available=True):
    with sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=f'cap-{agent_id}', kind='agent_capacity', group_id=1,
            ticket_id=None, author_id=3,
            data={'agent_id': agent_id, 'skills': skills,
                  'max_open_tickets': max_open,
                  'available_for_routing': available}))


def _allocations(sessions, ticket_id):
    with sessions() as db:
        return list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'routing_allocations',
            WorkspaceRecord.ticket_id == ticket_id)))


def _audits(sessions, action):
    with sessions() as db:
        return list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.action == action)))


# ------------------------------------------------------- SLA evaluation

def _policy_row(data):
    return WorkspaceRecord(id='pol-test', kind='sla_policies', group_id=1,
                           ticket_id=None, author_id=3, data=data)


def _sla_data(**extra):
    data = {'name': 'Standard', 'first_response_minutes': 30,
            'resolution_minutes': 240, 'warn_percent': 80,
            'update_minutes': 60, 'update_mode': 'between_agent_updates',
            'timezone': 'Asia/Dhaka', 'business_days': [6, 0, 1, 2, 3],
            'business_start_hour': 9, 'business_end_hour': 18,
            'pause_states': ['pending reminder', 'pending close', 'closed']}
    data.update(extra)
    return data


def test_compute_ticket_sla_fixed_now_breach_and_deadlines():
    # Created Wed 09:00 Dhaka; now Thu 11:00 Dhaka: 540 + 120 = 660
    # business minutes. All three clocks breached.
    policy = _policy_row(_sla_data())
    ticket = {'id': 101, 'group_id': 1, 'priority_id': 2, 'state': 'open',
              'created_at': WED_0900_DHAKA, 'updated_at': WED_0900_DHAKA}
    result = compute_ticket_sla(
        policy=policy, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-26T05:00:00Z'))
    block = result['policy']
    assert block['first_response']['status'] == 'breached'
    assert block['first_response']['elapsed_minutes'] == 660.0
    # 30 business minutes from Wed 09:00 Dhaka lands Wed 09:30 Dhaka.
    assert block['first_response']['deadline'] == '2026-11-25T03:30:00Z'
    assert block['resolution']['status'] == 'breached'
    assert block['resolution']['deadline'] == '2026-11-25T07:00:00Z'
    assert block['update']['status'] == 'breached'
    assert block['escalation']['breached'] is True


def test_compute_ticket_sla_near_breach_and_on_track():
    policy = _policy_row(_sla_data())
    ticket = {'id': 101, 'group_id': 1, 'priority_id': 2, 'state': 'open',
              'created_at': WED_0900_DHAKA, 'updated_at': WED_0900_DHAKA}
    # 24 of 30 first-response minutes: at the 80% warn line.
    near = compute_ticket_sla(
        policy=policy, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-25T03:24:00Z'))
    assert near['policy']['first_response']['status'] == 'near_breach'
    assert near['policy']['first_response']['elapsed_minutes'] == 24.0
    # 10 of 30 minutes: on track.
    early = compute_ticket_sla(
        policy=policy, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-25T03:10:00Z'))
    assert early['policy']['first_response']['status'] == 'on_track'


def test_compute_ticket_sla_no_policy_is_none():
    ticket = {'id': 101, 'group_id': 1, 'priority_id': 2, 'state': 'open',
              'created_at': WED_0900_DHAKA, 'updated_at': WED_0900_DHAKA}
    assert compute_ticket_sla(
        policy=None, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-26T05:00:00Z')) == {'policy': None}


def test_decide_actions_flags_breach_and_near_breach_only():
    sla = {'policy': {
        'id': 'p', 'name': 'Standard',
        'first_response': {'target_minutes': 30, 'elapsed_minutes': 25.0,
                           'status': 'near_breach', 'deadline': '2026-11-25T03:30:00Z'},
        'update': {'status': 'waiting_customer', 'deadline': None},
        'resolution': {'target_minutes': 240, 'elapsed_minutes': 10.0,
                       'status': 'on_track', 'deadline': '2026-11-25T07:00:00Z'}}}
    actions = _decide_actions({'id': 101, 'group_id': 1}, sla, _dt('2026-11-25T03:24:00Z'))
    assert len(actions) == 1
    assert actions[0]['clock'] == 'first_response'
    assert actions[0]['sla_status'] == 'near_breach'
    assert actions[0]['action'] == 'flag_for_review'
    # The waiting-customer update clock never produces an action.
    assert all(a['clock'] != 'update' for a in actions)


# ------------------------------------------------------------ SLA sweep

def test_sla_sweep_escalates_breaches_and_is_idempotent(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _sla_policy(client, headers, update_minutes=60)
    state['ticket']['created_at'] = WED_0900_DHAKA
    state['ticket']['updated_at'] = WED_0900_DHAKA
    state['articles'] = []
    first = client.post('/cx/desk/sla-sweep', headers=headers, json={})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body['checked'] == 1
    # First response, update and resolution are all breached.
    assert body['escalated'] == 3
    assert body['watched'] == 0
    assert body['errors'] == []
    second = client.post('/cx/desk/sla-sweep', headers=headers, json={}).json()
    assert second['escalated'] == 0
    assert second['skipped_duplicate'] == 3
    listed = client.get('/cx/desk/sla-escalations', headers=headers).json()
    assert {item['clock'] for item in listed['items']} == {
        'first_response', 'update', 'resolution'}
    assert all(item['action'] == 'escalate_to_supervisor' for item in listed['items'])
    assert all(item['state'] == 'open' for item in listed['items'])
    # No customer message was sent: the sweep writes records + audit only.
    assert len(_audits(sessions, 'sla.escalated')) == 3
    assert len(_audits(sessions, 'sla.sweep_completed')) == 1  # the second, quiet run is not audited
    runs = client.get('/cx/desk/sla-sweeps', headers=headers).json()
    assert len(runs['items']) == 2
    assert runs['items'][0]['checked'] == 1


def test_sla_sweep_supervisor_resolve_sticks(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _sla_policy(client, headers, update_minutes=60)
    state['ticket']['created_at'] = WED_0900_DHAKA
    state['ticket']['updated_at'] = WED_0900_DHAKA
    state['articles'] = []
    client.post('/cx/desk/sla-sweep', headers=headers, json={})
    listed = client.get('/cx/desk/sla-escalations', headers=headers).json()
    first_response = next(i for i in listed['items'] if i['clock'] == 'first_response')
    resolved = client.post(
        f"/cx/desk/sla-escalations/{first_response['id']}/resolve", headers=headers, json={})
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()['state'] == 'resolved'
    third = client.post('/cx/desk/sla-sweep', headers=headers, json={}).json()
    assert third['escalated'] == 0
    assert third['skipped_resolved'] == 1
    assert third['skipped_duplicate'] == 2
    assert len(_audits(sessions, 'sla.escalation_resolved')) == 1


def test_sla_sweep_skips_closed_tickets_and_no_policy(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    # No policy at all: nothing to escalate, but the run is recorded.
    body = client.post('/cx/desk/sla-sweep', headers=headers, json={}).json()
    assert body['checked'] == 0 and body['escalated'] == 0
    _sla_policy(client, headers)
    state['ticket']['state'] = 'closed'
    body = client.post('/cx/desk/sla-sweep', headers=headers, json={}).json()
    assert body['checked'] == 0 and body['escalated'] == 0


def test_sla_sweep_is_manager_only(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(7)
    assert client.post('/cx/desk/sla-sweep', headers=headers, json={}).status_code == 403
    assert client.get('/cx/desk/sla-escalations', headers=headers).status_code == 403


# --------------------------------------------------------- auto-routing

def _create_payload():
    return {'request_id': str(uuid4()), 'title': 'Payment problem',
            'body': 'A payment did not arrive.', 'group_id': 1,
            'customer_id': 30, 'priority_id': 2, 'kind': 'note',
            'attachments': []}


def test_auto_route_on_create_assigns_unassigned_ticket(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _routing_rule(client, headers)
    _capacity(sessions, 7, [], 5)
    response = client.post('/cx/desk/tickets', headers=headers, json=_create_payload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['ticket']['id'] == 201
    routing = body['routing']
    assert routing['attempted'] is True
    assert routing['trigger'] == 'created'
    assert routing['applied'] is True
    assert routing['owner_id'] == 7
    assert state['created_ticket']['owner_id'] == 7
    allocations = _allocations(sessions, 201)
    assert len(allocations) == 1
    assert allocations[0].data['trigger'] == 'created'
    assert allocations[0].data['mode'] == 'round_robin'
    assert len(_audits(sessions, 'routing.assigned')) == 1


def test_auto_route_on_create_skips_when_no_rule_matches(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _capacity(sessions, 7, [], 5)
    response = client.post('/cx/desk/tickets', headers=headers, json=_create_payload())
    assert response.status_code == 200, response.text
    assert response.json()['routing'] == {
        'attempted': True, 'trigger': 'created', 'matched': None,
        'applied': False, 'fallback': False}
    assert state['created_ticket']['owner_id'] == 1
    assert _allocations(sessions, 201) == []


def test_auto_route_on_update_routes_unassigned_ticket(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _routing_rule(client, headers)
    _capacity(sessions, 7, [], 5)
    state['ticket']['owner_id'] = 1
    state['ticket']['updated_at'] = '2026-11-25T14:00:00Z'
    response = client.put('/cx/desk/tickets/101', headers=headers, json={
        'updated_at': '2026-11-25T14:00:00Z', 'state_id': 2})
    assert response.status_code == 200, response.text
    assert state['ticket']['owner_id'] == 7
    allocations = _allocations(sessions, 101)
    assert len(allocations) == 1
    assert allocations[0].data['trigger'] == 'updated'


def test_auto_route_on_update_respects_explicit_unassign(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _routing_rule(client, headers)
    _capacity(sessions, 7, [], 5)
    state['ticket']['owner_id'] = 7
    state['ticket']['updated_at'] = '2026-11-25T14:00:00Z'
    response = client.put('/cx/desk/tickets/101', headers=headers, json={
        'updated_at': '2026-11-25T14:00:00Z', 'owner_id': 1})
    assert response.status_code == 200, response.text
    # The agent explicitly unassigned: routing must not reassign it.
    assert state['ticket']['owner_id'] == 1
    assert _allocations(sessions, 101) == []


def test_routing_sweep_catches_up_unassigned_tickets(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _routing_rule(client, headers)
    _capacity(sessions, 7, [], 5)
    state['ticket']['owner_id'] = 1
    body = client.post('/cx/desk/routing-sweep', headers=headers, json={}).json()
    assert body['checked'] == 1
    assert body['routed'] == 1
    assert body['skipped'] == 0
    assert state['ticket']['owner_id'] == 7
    assert _allocations(sessions, 101)[0].data['trigger'] == 'sweep'
    history = client.get('/cx/desk/tickets/101/routing', headers=headers).json()
    assert history['ticket_id'] == 101
    assert history['items'][0]['trigger'] == 'sweep'
    assert history['items'][0]['rule_name'] == 'Inc28 routing'


def test_routing_sweep_skips_assigned_tickets(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(3)
    _routing_rule(client, headers)
    _capacity(sessions, 7, [], 5)
    # Ticket 101 is owned by agent 7 in the fixture.
    body = client.post('/cx/desk/routing-sweep', headers=headers, json={}).json()
    assert body['checked'] == 1
    assert body['routed'] == 0
    assert body['skipped'] == 1
    assert _allocations(sessions, 101) == []


# -------------------------------------------------------------- presence

def test_presence_heartbeat_lists_others_not_self(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(7)
    beat = client.post('/cx/desk/tickets/101/presence', headers=headers,
                       json={'mode': 'editing'})
    assert beat.status_code == 200, beat.text
    assert beat.json()['agent_id'] == 7
    assert beat.json()['mode'] == 'editing'
    # The caller never sees themselves.
    # D-T6: the presence payload also carries the collision warning.
    assert client.get('/cx/desk/tickets/101/presence', headers=headers).json() == {
        'ticket_id': 101, 'present': [], 'collision_warning': None}
    as_user(3)
    others = client.get('/cx/desk/tickets/101/presence', headers=headers).json()
    assert len(others['present']) == 1
    assert others['present'][0]['agent_id'] == 7
    assert others['present'][0]['mode'] == 'editing'
    assert others['present'][0]['agent_name'] == 'Test'
    # A second agent joins; the first sees them too.
    client.post('/cx/desk/tickets/101/presence', headers=headers, json={'mode': 'viewing'})
    as_user(7)
    seen = client.get('/cx/desk/tickets/101/presence', headers=headers).json()
    assert [p['agent_id'] for p in seen['present']] == [3]
    assert seen['present'][0]['mode'] == 'viewing'


def test_presence_leave_and_expiry_prune(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(7)
    client.post('/cx/desk/tickets/101/presence', headers=headers, json={'mode': 'viewing'})
    left = client.request('DELETE', '/cx/desk/tickets/101/presence', headers=headers, json={})
    assert left.status_code == 200, left.text
    as_user(3)
    assert client.get('/cx/desk/tickets/101/presence', headers=headers).json()['present'] == []
    # Expired heartbeats are pruned on read: move the row 10 minutes back.
    as_user(7)
    client.post('/cx/desk/tickets/101/presence', headers=headers, json={'mode': 'viewing'})
    with sessions.begin() as db:
        row = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'ticket_presence'))
        from priyo_bridge.db import utcnow
        row.updated_at = utcnow() - timedelta(minutes=10)
    as_user(3)
    assert client.get('/cx/desk/tickets/101/presence', headers=headers).json()['present'] == []
    with sessions() as db:
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'ticket_presence')) is None


def test_presence_rejects_bad_mode_and_customer(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    as_user(7)
    # D-T6: 'typing' is a real presence mode for agents now (Viewers are
    # downgraded to viewing); a genuinely unknown mode still 422s.
    assert client.post('/cx/desk/tickets/101/presence', headers=headers,
                       json={'mode': 'typing'}).status_code == 200
    assert client.post('/cx/desk/tickets/101/presence', headers=headers,
                       json={'mode': 'bogus'}).status_code == 422
    as_user(9)
    assert client.post('/cx/desk/tickets/101/presence', headers=headers,
                       json={'mode': 'viewing'}).status_code == 403
    assert client.get('/cx/desk/tickets/101/presence', headers=headers).status_code == 403


# -------------------------------------------------------- portal account

def _register_payload(email='new@example.invalid', password='priyo2026!'):
    return {'firstname': 'Test', 'lastname': 'Customer', 'email': email,
            'password': password}


def _add_mail_sender(sessions, client=None):
    """A live sending mailbox on the local core: only then may
    emailed links be promised (fix2 A2-D-11)."""
    if client is not None:
        client.app.state.config.core_backend = 'local'
    from priyo_bridge.core.models import CoreMailAccount
    with sessions.begin() as db:
        db.add(CoreMailAccount(email='support@example.invalid', group_id=1,
                               username='support@example.invalid',
                               smtp_host='smtp.example.invalid', active=True, mode='live'))


def _outbox_token(sessions, purpose):
    from priyo_bridge.core.models import CoreOutbox
    with sessions() as db:
        rows = list(db.scalars(select(CoreOutbox).where(CoreOutbox.purpose == purpose)))
    assert rows, 'expected queued real mail'
    row = rows[-1]
    match = re.search(r'#portal\?(?:verify|reset)=(\S+)', row.payload['body'])
    assert match, row.payload['body']
    return match.group(1), row


def test_portal_register_and_verify(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    _add_mail_sender(sessions, client)
    response = client.post('/cx/portal/register', json=_register_payload())
    assert response.status_code == 201, response.text
    assert response.json()['status'] == 'created'
    # The password went straight to native; it is never stored.
    assert state['signup_posts'] == [{
        'login': 'new@example.invalid', 'email': 'new@example.invalid',
        'firstname': 'Test', 'lastname': 'Customer', 'password': 'priyo2026!'}]
    assert response.json()['confirmation_required'] is True
    token, mail = _outbox_token(sessions, 'registration_confirmation')
    assert mail.recipient == 'new@example.invalid'
    assert 'Thank you for choosing Priyo.' in mail.payload['body']
    verified = client.post('/cx/portal/register/verify', json={'token': token})
    assert verified.status_code == 200, verified.text
    assert verified.json() == {'status': 'verified', 'email': 'new@example.invalid'}
    # Replay of a consumed token returns the same verified answer.
    assert client.post('/cx/portal/register/verify', json={'token': token}).status_code == 200
    assert client.post('/cx/portal/register/verify', json={'token': 'nope-nope-nope'}).status_code == 404
    with sessions() as db:
        row = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_registrations'))
        assert row.data['status'] == 'verified'
        # The token hash stays as the lookup key; single-use is the
        # status flip, not hash deletion (a replay must find the row).
        assert row.data['token_hash'] is not None
        assert row.data['native_user_id'] == 301
    assert len(_audits(sessions, 'portal.registration_created')) == 1
    assert len(_audits(sessions, 'portal.registration_verified')) == 1


def test_portal_register_rejects_weak_password_and_closed_signup(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    assert client.post('/cx/portal/register',
                       json=_register_payload(password='short1')).status_code == 422
    assert client.post('/cx/portal/register',
                       json=_register_payload(email='not-an-email')).status_code == 422
    state['signup_enabled'] = False
    response = client.post('/cx/portal/register', json=_register_payload())
    assert response.status_code == 409, response.text
    assert state['signup_posts'] == []


def test_portal_register_verify_expired_token(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    _add_mail_sender(sessions, client)
    client.post('/cx/portal/register', json=_register_payload())
    token, _ = _outbox_token(sessions, 'registration_confirmation')
    with sessions.begin() as db:
        row = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_registrations'))
        from priyo_bridge.db import utcnow
        data = dict(row.data)
        data['token_expires_at'] = (utcnow() - timedelta(hours=1)).isoformat()
        row.data = data
    assert client.post('/cx/portal/register/verify', json={'token': token}).status_code == 410


def test_portal_register_rate_limit(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    for _ in range(5):
        assert client.post('/cx/portal/register', json=_register_payload()).status_code == 201
    assert client.post('/cx/portal/register', json=_register_payload()).status_code == 429


def test_portal_recover_native_path_sends_no_test_mail(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    _add_mail_sender(sessions, client)
    response = client.post('/cx/portal/recover', json={'email': 'someone@example.invalid'})
    assert response.status_code == 200, response.text
    # The same generic answer whether or not an account exists.
    assert response.json()['message'].startswith('If an account exists')
    assert state['reset_posts'] == [{'username': 'someone@example.invalid'}]
    with sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_recovery_requests')))
        assert len(rows) == 1
        assert rows[0].data['status'] == 'native_requested'
        assert rows[0].data['token_hash'] is None
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'test_mail_outbox')) is None


def test_portal_recover_native_unreachable_promises_nothing_extra(inc28):
    """fix2 A2-D-11: when native cannot queue the reset, no test-fake
    link is invented; the generic answer stands and the request is
    recorded as unreachable for staff follow-up."""
    client, headers, state, as_user, sessions, engine = inc28
    _add_mail_sender(sessions, client)
    state['reset_fail'] = True
    response = client.post('/cx/portal/recover', json={'email': 'someone@example.invalid'})
    assert response.status_code == 200, response.text
    assert response.json()['message'].startswith('If an account exists')
    with sessions() as db:
        row = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_recovery_requests'))
        assert row.data['status'] == 'native_unreachable'
        assert row.data['token_hash'] is None
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'test_mail_outbox')) is None


def test_portal_recover_reset_weak_password(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    assert client.post('/cx/portal/recover/reset',
                       json={'token': 'some-token-value', 'password': 'short1'}).status_code == 422


def test_portal_test_mail_is_manager_only(inc28):
    client, headers, state, as_user, sessions, engine = inc28
    # Historical test-fake rows stay readable by managers only; nothing
    # writes new ones (fix2 A2-D-11).
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id='historical-test-mail', kind='test_mail_outbox',
                               group_id=0, ticket_id=None, author_id=0,
                               data={'kind': 'registration_verification',
                                     'to_email': 'new@example.invalid',
                                     'subject': 'Confirm', 'body': 'old'}))
    as_user(3)
    listed = client.get('/cx/portal/test-mail', headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()['items']) == 1
    assert listed.json()['items'][0]['kind'] == 'registration_verification'
    as_user(7)
    assert client.get('/cx/portal/test-mail', headers=headers).status_code == 403


def test_sla_policy_delete_removes_row_and_leaves_tombstone(inc28):
    """PR #12 fix-first: deleting an SLA policy used to 500 with a
    ``_tombstone`` NameError; the delete must now succeed, the row
    must be gone, and a ``policy_deletions`` tombstone carrying the
    snapshot must remain (audit rows re-pointed at it)."""
    client, headers, state, as_user, sessions, engine = inc28
    policy = _sla_policy(client, headers)
    deleted = client.post(f"/cx/desk/sla-policies/{policy['id']}/delete",
                          headers=headers, json={})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {'status': 'deleted'}
    assert client.post(f"/cx/desk/sla-policies/{policy['id']}/delete",
                       headers=headers, json={}).status_code == 404
    listed = client.get('/cx/desk/sla-policies', headers=headers).json()['items']
    assert all(item['id'] != policy['id'] for item in listed)
    with sessions() as db:
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.id == policy['id'])) is None
        tombstones = [row for row in db.scalars(select(WorkspaceRecord))
                      if row.kind == 'policy_deletions'
                      and row.data.get('deleted_kind') == 'sla_policy']
        assert len(tombstones) == 1
        assert tombstones[0].data['snapshot']['id'] == policy['id']
        assert tombstones[0].data['snapshot']['name'] == 'Inc28 SLA'
        # The creation audit row was re-pointed at the tombstone (the
        # audit FK would otherwise block the delete) and the chain
        # still verifies.
        created_rows = [row for row in db.scalars(select(WorkspaceAudit))
                        if row.action == 'sla_policy.created']
        assert len(created_rows) == 1
        assert created_rows[0].record_id == tombstones[0].id
        chain = verify_chain(db)
    assert chain['status'] == 'valid', chain


def test_routing_rule_delete_removes_row_and_leaves_tombstone(inc28):
    """PR #12 fix-first: same ``_tombstone`` NameError on the routing
    delete path; the rule must be deleted and tombstoned."""
    client, headers, state, as_user, sessions, engine = inc28
    rule = _routing_rule(client, headers)
    deleted = client.post(f"/cx/desk/routing-rules/{rule['id']}/delete",
                          headers=headers, json={})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {'status': 'deleted'}
    assert client.post(f"/cx/desk/routing-rules/{rule['id']}/delete",
                       headers=headers, json={}).status_code == 404
    listed = client.get('/cx/desk/routing-rules', headers=headers).json()['items']
    assert all(item['id'] != rule['id'] for item in listed)
    with sessions() as db:
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.id == rule['id'])) is None
        tombstones = [row for row in db.scalars(select(WorkspaceRecord))
                      if row.kind == 'policy_deletions'
                      and row.data.get('deleted_kind') == 'routing_rule']
        assert len(tombstones) == 1
        assert tombstones[0].data['snapshot']['id'] == rule['id']
        chain = verify_chain(db)
    assert chain['status'] == 'valid', chain


def test_sla_holiday_delete_removes_row(inc28):
    """The holiday delete shares the same ``_tombstone`` call site."""
    client, headers, state, as_user, sessions, engine = inc28
    created = client.post('/cx/desk/sla-holidays', headers=headers,
                          json={'group_id': 1, 'date': '2026-12-25',
                                'name': 'Christmas'})
    assert created.status_code == 201, created.text
    holiday = created.json()
    deleted = client.post(f"/cx/desk/sla-holidays/{holiday['id']}/delete",
                          headers=headers, json={})
    assert deleted.status_code == 200, deleted.text
    listed = client.get('/cx/desk/sla-holidays', headers=headers).json()['items']
    assert all(item['id'] != holiday['id'] for item in listed)
