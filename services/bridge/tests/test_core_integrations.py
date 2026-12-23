"""Round 2.9: outgoing webhooks sent from the job table, and personal API tokens usable over HTTP."""
import hashlib
import hmac
import json
import socket
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge import webhooks_out
from priyo_bridge.core.models import CoreJob
from priyo_bridge.db import WorkspaceRecord

from test_core_accounts import ORIGIN, WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent, _put, _tick
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401  (fixtures)


@pytest.fixture
def receiver(monkeypatch):
    """A fake receiving system: records requests and answers what the test says."""
    calls, answers = [], []

    def handle(request):
        calls.append(request)
        answer = answers.pop(0) if answers else 200
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, json={})
    monkeypatch.setattr(webhooks_out, 'http_transport', httpx.MockTransport(handle))
    monkeypatch.setattr(webhooks_out, 'resolve', lambda host, port, proto=0: [(socket.AF_INET, 1, 6, '', ('93.184.216.34', port))])
    return calls, answers


def _switch(client, key, value):
    assert client.put(f'/cx/core/config/{key}', json={'value': value}, headers=WRITE).status_code == 200


def _subscribe(client, events=('ticket.created', 'comment.added', 'ticket.closed'), **extra):
    created = client.post('/cx/desk/setup/dev/webhooks/subscriptions', headers=WRITE,
                          json={'group_id': 1, 'name': 'Billing system', 'url': 'https://hooks.example.com/priyo', 'events': list(events)} | extra)
    assert created.status_code == 201, created.text
    return created.json()


def _send(client):
    return webhooks_out.send_due(client.app.state.sessions, 'k' * 40)


def _log(client, sub_id):
    return client.get(f'/cx/desk/setup/dev/webhooks/subscriptions/{sub_id}/deliveries?group_id=1').json()['items']


def test_webhooks_are_queued_once_signed_and_sent_only_when_switched_on(desk, receiver):
    client, portal, sessions, customer_id = desk
    calls, answers = receiver
    sub = _subscribe(client)
    secret = sub['signing_secret']
    assert secret.startswith('whsec_') and 'signing_secret_enc' not in sub['data'] and sub['data']['has_secret']
    listed = client.get('/cx/desk/setup/dev/webhooks/subscriptions?group_id=1').json()
    assert listed['switched_on'] is False and 'signing_secret_enc' not in json.dumps(listed) and secret not in json.dumps(listed)
    _tick(client)
    _new_ticket(client, customer_id)  # switched off: nothing queued
    _tick(client)
    assert _log(client, sub['id']) == [] and _send(client)['sent'] == 0
    test = client.post(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}/test", json={'group_id': 1}, headers=WRITE).json()
    assert test['test'] == 'refused' and 'switched off' in test['note']

    _switch(client, 'webhooks_enabled', True)
    ticket = _new_ticket(client, customer_id, title='Second')
    _tick(client)
    _tick(client)  # a repeated tick queues nothing new
    assert sorted(d['event'] for d in _log(client, sub['id'])) == ['ticket.created']  # the first message is a private note
    assert _send(client)['sent'] == 1
    [request] = calls
    body = request.content
    stamp = request.headers['x-priyo-timestamp']
    expected = 'sha256=' + hmac.new(secret.encode(), f'{stamp}.'.encode() + body, hashlib.sha256).hexdigest()
    assert request.headers['x-priyo-signature'] == expected and request.headers['x-priyo-event'] == 'ticket.created'
    sent = json.loads(body)
    assert sent['ticket']['id'] == ticket['id'] and sent['id'] == request.headers['x-priyo-delivery']
    assert [d['status'] for d in _log(client, sub['id'])] == ['sent']
    # A public reply: comment.added, without the text unless asked for.
    reply = client.post(f"/cx/desk/tickets/{ticket['id']}/messages", headers=WRITE,
                        json={'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Private thought'})
    assert reply.status_code == 200
    _tick(client)
    assert _send(client)['sent'] == 0  # a private note is never sent
    answer = portal.post(f"/cx/portal/tickets/{ticket['id']}/messages", json={'request_id': str(uuid.uuid4()), 'body': 'Any news?'},
                         headers=WRITE)
    assert answer.status_code in (200, 201), answer.text
    _tick(client)
    assert _send(client)['sent'] == 1
    added = json.loads(calls[-1].content)
    assert added['event'] == 'comment.added' and added['message']['from'] == 'customer' and 'text' not in added['message']
    with sessions() as db:
        assert db.scalars(select(CoreJob)).all() == []


def test_retries_only_when_nothing_arrived_and_never_after_an_unknown_answer(desk, receiver):
    client, portal, sessions, customer_id = desk
    calls, answers = receiver
    _switch(client, 'webhooks_enabled', True)
    sub = _subscribe(client)
    _tick(client)
    _new_ticket(client, customer_id)
    _tick(client)
    answers.extend([httpx.ConnectError('refused'), 503])
    assert _send(client)['retry'] == 1
    with sessions() as db:  # make the retry due now
        for job in db.scalars(select(CoreJob)):
            job.run_at = job.run_at.replace(year=2000)
        db.commit()
    assert _send(client)['retry'] == 1  # 503: the receiver answered and said try again
    with sessions() as db:
        for job in db.scalars(select(CoreJob)):
            job.run_at = job.run_at.replace(year=2000)
        db.commit()
    answers.append(httpx.ReadTimeout('no answer'))
    assert _send(client)['uncertain'] == 1
    [delivery] = _log(client, sub['id'])
    assert delivery['status'] == 'uncertain' and delivery['attempts'] == 3
    with sessions() as db:
        assert db.scalars(select(CoreJob)).all() == []  # not retried automatically
    assert _send(client) == {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}
    again = client.post(f"/cx/desk/setup/dev/webhooks/deliveries/{delivery['id']}/resend", json={'group_id': 1}, headers=WRITE)
    assert again.status_code == 200
    assert _send(client)['sent'] == 1
    assert calls[-1].headers['x-priyo-delivery'] == delivery['id']  # same id: the receiver can drop the duplicate
    assert client.post(f"/cx/desk/setup/dev/webhooks/deliveries/{delivery['id']}/resend", json={'group_id': 1},
                       headers=WRITE).status_code == 409


def test_private_addresses_bad_answers_ping_and_new_secret(desk, receiver, monkeypatch):
    client, portal, sessions, customer_id = desk
    calls, answers = receiver
    _switch(client, 'webhooks_enabled', True)
    sub = _subscribe(client, include_text=True)
    ping = client.post(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}/test", json={'group_id': 1}, headers=WRITE).json()
    assert ping['test'] == 'queued' and ping['delivered'] is False
    answers.append(404)
    assert _send(client)['failed'] == 1
    assert _log(client, sub['id'])[0]['error'] == 'http_404'
    monkeypatch.setattr(webhooks_out, 'resolve', lambda host, port, proto=0: [(socket.AF_INET, 1, 6, '', ('10.0.0.5', port))])
    client.post(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}/test", json={'group_id': 1}, headers=WRITE)
    before = len(calls)
    assert _send(client)['failed'] == 1 and len(calls) == before
    assert _log(client, sub['id'])[0]['error'] == 'private_address'
    renewed = client.post(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}/secret", json={'group_id': 1}, headers=WRITE).json()
    assert renewed['signing_secret'] != sub['signing_secret']
    # switched off subscription: its queued deliveries fail instead of being sent
    edit = client.put(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}", headers=WRITE,
                      json={'group_id': 1, 'name': 'Billing system', 'url': 'https://hooks.example.com/priyo', 'events': ['ticket.created'],
                            'active': False})
    assert edit.status_code == 200 and edit.json()['data']['active'] is False and edit.json()['data']['has_secret']
    assert client.post(f"/cx/desk/setup/dev/webhooks/subscriptions/{sub['id']}/test", json={'group_id': 1},
                       headers=WRITE).json()['test'] == 'refused'
    with sessions() as db:
        assert db.get(WorkspaceRecord, sub['id']).data['signing_secret_enc'] not in json.dumps(edit.json())


def test_api_tokens_are_shown_once_work_over_http_and_can_be_revoked(desk):
    client, portal, sessions, customer_id = desk
    made = client.post('/cx/desk/me/api-tokens', json={'name': 'Billing sync'}, headers=WRITE)
    assert made.status_code == 200, made.text
    token = made.json()['token']
    listed = client.get('/cx/desk/me/api-tokens').json()
    assert [t['name'] for t in listed['items']] == ['Billing sync'] and token not in json.dumps(listed)
    assert 'in-process' not in json.dumps(listed)  # the automation account's token is never listed
    outside = TestClient(client.app, base_url=ORIGIN)
    me = outside.get('/cx/api/v1/users/me', headers={'Authorization': f'Token token={token}'})
    assert me.status_code == 200 and me.json()['email'] == 'admin@priyo.example'
    created = outside.post('/cx/api/v1/tickets', headers={'Authorization': f'Token token={token}'},
                           json={'title': 'From the billing system', 'group_id': 1, 'customer_id': customer_id,
                                 'article': {'type': 'note', 'internal': True, 'body': 'Created by API'}})
    assert created.status_code in (200, 201), created.text
    # the session cookie alone never works here
    assert client.get('/cx/api/v1/users/me').status_code == 401
    assert outside.get('/cx/api/v1/users/me', headers={'Authorization': 'Token token=wrong'}).status_code == 401
    # another agent cannot see or revoke it; the admin can see theirs
    rafi_id, rafi = _agent(client, sessions)
    with sessions() as db:  # a plain agent, not an administrator
        from priyo_bridge.core.models import CoreUserRole
        from priyo_bridge.core.reference import ROLE_ADMIN
        db.delete(db.get(CoreUserRole, (rafi_id, ROLE_ADMIN)))
        db.commit()
    mine = rafi.get('/cx/desk/me/api-tokens').json()
    assert mine['items'] == [] and mine['others'] == [] and mine['can_manage_all'] is False
    assert rafi.post(f"/cx/desk/me/api-tokens/{listed['items'][0]['id']}/revoke", json={}, headers=WRITE).status_code == 404
    rafi.post('/cx/desk/me/api-tokens', json={'name': 'Rafi script'}, headers=WRITE)
    assert [t['name'] for t in client.get('/cx/desk/me/api-tokens').json()['others']] == ['Rafi script']
    assert client.post(f"/cx/desk/me/api-tokens/{listed['items'][0]['id']}/revoke", json={}, headers=WRITE).status_code == 200
    assert outside.get('/cx/api/v1/users/me', headers={'Authorization': f'Token token={token}'}).status_code == 401


# ------------------------------------------------------------------ round 2.9 part 3: the other events

def test_resolved_is_a_close_by_staff_and_not_by_the_customer():
    from types import SimpleNamespace as NS
    ticket = NS(customer_id=7)
    closed_by = lambda actor: webhooks_out.event_names(NS(action='state', new_value='closed', actor_id=actor), ticket)  # noqa: E731
    assert closed_by(3) == ['ticket.resolved', 'ticket.closed', 'ticket.updated']
    assert closed_by(None) == ['ticket.resolved', 'ticket.closed', 'ticket.updated']  # pending close timer
    assert closed_by(7) == ['ticket.closed', 'ticket.updated']
    assert webhooks_out.event_names(NS(action='state', new_value='open', actor_id=3), ticket) == ['ticket.updated']


def test_agent_resolving_a_ticket_sends_ticket_resolved(desk, receiver):
    client, portal, sessions, customer_id = desk
    sub = _subscribe(client, events=('ticket.resolved',))
    _switch(client, 'webhooks_enabled', True)
    ticket = _new_ticket(client, customer_id)
    _tick(client)
    closed = _put(client, ticket['id'], state_id=4)
    assert closed.status_code == 200, closed.text
    _tick(client)
    assert [d['event'] for d in _log(client, sub['id'])] == ['ticket.resolved']


def test_new_customers_are_sent_once_with_details_only_when_asked(desk, receiver):
    client, portal, sessions, customer_id = desk
    plain = _subscribe(client, events=('customer.created',))
    detailed = _subscribe(client, events=('customer.created',), include_text=True, name='CRM')
    assert webhooks_out.enqueue_new_customers(sessions) == 0  # switched off: starts from now
    _switch(client, 'webhooks_enabled', True)
    made = client.post('/cx/desk/customers', headers=WRITE, json={'request_id': str(uuid.uuid4()), 'firstname': 'Karim',
                                                                  'lastname': 'Uddin', 'email': 'karim@example.invalid', 'phone': ''})
    assert made.status_code == 200, made.text
    _agent(client, sessions)  # staff are not customers
    assert webhooks_out.enqueue_new_customers(sessions) == 2
    assert webhooks_out.enqueue_new_customers(sessions) == 0  # never twice
    assert _send(client)['sent'] == 2
    with sessions() as db:
        bodies = {r.data['subscription_id']: json.loads(r.data['body'])
                  for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == webhooks_out.DELIVERY))}
    assert bodies[detailed['id']]['customer']['email'] == 'karim@example.invalid'
    assert 'email' not in bodies[plain['id']]['customer'] and bodies[plain['id']]['customer']['id'] == made.json()['customer']['id']


def test_sla_breach_and_published_article_are_queued_per_department(desk, receiver):
    client, portal, sessions, customer_id = desk
    sub = _subscribe(client, events=('sla.breached', 'article.published'))
    ticket = _new_ticket(client, customer_id)
    action = {'ticket_id': ticket['id'], 'group_id': 1, 'clock': 'first_response', 'deadline': '2026-12-21T10:00:00Z',
              'target_minutes': 60, 'elapsed_minutes': 75, 'policy_id': 'p1', 'policy_name': 'Standard'}
    with sessions() as db:
        assert webhooks_out.enqueue_sla_breach(db, 'esc1', action, '2026-12-21T10:15:00Z') == 0  # switched off
    _switch(client, 'webhooks_enabled', True)
    with sessions() as db:
        assert webhooks_out.enqueue_sla_breach(db, 'esc1', action, '2026-12-21T10:15:00Z') == 1
        assert webhooks_out.enqueue_sla_breach(db, 'esc1', action, '2026-12-21T10:15:00Z') == 0
        assert webhooks_out.enqueue_sla_breach(db, 'esc2', {**action, 'group_id': 99}, 'x') == 0  # other department
        draft = WorkspaceRecord(id='kd1', kind='knowledge_drafts', group_id=1, ticket_id=None, author_id=1,
                                data={'audience': 'public', 'published_at': '2026-12-21T09:00:00Z',
                                      'translations': [{'locale': 'en', 'title': 'Resetting your PIN', 'body': 'Long text'}]})
        db.add(draft)
        db.flush()
        assert webhooks_out.enqueue_article_published(db, draft, 42) == 1
        db.commit()
    assert _send(client)['sent'] == 2
    by_event = {json.loads(r.content)['event']: json.loads(r.content) for r in receiver[0]}
    assert by_event['sla.breached']['sla']['clock'] == 'first_response' and by_event['sla.breached']['ticket']['id'] == ticket['id']
    assert by_event['article.published']['article'] == {'id': 42, 'draft_id': 'kd1', 'audience': 'public', 'titles': {'en': 'Resetting your PIN'},
                                                        'group_id': 1, 'published_at': '2026-12-21T09:00:00Z'}
    assert 'Long text' not in json.dumps(by_event)


def test_api_tokens_are_rate_limited_per_minute(desk):
    from priyo_bridge import api_tokens
    client, portal, sessions, customer_id = desk
    api_tokens._calls.clear()
    _switch(client, 'api_requests_per_minute', 3)
    token = client.post('/cx/desk/me/api-tokens', json={'name': 'Busy script'}, headers=WRITE).json()['token']
    outside = TestClient(client.app, base_url=ORIGIN)
    auth = {'Authorization': f'Token token={token}'}
    answers = [outside.get('/cx/api/v1/users/me', headers=auth) for _ in range(4)]
    assert [a.status_code for a in answers] == [200, 200, 200, 429]
    assert [a.headers.get('x-ratelimit-remaining') for a in answers[:3]] == ['2', '1', '0']
    assert int(answers[3].headers['retry-after']) >= 1 and 'More than 3 requests' in answers[3].json()['detail']
    # a sliding minute: the window empties again
    assert api_tokens._over_limit('k', 1, now=0.0)[0] is False and api_tokens._over_limit('k', 1, now=30.0)[0] is True
    assert api_tokens._over_limit('k', 1, now=60.5)[0] is False
    _switch(client, 'api_requests_per_minute', 0)  # 0 = no limit
    assert outside.get('/cx/api/v1/users/me', headers=auth).status_code == 200
    api_tokens._calls.clear()
