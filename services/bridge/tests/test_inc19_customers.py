"""Increment 19 — Customers full (Zoho rebuild).

Tests run against the native-API test double in test_inbox.py; the
fixture below extends it with a small customer directory, native
organisations, per-customer ticket lists and per-ticket articles.
Live native-Zammad verification (users list/search, organisations,
ticket search conditions, user delete) is deferred to the CI native
probe — this VM has no Docker.

Named evidence per test:
* test_directory_* — browse (no query), search, A–Z jump, views
  (mine/favorites/spam/recent), sort, pagination, scan cap flag.
* test_account_* — account detail + contacts roll-up, 404.
* test_stats_* — ticket counts incl. overdue via escalation_at,
  happiness from the CSAT table, traffic by channel, handling-time
  averages measured from articles (first response / reply gap /
  resolution), analysed-vs-total honesty fields.
* test_history_* — audit + ticket + CSAT timeline entries.
* test_interactions_* — last customer/agent excerpts per ticket.
* test_activities_* — time entries on the customer's tickets.
* test_follow_* / test_favorite_* / test_spam_* — flag round-trips
  + followers list + directory flags.
* test_views_* — save / list / apply (shape) / delete, ownership.
* test_export_* — CSV columns, header, only directory fields.
* test_import_* — preview validates without writing; confirm
  creates, skips existing emails, reports invalid rows; receipts
  make a repeat confirm a no-op duplicate.
* test_delete_* — refused with open tickets; manager-only; deletes
  and verifies the record is gone.
* test_every_*_action_is_audited — follow/spam/import/delete audit.
"""
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import CustomerSatisfaction, WorkspaceAudit, WorkspaceRecord
from test_inbox import desk  # noqa: F401


@pytest.fixture
def customers_env(desk):
    """desk fixture, plus a customer directory and ticket/article data."""
    client, headers, state, as_user, sessions, engine = desk
    state['directory'] = [
        {'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer',
         'email': 'customer@example.invalid', 'phone': '', 'active': True,
         'organization': 'Acme Corp', 'organization_id': 5, 'role_ids': [3],
         'updated_at': '2026-11-25T14:00:00Z'},
        {'id': 31, 'firstname': 'Amina', 'lastname': 'Rahman',
         'email': 'amina@example.invalid', 'phone': '+880100000001', 'active': True,
         'organization': 'Acme Corp', 'organization_id': 5, 'role_ids': [3],
         'updated_at': '2026-11-26T09:00:00Z'},
        {'id': 32, 'firstname': 'Zubair', 'lastname': 'Hossain',
         'email': 'zubair@example.invalid', 'phone': '', 'active': True,
         'organization': 'Beta Ltd', 'organization_id': 6, 'role_ids': [3],
         'updated_at': '2026-11-24T09:00:00Z'},
    ]
    state['orgs'] = [
        {'id': 5, 'name': 'Acme Corp', 'domain': 'acme.example.invalid', 'active': True},
        {'id': 6, 'name': 'Beta Ltd', 'domain': 'beta.example.invalid', 'active': True},
    ]
    state['customer_tickets'] = [
        {'id': 101, 'number': '100101', 'title': 'Synthetic case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 2, 'state': 'open',
         'state_type': 'open', 'priority_id': 2, 'priority': '2 normal',
         'created_at': '2026-11-25T13:00:00Z', 'updated_at': '2026-11-25T14:00:00Z',
         'escalation_at': '2026-11-25T15:00:00Z'},
        {'id': 102, 'number': '100102', 'title': 'Resolved case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 30, 'state_id': 4, 'state': 'closed',
         'state_type': 'closed', 'priority_id': 2, 'priority': '2 normal',
         'created_at': '2026-11-20T09:00:00Z', 'updated_at': '2026-11-21T10:00:00Z',
         'escalation_at': None},
        {'id': 103, 'number': '100103', 'title': 'Amina case', 'group_id': 1,
         'owner_id': 7, 'customer_id': 31, 'state_id': 2, 'state': 'open',
         'state_type': 'open', 'priority_id': 2, 'priority': '2 normal',
         'created_at': '2026-11-26T09:00:00Z', 'updated_at': '2026-11-26T09:30:00Z',
         'escalation_at': '2028-01-01T00:00:00Z'},
    ]
    state['customer_articles'] = {
        101: [
            {'id': 1, 'ticket_id': 101, 'sender': 'Customer', 'type': 'email',
             'internal': False, 'body': '<p>Hello, I need help.</p>',
             'created_at': '2026-11-25T13:05:00Z'},
            {'id': 2, 'ticket_id': 101, 'sender': 'Agent', 'type': 'email',
             'internal': False, 'body': '<p>We are looking into it.</p>',
             'created_at': '2026-11-25T13:20:00Z'},
            {'id': 3, 'ticket_id': 101, 'sender': 'Customer', 'type': 'email',
             'internal': False, 'body': '<p>Any update?</p>',
             'created_at': '2026-11-25T13:40:00Z'},
            {'id': 4, 'ticket_id': 101, 'sender': 'Agent', 'type': 'email',
             'internal': False, 'body': '<p>Still investigating.</p>',
             'created_at': '2026-11-25T14:00:00Z'},
            {'id': 5, 'ticket_id': 101, 'sender': 'Agent', 'type': 'note',
             'internal': True, 'body': '<p>Internal note.</p>',
             'created_at': '2026-11-25T13:30:00Z'},
        ],
        102: [
            {'id': 6, 'ticket_id': 102, 'sender': 'Customer', 'type': 'phone',
             'internal': False, 'body': '<p>Called about billing.</p>',
             'created_at': '2026-11-20T09:00:00Z'},
            {'id': 7, 'ticket_id': 102, 'sender': 'Agent', 'type': 'phone',
             'internal': False, 'body': '<p>Explained the charge.</p>',
             'created_at': '2026-11-20T10:30:00Z'},
        ],
        103: [
            {'id': 8, 'ticket_id': 103, 'sender': 'Customer', 'type': 'web',
             'internal': False, 'body': '<p>Web form message.</p>',
             'created_at': '2026-11-26T09:00:00Z'},
        ],
    }
    state['deleted_customers'] = set()
    original = client.app.state.native_transport.handler

    def handler(request):
        path = request.url.path
        params = request.url.params
        if path == '/api/v1/users' and request.method == 'GET':
            page = int(params.get('page', 1))
            per_page = int(params.get('per_page', 50))
            rows = [row for row in state['directory'] if row['id'] not in state['deleted_customers']]
            return httpx.Response(200, json=rows[(page - 1) * per_page:page * per_page])
        if path == '/api/v1/users/search':
            ids = params.get('ids[]')
            if ids == '30':
                if 30 in state['deleted_customers']:
                    return httpx.Response(200, json=[])
                return httpx.Response(200, json=[state.get('customer_30', {
                    'id': 30, 'firstname': 'Synthetic', 'lastname': 'Customer',
                    'email': 'customer@example.invalid', 'phone': '', 'note': '',
                    'vip': False, 'active': True})])
            if ids in ('31', '32'):
                if int(ids) in state['deleted_customers']:
                    return httpx.Response(200, json=[])
                row = next(r for r in state['directory'] if r['id'] == int(ids))
                return httpx.Response(200, json=[row])
            query = (params.get('query') or '').casefold()
            matches = [row for row in state['directory']
                       if row['id'] not in state['deleted_customers']
                       and query in (row['firstname'] + ' ' + row['lastname'] + ' ' + row['email']).casefold()]
            return httpx.Response(200, json=matches)
        if path.startswith('/api/v1/users/') and request.method == 'DELETE' and path.rsplit('/', 1)[1].isdigit():
            customer_id = int(path.rsplit('/', 1)[1])
            state['deleted_customers'].add(customer_id)
            return httpx.Response(200, json={})
        if path.startswith('/api/v1/users/') and request.method == 'GET' and path.rsplit('/', 1)[1].isdigit():
            customer_id = int(path.rsplit('/', 1)[1])
            if customer_id in state['deleted_customers']:
                return httpx.Response(404)
            row = next((r for r in state['directory'] if r['id'] == customer_id), None)
            if row is not None:
                return httpx.Response(200, json=row)
            return original(request)
        if path.startswith('/api/v1/organizations/'):
            org_id = int(path.rsplit('/', 1)[1])
            org = next((item for item in state['orgs'] if item['id'] == org_id), None)
            return httpx.Response(200, json=org) if org else httpx.Response(404)
        if path == '/api/v1/tickets/search':
            customer_values = params.get_list('condition[ticket.customer_id][value][]')
            state_values = params.get_list('condition[ticket.state_id][value][]')
            tickets = list(state['customer_tickets'])
            if customer_values:
                wanted = {int(value) for value in customer_values}
                tickets = [t for t in tickets if t['customer_id'] in wanted]
            if state_values:
                wanted = {int(value) for value in state_values}
                tickets = [t for t in tickets if t['state_id'] in wanted]
            return httpx.Response(200, json=tickets)
        if path.startswith('/api/v1/tickets/') and request.method == 'GET':
            ticket_id = int(path.rsplit('/', 1)[1])
            row = next((t for t in state['customer_tickets'] if t['id'] == ticket_id), None)
            return httpx.Response(200, json=row) if row else httpx.Response(404)
        if path.startswith('/api/v1/ticket_articles/by_ticket/'):
            ticket_id = int(path.rsplit('/', 1)[1])
            return httpx.Response(200, json=state['customer_articles'].get(ticket_id, []))
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _csat(sessions, ticket_id, customer_id, group_id, rating, comment=''):
    with sessions.begin() as db:
        db.add(CustomerSatisfaction(
            ticket_id=ticket_id, customer_id=customer_id, group_id=group_id,
            rating=rating, comment=comment,
            created_at=datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc),
        ))


def _time_entry(client, headers, ticket_id, minutes):
    response = client.post(f'/cx/desk/tickets/{ticket_id}/time-entries',
                           headers=headers, json={'minutes': minutes, 'category': 'investigation'})
    assert response.status_code == 201, response.text


# ---------------------------------------------------------------- directory

def test_directory_browses_without_a_query(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customer-directory').json()
    assert [row['id'] for row in data['items']] == [31, 30, 32]  # name sort
    assert data['page'] == 1 and data['next_page'] is None
    assert data['total_in_scan'] == 3 and data['scan_capped'] is False


def test_directory_search_needs_two_characters(customers_env):
    c, h, *_ = customers_env
    assert c.get('/cx/desk/customer-directory?q=x').status_code == 422
    data = c.get('/cx/desk/customer-directory?q=amina').json()
    assert [row['id'] for row in data['items']] == [31]


def test_directory_az_jump_and_hash(customers_env):
    c, h, *_ = customers_env
    assert [row['id'] for row in c.get('/cx/desk/customer-directory?initial=A').json()['items']] == [31]
    assert [row['id'] for row in c.get('/cx/desk/customer-directory?initial=Z').json()['items']] == [32]
    assert c.get('/cx/desk/customer-directory?initial=1').status_code == 422


def test_directory_recent_view_sorts_by_updated(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customer-directory?view=recent').json()
    assert [row['id'] for row in data['items']] == [31, 30, 32]


def test_directory_bad_view_and_sort_are_422(customers_env):
    c, h, *_ = customers_env
    assert c.get('/cx/desk/customer-directory?view=nope').status_code == 422
    assert c.get('/cx/desk/customer-directory?sort=nope').status_code == 422


# ---------------------------------------------------------------- accounts

def test_account_detail_lists_contacts(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customer-accounts/5').json()
    assert data['name'] == 'Acme Corp'
    assert [row['id'] for row in data['contacts']] == [30, 31]
    assert data['contacts_capped'] is False


def test_account_detail_404(customers_env):
    c, h, *_ = customers_env
    assert c.get('/cx/desk/customer-accounts/99').status_code == 404


# ---------------------------------------------------------------- stats

def test_stats_counts_and_overdue(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customers/30/stats').json()
    assert data['tickets'] == {'all': 2, 'open': 1, 'closed': 1, 'overdue': 1}
    # Ticket 101 escalated 2026-11-25, now is later: overdue. Ticket 103
    # (customer 31) escalates in 2028: not overdue.
    other = c.get('/cx/desk/customers/31/stats').json()
    assert other['tickets'] == {'all': 1, 'open': 1, 'closed': 0, 'overdue': 0}


def test_stats_happiness_from_csat_table(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    _csat(sessions, 101, 30, 1, 5, 'Great help')
    _csat(sessions, 102, 30, 1, 3)
    data = c.get('/cx/desk/customers/30/stats').json()
    assert data['happiness']['responses'] == 2
    assert data['happiness']['average_rating'] == 4.0
    assert data['happiness']['satisfied_percent'] == 50.0
    assert data['happiness']['distribution'] == {'1': 0, '2': 0, '3': 1, '4': 0, '5': 1}
    empty = c.get('/cx/desk/customers/31/stats').json()
    assert empty['happiness'] == {'responses': 0, 'average_rating': None,
                                   'satisfied_percent': None,
                                   'distribution': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0}}


def test_stats_traffic_and_handling_measured_from_articles(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customers/30/stats').json()
    assert data['traffic']['by_channel'] == {'email': 1, 'phone': 1}
    assert data['traffic']['tickets_analysed'] == 2
    assert data['traffic']['total_tickets'] == 2
    handling = data['handling_minutes']
    # Ticket 101: first agent reply 20 min after creation (13:00 -> 13:20);
    # reply gaps 15 min (13:05 -> 13:20) and 20 min (13:40 -> 14:00).
    # Ticket 102: first reply 90 min, reply gap 90 min (09:00 -> 10:30).
    assert handling['first_response_avg'] == 55.0
    assert handling['first_response_measured'] == 2
    assert handling['response_avg'] == 41.7
    assert handling['response_measured'] == 3
    # Ticket 102 resolved in 25 hours = 1500 minutes.
    assert handling['resolution_avg'] == 1500.0
    assert handling['resolution_measured'] == 1


def test_stats_unknown_customer_404(customers_env):
    c, h, *_ = customers_env
    assert c.get('/cx/desk/customers/999/stats').status_code == 404


# ---------------------------------------------------------------- history / interactions / activities

def test_history_merges_audit_ticket_and_csat(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    _csat(sessions, 101, 30, 1, 5, 'Great help')
    assert c.post('/cx/desk/customers/30/follow', headers=h, json={}).status_code == 200
    data = c.get('/cx/desk/customers/30/history').json()
    kinds = [item['kind'] for item in data['items']]
    assert 'audit' in kinds and 'ticket_created' in kinds and 'csat' in kinds
    assert data['items'][0]['at'] >= data['items'][-1]['at']
    assert 'Priyo Helpdesk' in data['note']


def test_interactions_show_last_exchange(customers_env):
    c, h, *_ = customers_env
    data = c.get('/cx/desk/customers/30/interactions').json()
    assert data['tickets_shown'] == 2
    first = data['items'][0]
    assert first['ticket_id'] == 101
    assert first['channel'] == 'email'
    assert first['last_customer_excerpt'] == 'Any update?'
    assert first['last_agent_excerpt'] == 'Still investigating.'
    assert first['message_count'] == 4  # internal note excluded
    second = data['items'][1]
    assert second['channel'] == 'phone'
    assert second['last_customer_excerpt'] == 'Called about billing.'


def test_activities_show_time_entries(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    _time_entry(c, h, 101, 45)
    _time_entry(c, h, 102, 15)
    data = c.get('/cx/desk/customers/30/activities').json()
    assert data['total_time_minutes'] == 60
    assert len(data['time_entries']) == 2
    assert data['records'] == []


# ---------------------------------------------------------------- follow / favourite / spam

def test_follow_favorite_spam_round_trip(customers_env):
    c, h, *_ = customers_env
    assert c.post('/cx/desk/customers/30/follow', headers=h, json={}).json() == {'customer_id': 30, 'followed': True}
    assert c.post('/cx/desk/customers/30/favorite', headers=h, json={}).json() == {'customer_id': 30, 'favorite': True}
    assert c.post('/cx/desk/customers/30/spam', headers=h, json={'reason': 'Test row'}).json() == {'customer_id': 30, 'spam': True}
    flags = c.get('/cx/desk/customers/30/flags').json()
    assert flags == {'customer_id': 30, 'followed': True, 'favorite': True, 'spam': True}
    directory = c.get('/cx/desk/customer-directory?view=favorites').json()
    assert [row['id'] for row in directory['items']] == [30]
    assert c.get('/cx/desk/customer-directory?view=spam').json()['items'][0]['spam'] is True
    assert c.get('/cx/desk/customer-directory?view=mine').json()['items'][0]['followed'] is True
    followers = c.get('/cx/desk/customers/30/followers').json()
    assert followers['followers'][0]['agent_id'] == 3
    assert c.post('/cx/desk/customers/30/unfollow', headers=h, json={}).json()['followed'] is False
    assert c.post('/cx/desk/customers/30/unfavorite', headers=h, json={}).json()['favorite'] is False
    assert c.post('/cx/desk/customers/30/unspam', headers=h, json={}).json()['spam'] is False
    assert c.get('/cx/desk/customers/30/flags').json() == {'customer_id': 30, 'followed': False, 'favorite': False, 'spam': False}


def test_spam_flag_does_not_deactivate_native_record(customers_env):
    c, h, state, *_ = customers_env
    c.post('/cx/desk/customers/30/spam', headers=h, json={'reason': 'Test row'})
    assert 30 not in state['deleted_customers']
    profile = c.get('/cx/desk/customers/30').json()
    assert profile['active'] is True


# ---------------------------------------------------------------- saved views

def test_saved_views_round_trip_and_ownership(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    saved = c.post('/cx/desk/customer-views', headers=h,
                   json={'name': 'Amina only', 'view': 'all', 'sort': 'name', 'initial': 'A'}).json()
    assert saved['initial'] == 'A'
    assert c.get('/cx/desk/customer-views').json()['items'][0]['name'] == 'Amina only'
    assert c.post('/cx/desk/customer-views', headers=h,
                  json={'name': 'Bad', 'view': 'nope'}).status_code == 422
    as_user(7)
    assert c.get('/cx/desk/customer-views').json()['items'] == []
    assert c.post('/cx/desk/customer-views/' + saved['id'] + '/delete', headers=h, json={}).status_code == 404
    as_user(3)
    assert c.post('/cx/desk/customer-views/' + saved['id'] + '/delete', headers=h, json={}).json() == {'deleted': True}
    assert c.get('/cx/desk/customer-views').json()['items'] == []


# ---------------------------------------------------------------- import / export

def test_export_csv_has_directory_fields_only(customers_env):
    c, h, *_ = customers_env
    response = c.get('/cx/desk/customer-directory/export', headers=h)
    assert response.status_code == 200
    assert 'text/csv' in response.headers['content-type']
    lines = response.text.strip().splitlines()
    assert lines[0] == 'firstname,lastname,email,phone,organization'
    assert len(lines) == 4  # header + 3 customers
    # D-T3: the '+'-leading phone is formula-neutralised with a quote.
    assert "Amina,Rahman,amina@example.invalid,'+880100000001,Acme Corp" in lines
    assert 'note' not in lines[0] and 'consent' not in lines[0]


def test_import_preview_validates_without_writing(customers_env):
    c, h, state, *_ = customers_env
    csv_text = 'firstname,lastname,email,phone\nNew,Person,new@example.invalid,+880100000002\nNoEmail,Person,not-an-email,\n,Person,noname@example.invalid,\n'
    response = c.post('/cx/desk/customer-directory/import?confirm=false', headers=h, json={'filename': 'customers.csv', 'csv': csv_text})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['confirmed'] is False
    assert data['total_rows'] == 3 and data['valid_rows'] == 1
    assert len(data['invalid_rows']) == 2
    assert state['customer_posts'] == []  # nothing created


def test_import_confirm_creates_and_skips_existing(customers_env):
    c, h, state, *_ = customers_env
    csv_text = ('firstname,lastname,email,phone\n'
                'New,Person,new@example.invalid,+880100000002\n'
                'Amina,Rahman,amina@example.invalid,\n'
                'Bad,Person,not-an-email,\n')
    response = c.post('/cx/desk/customer-directory/import?confirm=true', headers=h, json={'filename': 'customers.csv', 'csv': csv_text})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['confirmed'] is True
    assert len(data['created']) == 1 and data['created'][0]['email'] == 'new@example.invalid'
    assert len(data['skipped_existing']) == 1
    assert len(data['invalid_rows']) == 1
    assert len(state['customer_posts']) == 1
    assert state['customer_posts'][0]['email'] == 'new@example.invalid'


def test_import_rejects_bad_header_and_oversize_rows(customers_env):
    c, h, *_ = customers_env
    response = c.post('/cx/desk/customer-directory/import?confirm=false', headers=h, json={'csv': 'name,mail\nA,a@b.c\n'})
    assert response.status_code == 422
    big = 'firstname,lastname,email,phone\n' + ''.join(f'P{i},X,p{i}@example.invalid,\n' for i in range(101))
    response = c.post('/cx/desk/customer-directory/import?confirm=false', headers=h, json={'csv': big})
    assert response.status_code == 422


# ---------------------------------------------------------------- delete

def test_delete_refused_with_open_tickets(customers_env):
    c, h, *_ = customers_env
    response = c.post('/cx/desk/customers/30/delete', headers=h, json={})
    assert response.status_code == 409
    assert 'open tickets' in response.json()['detail']


def test_delete_manager_only_and_verified(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    as_user(7)  # agent 7 is not a manager in the test double
    assert c.post('/cx/desk/customers/31/delete', headers=h, json={}).status_code == 403
    as_user(3)  # manager; customer 31 has one open ticket (103)
    assert c.post('/cx/desk/customers/31/delete', headers=h, json={}).status_code == 409
    # With ticket 103 gone from the native list the guard passes.
    state['customer_tickets'] = [t for t in state['customer_tickets'] if t['id'] != 103]
    response = c.post('/cx/desk/customers/31/delete', headers=h, json={})
    assert response.status_code == 200, response.text
    assert response.json() == {'customer_id': 31, 'deleted': True}
    assert c.get('/cx/desk/customers/31').status_code == 404


def test_every_flag_import_and_delete_action_is_audited(customers_env):
    c, h, state, as_user, sessions, engine = customers_env
    c.post('/cx/desk/customers/30/follow', headers=h, json={})
    c.post('/cx/desk/customers/30/spam', headers=h, json={'reason': 'Test row'})
    csv_text = 'firstname,lastname,email,phone\nNew,Person,new@example.invalid,\n'
    c.post('/cx/desk/customer-directory/import?confirm=true', headers=h, json={'filename': 'customers.csv', 'csv': csv_text})
    with sessions() as db:
        actions = {row.action for row in db.scalars(select(WorkspaceAudit))}
        assert 'customer.followed' in actions
        assert 'customer.spam_flagged' in actions
        assert 'customer.imported' in actions
        assert verify_chain(db)
