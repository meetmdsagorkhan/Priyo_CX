"""Wave 2 E3: WhatsApp Embedded Signup + Cloud API extras, on a fake Meta.

No real Meta account, number or token: ``channels.http_transport`` is an
httpx MockTransport scripted below. Covers signup code exchange (zero
typed IDs/tokens, token vaulted + masked, register, subscribe,
coexistence skip), signed idempotent inbound webhook -> ticket with
wa_id identity, outbound in-window send, out-of-window template
requirement, status receipts, signature failure, not-live gate, and
disconnect (unsubscribe + revoke + flow stops).
"""
import hashlib
import hmac
import json
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from priyo_bridge.core import channel_platform as platform
from priyo_bridge.core import channels as ch
from priyo_bridge.core.models import (CoreChannelAccount, CoreChannelContact, CoreMessage,
                                      CoreOutbox, CoreTicket, CoreUser, CoreUserRole)
from priyo_bridge.db import utcnow

from priyo_bridge.core import auth as core_auth
from test_core_accounts import _activate, _admin, _login, core  # noqa: F401  (fixture)

WRITE = {'Origin': 'https://helpdesk.example.com', 'X-Priyo-Request': '1'}

APP_SECRET = 'fake-meta-app-secret'
BUSINESS_TOKEN = 'EAAGfake-business-token'
WABA_ID = '4444555566'
PHONE_ID = '1111222233'
CUSTOMER_WA = '8801711000000'


class FakeMeta:
    """Scripted Meta Graph API. Records every request; never the network."""

    def __init__(self):
        self.requests = []
        self.registered = []
        self.subscribed = []
        self.unsubscribed = []
        self.revoked = 0
        self.sent = []
        self.fail_code = None  # next Graph call answers this Meta error code

    def __call__(self, request):
        self.requests.append(request)
        if self.fail_code:
            code, self.fail_code = self.fail_code, None
            return httpx.Response(400, json={'error': {'code': code, 'message': 'fake meta error'}})
        path, method = request.url.path, request.method
        if path.endswith('/oauth/access_token'):
            from urllib.parse import parse_qs
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            assert request.method == 'POST' and form['code'] == 'signup-code-1'
            assert form['client_secret'] == APP_SECRET
            assert APP_SECRET not in str(request.url) and 'signup-code-1' not in str(request.url)
            return httpx.Response(200, json={'access_token': BUSINESS_TOKEN, 'token_type': 'bearer'})
        if path.endswith('/debug_token'):
            assert request.headers['authorization'].startswith('Bearer 1234567890|')
            assert 'access_token' not in request.url.params
            return httpx.Response(200, json={'data': {'granular_scopes': [
                {'scope': 'whatsapp_business_management', 'target_ids': [WABA_ID]}]}})
        if path.endswith(f'/{WABA_ID}/phone_numbers'):
            return httpx.Response(200, json={'data': [
                {'id': PHONE_ID, 'display_phone_number': '+880 1700-000000', 'verified_name': 'Priyo'}]})
        if path.endswith(f'/{PHONE_ID}/register'):
            body = json.loads(request.content)
            assert body['messaging_product'] == 'whatsapp' and len(body['pin']) == 6
            self.registered.append(body)
            return httpx.Response(200, json={'success': True})
        if path.endswith(f'/{WABA_ID}/subscribed_apps'):
            if method == 'DELETE':
                self.unsubscribed.append(path)
            else:
                self.subscribed.append(json.loads(request.content) if request.content else {})
            return httpx.Response(200, json={'success': True})
        if path.endswith('/me/permissions') and method == 'DELETE':
            self.revoked += 1
            return httpx.Response(200, json={'success': True})
        if path.endswith(f'/{WABA_ID}/message_templates'):
            return httpx.Response(200, json={'data': [
                {'name': 'hello_world', 'status': 'APPROVED', 'category': 'UTILITY', 'language': 'en_US'},
                {'name': 'order_update', 'status': 'PENDING', 'category': 'UTILITY', 'language': 'en_US'}]})
        if path.endswith(f'/{PHONE_ID}/messages'):
            body = json.loads(request.content)
            assert request.headers['authorization'] == 'Bearer ' + BUSINESS_TOKEN
            self.sent.append(body)
            return httpx.Response(200, json={'messages': [{'id': 'wamid.OUT%d' % len(self.sent)}]})
        if path.endswith(f'/{PHONE_ID}'):
            return httpx.Response(200, json={
                'display_phone_number': '+880 1700-000000', 'verified_name': 'Priyo',
                'quality_rating': 'GREEN', 'messaging_limit_tier': 'TIER_1K',
                'code_verification_status': 'VERIFIED'})
        return httpx.Response(200, json={'success': True})


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    config = client.app.state.config
    config.meta_app_id = '1234567890'
    config.meta_app_secret = SecretStr(APP_SECRET)
    config.meta_embedded_signup_config_id = '9876543210'
    config.meta_webhook_verify_token = SecretStr('verify-me')
    config.public_origin = 'https://helpdesk.example.com'
    meta = FakeMeta()
    ch.http_transport = httpx.MockTransport(meta)
    yield client, sessions, meta
    ch.http_transport = None


def _signup(client, **extra):
    body = {'code': 'signup-code-1', 'group_id': 1, **extra}
    response = client.post('/cx/core/whatsapp/embedded-signup', json=body, headers=WRITE)
    assert response.status_code == 201, response.text
    return response.json()


def _webhook(client, payload, secret=APP_SECRET):
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post('/cx/whatsapp/webhook', content=raw,
                       headers={'X-Hub-Signature-256': signature, 'Content-Type': 'application/json'})


def _inbound(message_id='wamid.IN1', text='My card is blocked', sender=CUSTOMER_WA):
    return {'object': 'whatsapp_business_account', 'entry': [{'id': WABA_ID, 'changes': [{
        'field': 'messages', 'value': {
            'messaging_product': 'whatsapp',
            'metadata': {'display_phone_number': '8801700000000', 'phone_number_id': PHONE_ID},
            'contacts': [{'profile': {'name': 'Amina Begum'}, 'wa_id': sender}],
            'messages': [{'from': sender, 'id': message_id, 'timestamp': '1765800000',
                          'type': 'text', 'text': {'body': text}}]}}]}]}


def _status(message_id, status):
    return {'object': 'whatsapp_business_account', 'entry': [{'id': WABA_ID, 'changes': [{
        'field': 'messages', 'value': {
            'messaging_product': 'whatsapp',
            'metadata': {'phone_number_id': PHONE_ID},
            'statuses': [{'id': message_id, 'status': status, 'timestamp': '1765800060',
                          'recipient_id': CUSTOMER_WA}]}}]}]}


def _go_live(client, sessions, meta):
    """Signup + inbound test + outbound test + activate. Returns (card, ticket_id)."""
    card = _signup(client)['connection']
    assert _webhook(client, _inbound()).json()['stored'] == 1
    out = client.post(f"/cx/core/whatsapp/{card['id']}/test-outbound",
                      json={'to': '+8801711000000'}, headers=WRITE)
    assert out.status_code == 200, out.text
    activated = client.post(f"/cx/core/whatsapp/{card['id']}/activate", json={}, headers=WRITE)
    assert activated.status_code == 200, activated.text
    with sessions() as db:
        ticket = db.scalar(select(CoreTicket).where(CoreTicket.channel == 'whatsapp message'))
        return activated.json()['connection'], ticket.id


# ------------------------------------------------------------------ signup

def test_config_honest_when_meta_app_missing(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    config = client.get('/cx/core/whatsapp/config').json()
    assert config['configured'] is False
    assert 'BRIDGE_META_APP_ID' in config['missing']
    assert config['app_id'] is None  # no invented app, no secret anywhere
    refused = client.post('/cx/core/whatsapp/embedded-signup',
                          json={'code': 'x-code', 'group_id': 1},
                          headers={'Origin': 'http://127.0.0.1:5173', 'X-Priyo-Request': '1'})
    assert refused.status_code == 503
    assert 'not set up' in refused.json()['detail']['message']


def test_signup_code_exchange_vaults_token_registers_and_subscribes(desk):
    client, sessions, meta = desk
    # Admin typed zero IDs/tokens: only the popup code + department.
    result = _signup(client)
    card = result['connection']
    assert card['connection_kind'] == 'embedded_signup'
    assert card['status'] == 'not_live' and card['active'] is False  # not live until tests pass
    assert card['identity']['phone_number_id'] == PHONE_ID  # discovered via debug_token
    assert card['identity']['waba_id'] == WABA_ID
    assert card['identity']['display_phone_number'] == '+880 1700-000000'
    assert card['quality_rating'] == 'GREEN' and '1,000' in card['messaging_limit_words']
    assert card['secrets_set'] == {'access_token': True}
    assert BUSINESS_TOKEN not in json.dumps(result) and APP_SECRET not in json.dumps(result)
    assert len(meta.registered) == 1 and len(meta.subscribed) == 1
    assert meta.subscribed[0]['override_callback_uri'].endswith('/priyo/cx/whatsapp/webhook')
    assert meta.subscribed[0]['verify_token'] == 'verify-me'
    with sessions() as db:
        account = db.get(CoreChannelAccount, card['id'])
        assert BUSINESS_TOKEN.encode() not in (account.secret or b'')  # encrypted at rest
        creds = ch.read_secrets(account, 'k' * 40)
        assert creds['access_token'] == BUSINESS_TOKEN and creds['register_pin']


def test_signup_coexistence_skips_register(desk):
    client, sessions, meta = desk
    card = _signup(client, coexistence=True, waba_id=WABA_ID, phone_number_id=PHONE_ID)['connection']
    assert meta.registered == []  # coexistence numbers stay in the Business app
    assert card['identity']['coexistence'] is True
    assert 'coexistence' in card['coexistence_note'].lower()


def test_signup_meta_error_is_plain_language(desk):
    client, sessions, meta = desk
    meta.fail_code = 190
    refused = client.post('/cx/core/whatsapp/embedded-signup',
                          json={'code': 'signup-code-1', 'group_id': 1}, headers=WRITE)
    assert refused.status_code == 422
    detail = refused.json()['detail']
    assert 'expired or been revoked' in detail['message'] and 'Reconnect' in detail['fix']


# ------------------------------------------------------------------ webhook in

def test_webhook_inbound_creates_conversation_and_resolves_wa_id(desk):
    client, sessions, meta = desk
    card = _signup(client)['connection']
    # Existing customer with that phone: wa_id resolves to her, no duplicate.
    with sessions() as db:
        amina = CoreUser(email='amina@example.invalid', firstname='Amina', lastname='Begum',
                         active=True, mobile='+8801711000000')
        db.add(amina)
        db.flush()
        from priyo_bridge.core.reference import ROLE_CUSTOMER
        db.add(CoreUserRole(user_id=amina.id, role_id=ROLE_CUSTOMER))
        db.commit()
    assert _webhook(client, _inbound()).json() == {'ok': True, 'stored': 1}
    with sessions() as db:
        ticket = db.scalar(select(CoreTicket).where(CoreTicket.channel == 'whatsapp message'))
        assert ticket is not None and ticket.title == 'My card is blocked'
        customer = db.get(CoreUser, ticket.customer_id)
        assert customer.email == 'amina@example.invalid'
        contact = db.scalar(select(CoreChannelContact))
        assert contact.external_id == CUSTOMER_WA and contact.user_id == customer.id
        message = db.scalar(select(CoreMessage).where(CoreMessage.ticket_id == ticket.id))
        assert message.body_text == 'My card is blocked' and message.kind == 'customer'
    listed = client.get('/cx/core/whatsapp/connections').json()['items'][0]
    assert listed['tests']['inbound'] is True and listed['last_event_at']


def test_duplicate_webhook_is_idempotent(desk):
    client, sessions, meta = desk
    _signup(client)
    assert _webhook(client, _inbound()).json()['stored'] == 1
    assert _webhook(client, _inbound()).json()['stored'] == 0  # Meta retry: no second ticket/message
    with sessions() as db:
        assert len(list(db.scalars(select(CoreTicket)))) == 1
        assert len(list(db.scalars(select(CoreMessage)))) == 1


def test_signature_failure_rejected(desk):
    client, sessions, meta = desk
    _signup(client)
    bad = _webhook(client, _inbound(), secret='wrong-secret')
    assert bad.status_code == 401
    unsigned = client.post('/cx/whatsapp/webhook', content=json.dumps(_inbound()).encode(),
                           headers={'Content-Type': 'application/json'})
    assert unsigned.status_code == 401
    with sessions() as db:
        assert list(db.scalars(select(CoreTicket))) == []
    # Verify handshake: right token echoes the challenge, wrong one is refused.
    ok = client.get('/cx/whatsapp/webhook', params={
        'hub.mode': 'subscribe', 'hub.verify_token': 'verify-me', 'hub.challenge': '12345'})
    assert ok.status_code == 200 and ok.text == '12345'
    assert client.get('/cx/whatsapp/webhook', params={
        'hub.mode': 'subscribe', 'hub.verify_token': 'nope', 'hub.challenge': '1'}).status_code == 403


# ------------------------------------------------------------------ not-live gate + sends

def test_not_live_until_inbound_and_outbound_tests_pass(desk):
    client, sessions, meta = desk
    card = _signup(client)['connection']
    refused = client.post(f"/cx/core/whatsapp/{card['id']}/activate", json={}, headers=WRITE)
    assert refused.status_code == 422
    assert 'inbound test' in refused.json()['detail']['message']
    _webhook(client, _inbound())
    refused = client.post(f"/cx/core/whatsapp/{card['id']}/activate", json={}, headers=WRITE)
    assert refused.status_code == 422 and 'outbound test' in refused.json()['detail']['message']
    out = client.post(f"/cx/core/whatsapp/{card['id']}/test-outbound",
                      json={'to': '+8801711000000'}, headers=WRITE)
    assert out.status_code == 200 and meta.sent[-1]['type'] == 'template'
    assert meta.sent[-1]['template']['name'] == 'hello_world'
    live = client.post(f"/cx/core/whatsapp/{card['id']}/activate", json={}, headers=WRITE)
    assert live.status_code == 200
    assert live.json()['connection']['status'] == 'live'
    assert live.json()['connection']['health'] == 'ok'


def test_outbound_in_window_send_and_receipts(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)
    window = client.get(f'/cx/core/whatsapp/conversations/{ticket_id}/window').json()
    assert window['open'] is True and 0 < window['seconds_remaining'] <= 24 * 3600
    # Agent free-form reply queues, worker sends on the fake Meta.
    with sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        from priyo_bridge.core import tickets as core_tickets
        message = CoreMessage(ticket_id=ticket.id, kind='reply', channel='whatsapp message',
                              author_id=None, subject='', body='We are checking now.',
                              content_type='text/plain', body_text='We are checking now.',
                              sender='Priyo', to=CUSTOMER_WA, cc='', bcc='', delivery='queued',
                              mail_message_id='', in_reply_to='', preferences={})
        db.add(message)
        db.flush()
        ch.queue_reply(db, message, ticket)
        db.commit()
        message_id = message.id
    counts = ch.send_due(sessions, 'k' * 40)
    assert counts['sent'] == 1
    assert meta.sent[-1]['type'] == 'text' and meta.sent[-1]['text']['body'] == 'We are checking now.'
    # Delivery + read receipts update the thread, forwards only.
    assert _webhook(client, _status('wamid.OUT2', 'delivered')).json()['stored'] == 1
    assert _webhook(client, _status('wamid.OUT2', 'read')).json()['stored'] == 1
    assert _webhook(client, _status('wamid.OUT2', 'delivered')).json()['stored'] == 0  # duplicate
    with sessions() as db:
        message = db.get(CoreMessage, message_id)
        assert message.preferences['whatsapp_delivery_status'] == 'read'
        assert message.preferences['provider_read_at']


def test_out_of_window_requires_template(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)
    client.post(f"/cx/core/whatsapp/{card['id']}/test-connection", json={}, headers=WRITE)
    # Customer last wrote 25 hours ago: window closed.
    with sessions() as db:
        contact = db.scalar(select(CoreChannelContact))
        contact.last_inbound_at = utcnow() - timedelta(hours=25)
        db.commit()
    window = client.get(f'/cx/core/whatsapp/conversations/{ticket_id}/window').json()
    assert window['open'] is False and window['seconds_remaining'] == 0
    assert [t['name'] for t in window['approved_templates']] == ['hello_world']
    # Free-form media is refused with the template fix.
    media = client.post('/cx/core/whatsapp/send-media', headers=WRITE, json={
        'ticket_id': ticket_id, 'media_type': 'image', 'link': 'https://example.com/a.jpg'})
    assert media.status_code == 422
    assert 'template' in media.json()['detail']['fix']
    # A pending template is refused; the approved one queues and sends.
    pending = client.post('/cx/core/whatsapp/send-template', headers=WRITE, json={
        'ticket_id': ticket_id, 'template_name': 'order_update'})
    assert pending.status_code == 422 and 'not approved' in pending.json()['detail']['message']
    queued = client.post('/cx/core/whatsapp/send-template', headers=WRITE, json={
        'ticket_id': ticket_id, 'template_name': 'hello_world', 'parameters': []})
    assert queued.status_code == 200, queued.text
    assert ch.send_due(sessions, 'k' * 40)['sent'] == 1
    assert meta.sent[-1]['type'] == 'template' and meta.sent[-1]['to'] == CUSTOMER_WA


def test_media_send_in_window(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)
    queued = client.post('/cx/core/whatsapp/send-media', headers=WRITE, json={
        'ticket_id': ticket_id, 'media_type': 'document',
        'link': 'https://example.com/statement.pdf', 'caption': 'Your statement'})
    assert queued.status_code == 200, queued.text
    assert ch.send_due(sessions, 'k' * 40)['sent'] == 1
    assert meta.sent[-1]['type'] == 'document'
    assert meta.sent[-1]['document'] == {'link': 'https://example.com/statement.pdf',
                                         'caption': 'Your statement'}


def test_template_sync_and_test_connection_card(desk):
    client, sessions, meta = desk
    card = _signup(client)['connection']
    result = client.post(f"/cx/core/whatsapp/{card['id']}/test-connection", json={}, headers=WRITE)
    assert result.status_code == 200 and result.json()['ok'] is True
    synced = result.json()['connection']
    assert [(t['name'], t['status']) for t in synced['templates']] == [
        ('hello_world', 'APPROVED'), ('order_update', 'PENDING')]
    assert synced['quality_words'].startswith('Good')
    assert BUSINESS_TOKEN not in result.text


# ------------------------------------------------------------------ advanced + disconnect

def test_advanced_manual_is_masked_test_first_with_field_errors(desk):
    client, sessions, meta = desk
    bad = client.post('/cx/core/whatsapp/advanced/test', headers=WRITE, json={
        'name': 'Manual', 'group_id': 1, 'phone_number_id': 'not-digits',
        'business_account_id': WABA_ID, 'access_token': 'has spaces in it'})
    assert bad.json()['ok'] is False
    assert 'phone_number_id' in bad.json()['field_errors']
    assert 'access_token' in bad.json()['field_errors']
    good = {'name': 'Manual WhatsApp', 'group_id': 1, 'phone_number_id': PHONE_ID,
            'business_account_id': WABA_ID, 'access_token': BUSINESS_TOKEN, 'app_secret': APP_SECRET}
    tested = client.post('/cx/core/whatsapp/advanced/test', json=good, headers=WRITE)
    assert tested.json()['ok'] is True and BUSINESS_TOKEN not in tested.text
    created = client.post('/cx/core/whatsapp/advanced/connect', json=good, headers=WRITE)
    assert created.status_code == 201, created.text
    card = created.json()['connection']
    assert card['connection_kind'] == 'manual_advanced' and card['status'] == 'not_live'
    assert BUSINESS_TOKEN not in created.text


def test_disconnect_unsubscribes_and_stops_flow(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)
    result = client.post(f"/cx/core/whatsapp/{card['id']}/disconnect", json={}, headers=WRITE)
    assert result.status_code == 200 and result.json()['ok'] is True
    assert len(meta.unsubscribed) == 1 and meta.revoked == 0  # never DELETE /me/permissions (gap-fix final)
    disconnected = result.json()['connection']
    assert disconnected['status'] == 'disconnected' and disconnected['active'] is False
    assert disconnected['secrets_set']['access_token'] is False  # vault revoked
    # Inbound stops: acknowledged, nothing kept, no new ticket.
    assert _webhook(client, _inbound('wamid.IN2', 'Are you there?')).json()['stored'] == 0
    # Outbound stops: template send refused plainly.
    refused = client.post('/cx/core/whatsapp/send-template', headers=WRITE, json={
        'ticket_id': ticket_id, 'template_name': 'hello_world'})
    assert refused.status_code == 422 and 'not live' in refused.json()['detail']
    with sessions() as db:
        assert len(list(db.scalars(select(CoreTicket)))) == 1
        account = db.get(CoreChannelAccount, card['id'])
        assert ch.read_secrets(account, 'k' * 40) == {}


# ------------------------------------------------------------------ gap fixes F2

def test_gapfix_multiple_queued_template_and_media_send_in_order(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)
    client.post(f"/cx/core/whatsapp/{card['id']}/test-connection", json={}, headers=WRITE)
    queued = []
    for path, body in [
            ('/cx/core/whatsapp/send-template',
             {'ticket_id': ticket_id, 'template_name': 'hello_world'}),
            ('/cx/core/whatsapp/send-media',
             {'ticket_id': ticket_id, 'media_type': 'image', 'link': 'https://example.com/a.jpg'}),
            ('/cx/core/whatsapp/send-template',
             {'ticket_id': ticket_id, 'template_name': 'hello_world'})]:
        response = client.post(path, headers=WRITE, json=body)
        assert response.status_code == 200, response.text  # second queued used to 503
        queued.append(response.json()['message_id'])
    with sessions() as db:
        messages = [db.get(CoreMessage, mid) for mid in queued]
        mail_ids = [m.mail_message_id for m in messages]
        assert len(set(mail_ids)) == 3 and all(mail_ids)  # unique queue ids, never ''
        assert [r.message_id for r in db.scalars(
            select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp').order_by(CoreOutbox.id))] == queued
    assert ch.send_due(sessions, 'k' * 40)['sent'] == 3
    assert [b['type'] for b in meta.sent[-3:]] == ['template', 'image', 'template']  # in order
    with sessions() as db:
        assert [db.get(CoreMessage, mid).mail_message_id for mid in queued] == [
            'whatsapp:wamid.OUT2', 'whatsapp:wamid.OUT3', 'whatsapp:wamid.OUT4']


def test_gapfix_reconnect_must_keep_same_waba_and_number(desk):
    client, sessions, meta = desk
    card = _signup(client)['connection']
    refused = client.post('/cx/core/whatsapp/embedded-signup', headers=WRITE, json={
        'code': 'signup-code-1', 'group_id': 1, 'account_id': card['id'],
        'waba_id': '9999888877', 'phone_number_id': '6666555544'})
    assert refused.status_code == 422, refused.text
    assert 'different' in refused.json()['detail']['message']
    assert 'same' in refused.json()['detail']['fix']
    listed = client.get('/cx/core/whatsapp/connections').json()['items']
    assert len(listed) == 1
    assert listed[0]['identity']['waba_id'] == WABA_ID
    assert listed[0]['identity']['phone_number_id'] == PHONE_ID  # never silently switched
    assert len(meta.registered) == 1 and len(meta.subscribed) == 1  # nothing re-registered


def test_gapfix_reconnect_same_number_resets_tests_not_live(desk):
    client, sessions, meta = desk
    card, _ticket_id = _go_live(client, sessions, meta)
    assert card['status'] == 'live' and card['active'] is True
    again = _signup(client, account_id=card['id'], waba_id=WABA_ID, phone_number_id=PHONE_ID)
    reconnected = again['connection']
    assert reconnected['id'] == card['id']
    assert reconnected['status'] == 'not_live' and reconnected['active'] is False
    assert reconnected['tests'] == {'inbound': False, 'outbound': False}
    refused = client.post(f"/cx/core/whatsapp/{card['id']}/activate", json={}, headers=WRITE)
    assert refused.status_code == 422  # inbound + outbound retest required


def test_gapfix_unsynced_template_refused_never_queued(desk):
    client, sessions, meta = desk
    card, ticket_id = _go_live(client, sessions, meta)  # templates never synced
    refused = client.post('/cx/core/whatsapp/send-template', headers=WRITE, json={
        'ticket_id': ticket_id, 'template_name': 'never_synced'})
    assert refused.status_code == 422, refused.text
    detail = refused.json()['detail']
    assert 'not been synced' in detail['message'] and 'Sync templates' in detail['fix']
    with sessions() as db:
        assert list(db.scalars(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp'))) == []
        replies = list(db.scalars(select(CoreMessage).where(CoreMessage.kind == 'reply')))
        assert replies == []  # refused, never queued


def test_gapfix_advanced_connect_same_number_one_card_only(desk):
    client, sessions, meta = desk
    good = {'name': 'Manual WhatsApp', 'group_id': 1, 'phone_number_id': PHONE_ID,
            'business_account_id': WABA_ID, 'access_token': BUSINESS_TOKEN, 'app_secret': APP_SECRET}
    first = client.post('/cx/core/whatsapp/advanced/connect', json=good, headers=WRITE)
    assert first.status_code == 201, first.text
    second = client.post('/cx/core/whatsapp/advanced/connect', json=good, headers=WRITE)
    assert second.status_code == 201, second.text
    assert second.json()['connection']['id'] == first.json()['connection']['id']  # same card
    listed = client.get('/cx/core/whatsapp/connections').json()['items']
    assert len(listed) == 1  # one card/entry only, no duplicate
    assert listed[0]['status'] == 'not_live' and listed[0]['active'] is False
    assert listed[0]['tests'] == {'inbound': False, 'outbound': False}


def test_gapfix_whatsapp_audit_log_connect_test_disconnect_reconnect(desk):
    client, sessions, meta = desk
    card = _signup(client)['connection']
    client.post(f"/cx/core/whatsapp/{card['id']}/test-connection", json={}, headers=WRITE)
    client.post(f"/cx/core/whatsapp/{card['id']}/test-outbound",
                json={'to': '+8801711000000'}, headers=WRITE)
    client.post(f"/cx/core/whatsapp/{card['id']}/disconnect", json={}, headers=WRITE)
    _signup(client, account_id=card['id'], waba_id=WABA_ID, phone_number_id=PHONE_ID)
    listed = client.get('/cx/core/whatsapp/connections').json()['items'][0]
    actions = [entry['action'] for entry in listed['audit']]
    for expected in ('connect', 'test', 'disconnect', 'reconnect'):
        assert expected in actions, actions
    assert BUSINESS_TOKEN not in json.dumps(listed['audit'])
    with sessions() as db:  # audited like the platform, in the platform audit log
        platform_actions = [row['action'] for row in
                            platform.audit_log(db, f"whatsapp:{card['id']}", limit=50)]
    for expected in ('connect', 'test', 'disconnect', 'reconnect'):
        assert expected in platform_actions, platform_actions


# ------------------------------------------------------------------ gap-fix final (retester remainders)

def test_gapfix_final_disconnect_never_deletes_me_permissions(desk):
    """Retester remainder 2: WhatsApp disconnect called DELETE
    /me/permissions, which can break other numbers/Pages sharing the
    business user. Per-number unsubscribe + vault revoke only."""
    client, sessions, meta = desk
    card, _ticket_id = _go_live(client, sessions, meta)
    result = client.post(f"/cx/core/whatsapp/{card['id']}/disconnect", json={}, headers=WRITE)
    assert result.status_code == 200, result.text
    assert len(meta.unsubscribed) == 1  # this WABA unsubscribed
    assert meta.revoked == 0  # never DELETE /me/permissions
    assert not any(r.method == 'DELETE' and r.url.path.endswith('/me/permissions')
                   for r in meta.requests)
    steps = result.json()['steps']
    assert not any('Revoke the business token' in s['step'] for s in steps), steps
    assert any('vault' in s['step'].lower() and s['ok'] for s in steps), steps
    assert result.json()['connection']['secrets_set']['access_token'] is False
    with sessions() as db:
        account = db.get(CoreChannelAccount, card['id'])
        assert ch.read_secrets(account, 'k' * 40) == {}


def test_gapfix_final_no_meta_secret_in_request_urls(desk, caplog):
    """Retester remainder 3: app secret / signup code travelled as URL
    query params (proxy logs). Exchange is a POST form body now; the
    debug_token authorising app token rides the Authorization header.
    ``input_token`` is the one documented exception (Meta defines it
    only as a query parameter on GET /debug_token) — and no secret may
    appear in our logs."""
    import logging
    from urllib.parse import parse_qs
    client, sessions, meta = desk
    with caplog.at_level(logging.DEBUG):
        card = _signup(client)['connection']
        client.post(f"/cx/core/whatsapp/{card['id']}/disconnect", json={}, headers=WRITE)
    for request in meta.requests:
        url = str(request.url)
        assert APP_SECRET not in url, url
        assert 'signup-code-1' not in url, url
        assert 'access_token=' not in url and 'client_secret=' not in url, url
    exchange = next(r for r in meta.requests if r.url.path.endswith('/oauth/access_token'))
    assert exchange.method == 'POST'
    form = {k: v[0] for k, v in parse_qs(exchange.content.decode()).items()}
    assert form['client_secret'] == APP_SECRET and form['code'] == 'signup-code-1'
    debug = next(r for r in meta.requests if r.url.path.endswith('/debug_token'))
    assert debug.headers['authorization'] == f'Bearer 1234567890|{APP_SECRET}'
    assert set(debug.url.params) == {'input_token'}  # documented Meta exception only
    assert APP_SECRET not in caplog.text and BUSINESS_TOKEN not in caplog.text


@pytest.mark.parametrize('payload', [
    [1], 'x', 123,
    {'object': 'whatsapp_business_account', 'entry': 'x'},
    {'object': 'whatsapp_business_account', 'entry': ['x']},
    {'object': 'whatsapp_business_account', 'entry': [{'id': WABA_ID, 'changes': 'x'}]},
    {'object': 'whatsapp_business_account', 'entry': [{'id': WABA_ID, 'changes': [{'value': 'x'}]}]},
    {'object': 'whatsapp_business_account', 'entry': [{'id': WABA_ID, 'changes': [
        {'value': {'metadata': 'x', 'messages': [{'from': CUSTOMER_WA, 'id': 'wamid.BAD',
                                                  'type': 'text', 'text': {'body': 'hi'}}]}}]}]},
])
def test_gapfix_final_malformed_whatsapp_webhook_is_not_500(desk, payload):
    """Sibling audit: signed-but-malformed Meta payloads crashed routing
    / parsing with AttributeError (500). Plain 400 or stored-0, never 500,
    and nothing filed."""
    client, sessions, meta = desk
    _signup(client)
    response = _webhook(client, payload)
    assert response.status_code in (200, 400), response.text
    if response.status_code == 200:
        assert response.json()['stored'] == 0
    with sessions() as db:
        assert list(db.scalars(select(CoreTicket))) == []
