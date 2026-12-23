"""Phase 3 of the lightweight core: email in and out, on fake SMTP and IMAP servers (no network).

Covers the project's delivery rules: queued is not sent, an ambiguous send
is never retried automatically, private notes never leave, and inbound mail
cannot loop or be filed into someone else's ticket by guessing its number.
"""
import email
import smtplib
import socket
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.core import mail as core_mail
from priyo_bridge.core.models import CoreInboundMail, CoreMailAccount, CoreMessage, CoreOutbox, CoreTicket, CoreUser
from priyo_bridge.core.transport import local_transport
from priyo_bridge.db import utcnow

from priyo_bridge.core import auth as core_auth
from test_core_accounts import ORIGIN, WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)

KEY = 'k' * 40
MAILBOX = {'email': 'cx@priyo.example', 'display_name': 'Priyo Support', 'group_id': 1, 'username': 'cx@priyo.example',
           'password': 'app password 1234', 'imap_host': 'imap.example.invalid', 'smtp_host': 'smtp.example.invalid', 'active': True}


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


class FakeSMTP:
    """Records what would have been sent. `fail` picks where it breaks."""

    def __init__(self, fail=None, code=None):
        self.fail, self.code, self.sent = fail, code, []

    def __call__(self, account, password):
        assert password == 'app password 1234'  # decrypted only for the connection
        if self.fail == 'connect':
            raise ConnectionRefusedError()
        if self.fail == 'auth':
            raise smtplib.SMTPAuthenticationError(535, b'no')
        return self

    def mail(self, sender):
        return (250, b'ok')

    def rcpt(self, recipient):
        return (550, b'no such user') if self.fail == 'rcpt' else (250, b'ok')

    def rset(self):
        pass

    def data(self, raw):
        if self.fail == 'timeout':
            raise socket.timeout()
        if self.fail == 'data':
            raise smtplib.SMTPDataError(self.code, b'refused')
        self.sent.append(email.message_from_bytes(raw, policy=policy.default))
        return (250, b'queued')

    def quit(self):
        pass


class FakeIMAP:
    def __init__(self, messages, arrived=None, validity=7):
        self.messages = dict(messages)  # uid -> raw bytes
        self.arrived = dict(arrived or {})  # uid -> arrival time; now when not given
        self.validity = validity
        self.uidnext = True
        self.seen = set()

    def __call__(self, account, password):
        return self

    def select(self, folder, readonly=False):
        return 'OK', [str(len(self.messages)).encode()]

    def response(self, name):
        if name == 'UIDNEXT':
            return name, [str(max(self.messages, default=0) + 1).encode()] if self.uidnext else [None]
        return name, [str(self.validity).encode()]

    def uid(self, command, *args):
        if command == 'SEARCH' and args[1] == 'ALL':
            return 'OK', [' '.join(map(str, sorted(self.messages))).encode()]
        if command == 'SEARCH' and args[1].startswith('SINCE '):
            day = datetime.strptime(args[1][6:], '%d-%b-%Y').date()
            return 'OK', [' '.join(str(u) for u in sorted(self.messages) if self._at(u).date() >= day).encode()]
        if command == 'FETCH' and args[1] == '(INTERNALDATE)':
            low, high = map(int, args[0].split(':'))
            return 'OK', [f'{u} (UID {u} INTERNALDATE "{self._at(u):%d-%b-%Y %H:%M:%S +0000}")'.encode()
                          for u in sorted(self.messages) if low <= u <= high]
        if command == 'SEARCH':
            low = int(args[1].split()[1].split(':')[0])
            uids = [u for u in sorted(self.messages) if u >= low] or ([max(self.messages)] if self.messages else [])
            return 'OK', [' '.join(map(str, uids)).encode()]
        if command == 'FETCH' and args[1] == '(RFC822.SIZE)':
            uid = int(args[0])
            return 'OK', [f'{uid} (UID {uid} RFC822.SIZE {len(self.messages[uid])})'.encode()]
        if command == 'FETCH':
            uid = int(args[0])
            return 'OK', [(f'{uid} (UID {uid} BODY[] {{{len(self.messages[uid])}}}'.encode(), self.messages[uid]), b')']
        if command == 'STORE':
            self.seen.add(int(args[0]))
            return 'OK', [b'']
        raise AssertionError(command)

    def _at(self, uid):
        return self.arrived.get(uid) or datetime.now(timezone.utc)

    def logout(self):
        pass


def _mail(sender='Rahim Uddin <rahim@example.invalid>', subject='Card not working', body='My card is declined.', **headers):
    message = EmailMessage()
    message['From'] = sender
    message['To'] = 'cx@priyo.example'
    message['Subject'] = subject
    message['Message-ID'] = headers.pop('message_id', email.utils.make_msgid(domain='example.invalid'))
    for name, value in headers.items():
        message[name.replace('_', '-')] = value
    message.set_content(body)
    return message


@pytest.fixture
def mailroom(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    created = client.post('/cx/core/mail/accounts', json=MAILBOX, headers=WRITE)
    assert created.status_code == 200, created.text
    with sessions() as db:  # the admin's invitation was queued before the mailbox existed; not part of these tests
        for row in db.scalars(select(CoreOutbox).where(CoreOutbox.purpose == 'password_invite')):
            row.state = 'sent'
        db.commit()
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    native = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie})
    yield client, sessions, native
    native.close()


def _ticket_with_customer(native, address='farhan@example.invalid'):
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': address}).json()
    ticket = native.post('/api/v1/tickets', json={'title': 'Refund', 'group_id': 1, 'customer_id': customer['id'],
                                                  'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()
    return customer, ticket


def _reply(native, ticket, to='farhan@example.invalid'):
    response = native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'type': 'email', 'internal': False, 'sender': 'Agent',
                                                            'to': to, 'subject': 'Re: Refund', 'body': 'We are on it.'})
    assert response.status_code == 201, response.text
    return response.json()


def _outbox(sessions, purpose='reply'):
    with sessions() as db:
        return [(r.state, r.attempts, r.last_error) for r in db.scalars(select(CoreOutbox).where(CoreOutbox.purpose == purpose).order_by(CoreOutbox.id))]


def test_mailbox_password_is_encrypted_and_never_returned(mailroom):
    client, sessions, _ = mailroom
    listing = client.get('/cx/core/mail/accounts').json()
    assert listing['items'][0]['has_password'] is True and 'password' not in listing['items'][0] and 'secret' not in listing['items'][0]
    with sessions() as db:
        stored = db.scalar(select(CoreMailAccount)).secret
    assert b'app password' not in stored and core_mail.decrypt(KEY, stored, core_mail.SECRET_PURPOSE) == 'app password 1234'
    kept = client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'display_name': 'Priyo'}, headers=WRITE)
    assert kept.status_code == 200 and kept.json()['has_password'] is True  # blank keeps the password
    client.app.state.core_mail_connectors = (FakeSMTP(), FakeIMAP({}))
    assert client.post('/cx/core/mail/accounts/1/check', json={}, headers=WRITE).json() == {'imap': 'ok', 'smtp': 'ok'}
    client.app.state.core_mail_connectors = (FakeSMTP(fail='auth'), FakeIMAP({}))
    assert client.post('/cx/core/mail/accounts/1/check', json={}, headers=WRITE).json()['smtp'] == 'sign_in_refused'


def test_only_administrators_manage_mailboxes(mailroom):
    client, sessions, native = mailroom
    native.post('/api/v1/users', json={'firstname': 'Agent', 'email': 'agent@priyo.example', 'role_ids': [2], 'group_ids': {'1': ['full']}})
    from priyo_bridge.core.auth import issue_reset
    with sessions() as db:
        agent = db.scalar(select(CoreUser).where(CoreUser.email == 'agent@priyo.example'))
        link = issue_reset(db, agent, ORIGIN, purpose='invite')
        db.commit()
    client.post('/cx/auth/logout', headers=WRITE)
    _activate(client, link, 'river lantern 2026')
    assert _login(client, 'agent@priyo.example', 'river lantern 2026').status_code == 200
    assert client.get('/cx/core/mail/accounts').status_code == 403
    assert client.post('/cx/core/mail/accounts', json={**MAILBOX, 'email': 'x@priyo.example'}, headers=WRITE).status_code == 403


def test_reply_is_sent_with_threading_headers_and_marked_accepted_not_delivered(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    article = _reply(native, ticket)
    native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'type': 'note', 'internal': True, 'body': 'Secret'})
    assert _outbox(sessions) == [('queued', 0, '')]  # the note is not in the outbox
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 1
    [sent] = smtp.sent
    assert sent['To'] == 'farhan@example.invalid' and f'[#{ticket["number"]}]' in sent['Subject']
    assert sent['From'] == 'Priyo Support <cx@priyo.example>' and sent['Message-ID'].startswith('<priyo.')
    assert 'Secret' not in sent.as_string()
    after = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket["id"]}').json()
    reply = next(a for a in after if a['id'] == article['id'])
    assert reply['preferences']['delivery_status'] == 'success' and reply['preferences']['delivery_retry'] == 1
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 0  # never twice


def test_timeout_after_body_is_uncertain_and_never_resent_by_itself(mailroom):
    client, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='timeout'))['uncertain'] == 1
    smtp = FakeSMTP()
    later = utcnow() + timedelta(days=1)
    assert core_mail.send_due(sessions, KEY, connect=smtp, now=later)['sent'] == 0 and smtp.sent == []
    articles = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket["id"]}').json()
    assert articles[-1]['preferences'].get('delivery_uncertain') is True and 'delivery_status' not in articles[-1]['preferences']
    rows = client.get('/cx/core/mail/outbox', params={'state': 'uncertain'}).json()['items']
    assert len(rows) == 1
    # The operator checked the Sent folder and decided to resend: only now does it go again.
    assert client.post(f'/cx/core/mail/outbox/{rows[0]["id"]}/decision', json={'decision': 'resend'}, headers=WRITE).json()['state'] == 'queued'
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 1


def test_failures_before_the_body_retry_with_backoff_then_fail(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    now = utcnow()
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='connect'), now=now)['retry'] == 1
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='connect'), now=now)['retry'] == 0  # backing off
    for step in range(1, 6):
        core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='connect'), now=now + timedelta(hours=4 * step))
    assert _outbox(sessions)[0][:2] == ('failed', 5)
    articles = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket["id"]}').json()
    assert articles[-1]['preferences']['delivery_status'] == 'fail'


def test_permanent_refusals_fail_at_once(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='data', code=554))['failed'] == 1
    _reply(native, ticket)
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='rcpt'))['failed'] == 1
    _reply(native, ticket)
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP(fail='data', code=451))['retry'] == 1  # temporary


def test_without_a_sending_mailbox_mail_waits_and_counts_no_attempt(core):
    client, sessions = core
    _admin(sessions)  # the invitation email is queued; there is no mailbox to send it
    assert core_mail.send_due(sessions, KEY, connect=FakeSMTP()) == {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}
    assert _outbox(sessions, 'password_invite') == [('queued', 0, 'no_sending_mailbox')]
    # and "forgot password" says honestly that no email can go out, instead of promising one
    refused = client.post('/cx/auth/password/forgot', json={'email': 'admin@priyo.example'}, headers=WRITE)
    assert refused.status_code == 503 and _outbox(sessions, 'password_reset') == []


def test_password_reset_mail_is_marked_automatic(mailroom):
    client, sessions, _ = mailroom
    client.post('/cx/auth/password/forgot', json={'email': 'admin@priyo.example'}, headers=WRITE)
    smtp = FakeSMTP()
    core_mail.send_due(sessions, KEY, connect=smtp)
    [sent] = smtp.sent
    assert sent['To'] == 'admin@priyo.example' and sent['Auto-Submitted'] == 'auto-generated' and '#reset=' in sent.get_content()


def _file(sessions, *messages):
    with sessions() as db:
        account = db.scalar(select(CoreMailAccount))
        rows = [core_mail.store_raw(db, account, m.as_bytes()) for m in messages]
        db.commit()
    core_mail.file_pending(sessions)
    with sessions() as db:
        return [(r.state, r.reason, r.ticket_id) if r else None for r in (db.get(CoreInboundMail, row.id) if row else None for row in rows)]


def test_new_mail_opens_a_ticket_and_replies_thread_into_it(mailroom):
    _, sessions, native = mailroom
    first = _mail()
    [(state, _, ticket_id)] = _file(sessions, first)
    assert state == 'filed'
    ticket = native.get(f'/api/v1/tickets/{ticket_id}').json()
    assert (ticket['title'], ticket['customer'], ticket['create_article_type'], ticket['state']) == ('Card not working', 'Rahim Uddin', 'email', 'new')
    assert _file(sessions, first) == [None]  # the same Message-ID is stored once
    follow = _mail(subject='Re: Card not working', body='Still declined.', In_Reply_To=first['Message-ID'])
    assert _file(sessions, follow)[0][2] == ticket_id
    native.put(f'/api/v1/tickets/{ticket_id}', json={'state_id': 4})
    again = _mail(subject='Card not working', body='It happened again.', References=first['Message-ID'])
    assert _file(sessions, again)[0][2] == ticket_id
    assert native.get(f'/api/v1/tickets/{ticket_id}').json()['state'] == 'open'  # a follow-up reopens


def test_ticket_number_in_subject_only_threads_for_people_on_the_ticket(mailroom):
    _, sessions, native = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    number = native.get(f'/api/v1/tickets/{ticket_id}').json()['number']
    [(_, _, own)] = _file(sessions, _mail(subject=f'More info [#{number}]'))
    [(_, _, stranger)] = _file(sessions, _mail(sender='mallory@example.invalid', subject=f'Re: [#{number}] change my number'))
    assert own == ticket_id and stranger != ticket_id


def test_loops_automatic_mail_and_bounces(mailroom):
    _, sessions, native = mailroom
    assert _file(sessions, _mail(sender='cx@priyo.example'))[0][:2] == ('ignored', 'sent from our own mailbox')
    assert _file(sessions, _mail(message_id='<priyo.0123456789abcdef.abcd@priyo.example>'))[0][:2] == ('ignored', 'our own message')
    assert _file(sessions, _mail(Auto_Submitted='auto-replied', subject='Out of office'))[0][0] == 'ignored'
    assert _file(sessions, _mail(sender='newsletter@example.invalid', Precedence='bulk'))[0][0] == 'ignored'
    # A bounce for a reply we sent marks that reply failed.
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket, to='farhan@example.invalid')
    smtp = FakeSMTP()
    core_mail.send_due(sessions, KEY, connect=smtp)
    original = smtp.sent[0]
    bounce = EmailMessage()
    bounce['From'] = 'Mail Delivery Subsystem <mailer-daemon@example.invalid>'
    bounce['To'] = 'cx@priyo.example'
    bounce['Subject'] = 'Delivery Status Notification (Failure)'
    bounce['Message-ID'] = '<bounce-1@example.invalid>'
    bounce.set_content('Address not found.')
    bounce.make_mixed()
    bounce.set_type('multipart/report')
    bounce.set_param('report-type', 'delivery-status')
    headers = EmailMessage()
    headers.set_content(f"Message-ID: {original['Message-ID']}\nTo: farhan@example.invalid\n")
    headers.replace_header('Content-Type', 'text/rfc822-headers')
    bounce.attach(headers)
    assert _file(sessions, bounce)[0][:2] == ('filed', 'bounce')
    articles = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket["id"]}').json()
    sent_reply = next(a for a in articles if a['type'] == 'email')
    assert sent_reply['preferences']['delivery_status'] == 'fail'


def test_html_is_sanitised_and_attachments_kept(mailroom):
    _, sessions, native = mailroom
    message = _mail()
    message.clear_content()
    message.set_content('plain part')
    message.add_alternative('<p>Hello <script>alert(1)</script><b>there</b></p>', subtype='html')
    message.make_mixed()
    message.add_attachment(b'%PDF-1.4 statement', maintype='application', subtype='pdf', filename='statement.pdf')
    [(_, _, ticket_id)] = _file(sessions, message)
    article = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket_id}').json()[0]
    assert article['body'] == 'plain part\n' or 'script' not in article['body']
    assert [a['filename'] for a in article['attachments']] == ['statement.pdf']
    html_only = _mail()
    html_only.set_content('<p>Hi <script>alert(1)</script><b>x</b></p>', subtype='html')
    [(_, _, other)] = _file(sessions, html_only)
    body = native.get(f'/api/v1/ticket_articles/by_ticket/{other}').json()[0]
    assert body['content_type'] == 'text/html' and 'script' not in body['body'] and '<b>x</b>' in body['body']


def test_fetch_stores_new_mail_once_and_leaves_it_on_the_server(mailroom):
    _, sessions, _ = mailroom
    imap = FakeIMAP({1: _mail().as_bytes(), 2: _mail(subject='Second').as_bytes()})
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 2
    assert imap.seen == {1, 2}
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 0  # nothing new
    imap.messages[3] = _mail(subject='Third').as_bytes()
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 1
    assert core_mail.file_pending(sessions) == 3
    with sessions() as db:
        assert db.scalar(select(CoreMailAccount)).last_uid == 3
        assert len(list(db.scalars(select(CoreTicket)))) == 3


def _tickets(sessions):
    core_mail.file_pending(sessions)
    with sessions() as db:
        return [t.title for t in db.scalars(select(CoreTicket).order_by(CoreTicket.id))]


@pytest.mark.parametrize('uidnext', [True, False])
def test_live_mailbox_leaves_older_mail_alone(mailroom, uidnext):
    _, sessions, _ = mailroom
    now = datetime.now(timezone.utc)
    imap = FakeIMAP({1: _mail(subject='Last year').as_bytes(), 2: _mail(subject='An hour ago').as_bytes()},
                    {1: now - timedelta(days=365), 2: now - timedelta(hours=1)})
    imap.uidnext = uidnext
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 0
    assert imap.seen == set() and _tickets(sessions) == [] and _outbox(sessions) == []  # unread, no ticket, no answer
    imap.messages[3] = _mail(subject='New').as_bytes()
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 1
    assert imap.seen == {3} and _tickets(sessions) == ['New']


def test_live_mailbox_keeps_mail_that_arrives_before_the_first_read(mailroom):
    _, sessions, _ = mailroom
    now = datetime.now(timezone.utc)
    imap = FakeIMAP({5: _mail(subject='Old').as_bytes(), 6: _mail(subject='Just now').as_bytes()}, {5: now - timedelta(days=3)})
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 1
    assert _tickets(sessions) == ['Just now']


def test_empty_mailbox_starts_reading(mailroom):
    _, sessions, _ = mailroom
    imap = FakeIMAP({})
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 0
    imap.messages[1] = _mail(subject='First').as_bytes()
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 1


def test_renumbered_folder_does_not_bring_in_old_mail(mailroom):
    _, sessions, _ = mailroom
    now = datetime.now(timezone.utc)
    old, kept = _mail(subject='Old').as_bytes(), _mail(subject='Kept').as_bytes()
    assert core_mail.fetch(sessions, 1, KEY, connect=FakeIMAP({10: old, 11: kept}, {10: now - timedelta(days=30)})) == 1
    rebuilt = FakeIMAP({1: old, 2: kept, 3: _mail(subject='After').as_bytes()}, {1: now - timedelta(days=30)}, validity=8)
    assert core_mail.fetch(sessions, 1, KEY, connect=rebuilt) == 1  # 'Kept' is not stored twice
    assert _tickets(sessions) == ['Kept', 'After']


def test_changing_the_folder_starts_afresh_there(mailroom):
    client, sessions, _ = mailroom
    now = datetime.now(timezone.utc)
    assert core_mail.fetch(sessions, 1, KEY, connect=FakeIMAP({50: _mail().as_bytes()})) == 1
    changed = client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'imap_folder': 'Support'}, headers=WRITE)
    assert changed.status_code == 200, changed.text
    # same validity number and lower UIDs than the first folder: must neither skip new mail nor read old mail
    other = FakeIMAP({1: _mail(subject='Old').as_bytes(), 2: _mail(subject='New here').as_bytes()}, {1: now - timedelta(days=9)})
    assert core_mail.fetch(sessions, 1, KEY, connect=other) == 1
    assert _tickets(sessions)[-1] == 'New here'


def test_import_only_mailbox_reads_the_whole_folder(mailroom):
    client, sessions, _ = mailroom
    assert client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE).status_code == 200
    imap = FakeIMAP({1: _mail(subject='Last year').as_bytes()}, {1: datetime.now(timezone.utc) - timedelta(days=365)})
    assert core_mail.fetch(sessions, 1, KEY, connect=imap) == 1
    assert _tickets(sessions) == ['Last year'] and _outbox(sessions) == []


def test_import_only_mailbox_never_sends(mailroom):
    client, sessions, native = mailroom
    changed = client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE)
    assert changed.status_code == 200, changed.text
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 0 and smtp.sent == []
    assert _outbox(sessions) == [('queued', 0, 'no_sending_mailbox')]


def test_worker_stopping_mid_send_leaves_it_uncertain(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    with sessions() as db:
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.purpose == 'reply'))
        row.state, row.attempts, row.next_attempt_at = 'sending', 1, utcnow() - timedelta(hours=1)
        db.commit()
    assert core_mail.recover_stale(sessions) == 1
    assert _outbox(sessions)[0][0] == 'uncertain'


def test_desk_email_reply_goes_through_the_outbox(mailroom):
    import uuid
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    detail = client.get(f'/cx/desk/tickets/{ticket_id}').json()
    assert detail['can_reply_email'] is True and detail['email_from'] == 'cx@priyo.example'
    sent = client.post(f'/cx/desk/tickets/{ticket_id}/messages', json={'request_id': str(uuid.uuid4()), 'mode': 'email', 'body': 'Please try again now.'},
                       headers=WRITE)
    assert sent.status_code == 200, sent.text
    assert sent.json()['delivery'] == 'queued'
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 2  # the acknowledgement, then the reply
    reply = smtp.sent[1]
    assert reply['To'] == 'rahim@example.invalid' and reply['In-Reply-To'] and reply.get_content().strip() == 'Please try again now.'
    after = client.get(f'/cx/desk/tickets/{ticket_id}').json()['messages'][-1]
    assert after['delivery']['status'] == 'transport_accepted'
    client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE)
    assert client.get(f'/cx/desk/tickets/{ticket_id}').json()['can_reply_email'] is False


def test_new_email_ticket_is_acknowledged_once_and_automatically(mailroom):
    client, sessions, native = mailroom
    first = _mail()
    [(_, _, ticket_id)] = _file(sessions, first)
    _file(sessions, _mail(subject='Re: Card not working', In_Reply_To=first['Message-ID']))  # a follow-up: no second ack
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 1
    [ack] = smtp.sent
    number = native.get(f'/api/v1/tickets/{ticket_id}').json()['number']
    assert ack['To'] == 'rahim@example.invalid' and ack['Auto-Submitted'] == 'auto-replied' and f'[#{number}]' in ack['Subject']
    assert ack['In-Reply-To'] == first['Message-ID']
    articles = native.get(f'/api/v1/ticket_articles/by_ticket/{ticket_id}').json()
    assert [(a['sender'], a['internal']) for a in articles] == [('Customer', False), ('System', False), ('Customer', False)]
    # Mail sent by Priyo is recognised as ours when it comes back (a customer's auto-responder answering the ack).
    echo = _mail(subject='Out of office', Auto_Submitted='auto-replied', In_Reply_To=ack['Message-ID'])
    assert _file(sessions, echo)[0][0] == 'filed'
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 0  # no ack for an automatic reply: no loop
    # Import-only (parallel run): nothing is ever sent, not even an acknowledgement.
    client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE)
    _file(sessions, _mail(sender='nadia@example.invalid', subject='Another'))
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 0


def test_agent_is_told_when_someone_else_assigns_them_a_ticket(mailroom):
    _, sessions, native = mailroom
    agent = native.post('/api/v1/users', json={'firstname': 'Tanvir', 'email': 'tanvir@priyo.example', 'role_ids': [2],
                                               'group_ids': {'1': ['full']}}).json()
    _, ticket = _ticket_with_customer(native)
    assert native.put(f'/api/v1/tickets/{ticket["id"]}', json={'owner_id': agent['id']}).status_code == 200
    smtp = FakeSMTP()
    core_mail.send_due(sessions, KEY, connect=smtp)
    [notice] = smtp.sent
    assert notice['To'] == 'tanvir@priyo.example' and 'assigned to you' in notice['Subject'] and notice['Auto-Submitted'] == 'auto-generated'
    assert 'Opened' not in notice.get_content()  # no customer or note text in the notice
    me = native.get('/api/v1/users/me').json()['id']
    native.put(f'/api/v1/tickets/{ticket["id"]}', json={'owner_id': me})
    assert core_mail.send_due(sessions, KEY, connect=smtp)['sent'] == 0  # taking a ticket yourself sends nothing

