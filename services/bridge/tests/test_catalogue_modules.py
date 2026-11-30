"""Tests for SLA/routing, quality-based gamification, consent, community, copilot, and custom objects."""
import pytest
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
    from uuid import NAMESPACE_URL, uuid4, uuid5
    from sqlalchemy import select
    from priyo_bridge.db import NativeAction, WorkspaceAudit, WorkspaceRecord

    c, h, state, as_user, sessions, _ = desk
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
    assert 'escalated_ticket_id' not in topics[0]

    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30
    as_user(7)
    escalated = c.post(
        f'/cx/desk/community/{topic_id}/escalate',
        headers=h,
        json={'group_id': 1, 'request_id': str(uuid4())},
    )
    assert escalated.status_code == 201 and escalated.json() == {'ticket_id': 201, 'duplicate': False}
    # Re-escalating the same topic returns the existing ticket idempotently without a second native POST.
    again = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert again.status_code == 201 and again.json() == {'ticket_id': 201, 'duplicate': True}
    assert len(state['created']) == 1
    assert f'[priyo-community-topic:{topic_id}]' in state['created'][0]['article']['body']

    desk_items = c.get('/cx/desk/community?q=invoice').json()['items']
    assert len(desk_items) == 1 and desk_items[0]['escalated_ticket_id'] == 201
    as_user(9)
    assert 'escalated_ticket_id' not in c.get('/cx/portal/community?q=invoice').json()['items'][0]

    receipt_key = str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic_id}'))
    with sessions() as db:
        action = db.get(NativeAction, receipt_key)
        assert action is not None and action.status == 'posted' and action.ticket_id == 201
        audits = list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id == topic_id,
            WorkspaceAudit.action == 'community.escalated',
        )))
        assert len(audits) == 1 and audits[0].detail['ticket_id'] == 201


def test_community_escalation_permissions_and_validation(desk):
    from priyo_bridge.db import WorkspaceRecord

    c, h, state, as_user, sessions, _ = desk
    as_user(9)
    topic_id = c.post('/cx/portal/community', headers=h, json={
        'title': 'Permission check question',
        'body': 'Checking who can escalate community topics.',
        'category': 'Account',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30

    # Unauthenticated
    c.cookies.clear()
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1}).status_code == 401
    # Missing CSRF/Origin headers
    as_user(7)
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', json={'group_id': 1}).status_code == 403
    # Customer cannot escalate
    as_user(9)
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1}).status_code == 403
    # Read-only agent cannot escalate
    as_user(8)
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1}).status_code == 403
    # Unauthorized group_id
    as_user(7)
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 2}).status_code == 403
    # Validation errors (StrictModel extra field, group_id=0)
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 0}).status_code == 422
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1, 'extra': 1}).status_code == 422
    # 404 cases: unknown, >32 chars, and non-topic WorkspaceRecord
    assert c.post('/cx/desk/community/missing123/escalate', headers=h, json={'group_id': 1}).status_code == 404
    assert c.post(f'/cx/desk/community/{"x" * 33}/escalate', headers=h, json={'group_id': 1}).status_code == 404
    sla = c.post('/cx/desk/sla-policies', headers=h, json={
        'group_id': 1, 'name': 'Non-topic row', 'first_response_minutes': 30, 'resolution_minutes': 120,
    })
    if sla.status_code == 403:
        as_user(3)
        sla = c.post('/cx/desk/sla-policies', headers=h, json={
            'group_id': 1, 'name': 'Non-topic row', 'first_response_minutes': 30, 'resolution_minutes': 120,
        })
    non_topic_id = sla.json()['id']
    assert c.post(f'/cx/desk/community/{non_topic_id}/escalate', headers=h, json={'group_id': 1}).status_code == 404
    # Invalid topic author_id
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 0
    assert c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1}).status_code == 422


def test_community_escalation_recovery_without_duplicate_ticket(desk):
    import json
    from uuid import NAMESPACE_URL, uuid5
    import httpx
    from priyo_bridge.db import NativeAction, WorkspaceRecord

    c, h, state, as_user, sessions, _ = desk
    as_user(9)
    topic_id = c.post('/cx/portal/community', headers=h, json={
        'title': 'Delayed transfer needs recovery',
        'body': 'Payment did not settle after confirmation.',
        'category': 'Billing',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30

    native_tickets = []
    native_articles = {}
    mode = {'kind': 'created_then_timeout'}
    base_transport = c.app.state.native_transport

    def wrapped_handler(request):
        path = request.url.path
        if request.method == 'POST' and path == '/api/v1/tickets':
            data = json.loads(request.content)
            state['created'].append(data)
            if mode['kind'] == 'created_then_timeout':
                tid = 201
                native_tickets.append({
                    'id': tid, 'number': '100201', 'title': data['title'],
                    'group_id': data['group_id'], 'customer_id': data['customer_id'],
                    'state': 'new', 'priority_id': 2,
                })
                native_articles[tid] = [{'id': 501, 'ticket_id': tid, 'body': data['article']['body']}]
                raise httpx.ReadTimeout('Simulated timeout after Zammad commit', request=request)
            if mode['kind'] == 'pure_timeout':
                raise httpx.ReadTimeout('Simulated timeout before Zammad commit', request=request)
            if mode['kind'] == 'reject_422':
                return httpx.Response(422, json={'error': 'Customer invalid'})
            tid = 201 + len(native_tickets)
            row = {
                'id': tid, 'number': str(100200 + tid), 'title': data['title'],
                'group_id': data['group_id'], 'customer_id': data['customer_id'],
                'state': 'new', 'priority_id': 2,
            }
            native_tickets.append(row)
            native_articles[tid] = [{'id': 500 + tid, 'ticket_id': tid, 'body': data['article']['body']}]
            return httpx.Response(201, json=row)
        if request.method == 'GET' and path == '/api/v1/tickets/search':
            return httpx.Response(200, json=list(native_tickets))
        if request.method == 'GET' and path.startswith('/api/v1/ticket_articles/by_ticket/'):
            tid = int(path.rsplit('/', 1)[1])
            if tid in native_articles:
                return httpx.Response(200, json=native_articles[tid])
        if request.method == 'GET' and path.startswith('/api/v1/tickets/'):
            tid = int(path.rsplit('/', 1)[1])
            found = next((r for r in native_tickets if r['id'] == tid), None)
            if found:
                return httpx.Response(200, json=found)
        return base_transport.handle_request(request)

    c.app.state.native_transport = httpx.MockTransport(wrapped_handler)
    as_user(7)

    # Case 1: Zammad created ticket 201 before response timed out -> first call 409, retry recovers without POSTing again.
    first = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert first.status_code == 409
    assert len(state['created']) == 1

    recovered = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert recovered.status_code == 201
    assert recovered.json() == {'ticket_id': 201, 'duplicate': True}
    assert len(state['created']) == 1
    receipt_key = str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic_id}'))
    with sessions() as db:
        action = db.get(NativeAction, receipt_key)
        assert action.status == 'posted' and action.ticket_id == 201
        assert db.get(WorkspaceRecord, topic_id).data['escalated_ticket_id'] == 201

    # Case 2: Ambiguous timeout where Zammad has NO matching ticket must stay 409 and never auto-POST.
    as_user(9)
    topic2 = c.post('/cx/portal/community', headers=h, json={
        'title': 'Ambiguous timeout topic',
        'body': 'No ticket created in Zammad during timeout.',
        'category': 'Technical',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic2).author_id = 30
    mode['kind'] = 'pure_timeout'
    as_user(7)
    assert c.post(f'/cx/desk/community/{topic2}/escalate', headers=h, json={'group_id': 1}).status_code == 409
    assert c.post(f'/cx/desk/community/{topic2}/escalate', headers=h, json={'group_id': 1}).status_code == 409
    assert len(state['created']) == 2  # only 1 new POST for topic2

    # Case 3: Definitive 422 marks receipt rejected, allowing a later valid retry.
    as_user(9)
    topic3 = c.post('/cx/portal/community', headers=h, json={
        'title': 'Rejected then retried topic',
        'body': 'First attempt hits 422, second attempt succeeds.',
        'category': 'General',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic3).author_id = 30
    mode['kind'] = 'reject_422'
    as_user(7)
    assert c.post(f'/cx/desk/community/{topic3}/escalate', headers=h, json={'group_id': 1}).status_code == 422
    key3 = str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic3}'))
    with sessions() as db:
        assert db.get(NativeAction, key3).status == 'rejected'
    mode['kind'] = 'ok'
    ok = c.post(f'/cx/desk/community/{topic3}/escalate', headers=h, json={'group_id': 1})
    assert ok.status_code == 201 and ok.json()['duplicate'] is False
    assert len(state['created']) == 4  # 1 failed + 1 succeeded for topic3


def test_community_escalation_inflight_race_blocks_duplicate(desk):
    import json
    import httpx
    from priyo_bridge.db import WorkspaceRecord

    c, h, state, as_user, sessions, _ = desk
    as_user(9)
    topic_id = c.post('/cx/portal/community', headers=h, json={
        'title': 'In-flight race condition topic',
        'body': 'Two clicks while the first POST is still in flight.',
        'category': 'Billing',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30

    nested_statuses = []
    base_transport = c.app.state.native_transport

    def race_handler(request):
        if request.method == 'POST' and request.url.path == '/api/v1/tickets':
            data = json.loads(request.content)
            state['created'].append(data)
            if len(state['created']) == 1:
                nested = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
                nested_statuses.append(nested.status_code)
            return httpx.Response(201, json={
                'id': 201, 'number': '100201', 'title': data['title'],
                'group_id': data['group_id'], 'customer_id': data['customer_id'],
                'state': 'new', 'priority_id': 2,
            })
        return base_transport.handle_request(request)

    c.app.state.native_transport = httpx.MockTransport(race_handler)
    as_user(7)
    first = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert first.status_code == 201 and first.json() == {'ticket_id': 201, 'duplicate': False}
    assert nested_statuses == [409]
    assert len(state['created']) == 1

    third = c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1})
    assert third.status_code == 201 and third.json() == {'ticket_id': 201, 'duplicate': True}
    assert len(state['created']) == 1


def test_postgres_concurrent_community_escalation_never_creates_twice(desk):
    from concurrent.futures import ThreadPoolExecutor
    import json
    import threading
    import time
    import httpx
    from sqlalchemy import select
    from priyo_bridge.db import NativeAction, WorkspaceAudit, WorkspaceRecord
    from uuid import NAMESPACE_URL, uuid5

    c, h, state, as_user, sessions, engine = desk
    if engine.dialect.name != 'postgresql':
        pytest.skip('Requires PostgreSQL row-lock and CAS behavior.')

    as_user(9)
    topic_id = c.post('/cx/portal/community', headers=h, json={
        'title': 'Concurrent PG escalation test',
        'body': 'Four concurrent workers escalate the same topic.',
        'category': 'Technical',
    }).json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, topic_id).author_id = 30

    lock = threading.Lock()
    base_transport = c.app.state.native_transport

    def pg_handler(request):
        if request.method == 'POST' and request.url.path == '/api/v1/tickets':
            time.sleep(0.02)
            data = json.loads(request.content)
            with lock:
                state['created'].append(data)
                tid = 201 + len(state['created']) - 1
            return httpx.Response(201, json={
                'id': tid, 'number': str(100200 + tid), 'title': data['title'],
                'group_id': data['group_id'], 'customer_id': data['customer_id'],
                'state': 'new', 'priority_id': 2,
            })
        return base_transport.handle_request(request)

    c.app.state.native_transport = httpx.MockTransport(pg_handler)
    as_user(7)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(
            lambda _: c.post(f'/cx/desk/community/{topic_id}/escalate', headers=h, json={'group_id': 1}),
            range(4),
        ))
    assert all(r.status_code in (201, 409) for r in results)
    created_ok = [r for r in results if r.status_code == 201]
    assert len(created_ok) >= 1 and any(r.json() == {'ticket_id': 201, 'duplicate': False} for r in created_ok)
    assert len(state['created']) == 1

    receipt_key = str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic_id}'))
    with sessions() as db:
        action = db.get(NativeAction, receipt_key)
        assert action is not None and action.status == 'posted' and action.ticket_id == 201
        topic = db.get(WorkspaceRecord, topic_id)
        assert topic.data['escalated_ticket_id'] == 201
        audits = list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id == topic_id,
            WorkspaceAudit.action == 'community.escalated',
        )))
        assert len(audits) == 1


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
