"""Increment 30 — M1/M2: SLA sweep loop + webhook service identity.

M1: the sweep runs as an in-process periodic task inside the bridge
(``sla_scheduler``), ticking every PRIYO_SLA_SWEEP_INTERVAL_SECONDS
seconds, off when unset/0, under the dedicated service identity.
M2: webhook routing runs as ``system:webhook-router`` (per-channel
override allowed), recorded as the actor in audit rows — never a
real agent's name.

Named evidence per test:
* test_sla_sweep_interval_* — env parsing: unset/0/invalid/negative
  disable the loop; a positive value is the interval, capped at a day.
* test_build_service_identity_* — no token means no identity; a token
  resolves the dedicated service user (manager, full group rights)
  with its actor label; a rejected token means no identity.
* test_resolve_webhook_actor_* — default label, per-channel override,
  invalid overrides fall back to the default.
* test_webhook_receiver_records_actor — an accepted provider webhook
  stores its channel actor on the event record, override included.
* test_routing_under_service_identity_records_actor — an allocation
  made by the service identity carries the actor label in its audit
  row; a real agent's audit rows carry no label.
* test_scheduled_tick_* — one loop tick runs the SLA sweep (and the
  routing sweep) under the service identity; without a token the
  tick does nothing.
* test_loop_starts/stops — the lifespan starts the task only when
  configured and cancels it at shutdown; disabled is the default.
"""
import asyncio
import hashlib
import hmac
import json

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from priyo_bridge.auto_routing import maybe_auto_route
from priyo_bridge.connections import connection_record_id
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from priyo_bridge.service_identity import (
    SLA_SWEEP_ACTOR,
    WEBHOOK_ROUTER_ACTOR,
    build_service_identity,
    resolve_webhook_actor,
    sla_sweep_interval_seconds,
)
from priyo_bridge.sla_scheduler import run_scheduled_tick
from priyo_bridge.webhooks import webhook_event_record_id
from test_inbox import desk  # noqa: F401

SERVICE_USER_ID = 99


def _token_transport(client):
    """Answer token-auth native calls for the service user, delegating
    everything else to the desk double as a manager session.

    The service identity authenticates with ``Authorization: Token
    token=...`` and no cookie; the desk double keys on the cookie,
    so token requests get a manager cookie + CSRF header injected
    before delegation. /users/me and /roles/1 are answered directly
    so the service user is distinct (id 99) from any agent.
    """
    original = client.app.state.native_transport.handler

    def handler(request):
        auth = request.headers.get('authorization', '')
        if not auth.startswith('Token token='):
            return original(request)
        path = request.url.path
        if path == '/api/v1/users/me':
            return httpx.Response(200, json={
                'id': SERVICE_USER_ID, 'active': True,
                'firstname': 'Priyo', 'lastname': 'Automation',
                'role_ids': [1], 'group_ids': {'1': ['full']},
                'preferences': {}})
        if path == '/api/v1/roles/1':
            return httpx.Response(200, json={
                'active': True,
                'permissions': ['ticket.agent', 'admin']})
        headers = dict(request.headers)
        headers['cookie'] = 'desk_user=3'
        headers['x-csrf-token'] = 'native-session-csrf'
        delegated = httpx.Request(
            request.method, request.url, headers=headers,
            content=request.content)
        return original(delegated)

    client.app.state.native_transport = httpx.MockTransport(handler)


def _set_service_token(client):
    client.app.state.config.service_api_token = SecretStr('s' * 48)


def _service_identity(client, actor=WEBHOOK_ROUTER_ACTOR):
    _token_transport(client)
    _set_service_token(client)
    identity = build_service_identity(
        client.app.state.config, actor=actor,
        transport=client.app.state.native_transport)
    assert identity is not None, 'service identity should resolve'
    return identity


def _sla_policy(client, headers):
    payload = {'group_id': 1, 'name': 'Inc30 SLA',
               'first_response_minutes': 30, 'resolution_minutes': 240,
               'warn_percent': 80}
    response = client.post('/cx/desk/sla-policies', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _routing_rule(client, headers):
    payload = {'group_id': 1, 'name': 'Inc30 routing', 'keyword': '',
               'priority_id': None, 'target_owner_id': None,
               'set_priority_id': None, 'active': True,
               'mode': 'round_robin', 'required_skills': [],
               'fallback_owner_id': None}
    response = client.post('/cx/desk/routing-rules', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _capacity(sessions, agent_id, max_open=5):
    with sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=f'cap-{agent_id}', kind='agent_capacity', group_id=1,
            ticket_id=None, author_id=3,
            data={'agent_id': agent_id, 'skills': [],
                  'max_open_tickets': max_open,
                  'available_for_routing': True}))


def _audits(sessions, action):
    with sessions() as db:
        return list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.action == action)))


def _signed(secret, payload):
    raw = json.dumps(payload).encode()
    sig = 'sha256=' + hmac.new(secret, raw, hashlib.sha256).hexdigest()
    return raw, {'X-Hub-Signature-256': sig}


# ------------------------------------------------------- M1: interval

def test_sla_sweep_interval_unset_means_disabled(monkeypatch):
    monkeypatch.delenv('PRIYO_SLA_SWEEP_INTERVAL_SECONDS', raising=False)
    assert sla_sweep_interval_seconds() == 0


@pytest.mark.parametrize('raw,expected', [
    ('0', 0), ('', 0), ('abc', 0), ('-5', 0), (' 60 ', 60),
    ('300', 300), ('999999', 86400),
])
def test_sla_sweep_interval_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv('PRIYO_SLA_SWEEP_INTERVAL_SECONDS', raw)
    assert sla_sweep_interval_seconds() == expected


# ------------------------------------------------------- M2: service identity

def test_build_service_identity_requires_token(desk):
    client, *_ = desk
    assert build_service_identity(client.app.state.config) is None


def test_build_service_identity_resolves_manager(desk):
    client, *_ = desk
    identity = _service_identity(client)
    assert identity.id == SERVICE_USER_ID
    assert identity.manager is True
    assert identity.groups == {1: ['full']}
    assert identity.actor == WEBHOOK_ROUTER_ACTOR
    assert identity.name == 'Priyo Automation'
    # The native client works: a ticket read succeeds.
    assert identity.client.get('/api/v1/tickets/101').status_code == 200
    identity.client.close()


def test_build_service_identity_rejects_bad_token(desk):
    client, *_ = desk
    _set_service_token(client)

    def handler(request):
        return httpx.Response(401, json={'error': 'bad token'})

    client.app.state.native_transport = httpx.MockTransport(handler)
    assert build_service_identity(
        client.app.state.config,
        transport=client.app.state.native_transport) is None


# ------------------------------------------------------- M2: actor resolution

def test_resolve_webhook_actor_default(desk):
    client, _, _, _, sessions, _ = desk
    assert resolve_webhook_actor(sessions, 'messenger') == WEBHOOK_ROUTER_ACTOR


def test_resolve_webhook_actor_override_and_invalid(desk):
    client, _, _, _, sessions, _ = desk
    with sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=connection_record_id('messenger'), kind='channel_connection',
            group_id=0, ticket_id=None, author_id=3,
            data={'status': 'connected_test', 'enabled': True,
                  'webhook_route_actor': 'agent:desk-7'}))
    assert resolve_webhook_actor(sessions, 'messenger') == 'agent:desk-7'
    for bad in ('', '  ', 'has space', 'x' * 129, 7, None):
        with sessions.begin() as db:
            row = db.get(WorkspaceRecord, connection_record_id('messenger'))
            data = dict(row.data)
            data['webhook_route_actor'] = bad
            row.data = data
        assert resolve_webhook_actor(sessions, 'messenger') == WEBHOOK_ROUTER_ACTOR


def test_webhook_receiver_records_actor_and_override(desk):
    client, headers, _, _, sessions, _ = desk
    secret = client.app.state.config.webhook_secret.get_secret_value().encode()
    client.post('/cx/connections/messenger/connect', headers=headers,
                json={'transport': 'test-fake', 'account_label': 'Test Page',
                      'webhook_configured': True})
    raw, signed = _signed(secret, {'provider_message_id': 'm-1', 'from': 'user-1',
                                   'type': 'text', 'body': 'hi'})
    assert client.post('/cx/webhooks/messenger', content=raw, headers=signed).status_code == 202
    with sessions() as db:
        row = db.get(WorkspaceRecord, webhook_event_record_id('messenger', 'm-1'))
    assert row is not None and row.data['actor'] == WEBHOOK_ROUTER_ACTOR
    # Per-channel override: the next event carries the override label.
    with sessions.begin() as db:
        row = db.get(WorkspaceRecord, connection_record_id('messenger'))
        data = dict(row.data)
        data['webhook_route_actor'] = 'agent:desk-7'
        row.data = data
    raw, signed = _signed(secret, {'provider_message_id': 'm-2', 'from': 'user-1',
                                   'type': 'text', 'body': 'hi again'})
    assert client.post('/cx/webhooks/messenger', content=raw, headers=signed).status_code == 202
    with sessions() as db:
        row = db.get(WorkspaceRecord, webhook_event_record_id('messenger', 'm-2'))
    assert row is not None and row.data['actor'] == 'agent:desk-7'


# ------------------------------------------------------- M2: audit actor

def test_routing_under_service_identity_records_actor(desk):
    client, headers, state, _, sessions, _ = desk
    _routing_rule(client, headers)
    _capacity(sessions, 7)
    identity = _service_identity(client)
    try:
        state['ticket']['owner_id'] = 1  # unassigned: routing may run
        outcome = maybe_auto_route(sessions, identity, 101, trigger='webhook')
    finally:
        identity.client.close()
    assert outcome.get('applied') is True, outcome
    assert outcome.get('owner_id') == 7
    assert state['ticket']['owner_id'] == 7
    rows = _audits(sessions, 'routing.assigned')
    assert rows, 'expected a routing.assigned audit row'
    assert rows[0].actor_id == SERVICE_USER_ID
    assert rows[0].detail.get('actor') == WEBHOOK_ROUTER_ACTOR


def test_real_agent_audit_rows_carry_no_actor_label(desk):
    client, headers, _, _, sessions, _ = desk
    _sla_policy(client, headers)  # created by manager desk_user=3
    rows = _audits(sessions, 'sla_policy.created')
    assert rows, 'expected an sla_policy.created audit row'
    assert 'actor' not in (rows[0].detail or {})


# ------------------------------------------------------- M1: scheduled tick

def test_scheduled_tick_runs_sla_sweep_under_service_identity(desk):
    client, headers, _, _, sessions, _ = desk
    _sla_policy(client, headers)
    _token_transport(client)
    _set_service_token(client)
    result = asyncio.run(run_scheduled_tick(client.app))
    assert result['ran'] is True, result
    assert result['sla'].get('checked', 0) >= 1, result
    assert 'routing' in result
    with sessions() as db:
        runs = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'sla_sweep_runs')))
    assert runs, 'expected a sweep run record'
    assert runs[0].author_id == SERVICE_USER_ID
    rows = _audits(sessions, 'sla.escalated')
    assert rows, 'expected escalations for the long-breached ticket'
    assert all(row.detail.get('actor') == SLA_SWEEP_ACTOR for row in rows)


def test_scheduled_tick_without_token_does_nothing(desk):
    client, _, _, _, sessions, _ = desk
    result = asyncio.run(run_scheduled_tick(client.app))
    assert result == {'ran': False, 'reason': 'service_identity_unavailable'}
    with sessions() as db:
        runs = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'sla_sweep_runs')))
    assert runs == []


# ------------------------------------------------------- M1: loop lifecycle

def test_loop_starts_when_configured_and_stops_on_shutdown(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from priyo_bridge.api import create_app
    from priyo_bridge.db import connect
    from priyo_bridge.migrate import migrate
    from priyo_bridge.settings import Settings

    monkeypatch.setenv('PRIYO_SLA_SWEEP_INTERVAL_SECONDS', '3600')
    config = Settings(database_url=f'sqlite:///{tmp_path}/loop.db',
                      webhook_secret='w' * 48, operator_token='o' * 48,
                      service_api_token='s' * 48)
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    with TestClient(create_app(config, engine, sessions)) as client:
        task = getattr(client.app.state, 'sla_sweep_task', None)
        assert task is not None and not task.done()
    assert getattr(client.app.state, 'sla_sweep_task', None) is None
    engine.dispose()


def test_loop_disabled_by_default(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from priyo_bridge.api import create_app
    from priyo_bridge.db import connect
    from priyo_bridge.migrate import migrate
    from priyo_bridge.settings import Settings

    monkeypatch.delenv('PRIYO_SLA_SWEEP_INTERVAL_SECONDS', raising=False)
    config = Settings(database_url=f'sqlite:///{tmp_path}/loop-off.db',
                      webhook_secret='w' * 48, operator_token='o' * 48)
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    with TestClient(create_app(config, engine, sessions)) as client:
        assert getattr(client.app.state, 'sla_sweep_task', None) is None
    engine.dispose()
