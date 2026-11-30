"""Tests for admin feature flags, audit log, and scheduled ticket follow-up reminders."""
from datetime import datetime, timedelta, timezone
from test_inbox import desk  # noqa: F401


def test_admin_feature_flags_and_audit_log(desk):
    c, h, state, as_user, *_ = desk
    as_user(7)
    assert c.get('/cx/desk/admin/feature-flags?group_id=1').json()['ai_copilot'] is True
    assert c.put('/cx/desk/admin/feature-flags', headers=h, json={'group_id': 1, 'ai_copilot': False}).status_code == 403

    as_user(3)
    updated = c.put('/cx/desk/admin/feature-flags', headers=h, json={
        'group_id': 1,
        'ai_copilot': False,
        'community_forum': True,
        'csat_surveys': True,
        'time_tracking': True,
        'proactive_campaigns': True,
    })
    assert updated.status_code == 200 and updated.json()['ai_copilot'] is False
    assert c.get('/cx/desk/admin/feature-flags?group_id=1').json()['proactive_campaigns'] is True

    log = c.get('/cx/desk/admin/audit-log').json()['items']
    assert any(entry['action'] == 'admin.feature_flags_updated' for entry in log)


def test_ticket_follow_up_reminders(desk):
    c, h, state, as_user, *_ = desk
    as_user(7)
    remind_at = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    created = c.post('/cx/desk/tickets/101/reminders', headers=h, json={
        'remind_at': remind_at,
        'note': 'Follow up on bank receipt',
    })
    assert created.status_code == 201
    rid = created.json()['id']
    assert len(c.get('/cx/desk/tickets/101/reminders').json()['items']) == 1

    done = c.post(f'/cx/desk/tickets/101/reminders/{rid}/complete', headers=h, json={})
    assert done.status_code == 200 and done.json()['completed_at']
