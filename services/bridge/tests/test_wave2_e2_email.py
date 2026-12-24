"""Wave 2 E2: SendGrid API + Custom SMTP (Advanced). Fake transports and a
local fake SMTP server only — no real account, key, or priyo.com send."""
import base64
import json
import socket
import threading

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from priyo_bridge.core import sendgrid as sg
from priyo_bridge.core import smtp_advanced as smtp_adv
from priyo_bridge.core.models import CoreTicket
from priyo_bridge.db import WorkspaceRecord

from priyo_bridge.core import auth as core_auth
from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()

API_KEY = 'SG.' + 'a' * 22 + '.' + 'b' * 43


@pytest.fixture
def admin(core):  # noqa: F811
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    return client, sessions


class FakeSendGrid:
    def __init__(self, status=202):
        self.status, self.calls = status, []

    def __call__(self, api_key, payload):
        self.calls.append((api_key, payload))
        return self.status, {'X-Message-Id': 'sg-msg-1.filterdrecv'}, ''


def _ec_keys():
    private = ec.generate_private_key(ec.SECP256R1())
    public_b64 = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    return private, public_b64


def _create_sendgrid(client, public_b64='', inbound=False):
    body = {'sender_email': 'support@priyo.example', 'sender_name': 'Priyo Support', 'group_id': 1,
            'api_key': API_KEY, 'domain': 'priyo.example', 'webhook_public_key': public_b64,
            'inbound_enabled': inbound}
    created = client.post('/cx/core/email/sendgrid', json=body, headers=WRITE)
    assert created.status_code == 201, created.text
    return created.json()


def _signed(private, events, timestamp='1700000000'):
    raw = json.dumps(events).encode()
    signature = base64.b64encode(private.sign(timestamp.encode() + raw, ec.ECDSA(hashes.SHA256()))).decode()
    headers = {'Content-Type': 'application/json',
               'X-Twilio-Email-Event-Webhook-Signature': signature,
               'X-Twilio-Email-Event-Webhook-Timestamp': timestamp}
    return raw, headers


# ------------------------------------------------------------------ SendGrid

def test_sendgrid_key_masked_vaulted_and_not_live_until_test_send(admin):
    client, sessions = admin
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client)
    assert conn['status'] == 'not_live' and conn['has_secret'] is True
    assert conn['secret_hint'] == '••••' + API_KEY[-4:]
    assert API_KEY not in json.dumps(conn)
    with sessions() as db:
        stored = db.get(WorkspaceRecord, conn['id']).data
        from priyo_bridge.core import channel_platform as platform
        audit = platform.audit_log(db, conn['id'])
        vault = db.get(WorkspaceRecord, 'cv-' + conn['id'][3:]).data
    assert stored['kind'] == 'sendgrid'  # E1 platform connection record
    assert API_KEY not in json.dumps(stored)  # vault only, encrypted
    assert API_KEY not in json.dumps(vault)
    assert any(a['action'] == 'created' for a in audit)

    sent = client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                       json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert sent.status_code == 200, sent.text
    assert sent.json()['delivery']['state'] == 'transport_accepted'  # not claimed delivered
    assert sent.json()['connection']['status'] == 'connected'
    api_key, payload = fake.calls[0]
    assert api_key == API_KEY
    assert payload['from'] == {'email': 'support@priyo.example', 'name': 'Priyo Support'}
    assert payload['personalizations'][0]['custom_args']['priyo_delivery_id']


def test_sendgrid_bad_key_rejected_with_scope_guidance(admin):
    client, _ = admin
    bad = client.post('/cx/core/email/sendgrid', headers=WRITE, json={
        'sender_email': 'support@priyo.example', 'group_id': 1, 'api_key': 'not-a-key'})
    assert bad.status_code == 422
    assert 'Mail Send' in bad.text
    assert client.get('/cx/core/email/sendgrid').json()['items'] == []


def test_sendgrid_domain_auth_spf_dkim_with_fix_guidance(admin):
    client, _ = admin
    conn = _create_sendgrid(client)
    records = {('priyo.example', 'TXT'): ['v=spf1 include:sendgrid.net ~all'],
               ('s1._domainkey.priyo.example', 'CNAME'): ['s1.domainkey.u123.wl.sendgrid.net'],
               ('s2._domainkey.priyo.example', 'CNAME'): []}
    client.app.state.sendgrid_dns = lambda name, kind: records.get((name, kind), [])
    result = client.get(f"/cx/core/email/sendgrid/{conn['id']}/domain-auth").json()
    by_name = {c['name']: c for c in result['checks']}
    assert by_name['SPF']['status'] == 'pass'
    assert by_name['DKIM (s1)']['status'] == 'pass'
    assert by_name['DKIM (s2)']['status'] == 'missing'
    assert 'CNAME' in by_name['DKIM (s2)']['fix']
    assert result['ok'] is False


def test_sendgrid_bounce_event_suppresses_and_signature_failure_rejected(admin):
    client, _ = admin
    private, public_b64 = _ec_keys()
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client, public_b64)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/send", headers=WRITE,
                json={'to': 'customer@priyo.example', 'subject': 'Re: help', 'body': 'Hello'})
    delivery_id = fake.calls[0][1]['personalizations'][0]['custom_args']['priyo_delivery_id']
    events = [{'email': 'customer@priyo.example', 'event': 'bounce', 'sg_event_id': 'evt-1',
               'sg_message_id': 'sg-msg-1.filterdrecv', 'priyo_delivery_id': delivery_id,
               'reason': '550 mailbox unavailable'}]

    raw, headers = _signed(private, events)
    bad = client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw,
                      headers={**headers, 'X-Twilio-Email-Event-Webhook-Signature':
                               base64.b64encode(b'bad-signature').decode()})
    assert bad.status_code == 401
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    assert listing['suppressions'] == []  # rejected event changed nothing

    ok = client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw, headers=headers)
    assert ok.json() == {'applied': 1, 'duplicates': 0}
    again = client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw, headers=headers)
    assert again.json() == {'applied': 0, 'duplicates': 1}  # idempotent

    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    assert listing['suppressions'][0]['email'] == 'customer@priyo.example'
    assert listing['suppressions'][0]['reason'] == 'bounced'
    assert listing['deliveries'][-1]['state'] == 'failed'

    calls_before = len(fake.calls)
    blocked = client.post(f"/cx/core/email/sendgrid/{conn['id']}/send", headers=WRITE,
                          json={'to': 'customer@priyo.example', 'subject': 'Again', 'body': 'Hello'})
    assert blocked.json()['delivery']['state'] == 'suppressed'
    assert len(fake.calls) == calls_before  # never sent to a suppressed address

    freed = client.post(
        f"/cx/core/email/sendgrid/{conn['id']}/suppressions/customer@priyo.example/unsuppress",
        json={}, headers=WRITE)
    assert freed.json()['removed'] == 1
    assert freed.json()['connection']['suppressions'] == []


def test_sendgrid_delivered_event_and_rotate_revoke(admin):
    client, _ = admin
    private, public_b64 = _ec_keys()
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, public_b64)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    raw, headers = _signed(private, [{'email': 'admin@priyo.example', 'event': 'delivered',
                                      'sg_event_id': 'evt-d1', 'sg_message_id': 'sg-msg-1.x'}])
    assert client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw, headers=headers).status_code == 200
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    assert listing['status'] == 'connected' and listing['deliveries'][-1]['state'] == 'delivered'

    rotated = client.post(f"/cx/core/email/sendgrid/{conn['id']}/rotate", headers=WRITE,
                          json={'api_key': 'SG.' + 'c' * 22 + '.' + 'd' * 43})
    assert rotated.json()['status'] == 'not_live'  # new key must pass a test again
    assert rotated.json()['secret_hint'].endswith('dddd')
    revoked = client.post(f"/cx/core/email/sendgrid/{conn['id']}/revoke", json={}, headers=WRITE)
    assert revoked.json()['has_secret'] is False and revoked.json()['status'] == 'not_live'


def test_sendgrid_inbound_parse_creates_ticket_and_gates_live(admin):
    client, sessions = admin
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, inbound=True)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    assert listing['status'] == 'not_live'  # inbound test still owed
    url = listing['inbound_webhook_url']
    path = url[url.index('/cx/hooks'):]
    boundary = '----priyo-test-boundary'
    parts = []
    for name, value in [('from', 'Customer <customer@priyo.example>'), ('to', 'support@priyo.example'),
                        ('subject', 'Need help'), ('text', 'My payment is stuck.'),
                        ('headers', 'Message-ID: <inbound-1@priyo.example>\r\n')]:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n')
    body = (''.join(parts) + f'--{boundary}--\r\n').encode()
    filed = client.post(path, content=body,
                        headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert filed.status_code == 200, filed.text
    assert filed.json()['filed'] is True
    with sessions() as db:
        ticket = db.scalar(select(CoreTicket).where(CoreTicket.title == 'Need help'))
        assert ticket is not None and ticket.channel == 'email'
    duplicate = client.post(path, content=body,
                            headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    assert duplicate.json() == {'filed': False, 'duplicate': True}
    assert client.get('/cx/core/email/sendgrid').json()['items'][0]['status'] == 'connected'
    assert client.post(path.rsplit('/', 1)[0] + '/wrong-token', content=body,
                       headers={'Content-Type': f'multipart/form-data; boundary={boundary}'}).status_code == 404


# ------------------------------------------------------------------ SMTP Advanced

class FakeSmtpServer(threading.Thread):
    """Minimal real SMTP server on localhost for handshake/send tests."""

    def __init__(self, password='smtp-secret-123'):
        super().__init__(daemon=True)
        self.password, self.messages, self.authenticated = password, [], []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def stop(self):
        self.sock.close()

    def _handle(self, conn):
        stream = conn.makefile('rb')
        def send(line):
            conn.sendall((line + '\r\n').encode())
        send('220 fake.local ESMTP')
        data_mode, buffer = False, []
        while True:
            line = stream.readline()
            if not line:
                break
            text = line.decode('utf-8', 'replace').rstrip('\r\n')
            if data_mode:
                if text == '.':
                    self.messages.append('\n'.join(buffer)); buffer = []; data_mode = False
                    send('250 queued')
                else:
                    buffer.append(text)
                continue
            upper = text.upper()
            if upper.startswith(('EHLO', 'HELO')):
                send('250-fake.local'); send('250 AUTH LOGIN')
            elif upper.startswith('AUTH LOGIN'):
                initial = text.split()[2] if len(text.split()) > 2 else ''
                if initial:
                    user = base64.b64decode(initial).decode()
                else:
                    send('334 VXNlcm5hbWU6')
                    user = base64.b64decode(stream.readline().strip()).decode()
                send('334 UGFzc3dvcmQ6')
                password = base64.b64decode(stream.readline().strip()).decode()
                if password == self.password:
                    self.authenticated.append(user); send('235 authenticated')
                else:
                    send('535 authentication failed')
            elif upper.startswith(('MAIL FROM', 'RCPT TO', 'RSET', 'NOOP')):
                send('250 ok')
            elif upper == 'DATA':
                data_mode = True; send('354 end with .')
            elif upper == 'QUIT':
                send('221 bye'); break
            else:
                send('250 ok')
        conn.close()


@pytest.fixture
def smtp_server():
    server = FakeSmtpServer()
    server.start()
    yield server
    server.stop()


def _smtp_body(server, **over):
    body = {'sender_email': 'support@priyo.example', 'sender_name': 'Priyo Support', 'group_id': 1,
            'host': '127.0.0.1', 'port': server.port, 'security': 'none',
            'username': 'support@priyo.example', 'password': 'smtp-secret-123'}
    return {**body, **over}


def test_smtp_test_before_save_real_handshake_and_nothing_saved_on_failure(admin, smtp_server):
    client, _ = admin
    ok = client.post('/cx/core/email/smtp-advanced/check', json=_smtp_body(smtp_server), headers=WRITE)
    assert ok.json()['ok'] is True, ok.text
    assert smtp_server.authenticated == ['support@priyo.example']
    assert client.get('/cx/core/email/smtp-advanced').json()['items'] == []  # check saves nothing

    wrong = client.post('/cx/core/email/smtp-advanced', json=_smtp_body(smtp_server, password='wrong'),
                        headers=WRITE)
    assert wrong.status_code == 422
    assert 'password' in json.dumps(wrong.json())
    assert client.get('/cx/core/email/smtp-advanced').json()['items'] == []  # failed test: not saved


def test_smtp_create_masked_not_live_until_test_send_then_live(admin, smtp_server):
    client, sessions = admin
    created = client.post('/cx/core/email/smtp-advanced', json=_smtp_body(smtp_server), headers=WRITE)
    assert created.status_code == 201, created.text
    conn = created.json()
    assert conn['kind'] == 'smtp' and conn['status'] == 'not_live'
    assert conn['secret_hint'] == '••••-123'
    assert 'smtp-secret-123' not in json.dumps(conn)
    with sessions() as db:
        assert 'smtp-secret-123' not in json.dumps(db.get(WorkspaceRecord, conn['id']).data)

    sent = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                       json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert sent.json()['delivery']['state'] == 'transport_accepted'
    assert sent.json()['connection']['status'] == 'connected'
    assert any('Priyo Helpdesk test email' in m for m in smtp_server.messages)


def test_smtp_field_errors_plain_language(admin, smtp_server):
    client, _ = admin
    clear = client.post('/cx/core/email/smtp-advanced/check', headers=WRITE,
                        json=_smtp_body(smtp_server, host='smtp.priyo.example'))
    assert clear.json()['ok'] is False
    assert 'plain text' in clear.json()['field_errors']['security']
    mismatch = smtp_adv.test_connection(smtp_adv.SmtpIn(
        sender_email='support@priyo.example', group_id=1, host='smtp.priyo.example',
        port=587, security='ssl', username='u', password='p'))
    assert '465' in mismatch['field_errors']['port']
    refused = client.post('/cx/core/email/smtp-advanced/check', headers=WRITE,
                          json=_smtp_body(smtp_server, port=1))
    assert refused.json()['ok'] is False and 'host' in refused.json()['field_errors']


def test_smtp_health_retry_rotate_revoke_disconnect(admin, smtp_server):
    client, _ = admin
    conn = client.post('/cx/core/email/smtp-advanced', json=_smtp_body(smtp_server), headers=WRITE).json()
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    # Rotate is test-before-save (gap-fix F1): a wrong password is refused
    # and nothing is saved, so the connection stays live on the old one.
    rotated = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/rotate",
                          json={'password': 'wrong-now'}, headers=WRITE)
    assert rotated.status_code == 422
    assert client.get('/cx/core/email/smtp-advanced').json()['items'][0]['status'] == 'connected'
    # Break auth at the server instead: a failed test send records
    # health/last-error/retry backoff on the card.
    smtp_server.password = 'changed-elsewhere'
    failed = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                         json={'to': 'admin@priyo.example'}, headers=WRITE)
    card = failed.json()['connection']
    # Still live on the old password, but degraded with the plain error.
    assert card['status'] == 'degraded' and card['health'] == 'degraded'
    assert 'refused the sign-in' in card['last_error']
    assert card['retry']['count'] == 1 and card['retry']['next_retry_at']
    # Rotate the new server password in (tested before save), then retry.
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/rotate",
                json={'password': 'changed-elsewhere'}, headers=WRITE)
    retried = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/retry-test",
                          json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert retried.json()['connection']['status'] == 'connected'
    assert retried.json()['connection']['retry'] == {'count': 0, 'next_retry_at': None}
    gone = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/disconnect", json={}, headers=WRITE)
    assert gone.json()['status'] == 'disconnected'
    back = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/reconnect", json={}, headers=WRITE)
    assert back.json()['status'] == 'not_live'  # must retest
    revoked = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/revoke", json={}, headers=WRITE)
    assert revoked.json()['has_secret'] is False


# ------------------------------------------------------------------ gap-fix F1 (tester repros)

def test_sendgrid_disconnect_stops_sending_and_rotate_stays_disconnected(admin):
    """Tester FAIL: test-send after disconnect still called the transport;
    rotating while disconnected silently un-disconnected."""
    client, _ = admin
    fake = FakeSendGrid()
    client.app.state.sendgrid_transport = fake
    conn = _create_sendgrid(client)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert client.get('/cx/core/email/sendgrid').json()['items'][0]['status'] == 'connected'
    gone = client.post(f"/cx/core/email/sendgrid/{conn['id']}/disconnect", json={}, headers=WRITE)
    assert gone.json()['status'] == 'disconnected'
    calls = len(fake.calls)
    refused = client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                          json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert refused.status_code == 409, refused.text
    assert 'disconnected' in refused.text.lower()
    refused_send = client.post(f"/cx/core/email/sendgrid/{conn['id']}/send", headers=WRITE,
                               json={'to': 'customer@priyo.example', 'subject': 'Hi', 'body': 'Hello'})
    assert refused_send.status_code == 409
    assert len(fake.calls) == calls  # transport never called while disconnected
    # Rotate while disconnected: new key stored, still disconnected/not-live.
    rotated = client.post(f"/cx/core/email/sendgrid/{conn['id']}/rotate", headers=WRITE,
                          json={'api_key': 'SG.' + 'c' * 22 + '.' + 'd' * 43})
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()['status'] == 'disconnected'
    assert client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                       json={'to': 'admin@priyo.example'}, headers=WRITE).status_code == 409
    assert len(fake.calls) == calls
    # Explicit reconnect + test is the only way back to live.
    back = client.post(f"/cx/core/email/sendgrid/{conn['id']}/reconnect", json={}, headers=WRITE)
    assert back.json()['status'] == 'not_live'
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert client.get('/cx/core/email/sendgrid').json()['items'][0]['status'] == 'connected'


def test_sendgrid_event_state_is_monotonic(admin):
    """Tester: signed delivered then out-of-order processed regressed the
    delivery to transport_accepted. Terminal states never regress."""
    client, _ = admin
    private, public_b64 = _ec_keys()
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, public_b64)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)

    def event(kind, event_id):
        raw, headers = _signed(private, [{'email': 'admin@priyo.example', 'event': kind,
                                          'sg_event_id': event_id, 'sg_message_id': 'sg-msg-1.x'}])
        return client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw, headers=headers)

    def state():
        return client.get('/cx/core/email/sendgrid').json()['items'][0]['deliveries'][-1]['state']

    assert event('delivered', 'evt-m1').status_code == 200
    assert state() == 'delivered'
    assert event('processed', 'evt-m2').status_code == 200
    assert state() == 'delivered'  # no regression to transport_accepted
    assert event('deferred', 'evt-m3').status_code == 200
    assert state() == 'delivered'


def test_sendgrid_failed_delivery_cannot_become_delivered(admin):
    client, _ = admin
    private, public_b64 = _ec_keys()
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, public_b64)
    client.post(f"/cx/core/email/sendgrid/{conn['id']}/send", headers=WRITE,
                json={'to': 'customer@priyo.example', 'subject': 'Re: help', 'body': 'Hello'})

    def event(kind, event_id):
        raw, headers = _signed(private, [{'email': 'customer@priyo.example', 'event': kind,
                                          'sg_event_id': event_id, 'sg_message_id': 'sg-msg-1.x',
                                          'reason': '550 gone'}])
        return client.post(f"/cx/hooks/sendgrid/{conn['id']}/events", content=raw, headers=headers)

    assert event('bounce', 'evt-f1').status_code == 200
    assert event('delivered', 'evt-f2').status_code == 200
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    assert listing['deliveries'][-1]['state'] == 'failed'  # terminal stays terminal
    assert listing['suppressions'][0]['email'] == 'customer@priyo.example'


def test_sendgrid_inbound_parse_threads_on_reply_headers(admin):
    """Tester: Inbound Parse ignored In-Reply-To/References, so a reply
    opened a second ticket."""
    client, sessions = admin
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, inbound=True)
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    path = listing['inbound_webhook_url'][listing['inbound_webhook_url'].index('/cx/hooks'):]

    def inbound(subject, message_id, extra_headers=''):
        fields = {'from': 'Customer <customer@priyo.example>', 'to': 'support@priyo.example',
                  'subject': subject, 'text': 'Body of ' + subject,
                  'headers': f'Message-ID: {message_id}\r\n{extra_headers}'}
        return client.post(path, json=fields)

    first = inbound('Payment stuck', '<thread-1@priyo.example>')
    assert first.json()['filed'] is True
    reply = inbound('Re: Payment stuck', '<thread-2@priyo.example>',
                    'In-Reply-To: <thread-1@priyo.example>\r\n'
                    'References: <thread-1@priyo.example>\r\n')
    assert reply.json()['filed'] is True
    assert reply.json()['ticket_id'] == first.json()['ticket_id']  # same ticket
    with sessions() as db:
        tickets = list(db.scalars(select(CoreTicket)))
        assert len(tickets) == 1
        from priyo_bridge.core.models import CoreMessage
        messages = list(db.scalars(select(CoreMessage).order_by(CoreMessage.id)))
        assert [m.subject for m in messages] == ['Payment stuck', 'Re: Payment stuck']
        assert messages[-1].in_reply_to == '<thread-1@priyo.example>'


def test_smtp_disconnect_stops_sending(admin, smtp_server):
    """Tester FAIL: test-send after disconnect actually sent."""
    client, _ = admin
    conn = client.post('/cx/core/email/smtp-advanced', json=_smtp_body(smtp_server), headers=WRITE).json()
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert client.get('/cx/core/email/smtp-advanced').json()['items'][0]['status'] == 'connected'
    gone = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/disconnect", json={}, headers=WRITE)
    assert gone.json()['status'] == 'disconnected'
    sent_before = len(smtp_server.messages)
    refused = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                          json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert refused.status_code == 409, refused.text
    assert 'disconnected' in refused.text.lower()
    refused_retry = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/retry-test",
                                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert refused_retry.status_code == 409
    assert len(smtp_server.messages) == sent_before  # nothing sent


def test_smtp_rotate_tests_new_password_before_save(admin, smtp_server):
    """Tester FAIL: rotate to a wrong password saved it (200); only the
    next test-send failed. Rotate must test first and save nothing on
    failure, and must never silently un-disconnect."""
    client, _ = admin
    conn = client.post('/cx/core/email/smtp-advanced', json=_smtp_body(smtp_server), headers=WRITE).json()
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert client.get('/cx/core/email/smtp-advanced').json()['items'][0]['status'] == 'connected'
    wrong = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/rotate",
                        json={'password': 'wrong-now'}, headers=WRITE)
    assert wrong.status_code == 422, wrong.text
    assert 'password' in json.dumps(wrong.json())
    card = client.get('/cx/core/email/smtp-advanced').json()['items'][0]
    assert card['status'] == 'connected'  # nothing saved, old password still live
    assert card['secret_hint'] == '••••-123'
    # The old password still sends.
    still = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                        json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert still.json()['delivery']['state'] == 'transport_accepted'
    # Rotate with the correct (new) password: saved, back to not-live.
    smtp_server.password = 'new-secret-456'
    rotated = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/rotate",
                          json={'password': 'new-secret-456'}, headers=WRITE)
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()['status'] == 'not_live'
    assert rotated.json()['secret_hint'] == '••••-456'
    # Rotate while disconnected stays disconnected until reconnect + test.
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/disconnect", json={}, headers=WRITE)
    smtp_server.password = 'third-secret-789'
    rotated = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/rotate",
                          json={'password': 'third-secret-789'}, headers=WRITE)
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()['status'] == 'disconnected'
    sent_before = len(smtp_server.messages)
    assert client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                       json={'to': 'admin@priyo.example'}, headers=WRITE).status_code == 409
    assert len(smtp_server.messages) == sent_before
    back = client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/reconnect", json={}, headers=WRITE)
    assert back.json()['status'] == 'not_live'
    client.post(f"/cx/core/email/smtp-advanced/{conn['id']}/test-send",
                json={'to': 'admin@priyo.example'}, headers=WRITE)
    assert client.get('/cx/core/email/smtp-advanced').json()['items'][0]['status'] == 'connected'


# ------------------------------------------------------------------ gap-fix final (sibling audit)

@pytest.mark.parametrize('payload', [[1], 'x', 123, {'from': ['a@priyo.example']},
                                     {'from': 'a@priyo.example', 'subject': ['x']},
                                     {'from': 'a@priyo.example', 'headers': ['x']}])
def test_gapfix_final_malformed_sendgrid_inbound_is_not_500(admin, payload):
    """Sibling audit: a JSON (non-multipart) inbound post whose shape is
    not an object of strings crashed on ``fields.get`` / parseaddr (500)."""
    client, sessions = admin
    client.app.state.sendgrid_transport = FakeSendGrid()
    conn = _create_sendgrid(client, inbound=True)
    listing = client.get('/cx/core/email/sendgrid').json()['items'][0]
    path = listing['inbound_webhook_url'][listing['inbound_webhook_url'].index('/cx/hooks'):]
    response = client.post(path, json=payload)
    assert response.status_code in (400, 422), response.text
    with sessions() as db:
        assert list(db.scalars(select(CoreTicket))) == []


def test_gapfix_final_malformed_sendgrid_events_are_not_500(admin):
    """Sibling audit: signed event batches with non-object items are
    skipped/plainly refused, never a 500, and change nothing."""
    client, sessions = admin
    client.app.state.sendgrid_transport = FakeSendGrid()
    private, public_b64 = _ec_keys()
    conn = _create_sendgrid(client, public_b64=public_b64)
    for events in ([1, 'x', None], [{'event': ['delivered']}], {'event': 'delivered'}, 'x'):
        raw, headers = _signed(private, events)
        response = client.post(f"/cx/hooks/sendgrid/{conn['id']}/events",
                               content=raw, headers=headers)
        assert response.status_code in (200, 400, 422), response.text
