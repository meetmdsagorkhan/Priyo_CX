"""Phase 2: unified timeline, WhatsApp adapter (test transport), delivery
reconciliation, per-channel media pipeline.

Live WhatsApp qualification is NOT covered here: no real WhatsApp
Business account or credentials exist in this checkout, so every
provider interaction below runs against FakeWhatsAppTransport.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest

from test_inbox import desk  # noqa: F401
from priyo_bridge.attachments import (
    Upload,
    channel_media_limits,
    media_gate,
    prepare_channel_uploads,
    quarantine_record,
)
from priyo_bridge.channel_adapter import (
    FakeWhatsAppTransport,
    WhatsAppAdapter,
    WhatsAppCredentialsRevoked,
    WhatsAppRateLimited,
    WhatsAppScanGateError,
    WhatsAppTemplateNotApproved,
    WhatsAppTimeout,
    WhatsAppWindowExpired,
)
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.delivery import channel_delivery, reconcile_delivery


NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def article(article_id, created_at, **extra):
    row = {'id': article_id, 'ticket_id': 101, 'sender': 'Customer', 'type': 'email', 'internal': False, 'body': 'Body %d' % article_id, 'created_at': created_at}
    row.update(extra)
    return row


# --- Unified timeline ------------------------------------------------------


def test_timeline_merges_channels_in_time_order_without_duplicates(desk):
    c, h, state, *_ = desk
    state['articles'] = [
        article(3, '2026-11-25T14:00:03Z', type='whatsapp message', sender='Customer', body='WhatsApp follow-up'),
        article(1, '2026-11-25T14:00:01Z', type='email', sender='Customer', body='First email'),
        article(2, '2026-11-25T14:00:02Z', type='web', sender='Customer', body='Web reply'),
        article(1, '2026-11-25T14:00:01Z', type='email', sender='Customer', body='Duplicate email copy'),
        article(4, '2026-11-25T14:00:04Z', type='note', sender='Agent', internal=True, body='Private note'),
    ]
    context = c.get('/cx/desk/tickets/101').json()
    assert [m['id'] for m in context['messages']] == [1, 2, 3, 4]
    assert [m['channel'] for m in context['messages']] == ['email', 'web', 'whatsapp', 'note']
    assert [m['visibility'] for m in context['messages']] == ['public', 'public', 'public', 'private']
    assert context['channels'] == ['email', 'note', 'web', 'whatsapp']
    assert context['can_reply_whatsapp'] is False


def test_timeline_treats_unknown_visibility_as_private_and_hides_its_delivery(desk):
    c, h, state, *_ = desk
    state['articles'] = [
        article(1, '2026-11-25T14:00:01Z', type='email', sender='Agent', internal=False, body='Outbound', preferences={'delivery_status': 'success'}),
        article(2, '2026-11-25T14:00:02Z', type='note', sender='Agent', internal=None, body='Unknown visibility note'),
    ]
    messages = c.get('/cx/desk/tickets/101').json()['messages']
    assert messages[0]['visibility'] == 'public'
    assert messages[0]['delivery'] == {'status': 'transport_accepted', 'attempts': None, 'updated_at': None}
    assert messages[1]['visibility'] == 'private'
    assert messages[1]['delivery'] is None
    assert 'Unknown visibility note' in messages[1]['body']


def test_whatsapp_delivery_needs_a_provider_receipt(desk):
    c, h, state, *_ = desk
    state['articles'] = [
        article(1, '2026-11-25T14:00:01Z', type='whatsapp message', sender='Agent', body='Outbound WA', preferences={'whatsapp_delivery_status': 'delivered', 'whatsapp_provider_message_id': 'wamid.live-1'}),
        article(2, '2026-11-25T14:00:02Z', type='whatsapp message', sender='Agent', body='Unproven WA', preferences={'whatsapp_delivery_status': 'delivered'}),
    ]
    messages = c.get('/cx/desk/tickets/101').json()['messages']
    assert messages[0]['delivery']['status'] == 'delivered'
    assert messages[0]['delivery']['provider_message_id'] == 'wamid.live-1'
    # Same provider status, no provider message id: not evidence.
    assert messages[1]['delivery']['status'] == 'unknown'


# --- Delivery reconciliation ----------------------------------------------


@pytest.mark.parametrize('current,event,wanted', [
    ('queued', {'kind': 'transport_accepted'}, 'transport_accepted'),
    ('queued', {'kind': 'provider_receipt', 'provider_status': 'delivered', 'provider_message_id': 'wamid-1'}, 'delivered'),
    ('queued', {'kind': 'provider_receipt', 'provider_status': 'delivered', 'provider_message_id': ''}, 'queued'),
    ('queued', {'kind': 'provider_receipt', 'provider_status': 'delivered'}, 'queued'),
    ('queued', {'kind': 'provider_receipt', 'provider_status': 'bogus', 'provider_message_id': 'wamid-1'}, 'queued'),
    ('transport_accepted', {'kind': 'provider_receipt', 'provider_status': 'read', 'provider_message_id': 'wamid-1'}, 'read'),
    ('delivered', {'kind': 'provider_receipt', 'provider_status': 'read', 'provider_message_id': 'wamid-1'}, 'read'),
    ('read', {'kind': 'provider_receipt', 'provider_status': 'failed', 'provider_message_id': 'wamid-1'}, 'read'),
    ('delivered', {'kind': 'provider_receipt', 'provider_status': 'delivered', 'provider_message_id': 'wamid-1'}, 'delivered'),
    ('failed', {'kind': 'provider_receipt', 'provider_status': 'delivered', 'provider_message_id': 'wamid-1'}, 'failed'),
    ('transport_accepted', {'kind': 'timeout'}, 'unknown'),
    ('delivered', {'kind': 'timeout'}, 'delivered'),
    ('queued', {'kind': 'send_failed'}, 'failed'),
    ('attempt_failed', {'kind': 'provider_receipt', 'provider_status': 'delivered', 'provider_message_id': 'wamid-1'}, 'failed'),
])
def test_delivery_advances_only_on_provider_evidence(current, event, wanted):
    assert reconcile_delivery(current, event) == wanted


def test_channel_delivery_never_claims_delivery_for_private_or_inbound():
    assert channel_delivery({'type': 'email', 'sender': 'Agent', 'internal': True}) is None
    assert channel_delivery({'type': 'email', 'sender': 'Customer', 'internal': False}) is None
    assert channel_delivery({'type': 'whatsapp message', 'sender': 'Agent', 'internal': False, 'preferences': {'whatsapp_delivery_status': 'read', 'whatsapp_provider_message_id': 'wamid-9'}})['status'] == 'read'


# --- WhatsApp adapter (fake transport) --------------------------------------


def adapter(**kwargs):
    # Pin the adapter clock to NOW. The inbound seeds below are recorded
    # at NOW, and a send with no explicit `now` is judged against the
    # adapter clock — so the clock must be NOW too. Without this, the
    # inside-window tests silently became time-bombs: they passed only
    # while the suite ran within 24 hours of NOW (2026-12-04 12:00 UTC)
    # and failed once real time crossed NOW + 24h. That is exactly what
    # CI run 8 showed — the SQLite run passed before the boundary and
    # the Postgres re-run in the same job failed after it, with
    # WhatsAppWindowExpired on every inside-window send. The 24-hour
    # window rule itself is unchanged; only the test clock is fixed.
    kwargs.setdefault('now', NOW)
    return WhatsAppAdapter(FakeWhatsAppTransport(), approved_templates={'order_update'}, identity_store={'+8801700000001': 30}, **kwargs)


def inbound(adapter, phone='+8801700000001', when=NOW):
    return adapter.normalize_inbound({'provider_message_id': 'wamid-in-1', 'from_phone': phone, 'type': 'text', 'body': 'আমার অর্ডার কোথায়?'}, now=when)


def test_whatsapp_plain_and_bengali_text_inside_window():
    wa = adapter()
    assert inbound(wa)['article']['body'] == 'আমার অর্ডার কোথায়?'
    receipt = wa.send_text('+8801700000001', 'আপনার অর্ডার পথে আছে। Order #100101 is on its way.')
    assert receipt['state'] == 'transport_accepted'
    assert receipt['transport'] == 'test-fake'
    assert receipt['provider_message_id'].startswith('wamid.test-')
    assert wa.transport.sent[0]['body'].startswith('আপনার অর্ডার')


def test_whatsapp_inside_window_flow_does_not_depend_on_wall_clock():
    # Regression test for the CI run-8 failure: the inside-window tests
    # seed inbound at NOW but sent against the real wall clock, so they
    # passed only while the suite ran within 24 hours of NOW and failed
    # once real time crossed NOW + 24h (SQLite run passed, Postgres
    # re-run in the same job failed, identical WhatsAppWindowExpired).
    # The adapter() helper pins the adapter clock to NOW, so this flow
    # must succeed no matter when the suite runs.
    wa = adapter()
    inbound(wa)
    assert wa.window_open('+8801700000001') is True
    receipt = wa.send_text('+8801700000001', 'Still inside the window.')
    assert receipt['state'] == 'transport_accepted'


def test_whatsapp_free_form_refused_outside_window_but_template_allowed():
    wa = adapter()
    with pytest.raises(WhatsAppWindowExpired):
        wa.send_text('+8801700000001', 'Hello?')
    receipt = wa.send_text('+8801700000001', 'Your order shipped.', template_name='order_update')
    assert receipt['state'] == 'transport_accepted'
    with pytest.raises(WhatsAppTemplateNotApproved):
        wa.send_text('+8801700000001', 'Hi', template_name='not_approved')


def test_whatsapp_window_closes_24_hours_after_last_inbound():
    wa = adapter()
    inbound(wa, when=NOW - timedelta(hours=25))
    with pytest.raises(WhatsAppWindowExpired):
        wa.send_text('+8801700000001', 'Too late', now=NOW)


@pytest.mark.parametrize('media_type', ['image', 'audio', 'video', 'document', 'sticker'])
def test_whatsapp_each_media_type_requires_scan_gate(media_type):
    wa = adapter()
    inbound(wa)
    with pytest.raises(WhatsAppScanGateError):
        wa.send_media('+8801700000001', media_type, 'file.bin', b'bytes', scanned=False)
    receipt = wa.send_media('+8801700000001', media_type, 'file.bin', b'bytes', scanned=True)
    assert receipt['state'] == 'transport_accepted' and receipt['type'] == media_type


def test_whatsapp_media_limits_and_unknown_types_refused():
    wa = adapter()
    inbound(wa)
    with pytest.raises(ValueError):
        wa.send_media('+8801700000001', 'location', 'x.bin', b'bytes', scanned=True)
    with pytest.raises(ValueError):
        wa.send_media('+8801700000001', 'image', 'big.png', b'x' * (16 * 1024 * 1024 + 1), scanned=True)


def test_whatsapp_repeat_inbound_delivery_creates_one_article():
    wa = adapter()
    first = inbound(wa)
    assert first['duplicate'] is False and first['article']['internal'] is False
    assert first['customer_id'] == 30 and first['identity_new'] is False
    again = wa.normalize_inbound({'provider_message_id': 'wamid-in-1', 'from_phone': '+8801700000001', 'type': 'text', 'body': 'আমার অর্ডার কোথায়?'}, now=NOW)
    assert again == {'duplicate': True, 'provider_message_id': 'wamid-in-1'}


def test_whatsapp_identity_reconnects_but_never_silently_merges():
    wa = adapter()
    assert wa.resolve_identity('+8801700000001') == {'phone': '+8801700000001', 'customer_id': 30, 'new': False}
    assert wa.resolve_identity('+8801900000002') == {'phone': '+8801900000002', 'customer_id': None, 'new': True}


def test_whatsapp_private_notes_are_never_sent():
    wa = adapter()
    inbound(wa)
    with pytest.raises(ValueError, match='Private notes are never sent'):
        wa.send_text('+8801700000001', 'Internal only', internal=True)


def test_whatsapp_revoked_credentials_and_rate_limit_refuse_without_sending():
    wa = adapter()
    inbound(wa)
    wa.transport.revoke_credentials()
    with pytest.raises(WhatsAppCredentialsRevoked):
        wa.send_text('+8801700000001', 'Hello')
    assert wa.transport.sent == []
    wa2 = adapter()
    inbound(wa2)
    wa2.transport.rate_limit_next(60)
    with pytest.raises(WhatsAppRateLimited) as exc:
        wa2.send_text('+8801700000001', 'Hello')
    assert exc.value.retry_after_seconds == 60
    assert wa2.transport.sent == []


def test_whatsapp_timeout_is_ambiguous_and_never_retried_automatically():
    wa = adapter()
    inbound(wa)
    wa.transport.timeout_next()
    with pytest.raises(WhatsAppTimeout):
        wa.send_text('+8801700000001', 'Hello')
    assert len(wa.transport.sent) == 0
    assert wa.outbox[0]['state'] == 'unknown'
    assert wa.apply_receipt(None, 'delivered', 'unknown') == 'unknown'


def test_whatsapp_receipt_reconciliation():
    wa = adapter()
    assert wa.apply_receipt('wamid-1', 'delivered', 'queued') == 'delivered'
    assert wa.apply_receipt('wamid-1', 'read', 'delivered') == 'read'
    assert wa.apply_receipt('', 'delivered', 'queued') == 'queued'


# --- Per-channel media pipeline --------------------------------------------


def test_channel_media_limits_differ_and_gate_refuses_unscanned():
    assert channel_media_limits('whatsapp')['max_file_bytes'] == 16 * 1024 * 1024
    assert channel_media_limits('email')['max_file_bytes'] == 5 * 1024 * 1024
    assert channel_media_limits('unknown-channel')['max_file_bytes'] == 5 * 1024 * 1024
    assert media_gate('whatsapp', 'photo.png', b'bytes', scanned=False)['allowed'] is False
    assert media_gate('whatsapp', 'photo.png', b'x' * (17 * 1024 * 1024), scanned=True)['allowed'] is False
    assert media_gate('whatsapp', 'photo.png', b'bytes', scanned=True)['allowed'] is True


def test_channel_uploads_enforce_file_count():
    uploads = [Upload(filename='a.txt', data=base64.b64encode(b'hi').decode()) for _ in range(4)]
    with pytest.raises(Exception):
        prepare_channel_uploads('whatsapp', uploads)


def test_quarantine_record_keeps_metadata_only(desk):
    c, h, state, as_user, sessions, _ = desk
    with sessions.begin() as db:
        record_id = quarantine_record(db, channel='whatsapp', filename='bad.exe', size=123, reason='Blocked by scan gate.', ticket_id=101, author_id=3)
        row = db.get(WorkspaceRecord, record_id)
        assert row.kind == 'media_quarantine' and row.data['filename'] == 'bad.exe'
        assert row.data['retention_days'] == 90
        # Metadata only: no file bytes or content key is ever stored.
        # Phase 3 adds the operator-retrieval fields (status,
        # storage_ref, retained_until, scan_verdict) to the same record.
        assert set(row.data) == {'channel', 'filename', 'size', 'reason', 'retention_days', 'scan_verdict', 'storage_ref', 'status', 'retained_until'}


# --- Adapter registry + test webhook ----------------------------------------


def test_whatsapp_test_fake_registration_is_labelled_not_live_qualified(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    ok = c.post('/cx/desk/channels/adapters', headers=h, json={'group_id': 1, 'provider': 'whatsapp', 'account_label': 'Test WhatsApp', 'webhook_secret_configured': True, 'enabled': True, 'transport': 'test-fake'})
    assert ok.status_code == 201
    assert ok.json()['live_qualified'] is False
    assert ok.json()['transport'] == 'test-fake'
    live = c.post('/cx/desk/channels/adapters', headers=h, json={'group_id': 1, 'provider': 'whatsapp', 'account_label': 'Live WhatsApp', 'webhook_secret_configured': True, 'enabled': True})
    assert live.status_code == 501


def test_whatsapp_test_webhook_dedups_repeat_delivery(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    adapter_id = c.post('/cx/desk/channels/adapters', headers=h, json={'group_id': 1, 'provider': 'whatsapp', 'account_label': 'Test WhatsApp', 'webhook_secret_configured': True, 'enabled': True, 'transport': 'test-fake'}).json()['id']
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    payload = json.dumps({'provider_message_id': 'wamid-hook-1', 'from_phone': '+8801700000001', 'type': 'text', 'body': 'হ্যালো'}).encode()
    sig = 'sha256=' + hmac.new(secret, payload, hashlib.sha256).hexdigest()
    assert c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload).status_code == 401
    first = c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload, headers={'X-Priyo-Channel-Signature': sig})
    assert first.status_code == 202
    assert first.json()['accepted'] is True and first.json()['transport'] == 'test-fake'
    assert first.json()['article']['internal'] is False
    assert first.json()['article']['body'] == 'হ্যালো'
    again = c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload, headers={'X-Priyo-Channel-Signature': sig})
    assert again.status_code == 202
    assert again.json() == {'accepted': False, 'duplicate': True, 'transport': 'test-fake', 'provider_message_id': 'wamid-hook-1'}
    bad = json.dumps({'type': 'text'}).encode()
    bad_sig = 'sha256=' + hmac.new(secret, bad, hashlib.sha256).hexdigest()
    assert c.post(f'/cx/webhooks/channel/{adapter_id}', content=bad, headers={'X-Priyo-Channel-Signature': bad_sig}).status_code == 422
