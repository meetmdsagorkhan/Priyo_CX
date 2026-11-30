"""Tests for time tracking, coaching sessions, and external channel adapter contracts."""
import hashlib
import hmac
import json
from test_inbox import desk  # noqa: F401


def test_ticket_time_tracking_and_report(desk):
    c, h, state, as_user, *_ = desk
    as_user(7)
    res = c.post('/cx/desk/tickets/101/time-entries', headers=h, json={
        'minutes': 25,
        'category': 'investigation',
        'billable': True,
        'note': 'Reviewed gateway logs',
    })
    assert res.status_code == 201
    entries = c.get('/cx/desk/tickets/101/time-entries').json()
    assert entries['total_minutes'] == 25
    assert len(entries['items']) == 1

    report = c.get('/cx/desk/reports/time').json()
    assert report['total_minutes'] == 25 and report['billable_minutes'] == 25
    assert report['by_category']['investigation'] == 25


def test_coaching_sessions_and_agent_acknowledgement(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    created = c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1,
        'agent_id': 7,
        'ticket_id': 101,
        'focus_area': 'Empathetic closing',
        'action_plan': 'Confirm resolution steps before closing.',
    })
    assert created.status_code == 201
    sid = created.json()['id']

    as_user(7)
    assert len(c.get('/cx/desk/coaching/sessions').json()['items']) == 1
    ack = c.post(f'/cx/desk/coaching/sessions/{sid}/acknowledge', headers=h, json={})
    assert ack.status_code == 200 and ack.json()['acknowledged_at']


def test_channel_adapter_registry_and_signed_webhook(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # Cannot enable adapter without webhook secret configured.
    bad = c.post('/cx/desk/channels/adapters', headers=h, json={
        'group_id': 1,
        'provider': 'whatsapp',
        'account_label': 'Support WhatsApp',
        'webhook_secret_configured': False,
        'enabled': True,
    })
    assert bad.status_code == 422

    ok = c.post('/cx/desk/channels/adapters', headers=h, json={
        'group_id': 1,
        'provider': 'messenger',
        'account_label': 'Priyo Page Messenger',
        'webhook_secret_configured': True,
        'enabled': True,
    })
    assert ok.status_code == 501
    ok = c.post('/cx/desk/channels/adapters', headers=h, json={'group_id': 1, 'provider': 'messenger', 'account_label': 'Disabled registry', 'enabled': False})
    assert ok.status_code == 201
    adapter_id = ok.json()['id']
    assert len(c.get('/cx/desk/channels/adapters').json()['items']) == 1

    # Unsigned webhook fails closed.
    payload = json.dumps({'sender_id': 'fb-1', 'text': 'Hello'}).encode()
    assert c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload).status_code == 409
    # Simulate a legacy enabled row: signed events must still fail explicitly.
    from priyo_bridge.db import WorkspaceRecord
    sessions = desk[4]
    with sessions.begin() as db:
        row = db.get(WorkspaceRecord, adapter_id)
        row.data = {**row.data, 'enabled': True}
    assert c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload).status_code == 401

    # Signed webhook is accepted.
    sig = 'sha256=' + hmac.new(b'test-webhook-secret-value-123456', payload, hashlib.sha256).hexdigest()
    # Use the app's configured webhook secret from test fixture.
    from priyo_bridge.settings import settings
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    sig = 'sha256=' + hmac.new(secret, payload, hashlib.sha256).hexdigest()
    accepted = c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload, headers={'X-Priyo-Channel-Signature': sig})
    assert accepted.status_code == 501
    assert 'not accepted or queued' in accepted.json()['detail']
