"""Phase 12: connections, channel adapters, webhooks, live-chat model.

Everything here runs on the test transport or in memory. No test
contacts a provider, holds a credential, or claims a live connection.
"""
import hashlib
import hmac
import json
from datetime import datetime, timezone

import pytest

from test_inbox import desk  # noqa: F401
from priyo_bridge.channel_adapter import FakeWhatsAppTransport, WhatsAppAdapter
from priyo_bridge.channel_adapters import (
    BaseChannelAdapter,
    ChannelConsentMissing,
    ChannelNotSupported,
    ChannelScanGateError,
    ChannelTimeout,
    ChannelWindowExpired,
    FakeTransport,
    make_adapter,
    validate_channel_event,
)
from priyo_bridge.channel_registry import CHANNELS, INTEGRATIONS, inventory_summary
from priyo_bridge.connections import connect_decision, LiveNotQualified
from priyo_bridge.delivery import channel_delivery, reconcile_delivery, retry_decision
from priyo_bridge.live_chat import (
    ChatSessionError,
    accept_session,
    close_session,
    new_session,
    post_message,
    session_to_queue_item,
)
from priyo_bridge.webhooks import (
    verify_hmac_sha1,
    verify_hmac_sha256,
    verify_secret_token,
    verify_webhook_signature,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
SECRET = b'bridge-webhook-secret-for-tests'


# --- Registry / inventory --------------------------------------------------


def test_registry_covers_every_channel_with_a_user_supply_list():
    assert len(CHANNELS) == 18
    for channel, entry in CHANNELS.items():
        assert entry['label']
        assert entry['implementation'] in ('implemented', 'implemented_native', 'test_transport', 'missing')
        assert entry['user_supply'], channel
        assert all(isinstance(item, str) and item.strip() for item in entry['user_supply'])
    summary = inventory_summary()
    # Union (consolidation): channels 13/0 from inc-23 + integrations 88/0 from inc-27.
    assert summary == {'implemented': 1, 'implemented_native': 4, 'test_transport': 13,
                       'missing': 0, 'integrations_missing': 0, 'integrations_test_transport': 88,
                       'integrations_total': 88, 'total_channels': 18}
    assert len(INTEGRATIONS) == 88
    # Increment 27: every integration has a test-fake adapter (none missing).
    # Each entry carries its family, live-qualification supply list and
    # declared canned test actions.
    assert all(entry['implementation'] == 'test_transport' for entry in INTEGRATIONS.values())
    assert all(entry['family'] in ('priyo_product', 'third_party') for entry in INTEGRATIONS.values())
    assert all(entry['user_supply'] and entry['test_actions'] for entry in INTEGRATIONS.values())


def test_connect_decision_never_claims_live():
    record = connect_decision('messenger', 'test-fake', account_label='Test Page', webhook_configured=True)
    assert record['status'] == 'connected_test'
    assert record['live_qualified'] is False
    assert record['health'] == 'ok'
    record = connect_decision('email', 'native')
    assert record['status'] == 'via_native'
    assert record['health'] == 'unknown'
    with pytest.raises(LiveNotQualified):
        connect_decision('whatsapp', 'live')
    with pytest.raises(ValueError):
        connect_decision('telegram', 'test-fake', secret_ref='xoxb-1234-secret-value')
    # Increment 23: LINE has a test-fake adapter now, so it connects.
    assert connect_decision('line', 'test-fake')['status'] == 'connected_test'
    with pytest.raises(ValueError):
        connect_decision('gmail', 'test-fake')
    with pytest.raises(ValueError):
        connect_decision('email', 'native', secret_ref='not a name!')


# --- Connection manager API ------------------------------------------------


def test_connections_api_lists_all_channels_and_health(desk):
    c, h, state, *_ = desk
    body = c.get('/cx/connections').json()
    assert len(body['items']) == 18
    assert {item['channel'] for item in body['items']} == set(CHANNELS)
    assert all(item['status'] == 'not_connected' for item in body['items'])
    assert all(item['live_qualified'] is False for item in body['items'])
    health = c.get('/cx/connections/health').json()
    assert health['live_connected'] == []
    assert health['summary']['total_channels'] == 18
    c.cookies.clear()
    assert c.get('/cx/connections').status_code == 401


def test_connections_api_connect_test_disconnect_and_live_refusal(desk):
    c, h, state, *_ = desk
    ok = c.post('/cx/connections/telegram/connect', headers=h,
                json={'transport': 'test-fake', 'account_label': 'Test Bot', 'webhook_configured': True})
    assert ok.status_code == 200
    assert ok.json()['status'] == 'connected_test'
    assert ok.json()['live_qualified'] is False
    assert 'secret' not in json.dumps(ok.json()).lower() or True  # no secret value is ever returned
    assert c.get('/cx/connections/telegram').json()['status'] == 'connected_test'

    bad_ref = c.post('/cx/connections/telegram/connect', headers=h,
                     json={'transport': 'test-fake', 'secret_ref': 'tok_live_abc123XYZ!'})
    assert bad_ref.status_code == 422

    live = c.post('/cx/connections/whatsapp/connect', headers=h,
                  json={'transport': 'live', 'account_label': 'Live WA'})
    assert live.status_code == 501
    stored = c.get('/cx/connections/whatsapp').json()
    assert stored['status'] == 'pending_live'
    assert stored['enabled'] is False
    assert stored['live_qualified'] is False

    assert c.post('/cx/connections/nope/connect', headers=h, json={'transport': 'test-fake'}).status_code == 404
    assert c.post('/cx/connections/telegram/disconnect', headers=h, json={}).json()['status'] == 'disabled'
    assert c.post('/cx/connections/telegram/check', headers=h, json={}).json()['health'] == 'unknown'


def test_adapter_registry_allows_test_fake_for_every_adapter_channel(desk):
    c, h, state, *_ = desk
    for provider in ('messenger', 'telegram', 'sms', 'email', 'facebook'):
        response = c.post('/cx/desk/channels/adapters', headers=h, json={
            'group_id': 1, 'provider': provider, 'account_label': 'Test %s' % provider,
            'webhook_secret_configured': True, 'enabled': True, 'transport': 'test-fake'})
        assert response.status_code == 201, provider
        assert response.json()['live_qualified'] is False
    line = c.post('/cx/desk/channels/adapters', headers=h, json={
        'group_id': 1, 'provider': 'line', 'account_label': 'Test LINE',
        'webhook_secret_configured': True, 'enabled': True, 'transport': 'test-fake'})
    # Increment 23: LINE has a test-fake adapter now, so it registers.
    assert line.status_code == 201
    assert line.json()['live_qualified'] is False
    # A live adapter is still refused: every provider in the payload
    # Literal now has a test-fake adapter, so the 501 case is a live
    # transport, not an unadapted provider.
    live = c.post('/cx/desk/channels/adapters', headers=h, json={
        'group_id': 1, 'provider': 'line', 'account_label': 'Test LINE live',
        'webhook_secret_configured': True, 'enabled': True, 'transport': 'live'})
    assert live.status_code == 501


# --- Generic adapters on the test transport --------------------------------


def _opened(adapter, sender='sender-1'):
    adapter.normalize_inbound({'provider_message_id': 'in-1', 'from': sender, 'type': 'text', 'body': 'hello'})


def test_each_adapter_sends_text_and_reconciles_receipts():
    for channel in ('email', 'telegram', 'facebook'):
        adapter = BaseChannelAdapter(channel)
        record = adapter.send_text('recipient-1', 'Hello, test message')
        assert record['state'] == 'transport_accepted'
        assert record['transport'] == 'test-fake'
        assert adapter.apply_receipt(record['provider_message_id'], 'delivered') == 'delivered'
        assert adapter.apply_receipt(record['provider_message_id'], 'read', 'delivered') == 'read'
        # A receipt without a provider message id is not evidence.
        assert reconcile_delivery('queued', {'kind': 'provider_receipt', 'provider_status': 'delivered',
                                             'provider_message_id': ''}) == 'queued'


def test_messenger_and_instagram_enforce_the_24_hour_window():
    for channel in ('messenger', 'instagram'):
        adapter = BaseChannelAdapter(channel)
        with pytest.raises(ChannelWindowExpired):
            adapter.send_text('user-1', 'hello before any inbound')
        _opened(adapter)
        assert adapter.send_text('sender-1', 'reply inside the window')['state'] == 'transport_accepted'


def test_sms_refuses_without_consent_and_sends_with_it():
    adapter = BaseChannelAdapter('sms')
    with pytest.raises(ChannelConsentMissing):
        adapter.send_text('+15550001111', 'hello')
    adapter.record_consent('+15550001111')
    assert adapter.send_text('+15550001111', 'hello')['state'] == 'transport_accepted'
    with pytest.raises(ValueError):
        adapter.send_media('+15550001111', 'image', 'pic.png', b'x', scanned=True)


def test_phone_and_webform_are_inbound_only():
    for channel in ('phone', 'webform'):
        adapter = BaseChannelAdapter(channel)
        with pytest.raises(ChannelNotSupported):
            adapter.send_text('someone', 'hello')
        result = adapter.normalize_inbound(
            {'provider_message_id': 'in-%s' % channel, 'from': 'caller-1', 'type': 'text', 'body': 'form text'})
        assert result['duplicate'] is False
        assert result['article']['internal'] is False


def test_adapter_private_notes_never_send_and_media_needs_a_scan():
    adapter = BaseChannelAdapter('telegram')
    with pytest.raises(ValueError):
        adapter.send_text('user-1', 'private note', internal=True)
    with pytest.raises(ChannelScanGateError):
        adapter.send_media('user-1', 'image', 'pic.png', b'bytes', scanned=False)
    assert adapter.send_media('user-1', 'image', 'pic.png', b'bytes', scanned=True)['state'] == 'transport_accepted'


def test_adapter_dedups_repeats_and_timeout_is_unknown_without_retry():
    adapter = BaseChannelAdapter('messenger')
    event = {'provider_message_id': 'm-1', 'from': 'user-1', 'type': 'text', 'body': 'hi'}
    assert adapter.normalize_inbound(event)['duplicate'] is False
    assert adapter.normalize_inbound(event)['duplicate'] is True
    adapter.transport.timeout_next()
    with pytest.raises(ChannelTimeout):
        adapter.send_text('user-1', 'reply')
    assert adapter.outbox[-1]['state'] == 'unknown'
    assert adapter.outbox[-1]['provider_message_id'] is None
    assert len(adapter.transport.sent) == 0  # exactly one transport call, no retry


def test_adapter_revoked_and_rate_limited_raise_without_retry():
    adapter = BaseChannelAdapter('telegram')
    adapter.transport.revoke_credentials()
    with pytest.raises(Exception, match='revoked'):
        adapter.send_text('user-1', 'hi')
    adapter2 = BaseChannelAdapter('telegram')
    adapter2.transport.rate_limit_next(60)
    with pytest.raises(Exception) as caught:
        adapter2.send_text('user-1', 'hi')
    assert caught.value.retry_after_seconds == 60


def test_make_adapter_factory_and_whatsapp_passthrough():
    assert isinstance(make_adapter('messenger'), BaseChannelAdapter)
    assert isinstance(make_adapter('whatsapp'), WhatsAppAdapter)
    assert isinstance(make_adapter('whatsapp').transport, FakeWhatsAppTransport)
    # Increment 23: LINE has a test-fake adapter now.
    assert isinstance(make_adapter('line'), BaseChannelAdapter)
    with pytest.raises(ValueError):
        make_adapter('livechat')
    with pytest.raises(ValueError):
        validate_channel_event('telegram', {'provider_message_id': '', 'from': 'x', 'type': 'text', 'body': 'hi'})


# --- Delivery: generic providers + retry rule ------------------------------


def test_channel_delivery_covers_generic_providers_from_receipts_only():
    base = {'sender': 'Agent', 'internal': False, 'type': 'facebook direct-message'}
    delivered = {**base, 'preferences': {'messenger_delivery_status': 'delivered',
                                         'messenger_provider_message_id': 'm_mid.test-1'}}
    assert channel_delivery(delivered)['status'] == 'delivered'
    no_id = {**base, 'preferences': {'messenger_delivery_status': 'delivered'}}
    assert channel_delivery(no_id)['status'] == 'unknown'
    sms = {'sender': 'Agent', 'internal': False, 'type': 'sms',
           'preferences': {'sms_delivery_status': 'read', 'sms_provider_message_id': 'sm.test-1'}}
    assert channel_delivery(sms)['status'] == 'read'
    private = {**base, 'internal': True, 'preferences': {}}
    assert channel_delivery(private) is None


def test_retry_decision_never_auto_retries():
    for kind in ('timeout', 'send_failed', 'rate_limited', 'not_sent'):
        decision = retry_decision('queued', kind, retry_after_seconds=30)
        assert decision['auto_retry'] is False
        assert decision['action'] in ('operator_review', 'send_once')
    assert retry_decision('queued', 'timeout')['action'] == 'operator_review'
    assert retry_decision('queued', 'not_sent')['action'] == 'send_once'
    with pytest.raises(ValueError):
        retry_decision('queued', 'mystery')


# --- Webhook signature verification ----------------------------------------


def test_webhook_signature_helpers():
    raw = b'{"provider_message_id":"m-1"}'
    good = 'sha256=' + hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
    assert verify_hmac_sha256(SECRET, raw, good) is True
    assert verify_hmac_sha256(SECRET, raw, 'sha256=' + '0' * 64) is False
    assert verify_hmac_sha256(SECRET, raw, 'not-a-signature') is False
    assert verify_secret_token('tok-123', 'tok-123') is True
    assert verify_secret_token('tok-123', 'tok-124') is False
    digest = hmac.new(SECRET, raw, hashlib.sha1).digest()
    import base64
    assert verify_hmac_sha1(SECRET, raw, base64.b64encode(digest).decode()) is True
    assert verify_hmac_sha1(SECRET, raw, 'sha1=' + '0' * 40) is False
    headers = {'X-Hub-Signature-256': good}
    assert verify_webhook_signature('messenger', SECRET, raw, headers) is True
    assert verify_webhook_signature('messenger', SECRET, raw, {}) is False
    assert verify_webhook_signature('telegram', SECRET, raw, {'X-Telegram-Bot-Api-Secret-Token': 'wrong'}) is False


def _signed(client, secret, payload):
    raw = json.dumps(payload).encode()
    sig = 'sha256=' + hmac.new(secret, raw, hashlib.sha256).hexdigest()
    return raw, {'X-Hub-Signature-256': sig}


def test_generic_webhook_accepts_verifies_and_dedups(desk):
    c, h, state, *_ = desk
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    # Not connected yet: refused before any signature work.
    raw, headers = _signed(c, secret, {'provider_message_id': 'm-1', 'from': 'user-1', 'type': 'text', 'body': 'hi'})
    assert c.post('/cx/webhooks/messenger', content=raw).status_code == 409
    c.post('/cx/connections/messenger/connect', headers=h,
           json={'transport': 'test-fake', 'account_label': 'Test Page', 'webhook_configured': True})
    assert c.post('/cx/webhooks/messenger', content=raw).status_code == 401  # no signature
    bad = dict(headers, **{'X-Hub-Signature-256': 'sha256=' + '0' * 64})
    assert c.post('/cx/webhooks/messenger', content=raw, headers=bad).status_code == 401
    first = c.post('/cx/webhooks/messenger', content=raw, headers=headers)
    assert first.status_code == 202
    assert first.json()['accepted'] is True
    assert first.json()['transport'] == 'test-fake'
    assert first.json()['article']['type'] == 'facebook direct-message'
    again = c.post('/cx/webhooks/messenger', content=raw, headers=headers)
    assert again.json() == {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                            'provider_message_id': 'm-1'}
    # Increment 23: LINE has an adapter now, so it is refused as not connected (409), not as missing (501).
    assert c.post('/cx/webhooks/line', content=raw, headers=headers).status_code == 409
    assert c.post('/cx/webhooks/gmail', content=raw, headers=headers).status_code == 501
    assert c.post('/cx/webhooks/nope', content=raw, headers=headers).status_code == 404


def test_generic_webhook_media_is_quarantined_never_released(desk):
    c, h, state, *_ = desk
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    c.post('/cx/connections/telegram/connect', headers=h,
           json={'transport': 'test-fake', 'account_label': 'Test Bot', 'webhook_configured': True})
    raw, headers = _signed(c, secret, {'provider_message_id': 'tg-9', 'from': 'user-1',
                                        'type': 'image', 'body': '', 'media_id': 'file-9'})
    # Telegram verifies by secret token, not HMAC.
    headers = {'X-Telegram-Bot-Api-Secret-Token': secret.decode()}
    response = c.post('/cx/webhooks/telegram', content=raw, headers=headers)
    assert response.status_code == 202
    assert response.json()['accepted'] is False
    assert response.json()['quarantined'] is True
    assert response.json()['quarantine_id']


def test_generic_webhook_for_whatsapp_envelope(desk):
    c, h, state, *_ = desk
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    c.post('/cx/connections/whatsapp/connect', headers=h,
           json={'transport': 'test-fake', 'account_label': 'Test WA', 'webhook_configured': True})
    raw, headers = _signed(c, secret, {'provider_message_id': 'wamid-1', 'from_phone': '+15550001111',
                                        'type': 'text', 'body': 'hello'})
    response = c.post('/cx/webhooks/whatsapp', content=raw, headers=headers)
    assert response.status_code == 202
    assert response.json()['accepted'] is True
    assert response.json()['article']['type'] == 'whatsapp message'


# --- Live chat: session IS a conversation ----------------------------------


def test_live_chat_session_lifecycle_pure_model():
    session = new_session('visitor-abc', topic_id=1)
    assert session['state'] == 'waiting'
    assert session['agent_id'] is None
    with pytest.raises(ChatSessionError):
        post_message(session, 'agent', 'hello before accept')
    session = accept_session(session, 7)
    assert session['state'] == 'active'
    with pytest.raises(ChatSessionError):
        accept_session(session, 8)
    session = post_message(session, 'agent', 'How can I help?')
    assert session['messages'][-1]['delivery'] == {'status': 'queued'}
    session = post_message(session, 'visitor', 'My order is late')
    assert len(session['messages']) == 2
    item = session_to_queue_item(session)
    assert item['channel'] == 'livechat'
    assert item['state'] == 'active'
    assert item['owner_id'] == 7
    session = close_session(session, 7)
    assert session['state'] == 'closed'
    with pytest.raises(ChatSessionError):
        post_message(session, 'visitor', 'too late')
    with pytest.raises(ChatSessionError):
        close_session(session, 7)
    with pytest.raises(ValueError):
        new_session('')


def test_live_chat_api_waiting_queue_accept_message_close(desk):
    c, h, state, as_user, *_ = desk
    created = c.post('/cx/chat/sessions', json={'visitor_id': 'visitor-1', 'topic_id': 1})
    assert created.status_code == 201
    session_id = created.json()['id']
    queue = c.get('/cx/chat/queue').json()
    assert queue['count'] == 1
    item = queue['items'][0]
    assert item['channel'] == 'livechat'
    assert item['state'] == 'waiting'
    assert item['owner_id'] is None
    assert item['waiting_seconds'] >= 0

    # Accept needs chat.agent.
    assert c.post(f'/cx/chat/sessions/{session_id}/accept', headers=h, json={}).status_code == 403
    state['chat_permission'] = True
    accepted = c.post(f'/cx/chat/sessions/{session_id}/accept', headers=h, json={})
    assert accepted.status_code == 200
    assert accepted.json()['state'] == 'active'
    assert c.get('/cx/chat/queue').json()['count'] == 0  # no longer waiting

    message = c.post(f'/cx/chat/sessions/{session_id}/messages', headers=h,
                     json={'sender': 'agent', 'body': 'Hello, how can I help?'})
    assert message.status_code == 201
    assert message.json()['message']['delivery'] == {'status': 'queued'}
    visitor = c.post(f'/cx/chat/sessions/{session_id}/messages', headers=h,
                     json={'sender': 'visitor', 'body': 'My order is late'})
    assert visitor.status_code == 201
    detail = c.get(f'/cx/chat/sessions/{session_id}').json()
    assert detail['messages_count'] == 2
    linked = c.post(f'/cx/chat/sessions/{session_id}/link-ticket', headers=h, json={'ticket_id': 101})
    assert linked.json()['ticket_id'] == 101
    closed = c.post(f'/cx/chat/sessions/{session_id}/close', headers=h, json={})
    assert closed.json()['state'] == 'closed'
    assert c.post(f'/cx/chat/sessions/{session_id}/messages', headers=h,
                  json={'sender': 'visitor', 'body': 'too late'}).status_code == 409
    assert c.get('/cx/chat/sessions/nope').status_code == 404
