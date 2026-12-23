"""Round 2.9 part 2: the API channel — your own system posts customer messages in and receives agent replies."""
import hashlib
import hmac
import json
import socket
import time
import uuid

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge import webhooks_out
from priyo_bridge.core.models import CoreMessage, CoreOutbox, CoreTicket, CoreUser

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_channels import _fresh_rate_limit, _hook_path, _send, desk  # noqa: F401  (fixtures)

API = {'channel': 'api', 'name': 'Shop app', 'group_id': 1, 'settings': {'callback_url': 'https://shop.example.com/priyo/replies'}}


@pytest.fixture(autouse=True)
def _public_address(monkeypatch):
    monkeypatch.setattr(webhooks_out, 'resolve', lambda host, port, proto=0: [(socket.AF_INET, 1, 6, '', ('93.184.216.34', port))])


def _make(client, body=API, active=True):
    created = client.post('/cx/core/channels', json=body, headers=WRITE)
    assert created.status_code == 201, created.text
    account = created.json()
    if active:
        account = {**client.put(f"/cx/core/channels/{account['id']}", json={'active': True}, headers=WRITE).json(),
                   'generated_secret': account.get('generated_secret')}
    return account


def _post(client, account, payload, secret=None, stamp=None, raw=None):
    raw = raw if raw is not None else json.dumps(payload).encode()
    stamp = str(stamp if stamp is not None else int(time.time()))
    signature = 'sha256=' + hmac.new((secret or account['generated_secret']).encode(), f'{stamp}.'.encode() + raw, hashlib.sha256).hexdigest()
    return client.post(_hook_path(account), content=raw, headers={'X-Priyo-Signature': signature, 'X-Priyo-Timestamp': stamp,
                                                                  'Content-Type': 'application/json'})


def _message(mid='m-1', text='Where is my order?', contact=None):
    return {'contact': contact or {'id': 'cust-42', 'name': 'Rina Akter', 'email': 'rina@example.invalid', 'phone': '+8801711000042'},
            'message': {'id': mid, 'text': text}}


def test_messages_come_in_signed_once_and_join_one_ticket(desk):
    client, sessions, native, provider = desk
    account = _make(client)
    secret = account['generated_secret']
    assert secret.startswith('apisec_') and account['secrets_set'] == {'signing_secret': True}
    assert secret not in json.dumps(client.get('/cx/core/channels').json())  # shown once only
    assert _post(client, account, _message(), secret='wrong').status_code == 401
    assert _post(client, account, _message(), stamp=int(time.time()) - 600).status_code == 401  # too old: no replays
    assert _post(client, account, {'contact': {'name': 'x'}, 'message': {'text': 'no ids'}}).status_code == 422
    first = _post(client, account, _message())
    assert first.status_code == 200 and first.json()['stored'] == 1
    assert _post(client, account, _message()).json()['stored'] == 0  # same message id: kept once
    assert _post(client, account, _message('m-2', 'Order 991')).json()['stored'] == 1
    with sessions() as db:
        [ticket] = db.scalars(select(CoreTicket)).all()
        assert ticket.channel == 'api message' and ticket.title == 'Where is my order?'
        customer = db.get(CoreUser, ticket.customer_id)
        assert customer.email == 'rina@example.invalid' and customer.mobile == '+8801711000042'
        assert [m.body_text for m in db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket.id))] == ['Where is my order?', 'Order 991']
    # the desk lists it under the API source
    listed = client.get('/cx/desk/tickets?view=all&source=api').json()
    assert [t['id'] for t in listed['items']] == [ticket.id]


def test_a_known_customer_is_joined_by_email(desk):
    client, sessions, native, provider = desk
    known = native.post('/api/v1/users', json={'firstname': 'Rina', 'email': 'rina@example.invalid'}).json()
    account = _make(client)
    _post(client, account, _message())
    with sessions() as db:
        assert db.scalars(select(CoreTicket)).one().customer_id == known['id']


def test_replies_go_to_the_callback_signed_and_unknown_answers_are_not_retried(desk):
    client, sessions, native, provider = desk
    account = _make(client)
    _post(client, account, _message())
    ticket_id = client.get('/cx/desk/tickets?view=all&source=api').json()['items'][0]['id']
    detail = client.get(f'/cx/desk/tickets/{ticket_id}').json()
    assert detail['can_reply_channel'] is True and detail['channel_reply']['label'] == 'API channel'
    sent = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                       json={'request_id': str(uuid.uuid4()), 'mode': 'channel', 'body': 'It ships today.', 'content_type': 'text/plain'})
    assert sent.status_code == 200, sent.text
    assert _send(sessions)['sent'] == 1
    [request] = [r for r in provider.requests if r.url.host == 'shop.example.com']
    stamp, raw = request.headers['x-priyo-timestamp'], request.content
    expected = 'sha256=' + hmac.new(account['generated_secret'].encode(), f'{stamp}.'.encode() + raw, hashlib.sha256).hexdigest()
    assert request.headers['x-priyo-signature'] == expected
    body = json.loads(raw)
    assert body['contact']['id'] == 'cust-42' and body['message']['text'] == 'It ships today.' and body['ticket']['id'] == ticket_id
    # a 500 answer: the receiver may have stored it — uncertain, never retried automatically
    provider.answers.append(httpx.Response(500))
    client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                json={'request_id': str(uuid.uuid4()), 'mode': 'channel', 'body': 'Second', 'content_type': 'text/plain'})
    assert _send(sessions)['uncertain'] == 1
    assert _send(sessions) == {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}


def test_no_callback_means_no_replies_and_switched_off_keeps_nothing(desk):
    client, sessions, native, provider = desk
    account = _make(client, {**API, 'settings': {}})
    check = client.post(f"/cx/core/channels/{account['id']}/check", json={}, headers=WRITE).json()
    assert check['ok'] is True and check['code'] == 'receive_only'
    _post(client, account, _message())
    ticket_id = client.get('/cx/desk/tickets?view=all&source=api').json()['items'][0]['id']
    detail = client.get(f'/cx/desk/tickets/{ticket_id}').json()
    assert detail['can_reply_channel'] is False and 'no callback address' in detail['channel_reply']['problem']
    refused = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                          json={'request_id': str(uuid.uuid4()), 'mode': 'channel', 'body': 'Hi', 'content_type': 'text/plain'})
    assert refused.status_code in (409, 422)
    with sessions() as db:
        assert db.scalars(select(CoreOutbox).where(CoreOutbox.channel == 'api')).all() == []
    client.put(f"/cx/core/channels/{account['id']}", json={'active': False}, headers=WRITE)
    off = _post(client, account, _message('m-9'))
    assert off.status_code == 409 and 'switched off' in off.json()['detail']


def test_private_callback_addresses_are_refused(desk, monkeypatch):
    client, sessions, native, provider = desk
    monkeypatch.setattr(webhooks_out, 'resolve', lambda host, port, proto=0: [(socket.AF_INET, 1, 6, '', ('127.0.0.1', port))])
    account = _make(client)
    check = client.post(f"/cx/core/channels/{account['id']}/check", json={}, headers=WRITE).json()
    assert check['ok'] is False and check['code'] == 'private_address'
    _post(client, account, _message())
    ticket_id = client.get('/cx/desk/tickets?view=all&source=api').json()['items'][0]['id']
    client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                json={'request_id': str(uuid.uuid4()), 'mode': 'channel', 'body': 'Hi', 'content_type': 'text/plain'})
    assert _send(sessions)['failed'] == 1
    assert not [r for r in provider.requests if r.url.host == 'shop.example.com']
