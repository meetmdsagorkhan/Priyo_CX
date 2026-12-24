"""Phase 2 of the lightweight core: the desk and portal ticket flows with no Zammad running.

Every request below goes through the bridge's real modules (inbox,
portal, portal_create, portal_reply); their Zammad calls are answered by
priyo_bridge.core.tickets.
"""
import base64
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.models import CoreOutbox, CoreTicketEvent, CoreUser
from priyo_bridge.core.transport import local_transport

from test_core_accounts import ORIGIN, PASSWORD, WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)

CUSTOMER_PASSWORD = 'river garden 2026'


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


def _rid():
    return str(uuid.uuid4())


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    created = client.post('/cx/desk/customers', json={'request_id': _rid(), 'firstname': 'Amina', 'lastname': 'Begum',
                                                      'email': 'amina@example.invalid', 'phone': ''}, headers=WRITE)
    assert created.status_code == 200, created.text
    customer_id = created.json()['customer']['id']
    with sessions() as db:
        customer = db.get(CoreUser, customer_id)
        link = core_auth.issue_reset(db, customer, ORIGIN, purpose='invite')
        db.commit()
    assert _activate(client, link, CUSTOMER_PASSWORD).status_code == 200
    portal = TestClient(client.app, base_url=ORIGIN)
    assert _login(portal, 'amina@example.invalid', CUSTOMER_PASSWORD).status_code == 200
    return client, portal, sessions, customer_id


def _new_ticket(client, customer_id, title='Payment not received', kind='note', body='Customer called about a missing payment.', attachments=None):
    response = client.post('/cx/desk/tickets', json={'request_id': _rid(), 'title': title, 'body': body, 'group_id': 1,
                                                     'customer_id': customer_id, 'kind': kind, 'attachments': attachments or []},
                           headers=WRITE)
    assert response.status_code == 200, response.text
    return response.json()['ticket']


def test_agent_creates_lists_reads_and_updates_a_ticket(desk):
    client, _, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    assert ticket['number'] == str(10000 + ticket['id']) and ticket['state'] == 'new' and ticket['customer'] == 'Amina Begum'
    queue = client.get('/cx/desk/tickets', params={'view': 'open'}).json()
    assert [row['id'] for row in queue['items']] == [ticket['id']]
    assert client.get('/cx/desk/tickets', params={'view': 'closed'}).json()['items'] == []
    found = client.get('/cx/desk/tickets', params={'view': 'all', 'q': 'missing payment'}).json()['items']
    assert [row['id'] for row in found] == [ticket['id']]  # message text is searchable
    assert client.get('/cx/desk/tickets', params={'view': 'all', 'q': 'nothing like this'}).json()['items'] == []
    detail = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()
    assert detail['customer']['name'] == 'Amina Begum'
    assert [(m['visibility'], m['body']) for m in detail['messages']] == [('private', 'Customer called about a missing payment.')]

    note = client.post(f'/cx/desk/tickets/{ticket["id"]}/messages', json={'request_id': _rid(), 'mode': 'note', 'body': 'Checked the ledger.'}, headers=WRITE)
    assert note.status_code == 200, note.text
    current = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()['ticket']
    changed = client.put(f'/cx/desk/tickets/{ticket["id"]}', json={'updated_at': current['updated_at'], 'state_id': 4, 'priority_id': 3}, headers=WRITE)
    assert changed.status_code == 200, changed.text
    closed = client.get('/cx/desk/tickets', params={'view': 'closed'}).json()['items']
    assert [(row['id'], row['state'], row['priority']) for row in closed] == [(ticket['id'], 'closed', '3 high')]
    # D36: a stale snapshot caused only by the caller's own earlier edit
    # is not a conflict; the same person's latest intent applies.
    stale = client.put(f'/cx/desk/tickets/{ticket["id"]}', json={'updated_at': current['updated_at'], 'priority_id': 1}, headers=WRITE)
    assert stale.status_code == 200 and stale.json()['priority_id'] == 1
    with sessions() as db:
        actions = [e.field for e in db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.ticket_id == ticket['id']))]
    assert 'state' in actions and 'priority_id' in actions  # history is recorded


def test_customer_sees_only_public_messages_and_only_own_tickets(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    other = client.post('/cx/desk/customers', json={'request_id': _rid(), 'firstname': 'Nabil', 'email': 'nabil@example.invalid', 'phone': ''}, headers=WRITE).json()
    _new_ticket(client, other['customer']['id'], title='Someone else')
    mine = portal.get('/cx/portal/tickets')
    assert mine.status_code == 200, mine.text
    assert [row['id'] for row in mine.json()['items']] == [ticket['id']]
    reply = portal.post(f'/cx/portal/tickets/{ticket["id"]}/messages', json={'request_id': _rid(), 'body': 'Any news on my payment?'}, headers=WRITE)
    assert reply.status_code in (200, 201), reply.text
    detail = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()
    assert [(m['visibility'], m['sender']) for m in detail['messages']] == [('private', 'Agent'), ('public', 'Customer')]
    cookie = 'priyo_session=' + portal.cookies['priyo_session']
    with httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie}) as native:
        articles = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket["id"]}').json()
        assert [a['internal'] for a in articles] == [False]  # the private note never reaches the customer
        assert native.get(f'/api/v1/tickets/{ticket["id"] + 1}').status_code == 403
        assert native.put(f'/api/v1/tickets/{ticket["id"]}', json={'state_id': 4}).status_code == 403
        sneaky = native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'body': 'x', 'internal': True, 'type': 'note', 'sender': 'Agent'})
        assert sneaky.status_code == 201 and sneaky.json()['internal'] is False and sneaky.json()['sender'] == 'Customer'


def test_customer_creates_a_request_in_the_portal(desk):
    client, portal, _, customer_id = desk
    options = portal.get('/cx/portal/requests/options')
    created = portal.post('/cx/portal/tickets', json={'request_id': _rid(), 'title': 'Card blocked', 'body': 'My card is blocked.', 'group_id': 1}, headers=WRITE)
    assert created.status_code in (200, 201), (options.text, created.text)
    queue = client.get('/cx/desk/tickets', params={'view': 'open'}).json()['items']
    assert [(row['title'], row['customer_id']) for row in queue] == [('Card blocked', customer_id)]


def test_attachments_are_stored_once_and_downloaded_through_the_desk(desk):
    client, _, sessions, customer_id = desk
    client.app.state.attachment_scanner = lambda content: None  # a clean scan
    data = base64.b64encode(b'%PDF-1.4 statement').decode()
    ticket = _new_ticket(client, customer_id, attachments=[{'filename': 'statement.pdf', 'data': data}])
    files = client.get(f'/cx/desk/tickets/{ticket["id"]}/attachments').json()['items']
    assert [f['filename'] for f in files] == ['statement.pdf']
    download = client.get(files[0]['download_url'].removeprefix('/priyo'))
    assert download.status_code == 200, download.text
    assert download.content == b'%PDF-1.4 statement'


def test_outgoing_email_is_queued_never_claimed_as_sent(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    with httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie}) as native:
        customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
        ticket = native.post('/api/v1/tickets', json={'title': 'Refund', 'group_id': 1, 'customer_id': customer['id'],
                                                      'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()
        sent = native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'type': 'email', 'internal': False, 'sender': 'Agent',
                                                            'to': 'farhan@example.invalid', 'subject': 'Re: Refund', 'body': 'We are on it.'})
        assert sent.status_code == 201 and sent.json()['preferences'] == {}
        note = native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'type': 'note', 'internal': True, 'body': 'Private'})
        assert note.status_code == 201
        assert native.get('/api/v1/tickets/search', params={'query': '*', 'only_total_count': 'true'}).json() == {'total_count': 1}
        owners = native.get('/api/v1/ticket_overview').json()['form_meta']['dependencies']['group_id']['1']['owner_id']
        assert owners == [2]  # the admin (also an agent); never the system user
    with sessions() as db:
        queued = list(db.scalars(select(CoreOutbox).where(CoreOutbox.purpose == 'reply')))
    assert [(row.recipient, row.state) for row in queued] == [('farhan@example.invalid', 'queued')]  # the note is not in the outbox


def test_search_syntax_used_by_reports(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    with httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie}) as native:
        customer = native.post('/api/v1/users', json={'firstname': 'Nusrat', 'email': 'nusrat@example.invalid'}).json()
        for title in ('One', 'Two'):
            native.post('/api/v1/tickets', json={'title': title, 'group_id': 1, 'customer_id': customer['id'], 'article': {'type': 'note', 'body': title}})
        from datetime import date, timedelta
        today = date.today()
        window = f'created_at:[{(today - timedelta(days=1)).isoformat()} TO {today.isoformat()}]'
        assert len(native.get('/api/v1/tickets/search', params={'query': window}).json()) == 2
        old = f'created_at:[2020-01-01 TO 2020-01-31]'
        assert native.get('/api/v1/tickets/search', params={'query': old}).json() == []
        rows = native.get('/api/v1/tickets/search', params={'query': '*', 'sort_by': 'created_at', 'order_by': 'asc', 'per_page': 1, 'page': 2}).json()
        assert [r['title'] for r in rows] == ['Two']
        by_customer = native.get('/api/v1/tickets/search', params={'query': '*', 'condition[ticket.customer_id][operator]': 'is',
                                                                    'condition[ticket.customer_id][value][]': str(customer['id'])}).json()
        assert len(by_customer) == 2
        logged = native.post('/api/v1/tickets', json={'title': 'Phoned in', 'group_id': 1, 'customer_id': customer['id'],
                                                      'article': {'type': 'phone', 'sender': 'Customer', 'internal': False, 'body': 'Hello'}}).json()
        first = native.get(f'/api/v1/ticket_articles/by_ticket/{logged["id"]}').json()[0]
        assert (first['created_by_id'], first['from'], first['sender']) == (customer['id'], 'Nusrat', 'Customer')
