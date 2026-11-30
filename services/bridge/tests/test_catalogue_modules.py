"""Tests for SLA/routing, quality-based gamification, consent, community, copilot, and custom objects."""
from test_inbox import desk  # noqa: F401


def test_sla_policy_evaluation_and_routing_rules(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # Create an SLA policy for group 1.
    sla = c.post('/cx/desk/sla-policies', headers=h, json={
        'group_id': 1,
        'name': 'Standard Support SLA',
        'first_response_minutes': 30,
        'resolution_minutes': 240,
        'warn_percent': 80,
    })
    assert sla.status_code == 201
    state['ticket']['created_at'] = '2026-11-29T00:00:00Z'
    state['ticket']['updated_at'] = '2026-11-29T01:00:00Z'
    sla_status = c.get('/cx/desk/tickets/101/sla')
    assert sla_status.status_code == 200
    assert sla_status.json()['policy']['name'] == 'Standard Support SLA'
    assert sla_status.json()['policy']['resolution']['status'] in ('on_track', 'near_breach', 'breached')

    # Create a routing rule matching keyword 'Synthetic' and apply auto-route.
    rule = c.post('/cx/desk/routing-rules', headers=h, json={
        'group_id': 1,
        'name': 'Urgent Synthetic',
        'keyword': 'Synthetic',
        'set_priority_id': 3,
    })
    assert rule.status_code == 201
    routed = c.post('/cx/desk/tickets/101/auto-route', headers=h, json={})
    assert routed.status_code == 200
    assert routed.json()['applied'] is True
    assert state['writes'][-1]['priority_id'] == 3


def test_quality_gamification_leaderboard(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    rev = c.post('/cx/records/reviews', headers=h, json={
        'group_id': 1,
        'ticket_id': 101,
        'data': {
            'title': 'Great handling',
            'agent_id': 7,
            'status': 'published',
            'feedback': 'Clear and polite explanation.',
            'criteria': [{'name': 'Accuracy', 'score': 5, 'weight': 1, 'comment': ''}],
        },
    })
    assert rev.status_code == 201
    board = c.get('/cx/desk/gamification/leaderboard')
    assert board.status_code == 200
    agents = board.json()['agents']
    assert len(agents) == 1
    assert agents[0]['agent_id'] == 7
    assert agents[0]['xp'] == 25
    assert 'Quality Champion' in agents[0]['badges']


def test_customer_consent_ledger_staff_and_portal(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    assert c.get('/cx/portal/consent').json()['proactive_campaigns'] is False
    updated = c.put('/cx/portal/consent', headers=h, json={
        'email_updates': True,
        'whatsapp_updates': True,
        'sms_updates': False,
        'proactive_campaigns': True,
        'suppression_reason': '',
    })
    assert updated.status_code == 200
    assert updated.json()['whatsapp_updates'] is True

    as_user(3)
    staff_view = c.get('/cx/desk/customers/30/consent')
    assert staff_view.status_code == 200
    assert c.put('/cx/desk/customers/30/consent', headers=h, json={
        'email_updates': False,
        'whatsapp_updates': False,
        'sms_updates': False,
        'proactive_campaigns': False,
        'suppression_reason': 'Customer requested opt-out',
    }).status_code == 200


def test_community_qa_forum_and_solution_acceptance(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    topic = c.post('/cx/portal/community', headers=h, json={
        'title': 'How to download invoice PDF?',
        'body': 'Where can I find my monthly receipt in the portal?',
        'category': 'Billing',
    })
    assert topic.status_code == 201
    topic_id = topic.json()['id']

    as_user(7)
    reply = c.post(f'/cx/desk/community/{topic_id}/replies', headers=h, json={
        'body': 'Open your closed request and click the PDF attachment.',
    })
    assert reply.status_code == 201
    reply_id = reply.json()['id']

    as_user(9)
    assert c.post(f'/cx/portal/community/{topic_id}/vote', headers=h, json={}).json()['votes'] == 1
    assert c.post(f'/cx/portal/community/{topic_id}/accept/{reply_id}', headers=h, json={}).json()['accepted_reply_id'] == reply_id
    topics = c.get('/cx/portal/community?q=invoice').json()['items']
    assert len(topics) == 1 and topics[0]['accepted_reply_id'] == reply_id

    from priyo_bridge.db import WorkspaceRecord
    with desk[4].begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30
    as_user(7)
    escalated = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert escalated.status_code == 201 and escalated.json()['ticket_id'] == 201 and escalated.json()['duplicate'] is False
    # Re-escalating the same topic returns the existing ticket idempotently.
    again = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert again.status_code == 201 and again.json()['duplicate'] is True


def test_copilot_grounded_suggestion_and_custom_objects(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    state['knowledge_assets'] = {
        'KnowledgeBase': {'1': {'id': 1, 'active': True}},
        'KnowledgeBaseCategory': {'1': {'id': 1, 'knowledge_base_id': 1}},
        'KnowledgeBaseAnswer': {'1': {'id': 1, 'category_id': 1, 'published_at': '2026-11-20T00:00:00Z'}},
        'KnowledgeBaseAnswerTranslation': {'1': {'id': 1, 'answer_id': 1, 'title': 'Synthetic case troubleshooting', 'content_id': 1}},
    }
    state['knowledge_contents'] = {
        'KnowledgeBaseAnswerTranslationContent': {'1': {'id': 1, 'body': '<p>Check payment reference 4111111111111111 safely.</p>'}},
    }
    suggestion = c.post('/cx/desk/tickets/101/copilot-suggest', headers=h, json={'mode': 'email'})
    assert suggestion.status_code == 200
    body = suggestion.json()
    assert body['requires_human_review'] is True and body['auto_send'] is False
    assert '[REDACTED-NUMBER]' in body['draft']
    assert len(body['sources']) == 1

    schema = c.post('/cx/desk/custom-objects/schemas', headers=h, json={
        'group_id': 1,
        'name': 'Subscription',
        'fields': [{'key': 'plan_name', 'label': 'Plan', 'type': 'text', 'required': True}],
    })
    assert schema.status_code == 201
    schema_id = schema.json()['id']
    rec = c.post('/cx/desk/custom-objects/records', headers=h, json={
        'schema_id': schema_id,
        'ticket_id': 101,
        'values': {'plan_name': 'Enterprise'},
    })
    assert rec.status_code == 201
    assert len(c.get('/cx/desk/custom-objects/records?ticket_id=101').json()['items']) == 1
