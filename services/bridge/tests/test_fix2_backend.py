"""Fix round 2 (backend integrity): A2-F-1/F-4 event pipeline, A2-A-4 bulk
atomicity, A2-C-3 token scope boundary, A2-F-2/F-8 validation honesty,
A2-F-5 customer-export scoping. Each test failed before its fix."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge import core_events
from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.models import CoreGroup, CoreTicket, CoreTicketEvent, CoreUser

from test_core_accounts import ORIGIN, WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent, _bell, _put, _tick
from test_core_tickets import _new_ticket, desk  # noqa: F401  (fixture)
from test_wave3_g2 import _client, _person


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


def _rid():
    return str(uuid.uuid4())


# ---------------------------------------------------------- A2-F-1 / A2-F-4

def test_deleted_ticket_does_not_poison_the_event_pipeline(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)  # cursor set; nothing before this is acted on
    watch = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'New request watch', 'trigger': 'ticket_created',
        'actions': [{'kind': 'alert_agent', 'agent_id': rafi_id, 'message': 'A ticket was created.'}]})
    assert watch.status_code == 201, watch.text
    victim = _new_ticket(client, customer_id, title='Delete me fast')
    deleted = client.post(f"/cx/desk/tickets/{victim['id']}/delete", headers=WRITE, json={})
    assert deleted.status_code == 200, deleted.text
    later = _new_ticket(client, customer_id, title='Later ticket')
    assert _put(client, later['id'], owner_id=rafi_id).status_code == 200
    outcome = _tick(client)
    assert outcome['events']['failed'] == 0, outcome
    assert outcome['events']['skipped'] >= 1, outcome
    assert outcome['events']['backlog'] == 0, outcome
    bell = _bell(rafi)
    assert any(i['kind'] == 'assigned' and later['number'] in i['title'] for i in bell), bell
    # Automation rules for the later ticket ran too (not just notifications).
    assert any(i['kind'] == 'automation_alert' for i in bell), bell
    # And it keeps flowing on the next tick, not just once.
    third = _new_ticket(client, customer_id, title='Third ticket')
    assert _put(client, third['id'], owner_id=rafi_id).status_code == 200
    assert _tick(client)['events']['failed'] == 0
    assert sum(1 for i in _bell(rafi) if i['kind'] == 'assigned') == 2


def test_merged_ticket_events_do_not_stall_the_pipeline(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    survivor = _new_ticket(client, customer_id, title='Survivor')
    duplicate = _new_ticket(client, customer_id, title='Duplicate')
    merged = client.post(f"/cx/desk/tickets/{survivor['id']}/merge", headers=WRITE,
                         json={'target_ticket_id': duplicate['id'], 'request_id': _rid()})
    assert merged.status_code == 200, merged.text
    later = _new_ticket(client, customer_id, title='After merge')
    assert _put(client, later['id'], owner_id=rafi_id).status_code == 200
    outcome = _tick(client)
    assert outcome['events']['failed'] == 0, outcome
    assert any(i['kind'] == 'assigned' and later['number'] in i['title'] for i in _bell(rafi))


def test_a_failing_event_dead_letters_and_the_backlog_is_visible(desk, monkeypatch):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    _tick(client)
    with sessions() as db:
        bad = CoreTicketEvent(ticket_id=ticket['id'], actor_id=None, action='created')
        good = CoreTicketEvent(ticket_id=ticket['id'], actor_id=None, action='created')
        db.add_all([bad, good])
        db.commit()
        bad_id, good_id = bad.id, good.id
    handled = []
    real_handle = core_events._handle

    def flaky(sessions_, user, event, ticket_, service_id):
        if event.id == bad_id:
            raise RuntimeError('synthetic handler failure')
        handled.append(event.id)
        return {}

    monkeypatch.setattr(core_events, '_handle', flaky)
    first = core_events.process_events(sessions, user=None)
    assert first['failed'] == 1 and first['backlog'] >= 1, first
    # A2-F-4: a Lead can see the stall, not just empty counts.
    reliability = client.get('/cx/desk/admin/reliability')
    assert reliability.status_code == 200, reliability.text
    pipeline = reliability.json()['event_pipeline']
    assert pipeline['backlog'] >= 1 and pipeline['last_error']['event_id'] == bad_id, pipeline
    assert any('event pipeline' in alert.lower() for alert in reliability.json()['alerts'])
    second = core_events.process_events(sessions, user=None)
    assert second['failed'] == 1
    third = core_events.process_events(sessions, user=None)
    assert third['dead_lettered'] == 1 and third['backlog'] == 0, third
    assert handled == [good_id]  # later events flow again after dead-lettering
    pipeline = client.get('/cx/desk/admin/reliability').json()['event_pipeline']
    assert pipeline['backlog'] == 0 and pipeline['dead_lettered_count'] == 1, pipeline
    assert pipeline['dead_lettered'][0]['event_id'] == bad_id


# ------------------------------------------------------------------ A2-A-4

def test_bulk_with_a_merged_ticket_writes_nothing(desk):
    client, portal, sessions, customer_id = desk
    valid = _new_ticket(client, customer_id, title='Valid')
    survivor = _new_ticket(client, customer_id, title='Survivor')
    duplicate = _new_ticket(client, customer_id, title='Duplicate')
    merged = client.post(f"/cx/desk/tickets/{survivor['id']}/merge", headers=WRITE,
                         json={'target_ticket_id': duplicate['id'], 'request_id': _rid()})
    assert merged.status_code == 200, merged.text
    before = client.get(f"/cx/desk/tickets/{valid['id']}").json()['ticket']
    response = client.post('/cx/desk/tickets/bulk', headers=WRITE,
                           json={'ticket_ids': [valid['id'], duplicate['id']], 'priority_id': 3})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['updated'] == [] and body['all_or_nothing'] is True, body
    codes = {f['ticket_id']: f.get('code') for f in body['failed']}
    assert codes[valid['id']] == 'bulk_aborted' and duplicate['id'] in codes, body
    after = client.get(f"/cx/desk/tickets/{valid['id']}").json()['ticket']
    assert after['priority_id'] == before['priority_id']
    # Deleted (recycle-bin) tickets in a batch behave the same way.
    victim = _new_ticket(client, customer_id, title='Binned')
    assert client.post(f"/cx/desk/tickets/{victim['id']}/delete", headers=WRITE, json={}).status_code == 200
    response = client.post('/cx/desk/tickets/bulk', headers=WRITE,
                           json={'ticket_ids': [valid['id'], victim['id']], 'priority_id': 3})
    body = response.json()
    assert body['updated'] == [] and body['all_or_nothing'] is True, body
    assert client.get(f"/cx/desk/tickets/{valid['id']}").json()['ticket']['priority_id'] == before['priority_id']


# ------------------------------------------------------------------ A2-C-3

def _token(client, scopes):
    made = client.post('/cx/desk/me/api-tokens', headers=WRITE,
                       json={'name': 'Scope probe', 'scopes': scopes})
    assert made.status_code == 200, made.text
    return {'Authorization': f"Token token={made.json()['token']}"}


def test_write_token_cannot_administer_users(desk):
    client, portal, sessions, customer_id = desk  # client is the administrator
    outside = TestClient(client.app, base_url=ORIGIN)
    write = _token(client, ['read', 'write'])
    # Creating any user, deactivating one, and changing roles/departments
    # are staff administration: admin scope required, write is not enough.
    created = outside.post('/cx/api/v1/users', headers=write,
                           json={'firstname': 'Made', 'email': 'made@example.invalid'})
    assert created.status_code == 403, created.text
    deactivated = outside.put(f'/cx/api/v1/users/{customer_id}', headers=write, json={'active': False})
    assert deactivated.status_code == 403, deactivated.text
    roles = outside.put(f'/cx/api/v1/users/{customer_id}', headers=write, json={'role_ids': [2]})
    assert roles.status_code == 403, roles.text
    deleted = outside.delete(f'/cx/api/v1/users/{customer_id}', headers=write)
    assert deleted.status_code == 403, deleted.text
    with sessions() as db:
        assert db.get(CoreUser, customer_id).active is True
        assert db.scalars(select(CoreUser).where(CoreUser.email == 'made@example.invalid')).first() is None
    # Ordinary write work still works with the same token.
    ticket = outside.post('/cx/api/v1/tickets', headers=write,
                          json={'title': 'Via write token', 'group_id': 1, 'customer_id': customer_id,
                                'article': {'type': 'note', 'internal': True, 'body': 'hello'}})
    assert ticket.status_code in (200, 201), ticket.text
    # An admin-scope token (only an administrator can mint one) can do it.
    admin = _token(client, ['read', 'write', 'admin'])
    created = outside.post('/cx/api/v1/users', headers=admin,
                           json={'firstname': 'Made', 'email': 'made@example.invalid'})
    assert created.status_code == 201, created.text
    made_id = created.json()['id']
    deactivated = outside.put(f'/cx/api/v1/users/{made_id}', headers=admin, json={'active': False})
    assert deactivated.status_code == 200 and deactivated.json()['active'] is False, deactivated.text


def test_write_token_cannot_edit_someone_elses_profile_fields(desk):
    # Sibling hole: a plain profile edit of another person is also user
    # administration when it arrives on a token without admin scope.
    client, portal, sessions, customer_id = desk
    outside = TestClient(client.app, base_url=ORIGIN)
    write = _token(client, ['read', 'write'])
    edited = outside.put(f'/cx/api/v1/users/{customer_id}', headers=write, json={'phone': '+8801000000000'})
    assert edited.status_code == 403, edited.text


# ------------------------------------------------------------- A2-F-2 / F-8

def test_invalid_state_and_priority_are_422_field_errors(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    for field, value in (('state_id', 5), ('state_id', 6), ('state_id', 99),
                         ('priority_id', 5), ('priority_id', 99)):
        current = client.get(f"/cx/desk/tickets/{ticket['id']}").json()['ticket']
        response = client.put(f"/cx/desk/tickets/{ticket['id']}", headers=WRITE,
                              json={'updated_at': current['updated_at'], field: value})
        assert response.status_code == 422, (field, value, response.text)
        detail = response.json()['detail']
        assert isinstance(detail, list) and detail[0]['loc'][-1] == field, detail
    # Bulk refuses the same values before writing anything.
    response = client.post('/cx/desk/tickets/bulk', headers=WRITE,
                           json={'ticket_ids': [ticket['id']], 'state_id': 99})
    assert response.status_code == 422, response.text
    response = client.post('/cx/desk/tickets/bulk', headers=WRITE,
                           json={'ticket_ids': [ticket['id']], 'priority_id': 99})
    assert response.status_code == 422, response.text


def test_validation_errors_do_not_leak_internals(desk):
    client, portal, sessions, customer_id = desk
    # Unknown token scope: plain field error, no tuple.index.
    response = client.post('/cx/desk/me/api-tokens', headers=WRITE,
                           json={'name': 'Bad scope', 'scopes': ['read', 'everything']})
    assert response.status_code == 422, response.text
    assert 'tuple' not in response.text and 'index' not in response.text
    assert 'scope' in response.text.lower()
    # secret_ref: named in plain words, not as a raw field name.
    response = client.post('/cx/desk/setup/dev/connections', headers=WRITE, json={
        'group_id': 1, 'name': 'Probe', 'provider': 'probe', 'secret_ref': 'not a secret name!'})
    assert response.status_code == 422, response.text
    assert 'secret_ref' not in response.text, response.text
    # Workstation round-trip: what GET returns can be PUT back (no
    # "Agent id: Extra inputs are not permitted").
    current = client.get('/cx/desk/setup/personal/workstation', params={'group_id': 1})
    assert current.status_code == 200, current.text
    saved = client.put('/cx/desk/setup/personal/workstation', headers=WRITE,
                       json={**current.json(), 'group_id': 1})
    assert saved.status_code == 200, saved.text
    assert 'Agent id' not in saved.text


# ------------------------------------------------------------------ A2-F-5

def test_customer_export_is_scoped_to_the_managers_departments(desk):
    client, portal, sessions, customer_id = desk  # admin; customer has no ticket yet
    with sessions() as db:
        billing = CoreGroup(name='Billing', active=True, email_address='')
        db.add(billing)
        db.flush()
        billing_id = billing.id
        db.commit()
    outsider_id = _person(sessions, 'outsider@example.invalid', [4], {billing_id: 'full'})
    outsider = _client(client.app, None, sessions, outsider_id)
    # A customer with a ticket only in Support (group 1) is not the
    # Billing-only lead's to bulk-export.
    support_only = client.post('/cx/desk/customers', headers=WRITE, json={
        'request_id': _rid(), 'firstname': 'Support', 'lastname': 'Only',
        'email': 'support-only@example.invalid', 'phone': ''})
    assert support_only.status_code == 200, support_only.text
    _new_ticket(client, support_only.json()['customer']['id'], title='Support ticket')
    # A customer with a Billing ticket is in scope for the outsider.
    billing_customer = client.post('/cx/desk/customers', headers=WRITE, json={
        'request_id': _rid(), 'firstname': 'Billing', 'lastname': 'Customer',
        'email': 'billing-customer@example.invalid', 'phone': ''})
    assert billing_customer.status_code == 200, billing_customer.text
    with sessions() as db:
        db.add(CoreTicket(number='99002', title='Billing question', group_id=billing_id, owner_id=1,
                          customer_id=billing_customer.json()['customer']['id'], state='open',
                          priority=2, channel='email', fields={}, search_text='billing'))
        db.commit()
    exported = outsider.get('/cx/desk/customer-directory/export?format=json')
    assert exported.status_code == 200, exported.text
    emails = {row['email'] for row in exported.json()['items']}
    assert emails == {'billing-customer@example.invalid'}, emails
    # The administrator still exports the whole directory.
    everything = client.get('/cx/desk/customer-directory/export?format=json')
    assert everything.status_code == 200, everything.text
    all_emails = {row['email'] for row in everything.json()['items']}
    assert {'support-only@example.invalid', 'billing-customer@example.invalid'} <= all_emails
