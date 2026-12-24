"""The Zendesk history import, against a fake Zendesk (read-only, resumable, no copies twice, nobody contacted)."""
import base64
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import func, select

from priyo_bridge.core import zendesk
from priyo_bridge.core.models import (CoreAttachment, CoreFile, CoreGroup, CoreImportLink, CoreImportSource, CoreMessage, CoreOrganization,
                                      CoreOutbox, CoreTag, CoreTicket, CoreTicketTag, CoreUser)
from priyo_bridge.db import utcnow
from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)

KEY = 'k' * 40
BASE = 'https://priyo-test.zendesk.com'
TOKEN = 'zd-test-token-1234567890'


class FakeZendesk:
    """Enough of Zendesk's API for the import: incremental exports, comments, people, groups and one file."""

    def __init__(self):
        self.calls = []
        self.fail = {}  # path -> status to answer once
        self.token = TOKEN
        self.organizations = [{'id': 501, 'name': 'Acme Traders', 'shared_tickets': False}]
        self.users = [
            {'id': 11, 'name': 'Rahim Uddin', 'email': 'rahim@example.com', 'role': 'end-user', 'organization_id': 501, 'phone': '+8801711'},
            {'id': 12, 'name': 'Karim Ali', 'email': 'KARIM@example.com', 'role': 'end-user'},
            {'id': 21, 'name': 'Nadia Rahman', 'email': 'admin@priyo.example', 'role': 'admin'},
            {'id': 22, 'name': 'Old Agent', 'email': 'gone@priyo.example', 'role': 'agent'},
        ]
        self.tickets = [
            {'id': 1001, 'subject': 'Card blocked', 'status': 'solved', 'priority': 'urgent', 'requester_id': 11, 'assignee_id': 21,
             'group_id': 7, 'tags': ['card', 'VIP'], 'via': {'channel': 'email'},
             'created_at': '2025-03-01T10:00:00Z', 'updated_at': '2025-03-02T10:00:00Z'},
            {'id': 1002, 'subject': '', 'description': 'No subject here\nmore', 'status': 'pending', 'priority': None, 'requester_id': 12,
             'assignee_id': 22, 'group_id': 99, 'tags': [], 'via': {'channel': 'web'},
             'created_at': '2025-04-01T10:00:00Z', 'updated_at': '2025-04-01T11:00:00Z'},
            {'id': 1003, 'subject': 'Unknown requester', 'status': 'open', 'requester_id': 13, 'group_id': 7, 'tags': [],
             'created_at': '2025-05-01T10:00:00Z', 'updated_at': '2025-05-01T10:00:00Z'},
        ]
        self.extra_users = {13: {'id': 13, 'name': 'Late Person', 'email': 'late@example.com', 'role': 'end-user'}}
        self.comments = {
            1001: [
                {'id': 9001, 'author_id': 11, 'public': True, 'html_body': '<p>My card is <b>blocked</b><script>alert(1)</script></p>',
                 'plain_body': 'My card is blocked', 'created_at': '2025-03-01T10:00:00Z', 'via': {'channel': 'email'},
                 'attachments': [{'file_name': 'statement.txt', 'content_type': 'text/plain', 'size': 5,
                                  'content_url': BASE + '/attachments/token/abc/?name=statement.txt'}]},
                {'id': 9002, 'author_id': 21, 'public': False, 'body': 'Checked with the bank', 'created_at': '2025-03-01T11:00:00Z'},
                {'id': 9003, 'author_id': 21, 'public': True, 'body': 'Unblocked now', 'created_at': '2025-03-01T12:00:00Z'},
            ],
            1002: [
                {'id': 9011, 'author_id': 12, 'public': True, 'body': 'No subject here\nmore', 'created_at': '2025-04-01T10:00:00Z'},
                {'id': 9012, 'author_id': 22, 'public': True, 'body': 'Looking', 'created_at': '2025-04-01T11:00:00Z'},
            ],
            1003: [{'id': 9021, 'author_id': 13, 'public': True, 'body': 'Hello', 'created_at': '2025-05-01T10:00:00Z'}],
        }

    def __call__(self, request):
        url = urlsplit(str(request.url))
        self.calls.append((request.method, url.netloc, url.path))
        if request.method != 'GET':
            return httpx.Response(405)
        if url.netloc == 'priyo-test.zendesk.com':
            auth = request.headers.get('authorization', '')
            if auth != 'Basic ' + base64.b64encode(f'zd-admin@priyo.example/token:{self.token}'.encode()).decode():
                return httpx.Response(401, json={'error': 'Couldn\'t authenticate you'})
        status = self.fail.pop(url.path, None)
        if status:
            return httpx.Response(status, headers={'Retry-After': '30'} if status == 429 else {})
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path
        if path == '/api/v2/users/me.json':
            return httpx.Response(200, json={'user': {'id': 900, 'name': 'Import Admin', 'role': 'admin'}})
        if path == '/api/v2/groups.json':
            return httpx.Response(200, json={'groups': [{'id': 7, 'name': 'Cards'}, {'id': 99, 'name': 'General'}]})
        if path == '/api/v2/tickets/count.json':
            return httpx.Response(200, json={'count': {'value': len(self.tickets)}})
        if path == '/api/v2/incremental/organizations.json':
            return httpx.Response(200, json={'organizations': self.organizations, 'end_time': 1800000000, 'end_of_stream': True})
        if path == '/api/v2/incremental/users/cursor.json':
            return httpx.Response(200, json={'users': self.users, 'after_cursor': 'u1', 'end_of_stream': True})
        if path == '/api/v2/incremental/tickets/cursor.json':
            # Two pages: the first two tickets, then the rest; a later read from the end returns changed ones.
            cursor = q.get('cursor')
            start = int(q.get('start_time', 0) or 0)
            if cursor is None:
                chosen = [t for t in self.tickets if zendesk._time(t['created_at']).timestamp() >= start or True][:2]
                return httpx.Response(200, json={'tickets': chosen, 'after_cursor': 't1', 'end_of_stream': False})
            if cursor == 't1':
                return httpx.Response(200, json={'tickets': self.tickets[2:], 'after_cursor': 't2', 'end_of_stream': True})
            changed = [t for t in self.tickets if t.get('changed')]
            return httpx.Response(200, json={'tickets': changed, 'after_cursor': 't3' if changed else cursor, 'end_of_stream': True})
        if path.startswith('/api/v2/tickets/') and path.endswith('/comments.json'):
            ticket_id = int(path.split('/')[4])
            return httpx.Response(200, json={'comments': self.comments.get(ticket_id, []), 'meta': {'has_more': False}, 'links': {}})
        if path.startswith('/api/v2/users/'):
            user_id = int(path.split('/')[4].split('.')[0])
            person = next((u for u in self.users if u['id'] == user_id), None) or self.extra_users.get(user_id)
            return httpx.Response(200, json={'user': person}) if person else httpx.Response(404)
        if path.startswith('/attachments/'):
            return httpx.Response(200, content=b'12345')
        return httpx.Response(404)


@pytest.fixture
def zd(core, monkeypatch):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    fake = FakeZendesk()
    zendesk.http_transport = httpx.MockTransport(fake)
    monkeypatch.setattr(zendesk.Zendesk, '_wait', lambda self, export: None)
    with sessions() as db:
        cards = CoreGroup(name='Cards', active=True, email_address='')
        db.add(cards)
        db.commit()
        cards_id = cards.id
    yield client, sessions, fake, cards_id
    zendesk.http_transport = None


def _configure(client, cards_id, **extra):
    body = {'url': 'priyo-test', 'email': 'zd-admin@priyo.example', 'token': TOKEN, 'default_group_id': 1,
            'group_map': {'7': cards_id}, **extra}
    saved = client.put('/cx/core/imports/zendesk', json=body, headers=WRITE)
    assert saved.status_code == 200, saved.text
    return saved.json()


def _run(sessions, now=None):
    return zendesk.run_round(sessions, KEY, now=now)


def _start(client, source_id):
    checked = client.post(f'/cx/core/imports/{source_id}/check', json={}, headers=WRITE)
    assert checked.json()['ok'], checked.text
    started = client.post(f'/cx/core/imports/{source_id}/start', json={}, headers=WRITE)
    assert started.status_code == 200, started.text
    return started.json()


def test_imported_replies_carry_no_delivery_status():
    from priyo_bridge.delivery import email_delivery
    article = {'type': 'email', 'sender': 'Agent', 'internal': False, 'preferences': {}}
    assert email_delivery(article)['status'] == 'unconfirmed'
    assert email_delivery({**article, 'preferences': {'imported': 'zendesk'}}) is None


def test_settings_are_entered_in_setup_and_the_token_is_never_returned(zd):
    client, sessions, fake, cards_id = zd
    assert client.get('/cx/core/imports').json()['zendesk'] is None
    bad = client.put('/cx/core/imports/zendesk', json={'url': 'https://evil.example.com'}, headers=WRITE)
    assert bad.status_code == 422 and 'zendesk.com' in bad.json()['detail']
    source = _configure(client, cards_id)
    assert source['settings']['url'] == BASE and source['has_token'] and TOKEN not in json.dumps(source)
    assert source['state'] == 'draft' and source['missing'] == []
    with sessions() as db:
        row = db.get(CoreImportSource, source['id'])
        assert TOKEN.encode() not in row.secret
    # Starting needs a successful check first; a check with a wrong token says so.
    assert client.post(f"/cx/core/imports/{source['id']}/start", json={}, headers=WRITE).status_code == 422
    fake.token = 'another'
    failed = client.post(f"/cx/core/imports/{source['id']}/check", json={}, headers=WRITE).json()
    assert failed['ok'] is False and 'refused' in failed['error']
    fake.token = TOKEN
    checked = client.post(f"/cx/core/imports/{source['id']}/check", json={}, headers=WRITE).json()
    assert checked['ok'] and checked['groups'] == [{'id': 7, 'name': 'Cards'}, {'id': 99, 'name': 'General'}] and checked['tickets'] == 3
    # Nothing runs until it is started.
    assert _run(sessions) == {}
    assert all(method == 'GET' for method, _, _ in fake.calls)


def test_full_import_copies_history_once_and_contacts_nobody(zd):
    client, sessions, fake, cards_id = zd
    source = _configure(client, cards_id)
    with sessions() as db:
        outbox_before = db.scalar(select(func.count(CoreOutbox.id)))  # the administrator's own sign-in mail
    _start(client, source['id'])
    outcome = _run(sessions)
    assert outcome['error'] == '', outcome
    view = client.get('/cx/core/imports').json()['zendesk']
    assert view['state'] == 'done' and view['failed'] == 0 and view['waiting'] == 0
    assert view['counts']['tickets'] == 3 and view['counts']['comments'] == 6 and view['counts']['files'] == 1
    with sessions() as db:
        assert db.scalar(select(func.count(CoreOutbox.id))) == outbox_before  # no acknowledgement, no notice, nothing sent
        org = db.scalars(select(CoreOrganization).where(CoreOrganization.name == 'Acme Traders')).one()
        rahim = db.scalars(select(CoreUser).where(CoreUser.email == 'rahim@example.com')).one()
        assert rahim.organization_id == org.id and rahim.extra['zendesk_id'] == 11
        assert db.scalars(select(CoreUser).where(CoreUser.email == 'karim@example.com')).one()  # emails lower-cased
        assert db.scalars(select(CoreUser).where(CoreUser.email == 'gone@priyo.example')).first() is None  # no staff accounts made
        tickets = {t.fields['zendesk_id']: t for t in db.scalars(select(CoreTicket))}
        card = tickets[1001]
        # Zendesk 'urgent' maps to the real Urgent priority 4 (D35), not High.
        assert card.state == 'closed' and card.priority == 4 and card.group_id == cards_id and card.channel == 'email'
        assert card.owner_id == 1  # the admin matched by email is not a member of Cards, so unassigned
        assert card.created_at.isoformat().startswith('2025-03-01T10:00') and card.closed_at is not None
        tags = {t for (t,) in db.execute(select(CoreTag.name).join(CoreTicketTag, CoreTicketTag.tag_id == CoreTag.id)
                                         .where(CoreTicketTag.ticket_id == card.id))}
        assert tags == {'zendesk', 'card', 'vip', 'urgent'}
        messages = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == card.id).order_by(CoreMessage.created_at)).all()
        assert [m.kind for m in messages] == ['customer', 'note', 'reply']
        assert '<script' not in messages[0].body and '<b>blocked</b>' in messages[0].body and messages[0].author_id == rahim.id
        assert all(m.delivery == 'none' for m in messages)
        attachment = db.scalars(select(CoreAttachment).where(CoreAttachment.message_id == messages[0].id)).one()
        assert attachment.filename == 'statement.txt' and attachment.scan_state == 'pending' and db.get(CoreFile, attachment.sha256).content == b'12345'
        untitled = tickets[1002]
        # Zendesk 'pending' maps to the real plain Pending state (D35), not Open.
        assert untitled.title == 'No subject here' and untitled.state == 'pending' and untitled.group_id == 1 and untitled.priority == 2
        replies = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == untitled.id, CoreMessage.kind == 'reply')).all()
        assert replies[0].author_id is None and replies[0].sender == 'Old Agent (Zendesk)'
        assert 'Zendesk #1002' in untitled.search_text
        late = db.scalars(select(CoreUser).where(CoreUser.email == 'late@example.com')).one()  # fetched when a ticket needed them
        assert tickets[1003].customer_id == late.id
        count = db.scalar(select(func.count(CoreTicket.id)))
    # The tickets show in the desk like any other.
    found = client.get('/cx/core/imports').json()
    assert found['zendesk']['state'] == 'done'
    # Once records came from this Zendesk, the import cannot be pointed at another one.
    moved = client.put('/cx/core/imports/zendesk', json={'url': 'other-desk'}, headers=WRITE)
    assert moved.status_code == 409
    # Starting again re-reads from the saved positions and makes no second copy.
    _start(client, source['id'])
    _run(sessions)
    with sessions() as db:
        assert db.scalar(select(func.count(CoreTicket.id))) == count
        assert db.scalar(select(func.count(CoreMessage.id))) == 6
    assert all(method == 'GET' for method, _, _ in fake.calls)


def test_catch_up_brings_in_changes_until_the_cut_over(zd):
    client, sessions, fake, cards_id = zd
    source = _configure(client, cards_id, follow_changes=True, follow_minutes=5)
    _start(client, source['id'])
    _run(sessions)
    with sessions() as db:
        row = db.get(CoreImportSource, source['id'])
        assert row.state == 'done' and row.next_run_at is not None
    assert _run(sessions) == {}  # not due yet
    fake.tickets[1].update(changed=True, status='solved', updated_at='2025-04-03T10:00:00Z')
    fake.comments[1002].append({'id': 9013, 'author_id': 12, 'public': True, 'body': 'Thanks, solved', 'created_at': '2025-04-03T09:00:00Z'})
    _run(sessions, now=utcnow() + timedelta(minutes=6))
    with sessions() as db:
        ticket = db.scalars(select(CoreTicket).where(CoreTicket.search_text.contains('Zendesk #1002'))).one()
        assert ticket.state == 'closed'
        bodies = [m.body for m in db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket.id).order_by(CoreMessage.id))]
        assert bodies == ['No subject here\nmore', 'Looking', 'Thanks, solved']
        assert db.scalar(select(func.count(CoreTicket.id))) == 3
        assert db.get(CoreImportSource, source['id']).state == 'done'
    # Pausing stops the catch-up too.
    client.post(f"/cx/core/imports/{source['id']}/pause", json={}, headers=WRITE)
    assert _run(sessions, now=utcnow() + timedelta(hours=1)) == {}


def test_rate_limit_waits_and_resumes_where_it_stopped(zd):
    client, sessions, fake, cards_id = zd
    source = _configure(client, cards_id)
    _start(client, source['id'])
    fake.fail['/api/v2/tickets/1002/comments.json'] = 429
    _run(sessions)
    with sessions() as db:
        row = db.get(CoreImportSource, source['id'])
        assert row.state == 'running' and row.next_run_at is not None and row.locked_until is None
        assert db.scalar(select(func.count(CoreTicket.id))) == 1  # 1001 done, 1002 waits whole
        waited = row.next_run_at
    assert _run(sessions) == {}
    _run(sessions, now=zendesk._aware(waited) + timedelta(seconds=1))
    view = client.get('/cx/core/imports').json()['zendesk']
    assert view['state'] == 'done' and view['counts']['tickets'] == 3 and view['counts']['comments'] == 6


def test_a_bad_ticket_is_listed_and_can_be_retried(zd, monkeypatch):
    client, sessions, fake, cards_id = zd
    monkeypatch.setitem(fake.tickets[2], 'requester_id', None)
    source = _configure(client, cards_id)
    _start(client, source['id'])
    _run(sessions)
    view = client.get('/cx/core/imports').json()['zendesk']
    assert view['state'] == 'done' and view['failed'] == 1 and view['counts']['tickets'] == 2
    failures = client.get(f"/cx/core/imports/{source['id']}/failures").json()['items']
    assert failures == [{'kind': 'ticket', 'zendesk_id': '1003', 'subject': 'Unknown requester',
                         'reason': 'The ticket has no requester.', 'attempts': 3}]
    # Fixed in Zendesk: the retry reads the ticket again from the export on the next catch-up; here the stored copy is fixed.
    with sessions() as db:
        link = db.scalars(select(CoreImportLink).where(CoreImportLink.state == 'failed')).one()
        link.detail = {**link.detail, 'ticket': {**link.detail['ticket'], 'requester_id': 13}}
        db.commit()
    retried = client.post(f"/cx/core/imports/{source['id']}/retry", json={}, headers=WRITE).json()
    assert retried['retrying'] == 1 and retried['state'] == 'running'
    _run(sessions)
    view = client.get('/cx/core/imports').json()['zendesk']
    assert view['state'] == 'done' and view['failed'] == 0 and view['counts']['tickets'] == 3


def test_a_refused_token_stops_the_import_with_the_reason(zd):
    client, sessions, fake, cards_id = zd
    source = _configure(client, cards_id)
    _start(client, source['id'])
    fake.token = 'revoked'
    outcome = _run(sessions)
    assert 'refused' in outcome['error']
    view = client.get('/cx/core/imports').json()['zendesk']
    assert view['state'] == 'failed' and 'refused' in view['last_error']
    assert _run(sessions) == {}


def test_client_only_reads_and_only_from_zendesk(zd):
    client, sessions, fake, cards_id = zd
    reader = zendesk.Zendesk('priyo-test', 'zd-admin@priyo.example', TOKEN)
    with pytest.raises(RuntimeError):
        reader.request('POST', '/api/v2/tickets.json')
    with pytest.raises(zendesk.Unavailable):
        reader.get('https://elsewhere.example.com/api/v2/users/me.json')
    with pytest.raises(zendesk.Unavailable):
        reader.download('https://files.example.com/a.txt', 100)
    assert reader.download(BASE + '/attachments/token/abc/?name=a', 3) is None  # larger than the limit
    reader.close()
    for value, expected in (('priyo', BASE.replace('priyo-test', 'priyo')), ('https://priyo.zendesk.com/', 'https://priyo.zendesk.com')):
        assert zendesk.zendesk_url(value) == expected
    for bad in ('http://priyo.zendesk.com', 'https://priyo.zendesk.com.evil.example', 'https://user:pw@priyo.zendesk.com',
                'https://priyo.zendesk.com/agent'):
        with pytest.raises(ValueError):
            zendesk.zendesk_url(bad)


def test_only_administrators_and_only_the_local_core(zd):
    client, sessions, fake, cards_id = zd
    client.cookies.clear()
    assert client.get('/cx/core/imports').status_code in (401, 403)
