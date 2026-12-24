"""Messenger channels of the local core (WhatsApp, Messenger, Instagram, Telegram), on a fake provider (no network).

Covers: everything is configured in Setup (nothing in code or the environment), secrets are encrypted
and never returned, a connection cannot be switched on half-configured, webhooks are accepted only
with a valid provider signature, messages are stored once and filed into tickets, replies are queued
(not sent) and sent by the worker, an ambiguous send is uncertain and never retried, and delivery
receipts only move forwards.
"""
import hashlib
import hmac
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.core import channels as ch
from priyo_bridge.core import config as tunables
from priyo_bridge.core.models import (CoreAttachment, CoreChannelAccount, CoreChannelContact, CoreChannelEvent, CoreMessage, CoreOutbox,
                                      CoreTicket, CoreUser)
from priyo_bridge.core.transport import local_transport
from priyo_bridge.db import utcnow

from priyo_bridge.core import auth as core_auth
from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)

KEY = 'k' * 40
WA = {'channel': 'whatsapp', 'name': 'Priyo WhatsApp', 'group_id': 1,
      'settings': {'phone_number_id': '1111222233', 'business_account_id': '4444555566'},
      'secrets': {'access_token': 'EAAGtest-token', 'app_secret': 'meta-app-secret'}}


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


class Provider:
    """A fake provider: records requests and answers from a queue (default: success)."""

    def __init__(self):
        self.requests, self.answers = [], []

    def __call__(self, request):
        self.requests.append(request)
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        path = request.url.path
        if path.endswith('/messages'):
            if 'graph' in request.url.host:
                body = json.loads(request.content)
                if 'messaging_product' in body:
                    return httpx.Response(200, json={'messages': [{'id': 'wamid.OUT' + str(len(self.requests))}]})
                return httpx.Response(200, json={'recipient_id': body['recipient']['id'], 'message_id': 'm_OUT' + str(len(self.requests))})
        if path.endswith('/sendMessage'):
            return httpx.Response(200, json={'ok': True, 'result': {'message_id': 77}})
        if path.endswith('/setWebhook'):
            return httpx.Response(200, json={'ok': True, 'result': True})
        if path.endswith('/getMe'):
            return httpx.Response(200, json={'ok': True, 'result': {'username': 'priyo_help_bot'}})
        if path.endswith('/getFile'):
            return httpx.Response(200, json={'ok': True, 'result': {'file_path': 'photos/file_1.jpg'}})
        if '/file/bot' in path:
            return httpx.Response(200, content=b'\xff\xd8jpeg', headers={'content-type': 'image/jpeg'})
        if path.endswith('/MEDIA1'):
            return httpx.Response(200, json={'url': 'https://lookaside.fbsbx.example/media1'})
        if 'lookaside' in request.url.host:
            return httpx.Response(200, content=b'%PDF-1.4 test', headers={'content-type': 'application/pdf'})
        if path.endswith('/1111222233'):
            return httpx.Response(200, json={'display_phone_number': '+880 1700-000000', 'verified_name': 'Priyo'})
        return httpx.Response(200, json={'success': True})


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    provider = Provider()
    ch.http_transport = httpx.MockTransport(provider)
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    native = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie})
    yield client, sessions, native, provider
    native.close()
    ch.http_transport = None


def _seed_tests_passed(client, account_id, channel):
    # Wave 2 gate: WhatsApp/Messenger/Instagram switch on only after the
    # inbound + outbound tests pass on their panel card.
    if channel not in ('whatsapp', 'messenger', 'instagram'):
        return
    with client.app.state.sessions() as db:
        row = db.get(CoreChannelAccount, account_id)
        settings = dict(row.settings or {})
        if channel == 'whatsapp':
            settings['wa_tests'] = {'inbound': True, 'outbound': True}
        else:
            settings['connection'] = {**(settings.get('connection') or {}),
                                      'test': {'inbound_at': '2026-12-23T00:00:00Z',
                                               'outbound_at': '2026-12-23T00:00:00Z'}}
        row.settings = settings
        db.commit()


def _connect(client, body=WA, active=True):
    created = client.post('/cx/core/channels', json=body, headers=WRITE)
    assert created.status_code == 201, created.text
    account = created.json()
    if active:
        _seed_tests_passed(client, account['id'], body['channel'])
        switched = client.put(f'/cx/core/channels/{account["id"]}', json={'active': True}, headers=WRITE)
        assert switched.status_code == 200, switched.text
        account = switched.json()
    return account


def _hook_path(account):
    return '/cx/channels/hooks/' + account['webhook_url'].rsplit('/', 1)[1]


def _signed(client, account, payload, secret='meta-app-secret'):
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(_hook_path(account), content=raw, headers={'X-Hub-Signature-256': signature, 'Content-Type': 'application/json'})


def _wa_message(message_id='wamid.IN1', text='My card is blocked', sender='8801711000000', **extra):
    message = {'from': sender, 'id': message_id, 'timestamp': '1765800000', 'type': 'text', 'text': {'body': text}, **extra}
    if 'type' in extra and extra['type'] != 'text':
        message.pop('text')
    return {'object': 'whatsapp_business_account', 'entry': [{'id': '4444555566', 'changes': [{'field': 'messages', 'value': {
        'messaging_product': 'whatsapp', 'metadata': {'phone_number_id': '1111222233'},
        'contacts': [{'wa_id': sender, 'profile': {'name': 'Karim Ahmed'}}], 'messages': [message]}}]}]}


def _wa_status(message_id, status, **extra):
    return {'object': 'whatsapp_business_account', 'entry': [{'id': '4444555566', 'changes': [{'field': 'messages', 'value': {
        'messaging_product': 'whatsapp', 'metadata': {'phone_number_id': '1111222233'},
        'statuses': [{'id': message_id, 'status': status, 'timestamp': '1765800100', 'recipient_id': '8801711000000', **extra}]}}]}]}


def _reply(native, ticket_id, body='We have unblocked your card.', type_='whatsapp message'):
    return native.post('/api/v1/ticket_articles', json={'ticket_id': ticket_id, 'type': type_, 'internal': False, 'sender': 'Agent',
                                                        'body': body})


def _send(sessions):
    return ch.send_due(sessions, KEY)


# ------------------------------------------------------------------ setup

def test_connections_are_configured_in_setup_with_encrypted_secrets(desk):
    client, sessions, _, _ = desk
    listing = client.get('/cx/core/channels').json()
    assert {k['channel'] for k in listing['kinds']} == {'whatsapp', 'messenger', 'instagram', 'telegram', 'api'}
    assert listing['items'] == [] and listing['secret_key_configured'] is True
    whatsapp = next(k for k in listing['kinds'] if k['channel'] == 'whatsapp')
    assert {f['key'] for f in whatsapp['fields'] if f['type'] == 'secret'} == {'access_token', 'app_secret'}

    half = client.post('/cx/core/channels', json={**WA, 'secrets': {}}, headers=WRITE).json()
    assert half['active'] is False and set(half['missing']) == {'Access token', 'App secret'}
    refused = client.put(f'/cx/core/channels/{half["id"]}', json={'active': True}, headers=WRITE)
    assert refused.status_code == 422 and 'inbound test' in refused.json()['detail']  # Wave 2 gate first; card lists missing secrets

    gated = client.put(f'/cx/core/channels/{half["id"]}', json={'secrets': WA['secrets'], 'active': True}, headers=WRITE)
    assert gated.status_code == 422 and 'inbound test' in gated.json()['detail']  # Wave 2 test gate
    _seed_tests_passed(client, half['id'], 'whatsapp')
    account = client.put(f'/cx/core/channels/{half["id"]}', json={'secrets': WA['secrets'], 'active': True}, headers=WRITE).json()
    assert account['active'] is True and account['secrets_set'] == {'access_token': True, 'app_secret': True}
    text = json.dumps(account)
    assert 'EAAGtest-token' not in text and 'meta-app-secret' not in text
    with sessions() as db:
        stored = db.get(CoreChannelAccount, account['id'])
        assert b'EAAGtest' not in stored.secret and ch.read_secrets(stored, KEY)['access_token'] == 'EAAGtest-token'
    kept = client.put(f'/cx/core/channels/{account["id"]}', json={'secrets': {'access_token': ''}, 'name': 'WhatsApp BD'}, headers=WRITE)
    assert kept.json()['secrets_set']['access_token'] is True and kept.json()['name'] == 'WhatsApp BD'  # blank keeps the secret

    bad = client.put(f'/cx/core/channels/{account["id"]}', json={'settings': {'phone_number_id': '+880 17'}}, headers=WRITE)
    assert bad.status_code == 422
    assert client.post('/cx/core/channels', json={**WA, 'settings': {'unknown': 'x'}}, headers=WRITE).status_code == 422

    check = client.post(f'/cx/core/channels/{account["id"]}/check', json={}, headers=WRITE).json()
    assert check['ok'] is True and '+880' in check['detail']


def test_meta_webhook_verification_and_signature(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    path = _hook_path(account)
    ok = client.get(path, params={'hub.mode': 'subscribe', 'hub.verify_token': account['verify_token'], 'hub.challenge': 'c123'})
    assert ok.status_code == 200 and ok.text == 'c123'
    assert client.get(path, params={'hub.mode': 'subscribe', 'hub.verify_token': 'wrong', 'hub.challenge': 'c'}).status_code == 403
    assert client.get('/cx/channels/hooks/nope').status_code == 404
    assert _signed(client, account, _wa_message(), secret='not-the-secret').status_code == 401
    assert client.post(path, content=b'{}').status_code == 401
    with sessions() as db:
        assert db.scalar(select(CoreChannelEvent.id)) is None


# ------------------------------------------------------------------ inbound

def test_whatsapp_message_opens_a_ticket_once_and_follow_ups_join_it(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    first = _signed(client, account, _wa_message())
    assert first.status_code == 200 and first.json()['stored'] == 1
    again = _signed(client, account, _wa_message())  # Meta redelivers
    assert again.json()['stored'] == 0
    _signed(client, account, _wa_message('wamid.IN2', 'Still blocked'))
    with sessions() as db:
        tickets = list(db.scalars(select(CoreTicket)))
        assert len(tickets) == 1 and tickets[0].channel == 'whatsapp message' and tickets[0].title == 'My card is blocked'
        assert tickets[0].group_id == 1 and tickets[0].state == 'new'
        messages = list(db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == tickets[0].id).order_by(CoreMessage.id)))
        assert [m.body for m in messages] == ['My card is blocked', 'Still blocked'] and messages[0].kind == 'customer'
        customer = db.get(CoreUser, tickets[0].customer_id)
        assert (customer.firstname, customer.lastname, customer.mobile, customer.email) == ('Karim', 'Ahmed', '+8801711000000', None)
        assert db.scalar(select(CoreChannelContact)).last_inbound_at is not None


def test_closed_conversation_opens_a_new_ticket_or_reopens_by_setting(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    with sessions() as db:
        db.scalar(select(CoreTicket)).state = 'closed'
        db.commit()
    _signed(client, account, _wa_message('wamid.IN2', 'New problem'))
    with sessions() as db:
        assert db.scalar(select(CoreTicket).order_by(CoreTicket.id.desc())).title == 'New problem'
        db.scalar(select(CoreTicket).order_by(CoreTicket.id.desc())).state = 'closed'
        tunables.put(db, 'messenger_new_ticket_after_close', False)
        db.commit()
    _signed(client, account, _wa_message('wamid.IN3', 'Hello again'))
    with sessions() as db:
        tickets = list(db.scalars(select(CoreTicket).order_by(CoreTicket.id)))
        assert len(tickets) == 2 and tickets[1].state == 'open'


def test_media_is_downloaded_with_the_token(desk):
    client, sessions, _, provider = desk
    account = _connect(client)
    payload = _wa_message('wamid.DOC', type='document', document={'id': 'MEDIA1', 'mime_type': 'application/pdf',
                                                                   'filename': 'statement.pdf', 'caption': 'My statement'})
    _signed(client, account, payload)
    with sessions() as db:
        message = db.scalar(select(CoreMessage))
        attachment = db.scalar(select(CoreAttachment))
        assert message.body == 'My statement' and attachment.filename == 'statement.pdf' and attachment.scan_state == 'pending'
    media_calls = [r for r in provider.requests if 'MEDIA1' in r.url.path or 'lookaside' in r.url.host]
    assert len(media_calls) == 2 and all(r.headers['authorization'] == 'Bearer EAAGtest-token' for r in media_calls)


def test_switched_off_connection_keeps_nothing(desk):
    client, sessions, _, _ = desk
    account = _connect(client, active=False)
    response = _signed(client, account, _wa_message())
    assert response.status_code == 200 and response.json()['stored'] == 0
    with sessions() as db:
        assert db.scalar(select(CoreChannelEvent.id)) is None


# ------------------------------------------------------------------ outbound

def test_reply_is_queued_then_sent_and_receipts_move_forwards(desk):
    client, sessions, native, provider = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    response = _reply(native, 1)
    assert response.status_code == 201, response.text
    with sessions() as db:
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp'))
        assert (row.state, row.recipient) == ('queued', '8801711000000')
        assert db.get(CoreMessage, row.message_id).delivery == 'queued'
    assert not [r for r in provider.requests if r.url.path.endswith('/messages')]  # nothing sent inside the request
    assert _send(sessions) == {'sent': 1, 'retry': 0, 'failed': 0, 'uncertain': 0}
    sent = [r for r in provider.requests if r.url.path.endswith('/1111222233/messages')]
    assert len(sent) == 1 and json.loads(sent[0].content)['text']['body'] == 'We have unblocked your card.'
    with sessions() as db:
        message = db.get(CoreMessage, row.message_id)
        provider_id = message.preferences['whatsapp_provider_message_id']
        assert message.delivery == 'sent' and message.preferences['whatsapp_delivery_status'] == 'sent'
    _signed(client, account, _wa_status(provider_id, 'read'))
    _signed(client, account, _wa_status(provider_id, 'delivered'))  # late: must not move backwards
    with sessions() as db:
        assert db.get(CoreMessage, row.message_id).preferences['whatsapp_delivery_status'] == 'read'
    article = native.get(f'/api/v1/ticket_articles/by_ticket/1').json()[-1]
    from priyo_bridge.delivery import channel_delivery
    assert channel_delivery(article)['status'] == 'read'
    assert _send(sessions) == {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}  # sent once only


def test_ambiguous_send_is_uncertain_and_never_retried(desk):
    client, sessions, native, provider = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    _reply(native, 1)
    provider.answers.append(httpx.ReadTimeout('no answer'))
    assert _send(sessions)['uncertain'] == 1
    with sessions() as db:
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp'))
        message = db.get(CoreMessage, row.message_id)
        assert row.state == 'uncertain' and message.delivery == 'uncertain' and 'whatsapp_delivery_status' not in message.preferences
        row.next_attempt_at = utcnow() - timedelta(hours=1)
        db.commit()
    assert _send(sessions) == {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}
    log = client.get('/cx/core/mail/outbox').json()['items']
    assert log[0]['channel'] == 'whatsapp' and log[0]['state'] == 'uncertain'
    decided = client.post(f'/cx/core/mail/outbox/{log[0]["id"]}/decision', json={'decision': 'resend'}, headers=WRITE)
    assert decided.status_code == 200
    assert _send(sessions)['sent'] == 1  # only an operator's decision sends it again


def test_send_failures_retry_only_when_nothing_was_sent(desk):
    client, sessions, native, provider = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    _reply(native, 1)
    provider.answers.append(httpx.ConnectError('refused'))
    assert _send(sessions)['retry'] == 1
    with sessions() as db:
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp'))
        due = row.next_attempt_at if row.next_attempt_at.tzinfo else row.next_attempt_at.replace(tzinfo=utcnow().tzinfo)
        assert row.state == 'queued' and row.last_error == 'connect_failed' and due > utcnow()
        row.next_attempt_at = utcnow()
        db.commit()
    provider.answers.append(httpx.Response(400, json={'error': {'code': 131047, 'message': 'Re-engagement message'}}))
    assert _send(sessions)['failed'] == 1
    with sessions() as db:
        message = db.scalar(select(CoreMessage).where(CoreMessage.kind == 'reply'))
        assert message.delivery == 'failed' and message.preferences['delivery_status_message'] == 'outside_reply_window'


def test_rejected_token_waits_and_marks_the_connection(desk):
    client, sessions, native, provider = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    _reply(native, 1)
    provider.answers.append(httpx.Response(401, json={'error': {'code': 190, 'message': 'expired'}}))
    assert _send(sessions)['retry'] == 1
    assert 'rejected the saved token' in client.get('/cx/core/channels').json()['items'][0]['last_error']


def test_replies_are_refused_outside_the_window_and_when_switched_off(desk):
    client, sessions, native, _ = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    with sessions() as db:
        db.scalar(select(CoreChannelContact)).last_inbound_at = utcnow() - timedelta(hours=25)
        db.commit()
    refused = _reply(native, 1)
    assert refused.status_code == 409 and '24 hours' in refused.json()['error']
    with sessions() as db:
        db.scalar(select(CoreChannelContact)).last_inbound_at = utcnow()
        db.commit()
    client.put(f'/cx/core/channels/{account["id"]}', json={'active': False}, headers=WRITE)
    off = _reply(native, 1)
    assert off.status_code == 409 and 'switched off' in off.json()['error']
    with sessions() as db:
        assert db.scalar(select(CoreOutbox.id).where(CoreOutbox.channel == 'whatsapp')) is None
    files = native.post('/api/v1/ticket_articles', json={'ticket_id': 1, 'type': 'whatsapp message', 'internal': False, 'sender': 'Agent',
                                                         'body': 'see file', 'attachments': [{'filename': 'a.txt', 'data': 'aGk='}]})
    assert files.status_code == 422
    note = native.post('/api/v1/ticket_articles', json={'ticket_id': 1, 'type': 'note', 'internal': True, 'body': 'internal only'})
    assert note.status_code == 201  # private notes never touch the channel


def test_desk_offers_the_messenger_reply_and_sends_through_it(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    detail = client.get('/cx/desk/tickets/1').json()
    assert detail['can_reply_channel'] is True and detail['channel_reply']['label'] == 'WhatsApp'
    assert detail['channel_reply']['window_ends'] and detail['can_reply_email'] is False
    sent = client.post('/cx/desk/tickets/1/messages', json={'request_id': str(uuid.uuid4()), 'mode': 'channel',
                                                           'body': 'Done', 'content_type': 'text/plain'}, headers=WRITE)
    assert sent.status_code == 200, sent.text
    assert sent.json()['delivery'] == 'queued'
    with sessions() as db:
        assert db.scalar(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp')).state == 'queued'


def test_email_and_messenger_senders_never_take_each_others_rows(desk):
    client, sessions, native, _ = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    _reply(native, 1)
    from priyo_bridge.core import mail as core_mail
    assert core_mail.send_due(sessions, KEY, connect=lambda *a: pytest.fail('email sender took a messenger row'))['sent'] == 0
    with sessions() as db:
        db.add(CoreOutbox(request_id='x', message_id=None, purpose='notification', recipient='a@example.invalid',
                          payload={'subject': 's', 'body': 'b'}, state='queued'))
        db.commit()
    assert _send(sessions)['sent'] == 1  # the WhatsApp reply only
    with sessions() as db:
        assert db.scalar(select(CoreOutbox).where(CoreOutbox.request_id == 'x')).state == 'queued'


# ------------------------------------------------------------------ Messenger, Instagram, Telegram

def test_messenger_ignores_echoes_and_replies_with_the_page_token(desk):
    client, sessions, native, provider = desk
    account = _connect(client, {'channel': 'messenger', 'name': 'Priyo Page', 'group_id': 1, 'settings': {'page_id': '9090'},
                                'secrets': {'page_access_token': 'PAGE-TOKEN', 'app_secret': 'meta-app-secret'}})
    payload = {'object': 'page', 'entry': [{'id': '9090', 'messaging': [
        {'sender': {'id': '5150'}, 'recipient': {'id': '9090'}, 'timestamp': 1765800000000, 'message': {'mid': 'm_1', 'text': 'Hi'}},
        {'sender': {'id': '9090'}, 'recipient': {'id': '5150'}, 'timestamp': 1765800000001,
         'message': {'mid': 'm_2', 'text': 'echo', 'is_echo': True}}]}]}
    assert _signed(client, account, payload).json()['stored'] == 1
    assert _reply(native, 1, 'Hello!', 'facebook direct-message').status_code == 201
    assert _send(sessions)['sent'] == 1
    request = [r for r in provider.requests if r.url.path.endswith('/me/messages')][0]
    assert request.headers['authorization'] == 'Bearer PAGE-TOKEN'
    assert json.loads(request.content) == {'recipient': {'id': '5150'}, 'message': {'text': 'Hello!'}, 'messaging_type': 'RESPONSE'}


def test_instagram_message_and_reply(desk):
    client, sessions, native, provider = desk
    account = _connect(client, {'channel': 'instagram', 'name': 'Priyo IG', 'group_id': 1,
                                'settings': {'instagram_account_id': '1784', 'page_id': '9090'},
                                'secrets': {'page_access_token': 'PAGE-TOKEN', 'app_secret': 'meta-app-secret'}})
    payload = {'object': 'instagram', 'entry': [{'id': '1784', 'messaging': [
        {'sender': {'id': '6262'}, 'recipient': {'id': '1784'}, 'timestamp': 1765800000000, 'message': {'mid': 'ig_1', 'text': 'Price?'}}]}]}
    assert _signed(client, account, payload).json()['stored'] == 1
    assert _reply(native, 1, 'Here it is', 'instagram direct-message').status_code == 201
    assert _send(sessions)['sent'] == 1
    assert [r for r in provider.requests if r.url.path.endswith('/9090/messages')]


def test_telegram_register_webhook_and_private_chats_only(desk):
    client, sessions, native, provider = desk
    account = _connect(client, {'channel': 'telegram', 'name': 'Priyo bot', 'group_id': 1, 'settings': {},
                                'secrets': {'bot_token': '123456:ABCdef'}})
    with sessions() as db:
        row = db.get(CoreChannelAccount, account['id'])
        steps = ch.register_webhook(db, row, KEY, 'https://cx.example/priyo/cx/channels/hooks/' + row.webhook_key)
        db.commit()
        secret = ch.read_secrets(row, KEY)['webhook_secret']
    assert steps == [{'step': 'Tell Telegram the webhook address', 'ok': True, 'detail': ''}]
    registered = json.loads([r for r in provider.requests if r.url.path.endswith('/setWebhook')][0].content)
    assert registered['secret_token'] == secret and registered['url'].endswith(account['webhook_url'].rsplit('/', 1)[1])
    path = _hook_path(account)
    private = {'update_id': 1, 'message': {'message_id': 5, 'date': 1765800000, 'chat': {'id': 4242, 'type': 'private'},
                                           'from': {'id': 4242, 'first_name': 'Sumi', 'username': 'sumi'}, 'text': 'Need help'}}
    group = {'update_id': 2, 'message': {'message_id': 6, 'date': 1765800000, 'chat': {'id': -100, 'type': 'group'},
                                         'from': {'id': 1}, 'text': 'spam'}}
    assert client.post(path, json=private, headers={'X-Telegram-Bot-Api-Secret-Token': 'wrong'}).status_code == 401
    assert client.post(path, json=private, headers={'X-Telegram-Bot-Api-Secret-Token': secret}).json()['stored'] == 1
    assert client.post(path, json=group, headers={'X-Telegram-Bot-Api-Secret-Token': secret}).json()['stored'] == 0
    assert _reply(native, 1, 'On it', 'telegram personal-message').status_code == 201
    assert _send(sessions)['sent'] == 1
    sent = [r for r in provider.requests if r.url.path.endswith('/sendMessage')][0]
    assert '/bot123456:ABCdef/' in sent.url.path and json.loads(sent.content) == {'chat_id': '4242', 'text': 'On it'}


def test_webhook_registration_needs_https(desk):
    client, _, _, _ = desk
    account = _connect(client, {'channel': 'telegram', 'name': 'Priyo bot', 'group_id': 1, 'settings': {},
                                'secrets': {'bot_token': '123456:ABCdef'}})
    result = client.post(f'/cx/core/channels/{account["id"]}/register-webhook', json={}, headers=WRITE).json()
    assert result['ok'] is False and 'https' in result['steps'][0]['detail']


# ------------------------------------------------------------------ settings

def test_tunable_settings_are_validated_and_used(desk):
    client, sessions, _, _ = desk
    items = {i['key']: i for i in client.get('/cx/core/config').json()['items']}
    assert items['delivery_max_attempts']['value'] == 5 and items['meta_graph_version']['value'] == 'v21.0'
    assert client.put('/cx/core/config/delivery_max_attempts', json={'value': 0}, headers=WRITE).status_code == 422
    assert client.put('/cx/core/config/meta_graph_version', json={'value': '21'}, headers=WRITE).status_code == 422
    assert client.put('/cx/core/config/mail_ack_subject', json={'value': 'Got it {title'}, headers=WRITE).status_code == 422
    assert client.put('/cx/core/config/nope', json={'value': 1}, headers=WRITE).status_code == 404
    assert client.put('/cx/core/config/delivery_backoff_minutes', json={'value': '2, 10'}, headers=WRITE).json()['value'] == [2, 10]
    assert client.put('/cx/core/config/meta_graph_version', json={'value': 'v22.0'}, headers=WRITE).status_code == 200
    with sessions() as db:
        assert tunables.backoff(db, 1) == timedelta(minutes=2) and tunables.backoff(db, 5) == timedelta(minutes=10)
    account = _connect(client)
    _signed(client, account, _wa_message())
    with sessions() as db:
        assert ch._graph(db) == 'https://graph.facebook.com/v22.0'
    assert client.post('/cx/core/config/meta_graph_version/reset', json={}, headers=WRITE).json()['value'] == 'v21.0'
