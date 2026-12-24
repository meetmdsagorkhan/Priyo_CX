"""Increment 24: Reports / analytics aggregates — endpoint tests.

Runs against the test app (``desk`` fixture from ``test_inbox``), on the
test transport only. The fixture's native handler cannot serve the
date-range searches this increment needs, so the tests wrap its
transport: the wrapper answers ticket/user search and roles with
synthetic rows whose timestamps are relative to *now* (the tests must
not depend on a calendar date), and delegates every other path to the
original handler.

These tests need the ``reports_analytics`` router registered in
``api.py`` (push-time wiring item 1 in increment-24/README.md). They
were written and run with that wiring applied in the scratch tree; in
the delta the wiring is still a push-time step, so CI runs them after
the wiring lands.

RUN — see increment-24/TESTS-TO-RUN.md for the recorded results.
"""
import secrets
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.db import WorkspaceRecord
from test_inbox import desk  # noqa: F401


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def _tickets(now):
    """Synthetic native rows, all timestamps relative to now.

    T1 closed with a recorded first response; T2 open with no first
    response and a past escalation (overdue); T3 unassigned, escalation
    30 minutes out (unassigned due within the hour, due today); T4
    created 40 days ago (outside the 30-day window); T5 open with a
    last close (reopened); T6 pending in group 2.
    """
    return [
        {'id': 101, 'number': '100101', 'title': 'Closed case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 4, 'priority_id': 2,
         'state': 'closed', 'priority': '2 normal', 'customer': 'Customer',
         'owner': 'Agent', 'created_at': _iso(now - timedelta(days=2)),
         'updated_at': _iso(now - timedelta(days=2) + timedelta(hours=3)),
         'first_response_at': _iso(now - timedelta(days=2) + timedelta(minutes=45)),
         'first_response_in_min': 45,
         'close_at': _iso(now - timedelta(days=2) + timedelta(hours=3)),
         'close_in_min': 180, 'escalation_at': None, 'last_close_at': None},
        {'id': 102, 'number': '100102', 'title': 'Waiting case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'priority_id': 2,
         'state': 'open', 'priority': '2 normal', 'customer': 'Customer',
         'owner': 'Agent', 'created_at': _iso(now - timedelta(days=1)),
         'updated_at': _iso(now - timedelta(days=1)),
         'first_response_at': None, 'first_response_in_min': None,
         'close_at': None, 'close_in_min': None,
         'escalation_at': _iso(now - timedelta(hours=1)), 'last_close_at': None},
        {'id': 103, 'number': '100103', 'title': 'Unassigned case', 'group_id': 1,
         'owner_id': 1, 'customer_id': 30, 'state_id': 2, 'priority_id': 3,
         'state': 'open', 'priority': '3 high', 'customer': 'Customer',
         'owner': 'System', 'created_at': _iso(now - timedelta(days=1, hours=2)),
         'updated_at': _iso(now - timedelta(days=1, hours=2)),
         'first_response_at': None, 'first_response_in_min': None,
         'close_at': None, 'close_in_min': None,
         'escalation_at': _iso(now + timedelta(minutes=30)), 'last_close_at': None},
        {'id': 104, 'number': '100104', 'title': 'Old case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 4, 'priority_id': 2,
         'state': 'closed', 'priority': '2 normal', 'customer': 'Customer',
         'owner': 'Agent', 'created_at': _iso(now - timedelta(days=40)),
         'updated_at': _iso(now - timedelta(days=40)),
         'first_response_at': _iso(now - timedelta(days=40) + timedelta(minutes=10)),
         'first_response_in_min': 10,
         'close_at': _iso(now - timedelta(days=40) + timedelta(hours=1)),
         'close_in_min': 60, 'escalation_at': None, 'last_close_at': None},
        {'id': 105, 'number': '100105', 'title': 'Reopened case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'priority_id': 2,
         'state': 'open', 'priority': '2 normal', 'customer': 'Customer',
         'owner': 'Agent', 'created_at': _iso(now - timedelta(days=3)),
         'updated_at': _iso(now - timedelta(days=3)),
         'first_response_at': _iso(now - timedelta(days=3) + timedelta(minutes=20)),
         'first_response_in_min': 20,
         'close_at': None, 'close_in_min': None,
         'escalation_at': None,
         'last_close_at': _iso(now - timedelta(days=2))},
        {'id': 106, 'number': '100106', 'title': 'Pending case', 'group_id': 2,
         'owner_id': 7, 'customer_id': 30, 'state_id': 3, 'priority_id': 2,
         'state': 'pending reminder', 'priority': '2 normal', 'customer': 'Customer',
         'owner': 'Agent', 'created_at': _iso(now - timedelta(hours=2)),
         'updated_at': _iso(now - timedelta(hours=2)),
         'first_response_at': None, 'first_response_in_min': None,
         'close_at': None, 'close_in_min': None,
         'escalation_at': None, 'last_close_at': None},
    ]


def _users(now):
    return [
        {'id': 301, 'active': True, 'role_ids': [2], 'firstname': 'New',
         'lastname': 'Customer', 'email': 'new@example.invalid',
         'created_at': _iso(now - timedelta(days=2))},
        {'id': 302, 'active': True, 'role_ids': [2], 'firstname': 'Second',
         'lastname': 'Customer', 'email': 'second@example.invalid',
         'created_at': _iso(now - timedelta(days=2))},
        {'id': 303, 'active': True, 'role_ids': [1], 'firstname': 'New',
         'lastname': 'Agent', 'email': 'agent@example.invalid',
         'created_at': _iso(now - timedelta(days=1))},
        {'id': 304, 'active': True, 'role_ids': [2], 'firstname': 'Old',
         'lastname': 'Customer', 'email': 'old@example.invalid',
         'created_at': _iso(now - timedelta(days=40))},
    ]


def _chat_sessions(now):
    """Synthetic native Chat::Session rows, timestamps relative to now.

    S1 closed, handled in 5 min; S2 closed with no agent (missed);
    S3 still running; S4 created 40 days ago (outside the window);
    S5 closed, first response after an hour.
    """
    def message(created_by_id, at, text='Hello'):
        return {'id': 1, 'chat_session_id': 1, 'content': text,
                'created_at': _iso(at), 'created_by_id': created_by_id,
                'updated_at': _iso(at)}
    return [
        {'id': 1, 'session_id': 'a' * 32, 'chat_id': 1, 'state': 'closed',
         'user_id': 7, 'name': 'Visitor One',
         'created_at': _iso(now - timedelta(days=2)),
         'updated_at': _iso(now - timedelta(days=2) + timedelta(minutes=30)),
         'messages': [message(None, now - timedelta(days=2) + timedelta(minutes=1)),
                      message(7, now - timedelta(days=2) + timedelta(minutes=5), 'Hi, how can I help?')]},
        {'id': 2, 'session_id': 'b' * 32, 'chat_id': 1, 'state': 'closed',
         'user_id': None, 'name': 'Visitor Two',
         'created_at': _iso(now - timedelta(days=1)),
         'updated_at': _iso(now - timedelta(days=1) + timedelta(minutes=10)),
         'messages': [message(None, now - timedelta(days=1) + timedelta(minutes=1))]},
        {'id': 3, 'session_id': 'c' * 32, 'chat_id': 1, 'state': 'running',
         'user_id': 7, 'name': 'Visitor Three',
         'created_at': _iso(now - timedelta(hours=3)),
         'updated_at': _iso(now - timedelta(hours=2)),
         'messages': [message(None, now - timedelta(hours=3) + timedelta(minutes=1)),
                      message(7, now - timedelta(hours=3) + timedelta(minutes=2), 'Hello')]},
        {'id': 4, 'session_id': 'd' * 32, 'chat_id': 1, 'state': 'closed',
         'user_id': 7, 'name': 'Old Visitor',
         'created_at': _iso(now - timedelta(days=40)),
         'updated_at': _iso(now - timedelta(days=40) + timedelta(minutes=10)),
         'messages': [message(7, now - timedelta(days=40) + timedelta(minutes=2), 'Hello')]},
        {'id': 5, 'session_id': 'e' * 32, 'chat_id': 1, 'state': 'closed',
         'user_id': 7, 'name': 'Visitor Five',
         'created_at': _iso(now - timedelta(days=1)),
         'updated_at': _iso(now - timedelta(days=1) + timedelta(hours=1)),
         'messages': [message(None, now - timedelta(days=1) + timedelta(minutes=1)),
                      message(7, now - timedelta(days=1) + timedelta(hours=1), 'Sorry for the wait')]},
    ]


@pytest.fixture
def analytics_desk(desk):
    client, headers, state, as_user, sessions, engine = desk
    now = datetime.now(timezone.utc)
    rows = _tickets(now)
    users = _users(now)
    chat_sessions = _chat_sessions(now)
    state['chat_sessions'] = chat_sessions
    original = client.app.state.native_transport.handler

    def handler(request):
        path = request.url.path
        params = request.url.params
        if path == '/api/v1/search/chat_session':
            if state.get('chat_per_model_404'):
                return httpx.Response(404, json={})
            return httpx.Response(200, json=chat_sessions)
        if path == '/api/v1/search':
            return httpx.Response(200, json=[
                {'type': 'Chat::Session', **chat_sessions[0]},
                {'type': 'Ticket', 'id': 999, 'title': 'Not a chat',
                 'created_at': _iso(now - timedelta(days=1))},
            ])
        if path == '/api/v1/tickets/search':
            if params.get('only_total_count') == 'true':
                return httpx.Response(200, json={'total_count': 2})
            if params.get('query', '').startswith('created_at:['):
                page = int(params.get('page', 1))
                size = int(params.get('per_page', 100))
                return httpx.Response(200, json=rows[(page - 1) * size:page * size])
            open_rows = [row for row in rows if row['state'] != 'closed']
            page = int(params.get('page', 1))
            size = int(params.get('per_page', 100))
            return httpx.Response(200, json=open_rows[(page - 1) * size:page * size])
        if path == '/api/v1/users/search':
            page = int(params.get('page', 1))
            size = int(params.get('per_page', 100))
            return httpx.Response(200, json=users[(page - 1) * size:page * size])
        if path == '/api/v1/roles':
            return httpx.Response(200, json=[
                {'id': 1, 'active': True, 'permissions': ['ticket.agent', 'admin']},
                {'id': 2, 'active': True, 'permissions': ['ticket.customer', 'user_preferences']},
                {'id': 3, 'active': True, 'default_at_signup': True,
                 'permissions': ['ticket.customer', 'user_preferences']},
            ])
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    state['knowledge_assets'] = {
        'KnowledgeBaseAnswer': {'1': {'id': 1, 'category_id': 10}},
        'KnowledgeBaseCategory': {'10': {'id': 10}},
        'KnowledgeBaseAnswerTranslation': {'100': {
            'id': 100, 'answer_id': 1, 'title': 'Reset your password',
            'content_id': 1000, 'kb_locale_id': 1}},
        'KnowledgeBaseCategoryTranslation': {'200': {
            'id': 200, 'category_id': 10, 'kb_locale_id': 1, 'title': 'Accounts'}},
    }
    return client, headers, state, as_user, sessions, engine, now


def _policy(sessions, **overrides):
    group_id = overrides.pop('group_id', 1)
    data = {
        'name': 'Standard', 'priority_id': None,
        'first_response_minutes': 60, 'resolution_minutes': 240,
        'warn_percent': 80, 'timezone': 'Asia/Dhaka',
        # All-day, all-week calendar: business minutes equal wall
        # minutes whatever the calendar date, so the test does not
        # depend on which weekday "now" falls on.
        'business_days': [0, 1, 2, 3, 4, 5, 6],
        'business_start_hour': 0, 'business_end_hour': 24,
        'pause_states': ['pending reminder', 'pending close', 'closed'],
    }
    data.update(overrides)
    with sessions() as db:
        db.add(WorkspaceRecord(
            id=secrets.token_hex(16), kind='sla_policies', group_id=group_id,
            ticket_id=None, author_id=3, data=data))
        db.commit()


def test_analytics_daily_response_resolution_and_reopened(analytics_desk):
    c, h, *_ = analytics_desk
    data = c.get('/cx/desk/reports/analytics?days=30').json()
    assert data['tickets_considered'] == 5  # T4 (40 days ago) is outside
    assert data['sample_capped'] is False
    assert len(data['daily']) == 30
    assert sum(day['created'] for day in data['daily']) == 5
    assert sum(day['closed'] for day in data['daily']) == 1
    response = data['response']
    assert response['recorded'] == 2  # T1 + T5
    assert response['not_recorded'] == 3
    assert response['minutes']['count'] == 2
    assert response['minutes']['average'] == 32.5  # (45 + 20) / 2
    assert response['minutes']['median'] == 32.5
    assert response['business_minutes']['average'] == 32.5
    assert response['buckets'] == {'under_1h': 2, '1_to_4h': 0, '4_to_24h': 0, 'over_24h': 0}
    resolution = data['resolution']
    assert resolution['recorded'] == 1
    assert resolution['minutes']['average'] == 180.0
    assert data['stages'] == {'closed': 1, 'open': 3, 'pending reminder': 1}
    assert data['reopened']['total'] == 1
    assert data['reopened']['tickets'][0]['id'] == 105
    assert data['by_group'] == {'1': 4, '2': 1}
    assert data['by_owner_open'][0] == {'owner_id': 7, 'open': 3}
    assert data['rows'] == []  # include_rows defaults off
    assert 'no native first_response_at' in data['notes'][0]


def test_analytics_include_rows_and_group_filter(analytics_desk):
    c, h, *_ = analytics_desk
    data = c.get('/cx/desk/reports/analytics?days=30&include_rows=true').json()
    assert {row['id'] for row in data['rows']} == {101, 102, 103, 105, 106}
    assert data['rows'][0]['created_at'].endswith('Z')
    assert len(data['sla_rows']) == 5  # one per sampled ticket, policy None
    assert all(row['policy'] is None for row in data['sla_rows'])
    # The fixture agent can read group 1 only, so the filter is
    # exercised there; other groups are refused, not leaked.
    group1 = c.get('/cx/desk/reports/analytics?days=30&group_id=1').json()
    assert group1['tickets_considered'] == 4
    assert group1['stages'] == {'closed': 1, 'open': 3}
    assert c.get('/cx/desk/reports/analytics?days=30&group_id=2').status_code == 403
    assert c.get('/cx/desk/reports/analytics?days=30&group_id=99').status_code == 403
    assert c.get('/cx/desk/reports/analytics?days=0').status_code == 422
    assert c.get('/cx/desk/reports/analytics?days=91').status_code == 422


def test_all_day_calendar_end_hour_24():
    """Regression (increment 24): an all-day SLA policy (0-24) used to
    crash business_minutes_between — time(24) raises — and the value
    error surfaced as a misleading identity 503. The constructor
    allows end 24, so the window must end at next-day midnight."""
    from datetime import date as _date
    from priyo_bridge.sla_clocks import BusinessCalendar, business_minutes_between
    calendar = BusinessCalendar(timezone_name='Asia/Dhaka',
                                business_days=[0, 1, 2, 3, 4, 5, 6],
                                start_hour=0, end_hour=24)
    start, end = calendar.business_window(_date(2026, 12, 4))
    assert (end - start).total_seconds() == 24 * 3600
    assert calendar.is_business_time(datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert business_minutes_between(
        datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc),
        calendar) == 1440.0


def test_analytics_sla_standing_against_bridge_policy(analytics_desk):
    c, h, state, as_user, sessions, engine, now = analytics_desk
    _policy(sessions)
    _policy(sessions, group_id=2)  # T6 sits in group 2 and needs a policy too
    data = c.get('/cx/desk/reports/analytics?days=30&include_rows=true').json()
    assert data['sla']['policies'] == 2
    # T1: first response 45 business min <= 60, resolution 180 <= 240.
    # T5: first response 20 <= 60; still open and 3 days old, past 240.
    # T2/T3/T6: no first response and older than the 60-min target.
    assert data['sla']['first_response'] == {'met': 2, 'breached': 3, 'waiting': 0, 'no_policy': 0}
    # T1 met; T2/T3/T5 past 240 while open or closed late; T6 open, 2h old, within.
    assert data['sla']['resolution'] == {'met': 1, 'breached': 3, 'within': 1, 'no_policy': 0, 'not_recorded': 0}
    by_id = {row['id']: row for row in data['sla_rows']}
    assert by_id[101]['first_response'] == 'met'
    assert by_id[101]['resolution'] == 'met'
    assert by_id[102]['first_response'] == 'breached'
    assert by_id[103]['first_response'] == 'breached'
    assert by_id[105]['resolution'] == 'breached'
    assert by_id[106]['resolution'] == 'on_track'


def test_analytics_sla_no_policy_counts(analytics_desk):
    c, h, *_ = analytics_desk
    data = c.get('/cx/desk/reports/analytics?days=30&include_rows=true').json()
    assert data['sla']['policies'] == 0
    assert data['sla']['first_response']['no_policy'] == 5
    assert data['sla']['resolution']['no_policy'] == 5
    assert all(row['policy'] is None for row in data['sla_rows'])


def test_queue_health_overdue_due_today_on_hold(analytics_desk):
    c, h, *_ = analytics_desk
    data = c.get('/cx/desk/reports/queue-health').json()
    assert data['open_examined'] == 4  # T2, T3, T5, T6
    assert data['sample_capped'] is False
    assert data['overdue'] == 1  # T2 escalation in the past
    # T2 (past, today) + T3 (30 min out); T2 drops to yesterday if the
    # test runs in the first hour after midnight Dhaka, so allow both.
    assert data['due_today'] in (1, 2)
    assert data['on_hold'] == 2  # count-only pending search
    assert data['unassigned_due_1h'] == 1  # T3, owner 1, 30 min out


def test_customer_growth_split_by_role(analytics_desk):
    c, h, *_ = analytics_desk
    data = c.get('/cx/desk/reports/customer-growth?days=30').json()
    assert len(data['daily']) == 30
    assert sum(day['customers'] for day in data['daily']) == 2
    assert sum(day['agents'] for day in data['daily']) == 1
    assert sum(day['other'] for day in data['daily']) == 0
    assert data['totals'] == {'customers': 2, 'agents': 1, 'other': 0}
    assert data['sample_capped'] is False
    assert c.get('/cx/desk/reports/customer-growth?days=0').status_code == 422


def test_kb_feedback_records_views_and_votes(analytics_desk):
    c, h, state, as_user, *_ = analytics_desk
    assert c.post('/cx/desk/knowledge/100/view', headers=h, json={}).status_code == 200
    assert c.post('/cx/desk/knowledge/100/view', headers=h, json={}).status_code == 200
    as_user(8)
    assert c.post('/cx/desk/knowledge/100/view', headers=h, json={}).status_code == 200
    assert c.post('/cx/desk/knowledge/100/helpfulness', headers=h, json={'helpful': True}).status_code == 200
    assert c.post('/cx/desk/knowledge/100/helpfulness', headers=h, json={'helpful': False}).status_code == 200
    as_user(3)
    assert c.post('/cx/desk/knowledge/100/helpfulness', headers=h, json={'helpful': True}).status_code == 200
    assert c.post('/cx/desk/knowledge/0/view', headers=h, json={}).status_code == 422
    # The bridge's StrictModel is not pydantic-strict: 'yes' coerces
    # to True, so a truly unparseable value is the rejection case.
    assert c.post('/cx/desk/knowledge/100/helpfulness', headers=h, json={'helpful': 'maybe'}).status_code == 422
    data = c.get('/cx/desk/reports/kb-feedback').json()
    assert data['total_views'] == 2  # one per agent per day, not per click
    assert data['total_votes'] == 2  # re-vote replaces, it does not add
    assert data['helpful'] == 1
    assert data['not_helpful'] == 1
    assert data['articles'][0]['id'] == 100
    assert data['articles'][0]['title'] == 'Reset your password'
    assert data['articles'][0]['views'] == 2
    assert data['articles'][0]['helpfulness_percent'] == 50.0
    assert data['first_recorded_at'] is not None
    assert 'no earlier history' in data['note']


def test_report_schedules_are_scheduled_with_a_next_run(analytics_desk):
    c, h, state, as_user, *_ = analytics_desk
    payload = {'report_id': 'sla-tickets', 'name': 'Weekly SLA digest',
               'cadence': 'weekly', 'day_of_week': 0,
               'recipients': ['Lead@example.invalid'],
               'allow_external_recipients': True}
    created = c.post('/cx/desk/reports/schedules', headers=h, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()['data']['delivery'] == 'scheduled'
    assert created.json()['data']['next_run_at']
    assert created.json()['data']['recipients'] == ['lead@example.invalid']
    bad_report = c.post('/cx/desk/reports/schedules', headers=h,
                        json={**payload, 'report_id': 'nope'})
    assert bad_report.status_code == 422
    bad_cadence = c.post('/cx/desk/reports/schedules', headers=h,
                         json={**payload, 'cadence': 'weekly', 'day_of_week': None})
    assert bad_cadence.status_code == 422
    bad_email = c.post('/cx/desk/reports/schedules', headers=h,
                       json={**payload, 'recipients': ['not-an-email']})
    assert bad_email.status_code == 422
    listed = c.get('/cx/desk/reports/schedules').json()['items']
    assert len(listed) == 1
    schedule_id = listed[0]['id']
    as_user(8)
    assert c.post('/cx/desk/reports/schedules/%s/delete' % schedule_id,
                  headers=h, json={}).status_code == 403
    as_user(3)
    assert c.post('/cx/desk/reports/schedules/%s/delete' % schedule_id,
                  headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/reports/schedules').json()['items'] == []
    assert c.post('/cx/desk/reports/schedules/%s/delete' % schedule_id,
                  headers=h, json={}).status_code == 404


def test_chat_analytics_from_native_sessions(analytics_desk):
    c, h, state, *_ = analytics_desk
    data = c.get('/cx/desk/reports/chat?days=30').json()
    assert data['source'] == 'native-per-model-search'
    assert data['result_capped'] is False
    assert data['totals'] == {'started': 4, 'closed': 3, 'missed': 1, 'waiting_now': 1}
    assert sum(day['started'] for day in data['daily']) == 4
    assert sum(day['closed'] for day in data['daily']) == 3
    assert sum(day['missed'] for day in data['daily']) == 1
    first = data['first_response']
    assert first['recorded'] == 3
    assert first['not_recorded'] == 1
    assert first['minutes'] == {'count': 3, 'average': 22.3, 'median': 5.0, 'p90': 49.0}
    assert first['buckets'] == {'under_1h': 2, '1_to_4h': 1, '4_to_24h': 0, 'over_24h': 0}
    handle = data['handle']
    assert handle['recorded'] == 2
    assert handle['minutes'] == {'count': 2, 'average': 12.5, 'median': 12.5, 'p90': 22.5}
    assert data['by_agent'] == [{'agent_id': 7, 'handled': 3, 'median_first_response': 5.0}]
    assert data['ratings'] == {'good': 0, 'okay': 0, 'bad': 0, 'total': 0}
    assert 'no sync step' in data['notes'][0]
    assert c.get('/cx/desk/reports/chat?days=0').status_code == 422


def test_chat_analytics_falls_back_to_global_search(analytics_desk):
    c, h, state, *_ = analytics_desk
    state['chat_per_model_404'] = True
    data = c.get('/cx/desk/reports/chat?days=30').json()
    assert data['source'] == 'native-global-search'
    # Only the Chat::Session result counts; the Ticket result is ignored.
    assert data['totals']['started'] == 1
    assert data['totals']['closed'] == 1
    assert data['first_response']['recorded'] == 1


def test_chat_ratings_join_to_native_sessions(analytics_desk):
    c, h, state, *_ = analytics_desk
    c.cookies.clear()  # visitor-facing: no agent sign-in needed
    rated = c.post('/cx/desk/reports/chat/ratings',
                   json={'session_id': 'a' * 32, 'rating': 'good',
                         'feedback': 'Great service, very quick reply.'})
    assert rated.status_code == 201, rated.text
    assert rated.json()['recorded'] is True
    assert c.post('/cx/desk/reports/chat/ratings',
                  json={'session_id': 'b' * 32, 'rating': 'bad'}).status_code == 201
    assert c.post('/cx/desk/reports/chat/ratings',
                  json={'session_id': 'a' * 32, 'rating': 'okay'}).status_code == 409
    assert c.post('/cx/desk/reports/chat/ratings',
                  json={'session_id': 'not-a-session', 'rating': 'good'}).status_code == 422
    assert c.post('/cx/desk/reports/chat/ratings',
                  json={'session_id': 'a' * 32, 'rating': 'great'}).status_code == 422
    # A rating for a session id that never appears joins to nothing.
    assert c.post('/cx/desk/reports/chat/ratings',
                  json={'session_id': 'f' * 32, 'rating': 'good'}).status_code == 201
    c.cookies.set('desk_user', '3')
    data = c.get('/cx/desk/reports/chat?days=30').json()
    assert data['ratings'] == {'good': 1, 'okay': 0, 'bad': 1, 'total': 2}
    assert len(data['feedback']) == 1
    assert data['feedback'][0]['rating'] == 'good'
    assert data['feedback'][0]['feedback'] == 'Great service, very quick reply.'
    assert data['feedback'][0]['rated_at'] is not None


def test_analytics_requires_sign_in(analytics_desk):
    c, h, *_ = analytics_desk
    c.cookies.clear()
    assert c.get('/cx/desk/reports/analytics').status_code == 401
    assert c.get('/cx/desk/reports/queue-health').status_code == 401
    assert c.get('/cx/desk/reports/customer-growth').status_code == 401
    assert c.get('/cx/desk/reports/kb-feedback').status_code == 401
    assert c.get('/cx/desk/reports/chat').status_code == 401
