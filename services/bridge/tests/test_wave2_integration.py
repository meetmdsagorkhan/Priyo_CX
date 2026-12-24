"""Wave 2 integration: E2 on the E1 platform, gateway retry/dead-letter,
background maintenance, desk-reply routing, legacy switch-on gate, and
thread actions (WhatsApp template, Messenger private reply).

Fakes only — no real account, key, number, Page or priyo.com send.
"""
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.core import auth as core_auth
from priyo_bridge.core import channel_integration, channel_platform as platform
from priyo_bridge.core import channels as ch
from priyo_bridge.core import email_oauth, mail as core_mail, sendgrid as sg
from priyo_bridge.core.models import (CoreChannelAccount, CoreChannelContact, CoreGroup,
                                      CoreMessage, CoreOutbox, CoreTicket, CoreUser)
from priyo_bridge.db import WorkspaceRecord, utcnow
from priyo_bridge.settings import Settings

from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401

KEY = 'k' * 40
SG_KEY = 'SG.' + 'a' * 22 + '.' + 'b' * 43


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    with sessions() as db:
        group_id = db.scalar(select(CoreGroup.id))
    return client, sessions, group_id


class FakeSendGrid:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, api_key, payload):
        self.calls.append((api_key, payload))
        if self.fail:
            raise ConnectionError('no answer')
        return 202, {'X-Message-Id': 'sg-msg-9'}, ''


def _create_sendgrid(client, group_id, inbound=False):
    created = client.post('/cx/core/email/sendgrid', headers=WRITE, json={
        'sender_email': 'support@example.invalid', 'sender_name': 'Support',
        'group_id': group_id, 'api_key': SG_KEY, 'domain': 'example.invalid',
        'inbound_enabled': inbound})
    assert created.status_code == 201, created.text
    return created.json()


def _platform_card(client, connection_id):
    items = client.get('/cx/core/channel-platform').json()['items']
    return next(c for c in items if c['id'] == connection_id)


def test_sendgrid_lives_on_platform_and_outbound_only_gate(desk):
    client, sessions, group_id = desk
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client, group_id)
    card = _platform_card(client, conn['id'])
    assert card['kind'] == 'sendgrid' and card['status'] == 'not_live'
    assert SG_KEY not in json.dumps(card)
    with sessions() as db:
        assert platform.vault_keys(db, conn['id']) == ['secret']
        assert any(a['action'] == 'created' for a in platform.audit_log(db, conn['id']))
        assert db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'email_connection')).first() is None  # no parallel storage
    # Outbound-only: the test send alone goes live (both cards agree).
    sent = client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                       json={'to': 'admin@example.invalid'}, headers=WRITE)
    assert sent.json()['connection']['status'] == 'connected'
    card = _platform_card(client, conn['id'])
    assert card['status'] == 'connected' and card['test']['outbound'] is True
    assert card['meta'].get('inbound_required') is False
    with sessions() as db:
        assert platform.delivery_log(db, conn['id'])[0]['state'] == 'transport_accepted'
    # The generic platform test route delegates to the SendGrid provider.
    client.app.state.channel_transports = {'sendgrid': fake}
    tested = client.post(f"/cx/core/channel-platform/{conn['id']}/test", json={}, headers=WRITE)
    assert tested.status_code == 200, tested.text
    assert len(fake.calls) == 2
    # Platform disconnect drops the vault and stops the flow; reconnect
    # returns to not-live (a fresh key + test are owed).
    gone = client.post(f"/cx/core/channel-platform/{conn['id']}/disconnect", json={}, headers=WRITE)
    assert gone.json()['status'] == 'disconnected'
    with sessions() as db:
        assert platform.vault_keys(db, conn['id']) == []
    back = client.post(f"/cx/core/channel-platform/{conn['id']}/reconnect", json={}, headers=WRITE)
    assert back.json()['connection']['status'] == 'not_live'


def test_sendgrid_inbound_enabled_needs_both_tests(desk):
    client, sessions, group_id = desk
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, group_id, inbound=True)
    sent = client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                       json={'to': 'admin@example.invalid'}, headers=WRITE)
    assert sent.json()['connection']['status'] == 'not_live'  # inbound test still owed
    assert _platform_card(client, conn['id'])['meta']['inbound_required'] is True
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    token = listing['inbound_webhook_url'].rsplit('/', 1)[1]
    fields = {'from': 'Customer <customer@example.invalid>', 'to': 'support@example.invalid',
              'subject': 'Help', 'text': 'Please help.', 'headers': 'Message-ID: <in1@example.invalid>'}
    filed = client.post(f"/cx/hooks/sendgrid/{conn['id']}/inbound/{token}", json=fields)
    assert filed.json()['filed'] is True
    assert _platform_card(client, conn['id'])['status'] == 'connected'
    # Wrong token: 404, nothing filed. Duplicate: idempotent via the gateway.
    assert client.post(f"/cx/hooks/sendgrid/{conn['id']}/inbound/wrong", json=fields).status_code == 404
    again = client.post(f"/cx/hooks/sendgrid/{conn['id']}/inbound/{token}", json=fields)
    assert again.json() == {'filed': False, 'duplicate': True}
    with sessions() as db:
        assert len(list(db.scalars(select(CoreTicket)))) == 1
        hooks = [r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == platform.HOOK))]
        assert hooks and all(r.data['payload'] == {'_filed': True} for r in hooks)  # body not kept


def test_gateway_retry_dead_letter_and_replay_for_sendgrid(desk, monkeypatch):
    client, sessions, group_id = desk
    conn = _create_sendgrid(client, group_id, inbound=True)
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    token = listing['inbound_webhook_url'].rsplit('/', 1)[1]
    calls = {'n': 0}
    real_file = sg.file_inbound

    def flaky(adapter, db, record, fields):
        calls['n'] += 1
        raise RuntimeError('filing exploded')

    monkeypatch.setattr(sg, 'file_inbound', flaky)
    ctx = platform.PlatformContext(master_key=KEY, config=client.app.state.config)
    payload = {'_sendgrid': 'inbound', 'fields': {
        'from': 'customer@example.invalid', 'subject': 'Help', 'text': 'x',
        'headers': 'Message-ID: <retry@example.invalid>'}}
    with sessions() as db:
        result = platform.receive_webhook(
            db, ctx, 'sendgrid', conn['id'], b'{}',
            {'x-priyo-inbound-token': token}, '<retry@example.invalid>', payload=payload)
        assert result['state'] == 'queued' and result['attempts'] == 1
        event_id = result['event_id']
        for _ in range(4):
            result = platform.process_event(db, ctx, event_id)
        assert result['state'] == 'dead' and calls['n'] == 5
        assert platform.dead_letters(db)[0]['id'] == event_id
        monkeypatch.setattr(sg, 'file_inbound', real_file)
        replayed = platform.replay(db, ctx, event_id, actor_id=1)
        assert replayed['state'] == 'done' and replayed['result']['filed'] is True
        assert platform.dead_letters(db) == []
        assert any(a['action'] == 'webhook_replay' for a in platform.audit_log(db, conn['id']))


def test_maintenance_renews_watches_processes_queue_and_never_crashes(desk):
    client, sessions, group_id = desk
    # Configured like a real deployment (gap-fix F1: no topic = no watch,
    # never an invented one).
    client.app.state.config.google_pubsub_topic = 'projects/test/topics/helpdesk'
    google = email_oauth.FakeGoogleTransport()
    with sessions() as db:
        conn = platform.create_connection(db, 'google', google.identity, group_id, 1,
                                          {'watch_expiration': '2020-01-01T00:00:00Z'})
        platform.vault_store(db, KEY, conn['id'], {
            'access_token': 'fake-access',
            'expires_at': (utcnow() + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')})
        db.commit()
        conn_id = conn['id']
    result = channel_integration.channel_maintenance(
        sessions, client.app.state.config, master_key=KEY,
        transports={'google': google})
    assert result['renewed'] == [conn_id] and google.watching is True
    assert result['webhooks'] == {'processed': 0, 'dead': 0}

    class Broken:
        def watch(self, access, topic):
            raise RuntimeError('boom')

    with sessions() as db:  # force expiry again; renewal failure is logged, not raised
        conn = platform.get_connection(db, conn_id)
        conn['meta']['watch_expiration'] = '2020-01-01T00:00:00Z'
        platform.save_connection(db, conn)
        db.commit()
    result = channel_integration.channel_maintenance(
        sessions, client.app.state.config, master_key=KEY, transports={'google': Broken()})
    assert result['renewed'] == [] and 'webhooks' in result


def _reply_outbox(sessions, group_id, to='customer@example.invalid'):
    with sessions() as db:
        customer = CoreUser(email=to, firstname='Customer', lastname='', active=True)
        db.add(customer)
        db.flush()
        ticket = CoreTicket(number='pending-x', title='Refund please', group_id=group_id,
                            owner_id=1, customer_id=customer.id, state='open', priority=2,
                            channel='email', fields={}, search_text='')
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        message = CoreMessage(ticket_id=ticket.id, kind='reply', channel='email',
                              author_id=1, subject='Re: Refund please', body='On its way.',
                              content_type='text/plain', body_text='On its way.',
                              sender='Support', to=to, cc='', bcc='', delivery='queued',
                              mail_message_id='', in_reply_to='<orig@example.invalid>',
                              preferences={})
        db.add(message)
        db.flush()
        db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id,
                          purpose='reply', recipient=to, payload={'ticket_id': ticket.id},
                          state='queued', channel='email'))
        db.commit()
        return ticket.id, ticket.number, message.id


def test_desk_email_reply_routes_through_live_sendgrid(desk):
    client, sessions, group_id = desk
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client, group_id)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@example.invalid'}, headers=WRITE)
    ticket_id, number, message_id = _reply_outbox(sessions, group_id)
    ctx = channel_integration.make_ctx(client.app.state.config, KEY,
                                       transports={'sendgrid': fake})
    counts = core_mail.send_due(sessions, KEY, channel_ctx=ctx)
    assert counts['sent'] >= 1  # the reply (plus any queued system mail)
    _key, payload = fake.calls[-1]
    assert payload['personalizations'][0]['to'] == [{'email': 'customer@example.invalid'}]
    assert payload['subject'] == f'Re: Refund please [#{number}]'
    with sessions() as db:
        message = db.get(CoreMessage, message_id)
        assert message.delivery == 'sent'  # provider accepted, not claimed delivered
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.message_id == message_id))
        assert row.state == 'sent'
    # Ambiguous send: uncertain, never auto-retried.
    fake.fail = True
    _t, _n, message2 = _reply_outbox(sessions, group_id, to='other@example.invalid')
    assert core_mail.send_due(sessions, KEY, channel_ctx=ctx)['uncertain'] == 1
    calls = len(fake.calls)
    assert core_mail.send_due(sessions, KEY, channel_ctx=ctx)['sent'] == 0
    assert len(fake.calls) == calls  # no silent second send
    with sessions() as db:
        assert db.get(CoreMessage, message2).delivery == 'uncertain'


def test_desk_email_reply_routes_through_live_google(desk):
    client, sessions, group_id = desk
    google = email_oauth.FakeGoogleTransport()
    with sessions() as db:
        conn = platform.create_connection(db, 'google', google.identity, group_id, 1, {})
        conn['status'] = 'connected'
        conn['test'] = {'inbound': True, 'outbound': True, 'inbound_at': None, 'outbound_at': None}
        platform.save_connection(db, conn)
        platform.vault_store(db, KEY, conn['id'], {
            'access_token': 'fake-access',
            'expires_at': (utcnow() + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')})
        db.commit()
    _t, number, message_id = _reply_outbox(sessions, group_id)
    ctx = channel_integration.make_ctx(client.app.state.config, KEY,
                                       transports={'google': google})
    assert core_mail.send_due(sessions, KEY, channel_ctx=ctx)['sent'] >= 1
    raw = google.sent[-1]['raw']
    assert f'Re: Refund please [#{number}]' in raw and 'On its way.' in raw
    assert 'In-Reply-To: <orig@example.invalid>' in raw
    with sessions() as db:
        assert db.get(CoreMessage, message_id).delivery == 'sent'


def test_legacy_put_gate_messenger_needs_tests(desk):
    client, sessions, group_id = desk
    created = client.post('/cx/core/channels', headers=WRITE, json={
        'channel': 'messenger', 'name': 'Priyo Page', 'group_id': group_id,
        'settings': {'page_id': '9090'},
        'secrets': {'page_access_token': 'page-token', 'app_secret': 'app-secret'}})
    assert created.status_code == 201, created.text
    account_id = created.json()['id']
    refused = client.put(f'/cx/core/channels/{account_id}', json={'active': True}, headers=WRITE)
    assert refused.status_code == 422 and 'inbound test' in refused.json()['detail']
    with sessions() as db:
        account = db.get(CoreChannelAccount, account_id)
        settings = dict(account.settings or {})
        settings['connection'] = {'test': {'inbound_at': '2026-12-23T00:00:00Z',
                                           'outbound_at': '2026-12-23T00:00:00Z'}}
        account.settings = settings
        db.commit()
    switched = client.put(f'/cx/core/channels/{account_id}', json={'active': True}, headers=WRITE)
    assert switched.status_code == 200 and switched.json()['active'] is True


def _channel_ticket(sessions, group_id, channel, settings, secrets, *,
                    last_inbound_hours=25, comment_id=None):
    with sessions() as db:
        account = ch.new_account(channel, 'Priyo ' + channel, group_id)
        account.settings = {**(account.settings or {}), **settings}
        account.active = True
        ch.write_secrets(account, KEY, secrets)
        db.add(account)
        db.flush()
        customer = CoreUser(email='', firstname='Karim', lastname='', active=True)
        db.add(customer)
        db.flush()
        contact = CoreChannelContact(account_id=account.id, external_id='8801711000000',
                                     user_id=customer.id,
                                     display_name='Karim', last_inbound_at=utcnow() - timedelta(hours=last_inbound_hours))
        db.add(contact)
        db.flush()
        ticket = CoreTicket(number='pending-y', title='Help', group_id=group_id, owner_id=1,
                            customer_id=customer.id, state='open', priority=2,
                            channel=ch.KINDS[channel]['type'], fields={}, search_text='')
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        preferences = {'channel_account_id': account.id, 'channel_contact_id': contact.id}
        if comment_id:
            preferences.update({'comment_id': comment_id, 'source': 'comment'})
        db.add(CoreMessage(ticket_id=ticket.id, kind='customer',
                           channel=ch.KINDS[channel]['type'], author_id=customer.id,
                           subject='', body='Help please', content_type='text/plain',
                           body_text='Help please', sender='Karim', to='', cc='', bcc='',
                           delivery='none', mail_message_id=f'{channel}:in1',
                           in_reply_to='', preferences=preferences))
        db.commit()
        return account.id, ticket.id


def test_whatsapp_window_and_template_picker_backend(desk):
    client, sessions, group_id = desk
    _account, ticket_id = _channel_ticket(
        sessions, group_id, 'whatsapp',
        {'phone_number_id': '1111222233', 'business_account_id': '4444555566',
         'templates': [{'name': 'hello_world', 'language': 'en_US', 'status': 'APPROVED'},
                       {'name': 'promo', 'language': 'en_US', 'status': 'PENDING'}]},
        {'access_token': 'wa-token', 'app_secret': 'app-secret'})
    window = client.get(f'/cx/core/whatsapp/conversations/{ticket_id}/window')
    assert window.status_code == 200, window.text
    assert window.json()['open'] is False
    assert [t['name'] for t in window.json()['approved_templates']] == ['hello_world']
    sent = client.post('/cx/core/whatsapp/send-template', headers=WRITE, json={
        'ticket_id': ticket_id, 'template_name': 'hello_world', 'language': 'en_US',
        'parameters': []})
    assert sent.status_code == 200, sent.text
    assert sent.json()['state'] == 'queued'  # queued, not delivered
    with sessions() as db:
        row = db.scalar(select(CoreOutbox).where(CoreOutbox.channel == 'whatsapp'))
        assert row.payload['whatsapp_template']['name'] == 'hello_world'
        message = db.get(CoreMessage, row.message_id)
        assert message.delivery == 'queued' and message.author_id is not None


def test_messenger_private_reply_from_thread(desk):
    client, sessions, group_id = desk
    sent_bodies = []

    def fake_meta(request):
        sent_bodies.append(json.loads(request.content))
        return httpx.Response(200, json={'recipient_id': '5150', 'message_id': 'm_PR1'})

    ch.http_transport = httpx.MockTransport(fake_meta)
    try:
        _account, ticket_id = _channel_ticket(
            sessions, group_id, 'messenger', {'page_id': '9090'},
            {'page_access_token': 'page-token', 'app_secret': 'app-secret'},
            last_inbound_hours=1, comment_id='9090_111')
        state = client.get(f'/cx/core/messenger/conversations/{ticket_id}/private-reply')
        assert state.json()['available'] is True
        reply = client.post(f'/cx/core/messenger/conversations/{ticket_id}/private-reply',
                            headers=WRITE, json={'text': 'Sorry for the delay — checking now.'})
        assert reply.status_code == 200, reply.text
        assert reply.json()['state'] == 'sent'
        assert sent_bodies[-1]['recipient'] == {'comment_id': '9090_111'}
        with sessions() as db:
            message = db.scalar(select(CoreMessage).where(
                CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'reply'))
            assert message.delivery == 'sent'
            assert message.preferences['private_reply'] is True
    finally:
        ch.http_transport = None


def test_settings_meta_login_config_id(monkeypatch):
    monkeypatch.setenv('BRIDGE_DATABASE_URL', 'sqlite://')
    monkeypatch.setenv('BRIDGE_WEBHOOK_SECRET', 'w' * 40)
    monkeypatch.setenv('BRIDGE_OPERATOR_TOKEN', 'o' * 40)
    monkeypatch.setenv('BRIDGE_META_LOGIN_CONFIG_ID', 'config-42')
    assert Settings().meta_login_config_id == 'config-42'


# ------------------------------------------------------------------ gap-fix F1 (tester repros)

def test_desk_send_refused_while_sendgrid_or_smtp_disconnected(desk):
    """Tester FAIL: disconnect did not stop sending. The desk path
    (send_via_connection) must refuse plainly and never call the
    transport, even with a stale connection record."""
    client, sessions, group_id = desk
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client, group_id)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@example.invalid'}, headers=WRITE)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/disconnect", json={}, headers=WRITE)
    calls = len(fake.calls)
    ctx = channel_integration.make_ctx(client.app.state.config, KEY,
                                       transports={'sendgrid': fake})
    with sessions() as db:
        stale = platform.get_connection(db, conn['id'])
        outcome, code, _pid = channel_integration.send_via_connection(
            db, ctx, stale, to='customer@example.invalid', subject='Re: Help', body='Answer.')
        db.commit()
    assert (outcome, code) == ('failed', 'disconnected')
    assert len(fake.calls) == calls

    sent = []

    class FakeSmtpClient:
        def send_message(self, mail):
            sent.append(mail)
            return {}

        def quit(self):
            return None

    def fake_connect(host, port, security, username, password):
        if password != 'smtp-secret-123':
            raise AssertionError('wrong password reached the transport')
        return FakeSmtpClient()

    client.app.state.smtp_advanced_connect = fake_connect
    created = client.post('/cx/core/email/smtp-advanced', headers=WRITE, json={
        'sender_email': 'support@example.invalid', 'group_id': group_id,
        'host': '127.0.0.1', 'port': 2525, 'security': 'none',
        'username': 'support@example.invalid', 'password': 'smtp-secret-123'})
    assert created.status_code == 201, created.text
    smtp_id = created.json()['id']
    client.post(f'/cx/core/email/smtp-advanced/{smtp_id}/test-send',
                json={'to': 'admin@example.invalid'}, headers=WRITE)
    assert len(sent) == 1
    client.post(f'/cx/core/email/smtp-advanced/{smtp_id}/disconnect', json={}, headers=WRITE)
    ctx = channel_integration.make_ctx(client.app.state.config, KEY,
                                       transports={'smtp': fake_connect})
    with sessions() as db:
        stale = platform.get_connection(db, smtp_id)
        outcome, code, _pid = channel_integration.send_via_connection(
            db, ctx, stale, to='customer@example.invalid', subject='Re: Help', body='Answer.')
        db.commit()
    assert (outcome, code) == ('failed', 'disconnected')
    assert len(sent) == 1  # transport never called while disconnected


def test_legacy_mailbox_check_uses_stored_password_when_editing(desk):
    """Platform gap: legacy mailbox Save is test-locked like SMTP
    Advanced; editing must be testable without re-typing the stored
    password (account_id + empty password = use the stored one)."""
    from test_core_mail import MAILBOX, FakeIMAP, FakeSMTP
    client, sessions, group_id = desk
    created = client.post('/cx/core/mail/accounts', json=MAILBOX, headers=WRITE)
    assert created.status_code in (200, 201), created.text
    account_id = created.json()['id']
    client.app.state.core_mail_connectors = (FakeSMTP(), FakeIMAP({}))
    checked = client.post('/cx/core/mail/accounts/check', headers=WRITE, json={
        **MAILBOX, 'account_id': account_id, 'password': None, 'smtp_password': None,
        'display_name': 'Renamed Support'})
    assert checked.status_code == 200, checked.text
    assert checked.json() == {'imap': 'ok', 'smtp': 'ok'}
    # Without account_id and without a password the check honestly fails.
    unchecked = client.post('/cx/core/mail/accounts/check', headers=WRITE, json={
        **MAILBOX, 'password': None, 'smtp_password': None})
    assert unchecked.json() != {'imap': 'ok', 'smtp': 'ok'}



def test_gapfix_final_legacy_mailbox_save_reruns_handshake_server_side(desk):
    """Minor remainder: the legacy mailbox test-lock was UI-only — the
    save endpoint accepted settings that never passed (or no longer
    pass) the connection check. Save now re-runs the handshake with
    these exact settings first and saves nothing on failure; editing
    with a blank password reuses the stored one, like the check."""
    import smtplib
    from test_core_mail import MAILBOX, FakeIMAP, FakeSMTP
    client, sessions, group_id = desk
    # Failing handshake: nothing is saved.
    client.app.state.core_mail_connectors = (FakeSMTP(fail='auth'), FakeIMAP({}))
    refused = client.post('/cx/core/mail/accounts', json=MAILBOX, headers=WRITE)
    assert refused.status_code == 422, refused.text
    assert 'test' in refused.text.lower()
    assert client.get('/cx/core/mail/accounts').json()['items'] == []
    # Passing handshake: saved.
    client.app.state.core_mail_connectors = (FakeSMTP(), FakeIMAP({}))
    created = client.post('/cx/core/mail/accounts', json=MAILBOX, headers=WRITE)
    assert created.status_code in (200, 201), created.text
    account_id = created.json()['id']
    # Edit that no longer handshakes (blank password = stored one, which
    # the fake now refuses): refused, stored settings unchanged.
    client.app.state.core_mail_connectors = (FakeSMTP(fail='auth'), FakeIMAP({}))
    refused_edit = client.put(f'/cx/core/mail/accounts/{account_id}', headers=WRITE,
                              json={**MAILBOX, 'password': None, 'display_name': 'Renamed'})
    assert refused_edit.status_code == 422, refused_edit.text
    assert client.get('/cx/core/mail/accounts').json()['items'][0]['display_name'] == 'Priyo Support'
    # Same edit with a passing handshake (stored password reused) saves.
    client.app.state.core_mail_connectors = (FakeSMTP(), FakeIMAP({}))
    saved_edit = client.put(f'/cx/core/mail/accounts/{account_id}', headers=WRITE,
                            json={**MAILBOX, 'password': None, 'display_name': 'Renamed'})
    assert saved_edit.status_code == 200, saved_edit.text
    assert saved_edit.json()['display_name'] == 'Renamed'
    assert smtplib.SMTPAuthenticationError is not None  # (fake failure mode used above)
