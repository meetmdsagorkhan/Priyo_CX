"""Fixes from the 21 December 2026 full review: mail threading, sending, secrets, ticket deletion, authorship."""
import httpx

from priyo_bridge.core import mail as core_mail
from priyo_bridge.core import sessions as core_sessions
from priyo_bridge.core.security import SecretUnreadable, decrypt, encrypt
from priyo_bridge.core.transport import local_transport

from test_core_mail import KEY, MAILBOX, WRITE, FakeSMTP, _file, _mail, _outbox, _reply, _ticket_with_customer, mailroom  # noqa: F401
from test_core_mail import _fresh_rate_limit, core  # noqa: F401  (fixtures)


class AsciiSMTP(FakeSMTP):
    def rcpt(self, recipient):
        recipient.encode('ascii')  # what smtplib does with the RCPT command
        return super().rcpt(recipient)


def test_a_wildcard_sender_cannot_post_into_another_customers_ticket(mailroom):
    _, sessions, native = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    number = native.get(f'/api/v1/tickets/{ticket_id}').json()['number']
    [(_, _, stranger)] = _file(sessions, _mail(sender='%@%', subject=f'Re: [#{number}] change my number'))
    assert stranger != ticket_id


def test_one_non_ascii_recipient_fails_alone_and_the_batch_goes_on(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket, to='ráhim@example.invalid')
    _reply(native, ticket)
    counts = core_mail.send_due(sessions, KEY, connect=AsciiSMTP())
    states = [state for state, _, _ in _outbox(sessions)]
    assert 'sending' not in states and counts['failed'] == 1 and counts['sent'] >= 1
    assert ('failed', 1, 'smtp_recipient_not_ascii') in _outbox(sessions)


def test_an_import_only_mailbox_never_holds_back_sending(mailroom):
    client, sessions, native = mailroom
    assert client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE).status_code == 200
    created = client.post('/cx/core/mail/accounts', json={**MAILBOX, 'email': 'live@priyo.example', 'username': 'live@priyo.example'}, headers=WRITE)
    assert created.status_code == 200, created.text
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    core_mail.send_due(sessions, KEY, connect=FakeSMTP())
    assert [state for state, _, _ in _outbox(sessions)] == ['sent']


def test_a_secret_written_with_another_key_is_reported_not_crashed():
    blob = encrypt(KEY, 'mailbox-password', 'core-mail')
    other = 'x' * 40
    try:
        decrypt(other, blob, 'core-mail')
    except SecretUnreadable:
        pass
    else:
        raise AssertionError('expected SecretUnreadable')


def test_mail_with_an_unreadable_password_is_retried_without_stopping_the_round(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    counts = core_mail.send_due(sessions, 'y' * 40, connect=FakeSMTP())  # not the key the password was stored with
    assert counts['retry'] == 1 and _outbox(sessions)[0][2] == 'secret_unreadable'


def test_a_ticket_with_sent_email_can_be_deleted_and_keeps_its_send_log(mailroom):
    _, sessions, native = mailroom
    _, ticket = _ticket_with_customer(native)
    _reply(native, ticket)
    core_mail.send_due(sessions, KEY, connect=FakeSMTP())
    assert native.delete(f"/api/v1/tickets/{ticket['id']}").status_code == 200
    assert [state for state, _, _ in _outbox(sessions)] == ['sent']


def test_a_colleague_in_a_shared_organisation_is_the_author_of_their_own_reply(mailroom):
    client, sessions, native = mailroom
    org = native.post('/api/v1/organizations', json={'name': 'Acme', 'shared': True}).json()
    a = native.post('/api/v1/users', json={'firstname': 'A', 'email': 'a@acme.invalid', 'organization_id': org['id']}).json()
    b = native.post('/api/v1/users', json={'firstname': 'B', 'email': 'b@acme.invalid', 'organization_id': org['id']}).json()
    ticket = native.post('/api/v1/tickets', json={'title': 'X', 'group_id': 1, 'customer_id': a['id'],
                                                  'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()
    with sessions() as db:
        token = core_sessions.create_session(db, b['id'], mfa_verified=False)
        db.commit()
    colleague = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app),
                             headers={'Cookie': 'priyo_session=' + token})
    reply = colleague.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'body': 'from B'})
    assert reply.status_code in (200, 201), reply.text
    assert reply.json()['created_by_id'] == b['id']


def test_ticket_list_summary_carries_channel_and_last_contacts():
    # The ticket list shows the channel icon and how long the customer has waited; both come from the summary.
    from priyo_bridge.inbox import ticket_summary
    row = {'id': 1, 'number': '10001', 'title': 't', 'create_article_type': 'whatsapp',
           'last_contact_customer_at': '2026-12-22T11:00:00Z', 'last_contact_agent_at': None, 'search_text': 'x'}
    summary = ticket_summary(row)
    assert summary['create_article_type'] == 'whatsapp'
    assert summary['last_contact_customer_at'] == '2026-12-22T11:00:00Z'
    assert 'last_contact_agent_at' in summary and 'search_text' not in summary
