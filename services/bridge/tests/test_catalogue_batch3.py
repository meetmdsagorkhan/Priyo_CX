"""Tests for workforce capacity/leave, consent-gated campaigns, migrations/integrations, and AI eval lab."""
from datetime import datetime, timedelta, timezone
from test_inbox import desk  # noqa: F401


def test_workforce_capacity_leave_and_live_workload(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    cap = c.put('/cx/desk/workforce/capacity', headers=h, json={
        'group_id': 1,
        'agent_id': 7,
        'max_open_tickets': 1,
        'skills': ['billing', 'bn'],
        'available_for_routing': True,
    })
    assert cap.status_code == 200
    now = datetime.now(timezone.utc)
    leave = c.post('/cx/desk/workforce/leave', headers=h, json={
        'group_id': 1,
        'agent_id': 7,
        'starts_at': (now - timedelta(hours=1)).isoformat(),
        'ends_at': (now + timedelta(hours=4)).isoformat(),
        'reason': 'Medical leave',
    })
    assert leave.status_code == 201
    workload = c.get('/cx/desk/workforce/workload?group_id=1')
    assert workload.status_code == 200
    agent = workload.json()['agents'][0]
    assert agent['agent_id'] == 7 and agent['on_leave'] is True and agent['available_for_routing'] is False


def test_proactive_campaign_consent_suppression_and_supervisor_approval(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # Give customer 30 email + proactive consent; leave customer 31 unconsented.
    assert c.put('/cx/desk/customers/30/consent', headers=h, json={
        'email_updates': True,
        'whatsapp_updates': False,
        'sms_updates': False,
        'proactive_campaigns': True,
        'suppression_reason': '',
    }).status_code == 200

    camp = c.post('/cx/desk/campaigns', headers=h, json={
        'group_id': 1,
        'title': 'Scheduled maintenance notice',
        'channel': 'email',
        'subject': 'Maintenance window tonight',
        'body': 'We will perform scheduled maintenance between 02:00 and 03:00 UTC.',
        'customer_ids': [30, 31],
    })
    assert camp.status_code == 201
    cid = camp.json()['id']

    preview = c.get(f'/cx/desk/campaigns/{cid}/audience-preview')
    assert preview.status_code == 200
    assert preview.json()['eligible_customer_ids'] == [30]
    assert preview.json()['suppressed'][0]['customer_id'] == 31

    # Author cannot approve their own campaign.
    assert c.post(f'/cx/desk/campaigns/{cid}/approve', headers=h, json={}).status_code == 403


def test_migration_reconciliation_integrations_and_ai_eval(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    mig = c.post('/cx/desk/migrations/import', headers=h, json={
        'group_id': 1,
        'source': 'zendesk',
        'dry_run': True,
        'records': [
            {'external_id': 'ZD-1', 'subject': 'Invoice', 'requester_email': 'a@example.invalid', 'status': 'closed', 'comment_count': 3, 'attachment_checksums': ['abc']},
            {'external_id': 'ZD-1', 'subject': 'Dup', 'requester_email': 'bad-email', 'status': 'open', 'comment_count': 1, 'attachment_checksums': []},
        ],
    })
    assert mig.status_code == 201
    assert mig.json()['duplicate_ids'] == ['ZD-1']
    assert mig.json()['invalid_email_ids'] == ['ZD-1']
    assert mig.json()['ready'] is False
    assert len(c.get('/cx/desk/migrations/jobs').json()['items']) == 1

    app = c.post('/cx/desk/integrations/apps', headers=h, json={'group_id': 1, 'name': 'ERP Lookup', 'scopes': ['customers:read'], 'enabled': False})
    assert app.status_code == 201
    app_id = app.json()['id']
    assert c.post(f'/cx/desk/integrations/apps/{app_id}/toggle', headers=h, json={}).json()['enabled'] is True

    ev = c.post('/cx/desk/ai/evaluations/run', headers=h, json={})
    assert ev.status_code == 201
    assert ev.json()['passed'] == ev.json()['total'] == 3
