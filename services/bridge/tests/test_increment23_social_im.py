"""Increment 23: Social + IM — registry, new adapters, social helpers,
IM hub helpers, webhook signatures, delivery mapping.

Everything here runs on the test transport or in memory. No test
contacts a provider, holds a credential, or claims a live connection.
Endpoint tests for ``social.py`` / ``im_hub.py`` are NOT in this file:
their routers are registered in ``api.py`` at push time (see
increment-23/TESTS-TO-RUN.md), so the test app does not serve them
yet. The pure functions and adapters below are the testable seam
until then.

NOT RUN — see increment-23/TESTS-TO-RUN.md (local runs blocked
pending the user's go-ahead; CI is the gate).
"""
import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import pytest

from priyo_bridge.channel_adapters import (
    BaseChannelAdapter,
    ChannelNotSupported,
    ChannelScanGateError,
    ChannelTimeout,
    ChannelWindowExpired,
    FakeTransport,
    make_adapter,
    validate_channel_event,
)
from priyo_bridge.channel_registry import (
    ADAPTER_CHANNELS,
    CHANNELS,
    IM_CHANNELS,
    SOCIAL_CHANNELS,
    inventory_summary,
)
from priyo_bridge.connections import connect_decision
from priyo_bridge.delivery import channel_delivery, reconcile_delivery, retry_decision
from priyo_bridge.im_hub import conversation_key, window_open_from
from priyo_bridge.social import (
    SOCIAL_POST_LIMITS,
    keyword_matches,
    normalize_keyword,
    normalize_keywords,
    social_post_title,
    ticket_payload_for_post,
)
from priyo_bridge.webhooks import verify_hmac_sha1, verify_hmac_sha256, verify_webhook_signature

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
SECRET = b'test-webhook-secret'

NEW_CHANNELS = ('line', 'wechat', 'wecom', 'x', 'discord')


# --- Registry ------------------------------------------------------------


def test_no_channel_is_missing_any_more():
    summary = inventory_summary()
    # Consolidation: increment 27 landed, so the 88 integrations are
    # test-transport now (was integrations_missing 7 pre-union).
    assert summary == {'implemented': 1, 'implemented_native': 4, 'test_transport': 13,
                       'missing': 0, 'integrations_missing': 0,
                       'integrations_test_transport': 88, 'integrations_total': 88,
                       'total_channels': 18}
    assert len(CHANNELS) == 18
    for channel in NEW_CHANNELS:
        entry = CHANNELS[channel]
        assert entry['implementation'] == 'test_transport', channel
        assert entry['transport'] == 'test-fake', channel
        assert entry['user_supply'], channel


def test_social_and_im_groupings():
    assert SOCIAL_CHANNELS == frozenset({'facebook', 'x', 'instagram'})
    assert IM_CHANNELS == frozenset(
        {'whatsapp', 'telegram', 'line', 'wechat', 'wecom', 'messenger', 'instagram'})
    for channel in SOCIAL_CHANNELS | IM_CHANNELS:
        assert channel in ADAPTER_CHANNELS, channel
    # Business Messaging is Meta's umbrella name, not a separate channel.
    assert 'business_messaging' not in CHANNELS


def test_new_channels_connect_on_test_fake_only():
    for channel in NEW_CHANNELS:
        record = connect_decision(channel, 'test-fake', account_label='Test account')
        assert record['status'] == 'connected_test'
        assert record['health'] == 'ok'
        assert record['live_qualified'] is False
        assert record['enabled'] is True


# --- New adapters ----------------------------------------------------------


@pytest.mark.parametrize('channel', NEW_CHANNELS)
def test_make_adapter_new_channels(channel):
    adapter = make_adapter(channel)
    assert isinstance(adapter, BaseChannelAdapter)
    assert adapter.transport.TRANSPORT == 'test-fake'


@pytest.mark.parametrize('channel', NEW_CHANNELS)
def test_new_adapters_send_text_and_dedup(channel):
    adapter = make_adapter(channel)
    # WeChat has a 48h window: seed a recent customer message first,
    # the way im_hub seeds the adapter from the stored conversation.
    if adapter.spec['window_hours'] is not None:
        adapter.last_inbound_at['sender-1'] = NOW - timedelta(hours=1)
    sent = adapter.send_text('sender-1', 'Hello from Priyo.', now=NOW)
    assert sent['state'] == 'transport_accepted'
    assert sent['provider_message_id'].startswith(adapter.spec['id_prefix'])
    assert sent['transport'] == 'test-fake'
    event = {'provider_message_id': 'evt-1', 'from': 'sender-1',
             'type': 'text', 'body': 'Thanks!', 'media_id': None}
    first = adapter.normalize_inbound(event, now=NOW)
    assert first['duplicate'] is False
    assert first['article']['type'] == CHANNELS[channel]['article_type']
    assert adapter.normalize_inbound(event, now=NOW)['duplicate'] is True


def test_wechat_window_is_48h_and_enforced():
    adapter = make_adapter('wechat')
    assert adapter.spec['window_hours'] == 48
    with pytest.raises(ChannelWindowExpired):
        adapter.send_text('wx-user', 'Hello.', now=NOW)
    adapter.last_inbound_at['wx-user'] = NOW - timedelta(hours=47)
    assert adapter.send_text('wx-user', 'Hello.', now=NOW)['state'] == 'transport_accepted'
    adapter.last_inbound_at['wx-user'] = NOW - timedelta(hours=49)
    with pytest.raises(ChannelWindowExpired):
        adapter.send_text('wx-user', 'Too late.', now=NOW)


def test_line_has_no_window_and_discord_media_gate():
    adapter = make_adapter('line')
    assert adapter.spec['window_hours'] is None
    assert adapter.send_text('line-user', 'Hello.', now=NOW)['state'] == 'transport_accepted'
    discord = make_adapter('discord')
    with pytest.raises(ChannelScanGateError):
        discord.send_media('dc-user', 'image', 'pic.png', b'bytes', scanned=False)
    assert discord.send_media(
        'dc-user', 'image', 'pic.png', b'bytes', scanned=True)['state'] == 'transport_accepted'


def test_publish_post_is_public_and_never_auto_republished():
    adapter = make_adapter('x')
    posted = adapter.publish_post('Hello from Priyo.')
    assert posted['state'] == 'transport_accepted'
    assert posted['visibility'] == 'public'
    assert posted['provider_message_id'].startswith('x.test-')
    reply = adapter.publish_post('Thanks for writing in.', in_reply_to='x.test-9')
    assert reply['in_reply_to'] == 'x.test-9'
    adapter.transport.timeout_next()
    with pytest.raises(ChannelTimeout):
        adapter.publish_post('This one is ambiguous.')
    unknown = adapter.outbox[-1]
    assert unknown['state'] == 'unknown'
    assert unknown['provider_message_id'] is None
    phone = make_adapter('phone')
    with pytest.raises(ChannelNotSupported):
        phone.publish_post('Call logs cannot post.')


def test_window_seeding_uses_the_stored_conversation_clock():
    # The adapter is stateless across requests; im_hub seeds it from the
    # stored conversation's last_customer_at before sending.
    adapter = make_adapter('whatsapp')
    adapter.last_inbound_at['+15550001111'] = NOW - timedelta(hours=2)
    assert adapter.window_open('+15550001111', now=NOW) is True
    adapter.last_inbound_at['+15550001111'] = NOW - timedelta(hours=25)
    assert adapter.window_open('+15550001111', now=NOW) is False


# --- Social pure functions -------------------------------------------------


def test_normalize_keywords():
    assert normalize_keywords([' Refund ', 'refund', 'DELIVERY']) == ['refund', 'delivery']
    assert normalize_keywords([]) == []
    with pytest.raises(ValueError):
        normalize_keywords(['x'])
    with pytest.raises(ValueError):
        normalize_keywords(['ok'] * 11)
    with pytest.raises(ValueError):
        normalize_keyword('x' * 81)


def test_keyword_matches_is_case_insensitive_substring():
    assert keyword_matches('My REFUND never arrived', ['refund', 'outage']) == ['refund']
    assert keyword_matches('All good here', ['refund']) == []
    assert keyword_matches('', ['refund']) == []


def test_social_post_limits():
    assert SOCIAL_POST_LIMITS == {'facebook': 5000, 'x': 280, 'instagram': 2200}


def test_social_post_title_and_ticket_payload():
    post = {'channel': 'facebook', 'author_handle': 'Ayesha',
            'provider_message_id': 'fb.test-1',
            'text': 'My delivery is late and I need help with the refund.'}
    title = social_post_title('facebook', post['text'])
    assert title.startswith('[Facebook]')
    assert len(title) <= 200
    payload = ticket_payload_for_post(post, 3)
    assert payload['group_id'] == 3
    assert payload['priority_id'] == 2
    assert payload['kind'] == 'note'
    assert payload['customer'] is None
    assert 'Ayesha' in payload['body']
    assert 'fb.test-1' in payload['body']


# --- IM hub pure functions -------------------------------------------------


def test_conversation_key_is_stable_and_channel_scoped():
    assert conversation_key('line', 'u123') == conversation_key('line', 'u123')
    assert conversation_key('line', 'u123') != conversation_key('wechat', 'u123')
    assert conversation_key('line', 'u123') != conversation_key('line', 'u124')
    assert len(conversation_key('line', 'u123')) == 32


def test_window_open_from():
    assert window_open_from(None, None, now=NOW) is True
    assert window_open_from(None, 24, now=NOW) is False
    assert window_open_from(NOW - timedelta(hours=23), 24, now=NOW) is True
    assert window_open_from(NOW - timedelta(hours=25), 24, now=NOW) is False
    assert window_open_from(NOW - timedelta(hours=47), 48, now=NOW) is True


def test_im_receipts_are_receipt_only_and_never_auto_retry():
    assert reconcile_delivery('transport_accepted', {
        'kind': 'provider_receipt', 'provider_status': 'delivered',
        'provider_message_id': 'line.test-1'}) == 'delivered'
    # No provider message id: not evidence, state does not move.
    assert reconcile_delivery('transport_accepted', {
        'kind': 'provider_receipt', 'provider_status': 'delivered',
        'provider_message_id': ''}) == 'transport_accepted'
    assert retry_decision('failed', 'send_failed')['auto_retry'] is False
    assert retry_decision('unknown', 'timeout')['auto_retry'] is False


def test_channel_delivery_covers_new_article_types():
    for article_type, provider in (
            ('line message', 'line'), ('wechat message', 'wechat'),
            ('wecom message', 'wecom'), ('twitter direct-message', 'x'),
            ('twitter status', 'x'), ('discord message', 'discord')):
        article = {'type': article_type, 'sender': 'Agent', 'internal': False,
                   'preferences': {'%s_delivery_status' % provider: 'delivered',
                                   '%s_provider_message_id' % provider: '%s.test-1' % provider}}
        assert channel_delivery(article)['status'] == 'delivered', article_type
        # Delivered without a provider message id is not evidence.
        article['preferences'] = {'%s_delivery_status' % provider: 'delivered'}
        assert channel_delivery(article)['status'] == 'unknown', article_type


# --- Webhook signatures for the new channels -------------------------------


def test_webhook_signatures_new_channels():
    raw = b'{"provider_message_id":"evt-1"}'
    sha256_sig = 'sha256=' + hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
    sha1_sig = 'sha1=' + hmac.new(SECRET, raw, hashlib.sha1).hexdigest()
    headers = {'X-Hub-Signature-256': sha256_sig}
    for channel in ('line', 'wecom', 'x', 'discord'):
        assert verify_webhook_signature(channel, SECRET, raw, headers) is True, channel
        assert verify_webhook_signature(channel, SECRET, raw, {}) is False, channel
    assert verify_hmac_sha256(SECRET, raw, sha256_sig) is True
    assert verify_hmac_sha1(SECRET, raw, sha1_sig) is True
    assert verify_webhook_signature('wechat', SECRET, raw, {
        'X-Hub-Signature': sha1_sig}) is True
    assert verify_webhook_signature('wechat', SECRET, raw, {}) is False


def test_new_channel_events_validate():
    event = {'provider_message_id': 'evt-1', 'from': 'u123',
             'type': 'text', 'body': 'Hello', 'media_id': None}
    for channel in NEW_CHANNELS:
        assert validate_channel_event(channel, event)['type'] == 'text', channel
    with pytest.raises(ValueError):
        validate_channel_event('x', {**event, 'type': 'sticker'})
    with pytest.raises(ValueError):
        validate_channel_event('line', {**event, 'body': ''})
