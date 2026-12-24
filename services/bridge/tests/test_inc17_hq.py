"""Headquarters dashboard, Team Feeds, global search, notification centre
and preferences (Zoho rebuild, increment-17): bridge tests.

The mock native service is the same shape as test_inc16_tickets.py's:
uid 3 is a manager agent, uid 7 an agent without manager rights, uid 8
read-only, uid 9 a customer. The hq router is registered in the fixture,
mirroring the push-time api.py wiring.
"""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.db import CustomerSatisfaction, WorkspaceRecord


@pytest.fixture
def desk(system):
    client, config, engine, sessions = system
    # Push-time wiring, mirrored here so the delta is testable before
    # api.py gains the registration.
    from priyo_bridge.hq import router as hq_router
    client.app.include_router(hq_router)
    state = {'searches': [], 'posts': [], 'deny': False}
    ticket = {'id': 101, 'number': '100101', 'title': 'Synthetic case', 'group_id': 1, 'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'priority_id': 2, 'state': 'open', 'priority': '2 normal', 'customer': 'Customer', 'owner': 'Agent', 'updated_at': '2026-11-25T14:00:00Z', 'created_at': '2026-11-25T13:00:00Z'}
    kb_assets = {
        'KnowledgeBaseAnswer': {'1': {'id': 1, 'category_id': 1, 'published_at': '2026-11-01T00:00:00Z'}},
        'KnowledgeBaseCategory': {'1': {'id': 1}},
        'KnowledgeBaseAnswerTranslation': [{'id': 10, 'answer_id': 1, 'title': 'How to reset your password', 'content_id': 100, 'kb_locale_id': 1}],
        'KnowledgeBaseCategoryTranslation': [{'category_id': 1, 'kb_locale_id': 1, 'title': 'General'}],
    }

    def handler(request):
        cookie = request.headers.get('cookie', '')
        uid = next((n for n in (3, 7, 8, 9) if f'desk_user={n}' in cookie), None)
        if uid is None:
            return httpx.Response(401)
        path = request.url.path
        if path == '/api/v1/ticket_overview':
            return httpx.Response(200, json={})
        if path == '/api/v1/roles':
            return httpx.Response(200, json=[{'id': 3, 'active': True, 'default_at_signup': True, 'permissions': ['ticket.customer', 'user_preferences']}])
        if path == '/api/v1/signshow':
            return httpx.Response(200, json={'config': {'chat': True}, 'assets': {'TicketArticleType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['email', 'whatsapp message', 'facebook feed post', 'facebook feed comment', 'facebook direct-message', 'phone', 'telegram personal-message', 'sms', 'web', 'twitter status', 'twitter direct-message', 'chat'], 1)}, 'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['new', 'open', 'pending reminder', 'closed', 'pending action'], 1)}, 'TicketState': {str(i): {'id': i, 'state_type_id': i} for i in range(1, 6)}}})
        if path == '/api/v1/users/me':
            return httpx.Response(200, headers={'CSRF-TOKEN': 'native-session-csrf'}, json={'id': uid, 'active': True, 'firstname': 'Test', 'role_ids': [3 if uid == 9 else 1 if uid == 3 else 2], 'group_ids': {'1': ['read' if uid == 8 else 'full']}})
        if path.startswith('/api/v1/roles/'):
            return httpx.Response(200, json={'active': True, 'permissions': ['ticket.customer'] if uid == 9 else ['ticket.agent', 'admin'] if uid == 3 else ['ticket.agent']})
        if path == '/api/v1/tickets/search':
            state['searches'].append({**dict(request.url.params)})
            if request.url.params.get('only_total_count') == 'true':
                return httpx.Response(200, json={'total_count': 5})
            return httpx.Response(200, json=[ticket, {'id': 202, 'group_id': 2, 'title': 'Hidden case'}])
        if path == '/api/v1/tickets/101':
            return httpx.Response(403) if state['deny'] else httpx.Response(200, json=ticket)
        if path == '/api/v1/users/search':
            return httpx.Response(200, json=[{'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer', 'email': 'customer@example.invalid', 'phone': '', 'active': True}])
        if path == '/api/v1/users/30':
            return httpx.Response(200, json={'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer', 'email': 'customer@example.invalid', 'phone': '', 'active': True})
        if path == '/api/v1/knowledge_bases/init':
            return httpx.Response(200, json=kb_assets)
        if path == '/api/v1/groups':
            return httpx.Response(200, json=[{'id': 1, 'name': 'Support', 'active': True}, {'id': 2, 'name': 'Other', 'active': True}])
        return httpx.Response(404)

    client.app.state.native_transport = httpx.MockTransport(handler)

    def as_user(id):
        client.cookies.clear()
        client.cookies.set('desk_user', str(id))

    as_user(3)
    return client, {'Origin': config.public_origin, 'X-Priyo-Request': '1'}, state, as_user, sessions, engine


def _seed(sessions, kind, group_id=1, author_id=3, ticket_id=None, data=None):
    with sessions.begin() as db:
        row = WorkspaceRecord(id=__import__('secrets').token_hex(16), kind=kind, group_id=group_id,
                              ticket_id=ticket_id, author_id=author_id, data=data or {})
        db.add(row)
        return row.id


def test_dashboard_list_has_catalogue_and_prebuilt(desk):
    c, h, *_ = desk
    res = c.get('/cx/hq/dashboards', headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body['catalogue']['prebuilt']) == 10
    assert len(body['catalogue']['kpi_cards']) == 6
    assert len(body['catalogue']['widgets']) == 10
    slugs = [d['slug'] for d in body['catalogue']['prebuilt']]
    assert slugs == ['overview', 'knowledge', 'agents_performance', 'all_tickets', 'ticket_insights', 'ticket_categories', 'response_time', 'agent_load', 'sla_metrics', 'open_tickets']
    unavailable = [d for d in body['dashboards'] if d.get('available') is False]
    assert unavailable == []  # every prebuilt dashboard has its data (22 Dec 2026)
    overview = next(d for d in body['dashboards'] if d.get('slug') == 'overview')
    assert overview['read_only'] is True
    assert [c['component'] for c in overview['components']] == ['total', 'open', 'closed', 'happiness', 'today_status', 'channels', 'trend']


def test_dashboard_create_copy_update_delete(desk):
    c, h, state, as_user, sessions, engine = desk
    created = c.post('/cx/hq/dashboards', json={'name': 'Morning triage', 'scope': 'workspace'}, headers=h)
    assert created.status_code == 201, created.text
    dash_id = created.json()['id']
    assert created.json()['components'] == []
    copied = c.post('/cx/hq/dashboards', json={'name': 'Overview copy', 'scope': 'mine', 'copy_from': 'prebuilt:overview'}, headers=h)
    assert copied.status_code == 201, copied.text
    assert len(copied.json()['components']) == 7
    assert c.post('/cx/hq/dashboards', json={'name': 'Response copy', 'copy_from': 'prebuilt:response_time'}, headers=h).status_code == 201
    assert c.post('/cx/hq/dashboards', json={'name': 'Nope', 'copy_from': 'prebuilt:missing'}, headers=h).status_code == 404
    renamed = c.put(f'/cx/hq/dashboards/{dash_id}', json={'name': 'Morning triage 2', 'scope': 'mine'}, headers=h)
    assert renamed.status_code == 200 and renamed.json()['name'] == 'Morning triage 2'
    assert c.put('/cx/hq/dashboards/prebuilt:overview', json={'name': 'X', 'scope': 'mine'}, headers=h).status_code == 422
    # Non-owner, non-manager cannot delete; the manager can.
    as_user(7)
    assert c.post(f'/cx/hq/dashboards/{dash_id}/delete', headers=h, json={}).status_code == 403
    as_user(3)
    assert c.post(f'/cx/hq/dashboards/{dash_id}/delete', headers=h, json={}).status_code == 200
    assert c.get(f'/cx/hq/dashboards/{dash_id}', headers=h).status_code == 404


def test_dashboard_components_add_remove_move(desk):
    c, h, *_ = desk
    dash_id = c.post('/cx/hq/dashboards', json={'name': 'Mine', 'scope': 'mine'}, headers=h).json()['id']
    added = c.post(f'/cx/hq/dashboards/{dash_id}/components', json={'type': 'kpi', 'component': 'open'}, headers=h)
    assert added.status_code == 201, added.text
    first_id = added.json()['component']['id']
    assert c.post(f'/cx/hq/dashboards/{dash_id}/components', json={'type': 'kpi', 'component': 'open'}, headers=h).status_code == 409
    assert c.post(f'/cx/hq/dashboards/{dash_id}/components', json={'type': 'widget', 'component': 'not_a_widget'}, headers=h).status_code in (404, 422)
    assert c.post(f'/cx/hq/dashboards/{dash_id}/components', json={'type': 'widget', 'component': 'channels'}, headers=h).status_code == 201
    assert c.post('/cx/hq/dashboards/prebuilt:overview/components', json={'type': 'kpi', 'component': 'open'}, headers=h).status_code == 422
    second = c.get(f'/cx/hq/dashboards/{dash_id}', headers=h).json()['components']
    assert [item['component'] for item in second] == ['open', 'channels']
    moved = c.post(f'/cx/hq/dashboards/{dash_id}/components/{second[1]["id"]}/move', json={'direction': 'up'}, headers=h)
    assert moved.status_code == 200
    assert [item['component'] for item in moved.json()['dashboard']['components']] == ['channels', 'open']
    removed = c.post(f'/cx/hq/dashboards/{dash_id}/components/{first_id}/delete', headers=h, json={})
    assert removed.status_code == 200
    assert [item['component'] for item in removed.json()['dashboard']['components']] == ['channels']


def test_dashboard_data_workspace_and_mine(desk):
    c, h, state, as_user, sessions, engine = desk
    with sessions.begin() as db:
        db.add(CustomerSatisfaction(ticket_id=101, customer_id=30, group_id=1, rating=5, comment='Great help'))
        db.add(CustomerSatisfaction(ticket_id=102, customer_id=30, group_id=1, rating=3, comment='Slow'))
        db.add(WorkspaceRecord(id='d' * 32, kind='knowledge_drafts', group_id=1, ticket_id=None, author_id=3, data={'title': 'Draft', 'status': 'draft'}))
    data = c.get('/cx/hq/dashboards/prebuilt:overview/data?scope=workspace', headers=h).json()
    assert data['counts'] == {'total': 5, 'open': 5, 'unassigned': 5, 'high_priority': 5, 'closed': 5, 'pending': 5}  # real pending count, never null (wave1 gap-fix)
    assert data['channels']['channels'] == {key: 10 for key in ('email', 'whatsapp', 'facebook', 'messenger', 'telegram', 'sms', 'phone', 'web', 'x', 'chat')} | {'api': 0, 'instagram': 0, 'team': 0, 'widget': 0, 'other': 0}  # open+pending; the fake has no API channel type
    assert data['csat']['total_responses'] == 2
    assert data['csat']['satisfied_percent'] == 50.0
    assert data['knowledge']['published'] == 1
    assert data['knowledge']['drafts_by_status'] == {'draft': 1}
    assert data['knowledge']['categories'] == [{'label': 'General', 'value': 1}]
    assert data['unavailable'] == []
    mine = c.get('/cx/hq/dashboards/prebuilt:overview/data?scope=mine', headers=h).json()
    assert mine['counts']['unassigned'] is None and mine['counts']['high_priority'] is None
    assert mine['counts']['total'] == 5 and mine['counts']['open'] == 5
    assert c.get('/cx/hq/dashboards/prebuilt:response_time/data', headers=h).status_code == 200


def test_dashboard_data_section_failure_is_isolated(desk):
    c, h, *_ = desk
    # Group 2 is not readable for this agent, so the workload section
    # fails — but the counts section on the same response still resolves.
    data = c.get('/cx/hq/dashboards/prebuilt:agent_load/data?scope=workspace&group_id=2', headers=h).json()
    assert data['counts']['total'] == 5
    assert isinstance(data['workload'].get('error'), str)
    assert data['csat']['total_responses'] == 0


def test_feed_create_list_search_delete(desk):
    c, h, state, as_user, sessions, engine = desk
    first = c.post('/cx/hq/feeds', json={'body': 'Heads up: phones are down this morning.', 'request_id': str(uuid4())}, headers=h)
    assert first.status_code == 201, first.text
    assert first.json()['duplicate'] is False
    post_id = first.json()['id']
    again = c.post('/cx/hq/feeds', json={'body': 'Heads up: phones are down this morning.', 'request_id': first.json().get('request_id') or ''}, headers=h)
    # Same body without the same request_id is a new post, not a duplicate.
    assert again.status_code == 201 and again.json()['id'] != post_id
    listed = c.get('/cx/hq/feeds', headers=h).json()['items']
    assert len(listed) == 2
    assert c.get('/cx/hq/feeds?q=phones', headers=h).json()['items'] != []
    assert c.get('/cx/hq/feeds?q=zzz-no-match', headers=h).json()['items'] == []
    assert c.get('/cx/hq/feeds?filter=mine', headers=h).json()['items'] != []
    as_user(7)
    assert c.get('/cx/hq/feeds?filter=mine', headers=h).json()['items'] == []
    assert c.post(f'/cx/hq/feeds/{post_id}/delete', headers=h, json={}).status_code == 403
    as_user(3)
    assert c.post(f'/cx/hq/feeds/{post_id}/delete', headers=h, json={}).status_code == 200
    assert c.get(f'/cx/hq/feeds/{post_id}', headers=h).status_code == 404
    assert c.post('/cx/hq/feeds', json={'body': ''}, headers=h).status_code == 422
    assert c.post('/cx/hq/feeds', json={'body': 'x' * 2001}, headers=h).status_code == 422


def test_feed_duplicate_request_id_returns_first_post(desk):
    c, h, *_ = desk
    request_id = str(uuid4())
    first = c.post('/cx/hq/feeds', json={'body': 'Retry-safe post.', 'request_id': request_id}, headers=h)
    assert first.status_code == 201
    second = c.post('/cx/hq/feeds', json={'body': 'Retry-safe post.', 'request_id': request_id}, headers=h)
    assert second.status_code == 201 and second.json()['duplicate'] is True
    assert second.json()['id'] == first.json()['id']
    assert len(c.get('/cx/hq/feeds', headers=h).json()['items']) == 1


def test_global_search_sections(desk):
    c, h, state, as_user, sessions, engine = desk
    _seed(sessions, 'community_topics', data={'title': 'Synthetic billing question', 'body': 'How do refunds work?', 'category': 'Billing', 'author_name': 'Test'})
    res = c.get('/cx/hq/search?q=Synthetic', headers=h)
    assert res.status_code == 200, res.text
    sections = res.json()['sections']
    assert sections['tickets']['items'] and sections['tickets']['items'][0]['id'] == 101
    assert all(item['group_id'] != 2 for item in sections['tickets']['items'])
    assert sections['customers']['items'] and sections['customers']['items'][0]['id'] == 30
    assert sections['community']['items'] and sections['community']['items'][0]['title'] == 'Synthetic billing question'
    reset = c.get('/cx/hq/search?q=reset', headers=h).json()['sections']
    assert reset['articles']['items'] and reset['articles']['items'][0]['title'] == 'How to reset your password'
    assert c.get('/cx/hq/search?q=x', headers=h).status_code == 422


def test_notification_centre_read_state(desk):
    c, h, state, as_user, sessions, engine = desk
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    _seed(sessions, 'approvals', data={'status': 'pending', 'title': 'Refund approval', 'approver_ids': [3], 'step': 0})
    _seed(sessions, 'ticket_reminders', ticket_id=101, data={'remind_at': past, 'note': 'Call the customer back'})
    centre = c.get('/cx/hq/notifications/centre', headers=h)
    assert centre.status_code == 200, centre.text
    body = centre.json()
    assert body['count'] == 2 and body['unread_count'] == 2
    keys = {item['key'] for item in body['items']}
    assert any(k.startswith('approval:') for k in keys)
    assert any(k.startswith('reminder:') for k in keys)
    first_key = body['items'][0]['key']
    assert c.post('/cx/hq/notifications/read', json={'item_id': first_key}, headers=h).status_code == 200
    assert c.get('/cx/hq/notifications/centre', headers=h).json()['unread_count'] == 1
    assert c.post('/cx/hq/notifications/read', json={'mark_all': True}, headers=h).status_code == 200
    after = c.get('/cx/hq/notifications/centre', headers=h).json()
    assert after['unread_count'] == 0 and all(item['read'] for item in after['items'])
    assert c.post('/cx/hq/notifications/read', json={}, headers=h).status_code == 422


def test_preferences_round_trip_and_validation(desk):
    c, h, *_ = desk
    defaults = c.get('/cx/hq/preferences', headers=h).json()
    assert defaults == {'appearance': 'light', 'font_size': 'm', 'notify_approvals': True, 'notify_incidents': True, 'notify_reminders': True, 'default_scope': 'workspace'}
    saved = c.put('/cx/hq/preferences', json={'appearance': 'dark', 'font_size': 'l', 'notify_approvals': True, 'notify_incidents': False, 'notify_reminders': True, 'default_scope': 'mine'}, headers=h)
    assert saved.status_code == 200, saved.text
    assert saved.json()['appearance'] == 'dark' and saved.json()['default_scope'] == 'mine'
    assert c.get('/cx/hq/preferences', headers=h).json()['font_size'] == 'l'
    assert c.put('/cx/hq/preferences', json={'appearance': 'sepia'}, headers=h).status_code == 422
    # The old Night vocabulary is no longer accepted on write; the
    # client maps a stored 'night' to 'dark' on read (DARK-SPEC §3.6).
    assert c.put('/cx/hq/preferences', json={'appearance': 'night'}, headers=h).status_code == 422
