"""Increment 22 — contracts + support plans (Zoho rebuild).

Tests run against the native-API test double in test_inbox.py; the
fixture below extends it with native organisations, agent lookups
for ids 3 and 7, and the customer-30 organisation used by the
customer-contracts endpoint. Live native-Zammad verification (the
``/api/v1/organizations/search`` route family, native org reads) is
deferred to the CI native probe — this VM has no Docker.

Named evidence per test:
* test_parse_contract_date_* — typed dates accepted in every
  documented format; month-first and impossible dates rejected.
* test_expiry_status_* — status boundaries against a fixed today.
* test_expiring_contracts_* — pure window filter + deterministic
  notification ids (the worker hook point).
* test_support_plan_* — SLA reuse, allowance rules, delete guard.
* test_account_* — match-first search; create-new only on no match;
  exact-name create returns the existing account.
* test_contract_create_* — typed-date creation, auto number,
  duplicate number, bad refs, end-before-start.
* test_contract_ticket_* — create-from-ticket, link dedupe, unlink,
  ticket-side list.
* test_expiry_check_* — notify-once dedupe, per-agent list,
  acknowledge.
* test_customer_contracts_* — organisation resolved server-side.
* test_contract_list_* — views, search, sort.
* test_every_*_action_is_audited — contract + plan audit rows.
"""
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.contracts import (
    build_expiry_notifications,
    expiry_status,
    expiring_contracts,
    generate_contract_number,
    parse_contract_date,
)
from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from test_inbox import desk, search_users  # noqa: F401


@pytest.fixture
def contracts_env(desk):
    """desk fixture, plus native organisations and agent lookups.

    The shared desk mock only ever returns agent 7 from users/search,
    so this patch answers ids 3 and 7 (manager / agent) and serves a
    small organisation directory for the account lookup.
    """
    client, headers, state, as_user, sessions, engine = desk
    state['orgs'] = [
        {'id': 5, 'name': 'Acme Corp', 'active': True},
        {'id': 6, 'name': 'Beta Ltd', 'active': True},
    ]
    original = client.app.state.native_transport.handler

    def handler(request):
        path = request.url.path
        if path == '/api/v1/organizations/search':
            query = (request.url.params.get('query') or '').casefold()
            matches = [org for org in state['orgs'] if query in org['name'].casefold()]
            return httpx.Response(200, json=matches)
        if path == '/api/v1/organizations' and request.method == 'POST':
            import json
            data = json.loads(request.content)
            org = {'id': max(org['id'] for org in state['orgs']) + 1,
                   'name': data.get('name'), 'active': True}
            state['orgs'].append(org)
            return httpx.Response(201, json=org)
        if path.startswith('/api/v1/organizations/'):
            org_id = int(path.rsplit('/', 1)[1])
            org = next((item for item in state['orgs'] if item['id'] == org_id), None)
            return httpx.Response(200, json=org) if org else httpx.Response(404)
        if path == '/api/v1/users/search':
            ids = request.url.params.get('ids[]')
            if ids == '3':
                # Manager id 3 is Admin+Agent, as Zammad seeds its first admin:
                # the Agent role grants ticket.agent (the Admin role does not).
                return httpx.Response(200, json=search_users([{'id': 3, 'active': True, 'firstname': 'Manager', 'role_ids': [1, 2]}], request.url.params))
            if ids == '7':
                return httpx.Response(200, json=search_users([{'id': 7, 'active': True, 'firstname': 'Agent', 'role_ids': [2]}], request.url.params))
            return original(request)
        if path in ('/api/v1/users/3', '/api/v1/users/7'):
            agent_id = int(path.rsplit('/', 1)[1])
            return httpx.Response(200, json={
                'id': agent_id, 'active': True,
                'firstname': 'Manager' if agent_id == 3 else 'Agent'})
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _sla_policy_id(client, headers):
    response = client.post('/cx/desk/sla-policies', headers=headers, json={
        'group_id': 1, 'name': 'Gold', 'first_response_minutes': 360,
        'resolution_minutes': 1440})
    assert response.status_code == 201, response.text
    return response.json()['id']


def _plan(client, headers, sla_policy_id, **overrides):
    payload = {'group_id': 1, 'name': 'Standard', 'kind': 'ticket_based',
               'sla_policy_id': sla_policy_id, 'ticket_allowance': 10,
               'description': 'Standard cover.'}
    payload.update(overrides)
    response = client.post('/cx/desk/support-plans', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _contract(client, headers, plan_id, **overrides):
    payload = {'group_id': 1, 'name': 'Acme annual support', 'account_id': 5,
               'product': 'Priyo Business', 'start_date': '2026-12-01',
               'end_date': '2027-12-01', 'support_plan_id': plan_id,
               'description': 'Annual support contract.', 'notify_agent_ids': [7]}
    payload.update(overrides)
    return client.post('/cx/desk/contracts', headers=headers, json=payload)


# ---------------------------------------------------------------- pure dates

def test_parse_contract_date_accepts_typed_formats():
    assert parse_contract_date('2026-12-31') == date(2026, 12, 31)
    assert parse_contract_date('31 Dec 2026') == date(2026, 12, 31)
    assert parse_contract_date('31 December 2026') == date(2026, 12, 31)
    assert parse_contract_date('31/12/2026') == date(2026, 12, 31)
    assert parse_contract_date('2026/12/31') == date(2026, 12, 31)
    assert parse_contract_date('  1 Jan 2027  ') == date(2027, 1, 1)


def test_parse_contract_date_rejects_bad_input():
    for bad in ('Dec 31 2026', '31-12-2026', '2026-13-01', '31 Feb 2026',
                'not a date', '', '2026/31/12'):
        with pytest.raises(ValueError):
            parse_contract_date(bad)


def test_expiry_status_boundaries():
    today = date(2026, 12, 5)
    assert expiry_status(None, today) == ('no_expiry', None)
    assert expiry_status(date(2026, 12, 4), today) == ('expired', -1)
    assert expiry_status(date(2026, 12, 5), today) == ('expiring_soon', 0)
    assert expiry_status(date(2027, 1, 4), today) == ('expiring_soon', 30)
    assert expiry_status(date(2027, 1, 5), today) == ('active', 31)


def test_expiring_contracts_filters_and_notification_ids_are_deterministic():
    today = date(2026, 12, 5)
    contracts = [
        {'id': 'a', 'status': 'active', 'end_date': date(2026, 12, 20),
         'notify_agent_ids': [7, 3]},
        {'id': 'b', 'status': 'active', 'end_date': date(2027, 6, 1),
         'notify_agent_ids': [7]},
        {'id': 'c', 'status': 'cancelled', 'end_date': date(2026, 12, 10),
         'notify_agent_ids': [7]},
        {'id': 'd', 'status': 'active', 'end_date': None, 'notify_agent_ids': [7]},
        {'id': 'e', 'status': 'active', 'end_date': date(2026, 11, 1),
         'notify_agent_ids': [7]},
    ]
    found = expiring_contracts(contracts, today)
    assert [item['id'] for item in found] == ['a']
    assert found[0]['days_left'] == 15
    entries = build_expiry_notifications(contracts, today)
    assert [(entry['contract_id'], entry['agent_id']) for entry in entries] == [('a', 7), ('a', 3)]
    assert build_expiry_notifications(contracts, today) == entries


def test_generate_contract_number_skips_taken():
    assert generate_contract_number(1, []) == 'CTR-1-0001'
    assert generate_contract_number(1, ['CTR-1-0001', 'CTR-1-0002']) == 'CTR-1-0003'
    assert generate_contract_number(2, ['CTR-1-0001']) == 'CTR-2-0001'


# ---------------------------------------------------------------- support plans

def test_support_plan_reuses_sla_policy_and_validates_allowance(contracts_env):
    client, headers, *_ = contracts_env
    policy_id = _sla_policy_id(client, headers)
    assert client.post('/cx/desk/support-plans', headers=headers, json={
        'group_id': 1, 'name': 'Bad', 'kind': 'ticket_based',
        'sla_policy_id': 'missing'}).status_code == 422
    assert client.post('/cx/desk/support-plans', headers=headers, json={
        'group_id': 1, 'name': 'Bad', 'kind': 'ticket_based',
        'sla_policy_id': policy_id}).status_code == 422
    assert client.post('/cx/desk/support-plans', headers=headers, json={
        'group_id': 1, 'name': 'Bad', 'kind': 'unlimited',
        'sla_policy_id': policy_id, 'ticket_allowance': 5}).status_code == 422
    plan = _plan(client, headers, policy_id)
    assert plan['sla_policy_name'] == 'Gold'
    assert plan['first_response_minutes'] == 360
    assert plan['resolution_minutes'] == 1440
    listed = client.get('/cx/desk/support-plans', headers=headers).json()
    assert [item['id'] for item in listed['items']] == [plan['id']]
    updated = client.put(f"/cx/desk/support-plans/{plan['id']}", headers=headers,
                         json={'kind': 'unlimited'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['kind'] == 'unlimited'
    assert updated.json()['ticket_allowance'] is None


def test_support_plan_delete_blocked_while_a_contract_uses_it(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    contract = _contract(client, headers, plan['id'])
    assert contract.status_code == 201, contract.text
    contract_id = contract.json()['id']
    assert client.post(f"/cx/desk/support-plans/{plan['id']}/delete",
                       headers=headers, json={}).status_code == 409
    assert client.post(f"/cx/desk/contracts/{contract_id}/delete",
                       headers=headers, json={}).status_code == 200
    assert client.post(f"/cx/desk/support-plans/{plan['id']}/delete",
                       headers=headers, json={}).status_code == 200


# ---------------------------------------------------------------- accounts

def test_account_search_matches_first_and_create_is_match_guarded(contracts_env):
    client, headers, state, *_ = contracts_env
    found = client.get('/cx/desk/accounts?q=acme', headers=headers).json()
    assert [item['name'] for item in found['items']] == ['Acme Corp']
    assert client.get('/cx/desk/accounts?q=nope', headers=headers).json()['items'] == []
    before = len(state['orgs'])
    duplicate = client.post('/cx/desk/accounts', headers=headers, json={'name': 'Acme Corp'})
    assert duplicate.status_code == 201, duplicate.text
    assert duplicate.json()['duplicate'] is True
    assert duplicate.json()['account']['id'] == 5
    assert len(state['orgs']) == before
    created = client.post('/cx/desk/accounts', headers=headers, json={'name': 'New Co'})
    assert created.status_code == 201, created.text
    assert created.json()['duplicate'] is False
    assert created.json()['account']['name'] == 'New Co'
    assert len(state['orgs']) == before + 1


# ---------------------------------------------------------------- contracts

def test_contract_create_accepts_typed_dates_and_auto_numbers(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    response = _contract(client, headers, plan['id'], end_date='31 Dec 2027')
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['number'] == 'CTR-1-0001'
    assert body['account_name'] == 'Acme Corp'
    assert body['end_date'] == '2027-12-31'
    assert body['expiry_status'] == 'active'
    assert body['support_plan_name'] == 'Standard'
    second = _contract(client, headers, plan['id'], name='Second contract')
    assert second.json()['number'] == 'CTR-1-0002'


def test_contract_create_rejects_bad_dates_refs_and_duplicate_numbers(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    assert _contract(client, headers, plan['id'], end_date='Dec 31 2027').status_code == 422
    assert _contract(client, headers, plan['id'], end_date='2026-11-30').status_code == 422
    assert _contract(client, headers, plan['id'], account_id=999).status_code == 404
    # A plan id that does not exist is "not found" (the id comes from
    # the loaded plan list, so this is a stale-id edge case).
    assert _contract(client, headers, 'missing-plan').status_code == 404
    assert _contract(client, headers, plan['id'], notify_agent_ids=[999]).status_code == 422
    assert _contract(client, headers, plan['id'], number='C-1').status_code == 201
    assert _contract(client, headers, plan['id'], name='Other', number='c-1').status_code == 409


def test_contract_ticket_linking_from_ticket_and_unlink(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    created = _contract(client, headers, plan['id'], ticket_id=101)
    assert created.status_code == 201, created.text
    contract_id = created.json()['id']
    assert created.json()['linked_ticket_count'] == 1
    listed = client.get('/cx/desk/tickets/101/contracts', headers=headers).json()
    assert [item['id'] for item in listed['items']] == [contract_id]
    again = client.post(f'/cx/desk/contracts/{contract_id}/tickets',
                        headers=headers, json={'ticket_id': 101})
    assert again.status_code == 201, again.text
    assert again.json()['duplicate'] is True
    detail = client.get(f'/cx/desk/contracts/{contract_id}', headers=headers).json()
    assert [ticket['id'] for ticket in detail['linked_tickets']] == [101]
    assert detail['linked_tickets'][0]['number'] == '100101'
    assert detail['owner_name'] == 'Manager'
    assert [agent['name'] for agent in detail['notify_agents']] == ['Agent']
    assert detail['sla_policy']['name'] == 'Gold'
    unlinked = client.post(f'/cx/desk/contracts/{contract_id}/tickets/101/delete',
                           headers=headers, json={})
    assert unlinked.status_code == 200, unlinked.text
    assert client.get('/cx/desk/tickets/101/contracts', headers=headers).json()['items'] == []


def test_contract_list_views_search_and_sort(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    today = date.today()
    soon = _contract(client, headers, plan['id'], name='Soon deal',
                     end_date=(today + timedelta(days=10)).isoformat())
    far = _contract(client, headers, plan['id'], name='Far deal',
                    end_date=(today + timedelta(days=300)).isoformat())
    assert soon.status_code == 201 and far.status_code == 201
    cancelled = client.put(f"/cx/desk/contracts/{far.json()['id']}",
                           headers=headers, json={'status': 'cancelled'})
    assert cancelled.status_code == 200, cancelled.text
    expiring = client.get('/cx/desk/contracts?view=expiring_soon', headers=headers).json()
    assert [item['name'] for item in expiring['items']] == ['Soon deal']
    gone = client.get('/cx/desk/contracts?view=cancelled', headers=headers).json()
    assert [item['name'] for item in gone['items']] == ['Far deal']
    searched = client.get('/cx/desk/contracts?q=soon', headers=headers).json()
    assert [item['name'] for item in searched['items']] == ['Soon deal']
    ordered = client.get('/cx/desk/contracts?sort=end_date&direction=asc',
                         headers=headers).json()
    assert [item['name'] for item in ordered['items']] == ['Soon deal', 'Far deal']


# ---------------------------------------------------------------- expiry

def test_expiry_check_notifies_once_and_acknowledges(contracts_env):
    client, headers, state, as_user, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    today = date.today()
    created = _contract(client, headers, plan['id'],
                        end_date=(today + timedelta(days=10)).isoformat())
    assert created.status_code == 201, created.text
    first = client.post('/cx/desk/contracts/expiry-check', headers=headers,
                        json={'window_days': 30})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body['checked'] == 1
    assert body['expiring'] == 1
    assert body['notified'] == 1
    assert body['already_notified'] == 0
    assert body['window_days'] == 30
    assert len(body['items']) == 1
    assert body['items'][0]['contract_id'] == created.json()['id']
    assert body['items'][0]['name'] == 'Acme annual support'
    assert body['items'][0]['number'] == 'CTR-1-0001'
    # Days left is 10 from the test's clock; the bridge counts in
    # Asia/Dhaka, so allow the one-day UTC/Dhaka boundary shift.
    assert body['items'][0]['days_left'] in (9, 10)
    second = client.post('/cx/desk/contracts/expiry-check', headers=headers,
                         json={'window_days': 30})
    assert second.json()['notified'] == 0
    assert second.json()['already_notified'] == 1
    as_user(7)
    mine = client.get('/cx/desk/contracts/expiry-notifications', headers=headers).json()
    assert len(mine['items']) == 1
    # See the boundary note above: 9 or 10 depending on UTC/Dhaka.
    assert mine['items'][0]['days_left'] in (9, 10)
    assert mine['items'][0]['expiry_status'] == 'expiring_soon'
    note_id = mine['items'][0]['id']
    ack = client.post(f'/cx/desk/contracts/expiry-notifications/{note_id}/acknowledge',
                      headers=headers, json={})
    assert ack.status_code == 200, ack.text
    assert ack.json() == {'status': 'acknowledged'}
    assert client.get('/cx/desk/contracts/expiry-notifications',
                      headers=headers).json()['items'] == []


def test_expiry_check_ignores_contracts_without_agents(contracts_env):
    client, headers, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    today = date.today()
    created = _contract(client, headers, plan['id'], notify_agent_ids=[],
                        end_date=(today + timedelta(days=5)).isoformat())
    assert created.status_code == 201, created.text
    result = client.post('/cx/desk/contracts/expiry-check', headers=headers,
                         json={'window_days': 30}).json()
    assert result['expiring'] == 1
    assert result['notified'] == 0


# ---------------------------------------------------------------- customers

def test_customer_contracts_resolve_organisation_server_side(contracts_env):
    client, headers, state, *_ = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    assert _contract(client, headers, plan['id']).status_code == 201
    empty = client.get('/cx/desk/customers/30/contracts', headers=headers).json()
    assert empty == {'items': [], 'account_id': None}
    state['customer_30'] = {'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer',
                            'email': 'customer@example.invalid', 'phone': '',
                            'note': '', 'vip': False, 'active': True,
                            'organization_id': 5}
    found = client.get('/cx/desk/customers/30/contracts', headers=headers).json()
    assert found['account_id'] == 5
    assert [item['name'] for item in found['items']] == ['Acme annual support']


# ---------------------------------------------------------------- audit

def test_every_contract_and_plan_action_is_audited(contracts_env):
    client, headers, state, as_user, sessions, engine = contracts_env
    plan = _plan(client, headers, _sla_policy_id(client, headers))
    created = _contract(client, headers, plan['id'])
    assert created.status_code == 201, created.text
    contract_id = created.json()['id']
    assert client.put(f'/cx/desk/contracts/{contract_id}', headers=headers,
                      json={'product': 'Priyo Plus'}).status_code == 200
    assert client.post(f'/cx/desk/contracts/{contract_id}/delete',
                       headers=headers, json={}).status_code == 200
    with sessions() as db:
        actions = [row.action for row in db.scalars(select(WorkspaceAudit))]
    for action in ('support_plan.created', 'contract.created',
                   'contract.updated', 'contract.deleted'):
        assert action in actions, actions
    # Deleting re-points the contract's audit rows at the tombstone
    # (the audit FK would otherwise block the delete) and the chain
    # still verifies: verification follows stored prev-links only.
    with sessions() as db:
        created_rows = [row for row in db.scalars(select(WorkspaceAudit))
                        if row.action == 'contract.created']
        assert len(created_rows) == 1
        tombstones = [row for row in db.scalars(select(WorkspaceRecord))
                      if row.kind == 'policy_deletions']
        assert len(tombstones) == 1
        assert created_rows[0].record_id == tombstones[0].id
        chain = verify_chain(db)
    assert chain['status'] == 'valid', chain
