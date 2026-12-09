"""Tests for privacy export/retention/erasure, staff notifications, and knowledge authoring."""
from test_inbox import desk  # noqa: F401


def test_privacy_export_retention_and_dual_approved_erasure(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    ret = c.put('/cx/desk/privacy/retention', headers=h, json={
        'group_id': 1,
        'ticket_retention_days': 365,
        'legal_hold': False,
    })
    assert ret.status_code == 200
    assert len(c.get('/cx/desk/privacy/retention').json()['items']) == 1

    exported = c.get('/cx/desk/privacy/export/30')
    assert exported.status_code == 200
    assert exported.json()['customer']['id'] == 30

    req = c.post('/cx/desk/privacy/erasure-requests', headers=h, json={
        'group_id': 1,
        'customer_id': 30,
        'reason': 'Customer GDPR erasure request',
    })
    assert req.status_code == 201
    req_id = req.json()['id']

    # Same supervisor cannot execute their own erasure request.
    assert c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute', headers=h, json={}).status_code == 403


def test_staff_notifications_and_knowledge_authoring(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    inc = c.post('/cx/records/incidents', headers=h, json={
        'group_id': 1,
        'data': {'title': 'Gateway alert', 'summary': 'Investigating', 'severity': 'major', 'status': 'investigating', 'coordinator_id': 7},
    })
    assert inc.status_code == 201

    as_user(7)
    notifs = c.get('/cx/desk/notifications')
    assert notifs.status_code == 200
    assert notifs.json()['count'] == 1
    assert notifs.json()['items'][0]['kind'] == 'incident'

    draft = c.post('/cx/desk/knowledge/drafts', headers=h, json={
        'group_id': 1,
        'title': 'How to verify merchant settlement',
        'body': 'Check settlement batch ID and confirm clearing status.',
        'audience': 'public',
        'locale': 'en-us',
    })
    assert draft.status_code == 201
    draft_id = draft.json()['id']

    # Ordinary agent (7) cannot publish; supervisor (3) can publish.
    assert c.post(f'/cx/desk/knowledge/drafts/{draft_id}/publish', headers=h, json={}).status_code == 403
    as_user(3)
    # Phase 4: publication requires prior approval — an unapproved
    # draft is refused with 409, not published and not a 501.
    assert c.post(f'/cx/desk/knowledge/drafts/{draft_id}/publish', headers=h, json={}).status_code == 409
    pub = c.post(f'/cx/desk/knowledge/drafts/{draft_id}/approve', headers=h, json={})
    assert pub.status_code == 200 and pub.json()['status'] == 'approved'
