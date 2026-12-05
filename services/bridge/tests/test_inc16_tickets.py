"""Tickets core (Zoho rebuild, increment-16): bridge tests.

Covers the field overlay + widened PUT, tags, merge/split, side
chats/followers/skills, scheduled replies, time-entry costs, custom
views/saved filters, ticket actions, bulk tags/spam, composer
Cc/Bcc/forward/rich text, queues and the attachments list. The mock
native service is the same shape as test_inbox.py's: uid 3 is an
agent with admin (manager) permission, uid 7 an agent without it,
uid 8 read-only, uid 9 a customer.
"""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.db import WorkspaceRecord
from test_inbox import search_users


@pytest.fixture
def desk(system):
    client, config, engine, sessions = system
    # Push-time wiring, mirrored here so the delta is testable before
    # api.py gains these registrations: the eight new routers.
    from priyo_bridge.ticket_actions import router as ticket_actions_router
    from priyo_bridge.ticket_collaboration import router as ticket_collaboration_router
    from priyo_bridge.ticket_fields import router as ticket_fields_router
    from priyo_bridge.ticket_merge import router as ticket_merge_router
    from priyo_bridge.ticket_queues import router as ticket_queues_router
    from priyo_bridge.ticket_resolutions import router as ticket_resolutions_router
    from priyo_bridge.ticket_views import router as ticket_views_router
    from priyo_bridge.scheduled_replies import router as scheduled_replies_router
    for router in (ticket_fields_router, ticket_merge_router, ticket_collaboration_router,
                   ticket_resolutions_router, scheduled_replies_router, ticket_queues_router,
                   ticket_views_router, ticket_actions_router):
        client.app.include_router(router)
    state = {'customer_posts': [], 'customer_roles': [{'id': 3, 'active': True, 'default_at_signup': True, 'permissions': ['ticket.customer', 'user_preferences']}], 'customer_reject': False, 'chat_permission': False, 'chat_enabled': True, 'invalid_write': False, 'created': [], 'searches': [], 'posts': [], 'writes': [], 'deny': False, 'timeout': False, 'email': True, 'knowledge_status': 200, 'knowledge_assets': {}, 'knowledge_contents': {}, 'knowledge_requests': [], 'counts': {'open': 5, 'unassigned': 2, 'high_priority': 1, 'closed': 8}, 'delete_status': 200}
    ticket = {'id': 101, 'number': '100101', 'title': 'Synthetic case', 'group_id': 1, 'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'priority_id': 2, 'state': 'open', 'priority': '2 normal', 'customer': 'Customer', 'owner': 'Agent', 'updated_at': '2026-11-25T14:00:00Z', 'created_at': '2026-11-25T13:00:00Z'}
    ticket2 = {'id': 202, 'number': '100202', 'title': 'Second case', 'group_id': 1, 'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'priority_id': 2, 'state': 'open', 'priority': '2 normal', 'customer': 'Customer', 'owner': 'Agent', 'updated_at': '2026-11-25T14:00:00Z', 'created_at': '2026-11-25T13:00:00Z'}
    state['ticket'] = ticket
    state['ticket2'] = ticket2
    articles = [{'id': 1, 'ticket_id': 101, 'sender': 'Customer', 'type': 'email', 'internal': False, 'body': '<p>Hello</p><script>steal()</script><img onerror="bad()">', 'content_type': 'text/html', 'attachments': [{'id': 30, 'filename': 'sample.txt', 'size': 5}]}]
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7]}}}}}

    def handler(request):
        cookie = request.headers.get('cookie', '')
        uid = next((n for n in (3, 7, 8, 9) if f'desk_user={n}' in cookie), None)
        if uid is None:
            return httpx.Response(401)
        path = request.url.path
        if path == '/api/v1/ticket_overview':
            return httpx.Response(200, json=state['assignee_meta'])
        if path == '/api/v1/roles':
            return httpx.Response(200, json=state['customer_roles'])
        if path == '/api/v1/signshow':
            return httpx.Response(200, json={'config': {'chat': state['chat_enabled']}, 'assets': {'TicketArticleType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['email', 'whatsapp message', 'facebook feed post', 'facebook feed comment', 'facebook direct-message', 'phone'], 1)}, 'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['new', 'open', 'pending reminder', 'closed', 'pending action'], 1)}, 'TicketState': {str(i): {'id': i, 'state_type_id': i} for i in range(1, 6)}}})
        if path == '/api/v1/users/me':
            return httpx.Response(200, headers={'CSRF-TOKEN': 'native-session-csrf'}, json={'id': uid, 'active': True, 'firstname': 'Test', 'role_ids': [3 if uid == 9 else 1 if uid == 3 else 2], 'group_ids': {'1': ['read' if uid == 8 else 'full']}})
        if path.startswith('/api/v1/roles/'):
            return httpx.Response(200, json={'active': True, 'permissions': ['ticket.customer'] if uid == 9 else ['ticket.agent', 'admin'] if uid == 3 else ['ticket.agent']})
        if request.method == 'DELETE' and path in ('/api/v1/tickets/101', '/api/v1/tickets/202'):
            assert request.headers.get('x-csrf-token') == 'native-session-csrf'
            return httpx.Response(state['delete_status'])
        if request.method in ('POST', 'PUT'):
            assert request.headers.get('x-csrf-token') == 'native-session-csrf'
            data = json.loads(request.content)
            if path == '/api/v1/tickets':
                state['created'].append(data)
                return httpx.Response(201, json={**ticket, **data, 'id': 201, 'number': '100201'})
            if path == '/api/v1/ticket_articles':
                state['posts'].append(data)
                article = {**data, 'created_by_id': uid, 'id': len(articles) + 1}
                articles.append(article)
                return httpx.Response(201, json=article)
            if path == '/api/v1/tickets/101':
                state['writes'].append(data)
                ticket.update(data)
                return httpx.Response(200, json=ticket)
            if path == '/api/v1/tickets/202':
                state['writes'].append(data)
                ticket2.update(data)
                return httpx.Response(200, json=ticket2)
        if path == '/api/v1/tickets/search':
            state['searches'].append({**dict(request.url.params)})
            if request.url.params.get('only_total_count') == 'true':
                return httpx.Response(200, json={'total_count': 5})
            return httpx.Response(200, json=[ticket, {'id': 202, 'group_id': 2, 'title': 'Hidden case'}])
        if path == '/api/v1/tickets/201' and state['created']:
            return httpx.Response(200, json={**ticket, **state['created'][0], 'id': 201, 'number': '100201'})
        if path == '/api/v1/tickets/101':
            return httpx.Response(403) if state['deny'] else httpx.Response(200, json=ticket)
        if path == '/api/v1/tickets/202':
            return httpx.Response(200, json=ticket2)
        if path == '/api/v1/ticket_articles/by_ticket/101':
            return httpx.Response(200, json=[{**articles[0], 'type': 'email'}, *articles[1:]])
        if path == '/api/v1/ticket_articles/by_ticket/202':
            return httpx.Response(200, json=[])
        if path == '/api/v1/ticket_attachment/101/1/30':
            return httpx.Response(200, content=b'hello')
        if path == '/api/v1/users/30':
            return httpx.Response(200, json={'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer', 'email': 'customer@example.invalid', 'phone': '', 'active': True})
        if path == '/api/v1/users/search':
            return httpx.Response(200, json=search_users([
                {'id': 7, 'active': True, 'firstname': 'Agent', 'role_ids': [2]},
                {'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer', 'email': 'customer@example.invalid', 'phone': '', 'active': True, 'role_ids': [3]}], request.url.params))
        if path == '/api/v1/groups':
            return httpx.Response(200, json=[{'id': 1, 'name': 'Support', 'active': True}, {'id': 2, 'name': 'Other', 'active': True}])
        if path == '/api/v1/groups/1':
            return httpx.Response(200, json={'id': 1, 'email_address_id': 1 if state['email'] else None})
        if path == '/api/v1/email_addresses/1':
            return httpx.Response(200, json={'id': 1, 'email': 'support@example.invalid', 'active': True})
        if path == '/api/v1/ticket_states':
            return httpx.Response(200, json=[{'id': 2, 'name': 'open', 'active': True}, {'id': 4, 'name': 'closed', 'active': True}])
        if path == '/api/v1/ticket_priorities':
            return httpx.Response(200, json=[{'id': 2, 'name': '2 normal', 'active': True}])
        return httpx.Response(404)

    client.app.state.native_transport = httpx.MockTransport(handler)

    def as_user(id):
        client.cookies.clear()
        client.cookies.set('desk_user', str(id))

    as_user(3)
    return client, {'Origin': config.public_origin, 'X-Priyo-Request': '1'}, state, as_user, sessions, engine


UPDATED_AT = '2026-11-25T14:00:00Z'


def test_fields_put_and_get_round_trip(desk):
    c, h, state, *_ = desk
    payload = {'updated_at': UPDATED_AT, 'due_date': '2026-12-01T10:00:00Z', 'classification': 'problem', 'product': 'Priyo app', 'language': 'bn', 'tags': ['billing', 'refund'], 'channel': 'email'}
    response = c.put('/cx/desk/tickets/101/fields', json=payload, headers=h)
    assert response.status_code == 200, response.text
    fields = c.get('/cx/desk/tickets/101/fields').json()['fields']
    assert fields['classification'] == 'problem'
    assert fields['product'] == 'Priyo app'
    assert fields['language'] == 'bn'
    assert fields['tags'] == ['billing', 'refund']
    assert fields['channel'] == 'email'
    assert fields['due_date'].startswith('2026-12-01T10:00:00')
    listed = c.get('/cx/desk/tickets').json()['items']
    assert listed[0]['fields']['tags'] == ['billing', 'refund']
    assert c.put('/cx/desk/tickets/101/fields', json={**payload, 'classification': 'nope'}, headers=h).status_code == 422
    assert c.put('/cx/desk/tickets/101/fields', json={**payload, 'updated_at': '2020-01-01T00:00:00Z'}, headers=h).status_code == 409


def test_ticket_put_accepts_overlay_fields(desk):
    c, h, state, *_ = desk
    response = c.put('/cx/desk/tickets/101', json={'updated_at': UPDATED_AT, 'priority_id': 3, 'due_date': '2026-12-02T09:00:00Z', 'tags': ['urgent']}, headers=h)
    assert response.status_code == 200, response.text
    assert state['writes'] == [{'priority_id': 3}]
    fields = c.get('/cx/desk/tickets/101/fields').json()['fields']
    assert fields['due_date'].startswith('2026-12-02T09:00:00')
    assert fields['tags'] == ['urgent']


def test_tags_rename_and_delete(desk):
    c, h, state, *_ = desk
    c.put('/cx/desk/tickets/101/fields', json={'updated_at': UPDATED_AT, 'tags': ['billing', 'refund']}, headers=h)
    assert [t['tag'] for t in c.get('/cx/desk/tags').json()['items']] == ['billing', 'refund']
    renamed = c.post('/cx/desk/tags/billing/rename', json={'new_tag': 'payments'}, headers=h)
    assert renamed.status_code == 200, renamed.text
    assert c.get('/cx/desk/tickets/101/fields').json()['fields']['tags'] == ['payments', 'refund']
    deleted = c.post('/cx/desk/tags/refund/delete', json={}, headers=h)
    assert deleted.status_code == 200, deleted.text
    assert c.get('/cx/desk/tickets/101/fields').json()['fields']['tags'] == ['payments']


def test_merge_is_idempotent_and_links_duplicate(desk):
    c, h, state, *_ = desk
    payload = {'request_id': str(uuid4()), 'target_ticket_id': 202}
    first = c.post('/cx/desk/tickets/101/merge', json=payload, headers=h)
    assert first.status_code == 200, first.text
    assert first.json()['merged_state'] == 'closed'
    assert first.json()['duplicate'] is False
    assert state['ticket2']['state_id'] == 4
    second = c.post('/cx/desk/tickets/101/merge', json=payload, headers=h)
    assert second.status_code == 200 and second.json()['duplicate'] is True
    assert len([p for p in state['posts'] if 'merged into this ticket' in p.get('body', '')]) == 1
    links = c.get('/cx/desk/tickets/101/links').json()['items']
    assert any(item['ticket_id'] == 202 and item['relation'] == 'duplicate' for item in links)
    assert c.post('/cx/desk/tickets/101/merge', json={'request_id': str(uuid4()), 'target_ticket_id': 101}, headers=h).status_code == 422


def test_split_creates_ticket_and_links_parent(desk):
    c, h, state, *_ = desk
    payload = {'request_id': str(uuid4()), 'article_ids': [1], 'title': 'Split follow-up'}
    first = c.post('/cx/desk/tickets/101/split', json=payload, headers=h)
    assert first.status_code == 200, first.text
    assert first.json()['new_ticket_id'] == 201
    assert first.json()['duplicate'] is False
    second = c.post('/cx/desk/tickets/101/split', json=payload, headers=h)
    assert second.status_code == 200 and second.json()['duplicate'] is True
    links = c.get('/cx/desk/tickets/101/links').json()['items']
    # Stored as a parent link; from the source ticket's view the new
    # ticket is its child.
    assert any(item['ticket_id'] == 201 and item['relation'] == 'child' for item in links)
    assert c.post('/cx/desk/tickets/101/split', json={'request_id': str(uuid4()), 'article_ids': [999]}, headers=h).status_code == 422


def test_side_chats_followers_skills(desk):
    c, h, state, *_ = desk
    created = c.post('/cx/desk/tickets/101/side-chats', json={'contact_name': 'Outside Expert', 'contact_email': 'expert@example.invalid', 'subject': 'Need a second opinion'}, headers=h)
    assert created.status_code == 201, created.text
    chat_id = created.json()['id']
    assert created.json()['delivery'] == 'recorded_only'
    message = c.post(f'/cx/desk/tickets/101/side-chats/{chat_id}/messages', json={'body': 'Recorded for the collaborator.'}, headers=h)
    assert message.status_code == 201, message.text
    assert 'not sent' in message.json().get('delivery_note', '') or message.json().get('delivery') == 'recorded_only'
    assert c.post(f'/cx/desk/tickets/101/side-chats/{chat_id}/close', json={}, headers=h).status_code == 200
    assert c.get('/cx/desk/tickets/101/side-chats').json()['items'][0]['status'] == 'closed'

    assert c.post('/cx/desk/tickets/101/follow', json={}, headers=h).status_code == 200
    followers = c.get('/cx/desk/tickets/101/followers').json()
    assert followers['following'] is True
    assert c.post('/cx/desk/tickets/101/followers', json={'agent_id': 7}, headers=h).status_code == 201
    assert len(c.get('/cx/desk/tickets/101/followers').json()['items']) == 2
    assert c.post('/cx/desk/tickets/101/followers/7/remove', json={}, headers=h).status_code == 200
    assert c.post('/cx/desk/tickets/101/unfollow', json={}, headers=h).status_code == 200

    assert c.get('/cx/desk/skills').json()['items'] == []
    added = c.post('/cx/desk/tickets/101/skills', json={'skill': 'Billing'}, headers=h)
    assert added.status_code == 201, added.text
    assert c.get('/cx/desk/tickets/101/skills').json()['items'] == [{'skill': 'billing'}] or 'billing' in [i['skill'] for i in c.get('/cx/desk/tickets/101/skills').json()['items']]
    assert c.post('/cx/desk/tickets/101/skills/billing/remove', json={}, headers=h).status_code == 200


def test_scheduled_replies_default_off_then_manager_enable(desk):
    c, h, state, as_user, *_ = desk
    assert c.get('/cx/desk/scheduled-replies/settings').json()['enabled'] is False
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    body = {'body': 'We will update you soon.', 'mode': 'email', 'send_at': future}
    assert c.post('/cx/desk/tickets/101/scheduled-replies', json=body, headers=h).status_code == 422
    as_user(7)
    assert c.put('/cx/desk/scheduled-replies/settings', json={'enabled': True}, headers=h).status_code == 403
    as_user(3)
    assert c.put('/cx/desk/scheduled-replies/settings', json={'enabled': True}, headers=h).status_code == 200
    created = c.post('/cx/desk/tickets/101/scheduled-replies', json=body, headers=h)
    assert created.status_code == 201, created.text
    assert created.json()['dispatch'] == 'not_implemented'
    reply_id = created.json()['id']
    assert c.post(f'/cx/desk/tickets/101/scheduled-replies/{reply_id}/disable', json={}, headers=h).status_code == 200
    assert c.post(f'/cx/desk/tickets/101/scheduled-replies/{reply_id}/enable', json={}, headers=h).status_code == 200
    assert c.post(f'/cx/desk/tickets/101/scheduled-replies/{reply_id}/cancel', json={}, headers=h).status_code == 200
    assert c.get('/cx/desk/scheduled-replies?status=cancelled').json()['items']


def test_time_entry_costs_and_filters(desk):
    c, h, state, *_ = desk
    hourly = c.post('/cx/desk/tickets/101/time-entries', json={'minutes': 60, 'category': 'investigation', 'billable': True, 'cost_per_hour': 1000, 'charge_type': 'hourly'}, headers=h)
    assert hourly.status_code == 201, hourly.text
    assert hourly.json()['cost'] == 1000
    fixed = c.post('/cx/desk/tickets/101/time-entries', json={'minutes': 30, 'category': 'resolution', 'billable': False, 'cost_per_hour': 500, 'charge_type': 'fixed'}, headers=h)
    assert fixed.status_code == 201 and fixed.json()['cost'] == 500
    assert c.post('/cx/desk/tickets/101/time-entries', json={'minutes': 15, 'cost_per_hour': 100, 'charge_type': 'none'}, headers=h).status_code == 422
    listed = c.get('/cx/desk/tickets/101/time-entries').json()
    assert listed['total_minutes'] == 90
    assert listed['total_cost'] == 1500
    assert listed['billable_minutes'] == 60
    assert listed['billable_cost'] == 1000
    assert listed['currency'] == 'BDT'
    assert len(c.get('/cx/desk/tickets/101/time-entries?billable=true').json()['items']) == 1
    assert c.get('/cx/desk/tickets/101/time-entries?sort=total_time').json()['items'][0]['minutes'] == 60


def test_custom_views_and_saved_filters(desk):
    c, h, state, *_ = desk
    created = c.post('/cx/desk/views', json={'name': 'My overdue', 'filters': {'view': 'open', 'due': 'overdue'}, 'sort': 'due_date', 'work_mode': 'countdown', 'layout': 'compact'}, headers=h)
    assert created.status_code == 201, created.text
    view_id = created.json()['id']
    assert len(c.get('/cx/desk/views').json()['items']) == 1
    assert c.post('/cx/desk/views', json={'name': 'Bad', 'filters': {'view': 'open', 'due': 'never'}}, headers=h).status_code == 422
    saved = c.post('/cx/desk/saved-filters', json={'name': 'Billing only', 'filters': {'view': 'open', 'tag': 'billing'}}, headers=h)
    assert saved.status_code == 201, saved.text
    filter_id = saved.json()['id']
    assert len(c.get('/cx/desk/saved-filters').json()['items']) == 1
    assert c.post(f'/cx/desk/saved-filters/{filter_id}/delete', json={}, headers=h).status_code == 200
    assert c.post(f'/cx/desk/views/{view_id}/delete', json={}, headers=h).status_code == 200
    assert c.get('/cx/desk/views').json()['items'] == []


def test_actions_read_unread_spam_clone_feedback(desk):
    c, h, state, as_user, sessions, _ = desk
    assert c.post('/cx/desk/tickets/101/read', json={}, headers=h).status_code == 200
    detail = c.get('/cx/desk/tickets/101').json()
    assert detail['read'] is True
    assert c.post('/cx/desk/tickets/101/unread', json={}, headers=h).status_code == 200
    assert c.get('/cx/desk/tickets/101').json()['read'] is False
    assert c.get('/cx/desk/tickets').json()['items'][0]['unread'] is True

    spam = c.post('/cx/desk/tickets/101/spam', json={}, headers=h)
    assert spam.status_code == 200, spam.text
    assert c.get('/cx/desk/tickets').json()['items'][0]['spam'] is True
    assert c.post('/cx/desk/tickets/101/unspam', json={}, headers=h).status_code == 200
    assert c.get('/cx/desk/tickets').json()['items'][0]['spam'] is False

    clone_id = str(uuid4())
    clone = c.post('/cx/desk/tickets/101/clone', json={'request_id': clone_id}, headers=h)
    assert clone.status_code == 200, clone.text
    assert clone.json()['ticket']['id'] == 201
    assert clone.json()['duplicate'] is False
    repeat = c.post('/cx/desk/tickets/101/clone', json={'request_id': clone_id}, headers=h)
    assert repeat.status_code == 200 and repeat.json()['duplicate'] is True

    feedback = c.post('/cx/desk/tickets/101/feedback', json={}, headers=h)
    assert feedback.status_code == 201, feedback.text
    assert feedback.json()['status'] == 'requested'
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id='survey-manual', kind='survey_definitions', group_id=1, author_id=3, data={'trigger': 'manual', 'active': True, 'channel': 'portal', 'kind': 'csat'}))
    invited = c.post('/cx/desk/tickets/101/feedback', json={}, headers=h)
    assert invited.status_code == 201, invited.text
    assert invited.json()['status'] == 'invited'
    assert invited.json()['delivery'] == 'pending_provider'


def test_delete_reports_native_refusal(desk):
    c, h, state, *_ = desk
    state['delete_status'] = 403
    assert c.post('/cx/desk/tickets/101/delete', json={}, headers=h).status_code == 409
    state['delete_status'] = 200
    deleted = c.post('/cx/desk/tickets/101/delete', json={}, headers=h)
    assert deleted.status_code == 200 and deleted.json()['status'] == 'deleted'


def test_bulk_tags_and_spam(desk):
    c, h, state, *_ = desk
    response = c.post('/cx/desk/tickets/bulk', json={'ticket_ids': [101], 'tags_add': ['billing']}, headers=h)
    assert response.status_code == 200, response.text
    assert response.json()['updated'] == [101]
    assert c.get('/cx/desk/tickets/101/fields').json()['fields']['tags'] == ['billing']
    response = c.post('/cx/desk/tickets/bulk', json={'ticket_ids': [101], 'tags_remove': ['billing']}, headers=h)
    assert response.json()['updated'] == [101]
    assert c.get('/cx/desk/tickets/101/fields').json()['fields']['tags'] == []
    response = c.post('/cx/desk/tickets/bulk', json={'ticket_ids': [101], 'spam': True}, headers=h)
    assert response.status_code == 200, response.text
    assert response.json()['updated'] == [101]
    assert c.get('/cx/desk/tickets').json()['items'][0]['spam'] is True


def test_message_cc_bcc_forward_and_html_sanitisation(desk):
    c, h, state, *_ = desk
    data = {'request_id': str(uuid4()), 'mode': 'email', 'body': 'Checking your case.', 'cc': ['cc@example.invalid'], 'bcc': ['bcc@example.invalid']}
    response = c.post('/cx/desk/tickets/101/messages', json=data, headers=h)
    assert response.status_code == 200, response.text
    article = state['posts'][0]
    assert article['cc'] == ['cc@example.invalid'] and article['bcc'] == ['bcc@example.invalid']
    assert article['to'] == 'customer@example.invalid'

    forward = c.post('/cx/desk/tickets/101/messages', json={'request_id': str(uuid4()), 'mode': 'forward', 'body': 'Forwarding for review.', 'to': 'lead@example.invalid'}, headers=h)
    assert forward.status_code == 200, forward.text
    assert c.post('/cx/desk/tickets/101/messages', json={'request_id': str(uuid4()), 'mode': 'email', 'body': 'No recipient set.', 'to': 'other@example.invalid'}, headers=h).status_code == 422

    rich = c.post('/cx/desk/tickets/101/messages', json={'request_id': str(uuid4()), 'mode': 'email', 'body': '<p><b>Bold</b> reply</p><script>steal()</script>', 'content_type': 'text/html'}, headers=h)
    assert rich.status_code == 200, rich.text
    saved = state['posts'][-1]['body']
    assert '<script>' not in saved and 'steal()' not in saved
    assert 'Bold' in saved


def test_agent_queue_buckets_and_team_counts(desk):
    c, h, state, *_ = desk
    queue = c.get('/cx/desk/queues/agent?mode=countdown').json()
    assert set(queue['buckets']) == {'overdue', 'due_within_1h', 'due_within_6h', 'due_later', 'no_due_date'}
    assert queue['total'] == 1
    ordered = c.get('/cx/desk/queues/agent?mode=due_date').json()
    assert ordered['ordered'][0]['id'] == 101
    teams = c.get('/cx/desk/queues/teams').json()
    assert teams['teams'][0]['group_id'] == 1 and teams['teams'][0]['open_count'] == 5
    team = c.get('/cx/desk/queues/team?group_id=1&mode=countdown').json()
    assert team['total'] == 1 and team['by_agent'] == {'7': 1}
    tags = c.get('/cx/desk/queues/tags').json()
    assert tags['tags'] == []


def test_attachments_list_and_resolutions(desk):
    c, h, state, *_ = desk
    listed = c.get('/cx/desk/tickets/101/attachments').json()
    assert listed['count'] == 1
    assert listed['items'][0]['filename'] == 'sample.txt'
    assert 'No cloud storage' in listed['cloud_note']

    resolution = c.post('/cx/desk/tickets/101/resolutions', json={'request_id': str(uuid4()), 'body': 'Refund issued.', 'notify_contact': True}, headers=h)
    assert resolution.status_code == 201, resolution.text
    assert resolution.json()['notify'] == 'sent'
    draft = c.post('/cx/desk/tickets/101/resolutions', json={'request_id': str(uuid4()), 'body': 'Refund issued.', 'notify_contact': False, 'save_and_add_article': True, 'article_title': 'Refunds'}, headers=h)
    assert draft.status_code == 201, draft.text
    assert draft.json()['article_draft_id']
    assert len(c.get('/cx/desk/tickets/101/resolutions').json()['items']) == 2
