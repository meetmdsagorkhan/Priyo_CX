"""Wave 2 E1: channel platform + Google/Microsoft OAuth email + forwarding.

Everything runs on fake transports — no real Google/Microsoft call, no
real account. Covers the coordinator's live-test list: connect state
machine, inbound -> ticket, outbound reply -> fake send recorded,
disconnect revokes + stops flow, reconnect restores, webhook signature
failure rejected, duplicate webhook idempotent, dead-letter + replay.
"""
import base64
import hashlib
import hmac
import json

import pytest
from sqlalchemy import select

from priyo_bridge.core import channel_platform as platform
from priyo_bridge.core import email_oauth
from priyo_bridge.core.models import CoreGroup, CoreMessage, CoreTicket
from priyo_bridge.db import WorkspaceRecord
from test_core_accounts import ORIGIN, WRITE, _activate, _admin, _login, core  # noqa: F401
from priyo_bridge.core import auth as core_auth


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    # Like the WhatsApp/Messenger files: login attempts are process-wide,
    # so a long run must not rate-limit later tests' sign-ins (flaky
    # setup failures seen in the gap-fix final run).
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()

BASE = '/cx/core/channel-platform'


@pytest.fixture
def desk(core):  # noqa: F811
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    google = email_oauth.FakeGoogleTransport()
    microsoft = email_oauth.FakeMicrosoftTransport()
    forwarding = email_oauth.FakeForwardingTransport()
    client.app.state.channel_transports = {'google': google, 'microsoft': microsoft, 'forwarding': forwarding}
    # Configured like a real deployment: Pub/Sub topic + forwarding domain
    # set. Unconfigured states are tested explicitly below (gap-fix F1).
    client.app.state.config.google_pubsub_topic = 'projects/test/topics/helpdesk'
    client.app.state.config.channel_forwarding_domain = 'inbound.example.invalid'
    with sessions() as db:
        group_id = db.scalar(select(CoreGroup.id))
    return client, sessions, group_id, google, microsoft, forwarding


def _connect_oauth(client, kind, group_id, connection_id=None):
    body = {'group_id': group_id}
    if connection_id:
        body['connection_id'] = connection_id
    started = client.post('%s/oauth/%s/start' % (BASE, kind), json=body, headers=WRITE)
    assert started.status_code == 200, started.text
    auth_url = started.json()['auth_url']
    assert 'code_challenge=' in auth_url and 'state=' in auth_url
    state = auth_url.split('state=')[1].split('&')[0]
    callback = client.get('/cx/channel-platform/oauth/%s/callback' % kind,
                          params={'code': 'fake-code', 'state': state}, follow_redirects=False)
    assert callback.status_code == 303, callback.text
    assert 'connected=' in callback.headers['location'], callback.headers['location']
    return callback.headers['location'].split('connected=')[1]


def _card(client, connection_id):
    items = client.get(BASE).json()['items']
    return next(c for c in items if c['id'] == connection_id)


def _tickets(sessions):
    with sessions() as db:
        return [(t.id, t.title) for t in db.scalars(select(CoreTicket).order_by(CoreTicket.id))]


def test_google_connect_test_live_inbound_ticket_reply_disconnect_reconnect(desk):
    client, sessions, group_id, google, _, _ = desk
    google.seed(subject='Card declined', body='My card was declined.')
    connection_id = _connect_oauth(client, 'google', group_id)
    card = _card(client, connection_id)
    assert card['kind'] == 'google' and card['identity'] == 'support@example.invalid'
    assert card['status'] == 'not_live' and card['live'] is False  # honest until tests pass
    assert 'fake-google' not in json.dumps(card)  # tokens never rendered back
    with sessions() as db:  # vault holds ciphertext only
        blob = db.scalar(select(WorkspaceRecord).where(WorkspaceRecord.kind == platform.VAULT)).data['blob']
        assert 'fake-google-refresh' not in blob
        assert platform.vault_read(db, 'k' * 40, connection_id)['refresh_token'] == 'fake-google-refresh'

    # Outbound test to me; the self-send lands back and sync files it as the inbound test.
    tested = client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert tested.status_code == 200, tested.text
    card = _card(client, connection_id)
    assert card['test']['outbound'] is True and card['test']['inbound'] is True
    assert card['status'] == 'connected' and card['health'] == 'ok'
    assert google.sent and 'Priyo Helpdesk test' in google.sent[-1]['raw']

    # Inbound customer mail via Pub/Sub push (JWT verified) -> ticket, deduped on Message-ID.
    google.seed(subject='Refund please', body='Where is my refund?', message_id='<refund@example.invalid>')
    audience = ORIGIN + '/cx/channel-platform/hooks/google-pubsub'
    envelope = {'message': {'data': base64.b64encode(json.dumps(
        {'emailAddress': google.identity, 'historyId': str(google.history_id)}).encode()).decode(),
        'messageId': 'pubsub-1'}}
    headers = {'Authorization': 'Bearer ' + google.sign_jwt(audience)}
    pushed = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope, headers=headers)
    assert pushed.status_code == 200, pushed.text
    titles = [title for _, title in _tickets(sessions)]
    assert 'Refund please' in titles and 'Card declined' not in titles  # pre-connect mail not imported
    # Duplicate push: idempotent, no second ticket.
    again = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope, headers=headers)
    assert again.json().get('duplicate') is True
    assert [t for _, t in _tickets(sessions)].count('Refund please') == 1
    # Bad JWT rejected.
    bad = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope,
                      headers={'Authorization': 'Bearer not-a-jwt'})
    assert bad.status_code == 401

    # Outbound reply recorded on the fake transport with threading headers.
    reply = client.post('%s/%s/reply' % (BASE, connection_id), headers=WRITE, json={
        'to': 'customer@example.invalid', 'subject': 'Re: Refund please', 'body': 'On its way.',
        'in_reply_to': '<refund@example.invalid>', 'references': '<refund@example.invalid>'})
    assert reply.status_code == 200, reply.text
    assert 'In-Reply-To: <refund@example.invalid>' in google.sent[-1]['raw']
    log = client.get('%s/%s/delivery-log' % (BASE, connection_id)).json()
    assert any(d['direction'] == 'outbound' for d in log['items'])
    assert any(a['action'] == 'connect' for a in log['audit'])
    assert any(a['action'] == 'test' for a in log['audit'])

    # Disconnect revokes, stops watch, drops vault, stops flow.
    gone = client.post('%s/%s/disconnect' % (BASE, connection_id), json={}, headers=WRITE)
    assert gone.json()['status'] == 'disconnected'
    assert google.revoked is True and google.watching is False
    with sessions() as db:
        assert platform.vault_read(db, 'k' * 40, connection_id) is None
    refused = client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert refused.status_code == 422
    google.seed(subject='After disconnect', body='hello')
    envelope['message']['messageId'] = 'pubsub-2'
    envelope['message']['data'] = base64.b64encode(json.dumps(
        {'emailAddress': google.identity, 'historyId': str(google.history_id)}).encode()).decode()
    client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope, headers=headers)
    assert 'After disconnect' not in [t for _, t in _tickets(sessions)]

    # Reconnect restores the same connection; tests must pass again to go live.
    reconnected = client.post('%s/%s/reconnect' % (BASE, connection_id), json={}, headers=WRITE)
    assert reconnected.status_code == 200 and 'auth_url' in reconnected.json()
    state = reconnected.json()['auth_url'].split('state=')[1].split('&')[0]
    callback = client.get('/cx/channel-platform/oauth/google/callback',
                          params={'code': 'fake-code', 'state': state}, follow_redirects=False)
    assert 'connected=' + connection_id in callback.headers['location']
    assert _card(client, connection_id)['status'] == 'not_live'
    client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert _card(client, connection_id)['status'] == 'connected'


def test_microsoft_connect_notifications_and_disconnect(desk):
    client, sessions, group_id, _, microsoft, _ = desk
    connection_id = _connect_oauth(client, 'microsoft', group_id)
    card = _card(client, connection_id)
    assert card['identity'] == 'support@outlook.example.invalid' and card['status'] == 'not_live'
    assert microsoft.subscriptions  # change notification subscription created

    # Validation handshake echoes the token.
    echo = client.post('/cx/channel-platform/hooks/microsoft/%s' % connection_id,
                       params={'validationToken': 'validate-me'}, json={})
    assert echo.text == 'validate-me'

    client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert _card(client, connection_id)['status'] == 'connected'
    assert microsoft.sent

    microsoft.seed(subject='Outlook question', body='How do I…?', message_id='<ms1@example.invalid>')
    with sessions() as db:
        client_state = platform.vault_read(db, 'k' * 40, connection_id)['client_state']
    note = {'value': [{'subscriptionId': list(microsoft.subscriptions)[0], 'clientState': client_state,
                       'changeType': 'created', 'resourceData': {'id': 'm-new'}}]}
    pushed = client.post('/cx/channel-platform/hooks/microsoft/%s' % connection_id, json=note)
    assert pushed.status_code == 200, pushed.text
    assert 'Outlook question' in [t for _, t in _tickets(sessions)]
    duplicate = client.post('/cx/channel-platform/hooks/microsoft/%s' % connection_id, json=note)
    assert duplicate.json().get('duplicate') is True
    forged = {'value': [{**note['value'][0], 'clientState': 'wrong',
                         'resourceData': {'id': 'm-other'}}]}
    assert client.post('/cx/channel-platform/hooks/microsoft/%s' % connection_id, json=forged).status_code == 401

    client.post('%s/%s/disconnect' % (BASE, connection_id), json={}, headers=WRITE)
    assert microsoft.subscriptions == {}  # unsubscribed
    assert _card(client, connection_id)['status'] == 'disconnected'


def test_forwarding_address_verification_ticket_and_signature(desk):
    client, sessions, group_id, _, _, forwarding = desk
    created = client.post(BASE + '/forwarding', headers=WRITE,
                          json={'group_id': group_id, 'from_address': 'help@example.invalid'})
    assert created.status_code == 201, created.text
    card, secret = created.json(), created.json()['signing_secret']
    assert card['meta']['forwarding_address'].startswith('helpdesk+')
    assert 'SPF' in card['meta']['guidance']
    assert secret not in json.dumps(_card(client, card['id']))  # shown once only

    verified = client.post('%s/%s/verify' % (BASE, card['id']), json={}, headers=WRITE).json()
    payload = {'from': 'admin@example.invalid', 'subject': 'Priyo verification ' + verified['code'],
               'body': 'checking', 'message_id': '<verify@example.invalid>'}
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    hook = '/cx/channel-platform/hooks/forwarding/' + card['id']
    assert client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                    'X-Priyo-Signature': 'sha256=wrong'}).status_code == 401
    ok = client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                  'X-Priyo-Signature': signature})
    assert ok.status_code == 200, ok.text
    assert 'Forwarding verification' in [t for _, t in _tickets(sessions)]
    assert _card(client, card['id'])['test']['inbound'] is True
    duplicate = client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                         'X-Priyo-Signature': signature})
    assert duplicate.json().get('duplicate') is True

    client.post('%s/%s/test' % (BASE, card['id']), json={}, headers=WRITE)
    assert forwarding.sent and _card(client, card['id'])['status'] == 'connected'

    client.post('%s/%s/disconnect' % (BASE, card['id']), json={}, headers=WRITE)
    payload['message_id'] = '<after@example.invalid>'
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    stopped = client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                       'X-Priyo-Signature': signature})
    assert stopped.json().get('ignored') == 'disconnected'


def test_webhook_gateway_retry_dead_letter_and_replay(desk):
    client, sessions, group_id, *_ = desk
    created = client.post(BASE + '/forwarding', headers=WRITE, json={'group_id': group_id}).json()
    attempts = {'count': 0}

    def flaky(db, conn, payload, ctx):
        attempts['count'] += 1
        if attempts['count'] < 99:
            raise RuntimeError('boom')
        return {'ok': True}
    original = platform.PROVIDERS['forwarding']
    platform.register_provider(platform.Provider('forwarding', verify=lambda *a: True, handle=flaky))
    try:
        with sessions() as db:
            ctx = platform.PlatformContext(master_key='k' * 40)
            result = platform.receive_webhook(db, ctx, 'forwarding', created['id'], b'{}', {}, 'evt-1', payload={})
            event_id = result['event_id']
            for _ in range(platform.MAX_ATTEMPTS):
                result = platform.process_event(db, ctx, event_id)
            assert result['state'] == 'dead'
            assert platform.dead_letters(db)[0]['id'] == event_id
            attempts['count'] = 99
            replayed = platform.replay(db, ctx, event_id, actor_id=1)
            assert replayed['state'] == 'done'
            assert platform.dead_letters(db) == []
    finally:
        platform.register_provider(original)


def test_dns_auth_checks_with_injected_resolver(desk):
    client, sessions, group_id, *_ = desk
    records = {'example.invalid': ['v=spf1 include:_spf.google.com -all'],
               '_dmarc.example.invalid': ['v=DMARC1; p=none; rua=mailto:dmarc@example.invalid'],
               'google._domainkey.example.invalid': ['v=DKIM1; k=rsa; p=abc']}
    client.app.state.channel_dns_resolver = lambda name: records.get(name, [])
    created = client.post(BASE + '/forwarding', headers=WRITE,
                          json={'group_id': group_id, 'from_address': 'help@example.invalid'}).json()
    dns = client.get('%s/%s/dns' % (BASE, created['id'])).json()
    assert dns['spf']['status'] == 'ok' and dns['dkim']['status'] == 'ok'
    assert dns['dmarc']['status'] == 'weak' and 'quarantine' in dns['dmarc']['fix']
    missing = email_oauth.check_domain_auth('help@nowhere.example.invalid', lambda name: [])
    assert all(missing[k]['status'] == 'missing' and missing[k]['fix'] for k in ('spf', 'dkim', 'dmarc'))


def test_oauth_not_configured_is_plain_and_watch_renewal(desk):
    client, sessions, group_id, google, *_ = desk
    client.app.state.channel_transports = {}
    started = client.post(BASE + '/oauth/google/start', json={'group_id': group_id}, headers=WRITE)
    assert started.status_code == 422
    assert 'not set up' in started.text and 'BRIDGE_GOOGLE_OAUTH_CLIENT_ID' in started.text

    client.app.state.channel_transports = {'google': google}
    connection_id = _connect_oauth(client, 'google', group_id)
    with sessions() as db:  # force the watch near expiry, then renew
        conn = platform.get_connection(db, connection_id)
        conn['meta']['watch_expiration'] = '2026-01-01T00:00:00Z'
        platform.save_connection(db, conn)
        db.commit()
    renewed = client.post(BASE + '/maintenance/renew', json={}, headers=WRITE)
    assert connection_id in renewed.json()['renewed']
    assert _card(client, connection_id)['meta']['watch_expiration'] != '2026-01-01T00:00:00Z'


def test_only_admins_and_no_secret_in_cards(desk):
    client, sessions, group_id, *_ = desk
    assert client.get(BASE).status_code == 200
    client.post('/cx/auth/logout', json={}, headers=WRITE)
    assert client.get(BASE).status_code in (401, 403)
    with sessions() as db:
        assert db.scalar(select(CoreMessage.id)) is None  # nothing filed by the checks above


# ------------------------------------------------------------------ gap-fix F1 (tester repros)

def test_microsoft_empty_or_wrong_subscription_notification_rejected(desk):
    """Tester FAIL: {"value": []} bypassed clientState (vacuous all()) and
    filed mail; a wrong subscriptionId was also accepted."""
    client, sessions, group_id, _, microsoft, _ = desk
    connection_id = _connect_oauth(client, 'microsoft', group_id)
    client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert _card(client, connection_id)['status'] == 'connected'
    microsoft.seed(subject='Should not file', body='x', message_id='<evil@example.invalid>')
    hook = '/cx/channel-platform/hooks/microsoft/' + connection_id
    empty = client.post(hook, json={'value': []})
    assert empty.status_code == 401, empty.text
    assert 'Should not file' not in [t for _, t in _tickets(sessions)]
    with sessions() as db:
        client_state = platform.vault_read(db, 'k' * 40, connection_id)['client_state']
    wrong_sub = {'value': [{'subscriptionId': 'someone-elses-subscription',
                            'clientState': client_state, 'changeType': 'created',
                            'resourceData': {'id': 'm-evil'}}]}
    assert client.post(hook, json=wrong_sub).status_code == 401
    assert 'Should not file' not in [t for _, t in _tickets(sessions)]
    no_state = {'value': [{'subscriptionId': list(microsoft.subscriptions)[0],
                           'changeType': 'created', 'resourceData': {'id': 'm-evil2'}}]}
    assert client.post(hook, json=no_state).status_code == 401
    assert 'Should not file' not in [t for _, t in _tickets(sessions)]


def test_microsoft_reply_threading_headers_are_graph_valid(desk):
    """Graph internetMessageHeaders must be x- custom headers; a bare
    In-Reply-To/References header is rejected/ignored by real Graph."""
    client, sessions, group_id, _, microsoft, _ = desk
    connection_id = _connect_oauth(client, 'microsoft', group_id)
    reply = client.post('%s/%s/reply' % (BASE, connection_id), headers=WRITE, json={
        'to': 'customer@example.invalid', 'subject': 'Re: Help', 'body': 'Answer.',
        'in_reply_to': '<orig@example.invalid>',
        'references': '<root@example.invalid> <orig@example.invalid>'})
    assert reply.status_code == 200, reply.text
    headers = microsoft.sent[-1].get('internetMessageHeaders') or []
    names = [h['name'] for h in headers]
    assert 'In-Reply-To' not in names and 'References' not in names
    assert all(name.lower().startswith('x-') for name in names), names
    values = ' '.join(h['value'] for h in headers)
    assert '<orig@example.invalid>' in values  # threading ids still carried, validly


def test_microsoft_delta_follows_next_link_pagination():
    """A large delta page must not be skipped: @odata.nextLink is followed
    until @odata.deltaLink."""
    pages = {
        'https://graph.example/delta': {
            'value': [{'id': '1', 'internetMessageId': '<1@x>', 'subject': 'One',
                       'sender': {'emailAddress': {'address': 'a@x'}}, 'bodyPreview': 'a',
                       'conversationId': 'c1'}],
            '@odata.nextLink': 'https://graph.example/delta?page=2'},
        'https://graph.example/delta?page=2': {
            'value': [{'id': '2', 'internetMessageId': '<2@x>', 'subject': 'Two',
                       'sender': {'emailAddress': {'address': 'b@x'}}, 'bodyPreview': 'b',
                       'conversationId': 'c2'}],
            '@odata.deltaLink': 'https://graph.example/delta?token=done'},
    }
    transport = email_oauth.MicrosoftTransport()
    transport.request = lambda method, url, **kw: pages[url]
    result = transport.delta('access', 'https://graph.example/delta')
    assert [m['subject'] for m in result['messages']] == ['One', 'Two']
    assert result['delta_link'] == 'https://graph.example/delta?token=done'


def test_google_not_live_while_pubsub_watch_not_configured(desk):
    """Tester PARTIAL: with no Pub/Sub topic, one test send flipped the
    card to connected/live while watch_status stayed not_configured."""
    client, sessions, group_id, google, _, _ = desk
    client.app.state.config.google_pubsub_topic = ''
    connection_id = _connect_oauth(client, 'google', group_id)
    card = _card(client, connection_id)
    assert card['status'] == 'not_live' and card['live'] is False
    assert card['meta'].get('watch_status') == 'not_configured'
    assert card['last_error']['code'] == 'watch_not_configured'
    assert 'BRIDGE_GOOGLE_PUBSUB_TOPIC' in card['last_error']['fix']
    assert google.watching is False  # no watch was faked
    tested = client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert tested.status_code == 200, tested.text
    card = _card(client, connection_id)
    assert card['test']['outbound'] is True  # the send itself worked…
    assert card['status'] == 'not_live' and card['live'] is False  # …but not live
    assert card['health'] == 'degraded'
    assert card['last_error']['code'] == 'watch_not_configured'
    assert 'test_code' not in card['meta']  # secret hygiene: never on the card
    # Renewal must not invent a topic either.
    renewed = client.post(BASE + '/maintenance/renew', json={}, headers=WRITE)
    assert connection_id not in renewed.json()['renewed']
    assert google.watching is False
    assert _card(client, connection_id)['status'] == 'not_live'


def test_forwarding_unconfigured_domain_is_honest_not_faked(desk):
    """Tester PARTIAL: unconfigured domain returned a fake
    inbound.example.invalid address presented as real."""
    client, sessions, group_id, *_ = desk
    client.app.state.config.channel_forwarding_domain = ''
    listing = client.get(BASE).json()
    assert not listing['forwarding_domain']
    assert listing['forwarding_configured'] is False
    assert 'BRIDGE_CHANNEL_FORWARDING_DOMAIN' in listing['forwarding_fix']
    created = client.post(BASE + '/forwarding', headers=WRITE, json={'group_id': group_id})
    assert created.status_code == 422, created.text
    assert 'BRIDGE_CHANNEL_FORWARDING_DOMAIN' in created.text
    assert 'not set up' in created.text
    assert 'inbound.example.invalid' not in created.text
    assert client.get(BASE).json()['items'] == []  # nothing created


def test_forwarding_verification_clears_pending_and_code_from_card(desk):
    client, sessions, group_id, _, _, forwarding = desk
    created = client.post(BASE + '/forwarding', headers=WRITE,
                          json={'group_id': group_id, 'from_address': 'help@example.invalid'}).json()
    verified = client.post('%s/%s/verify' % (BASE, created['id']), json={}, headers=WRITE).json()
    card = _card(client, created['id'])
    assert 'test_code' not in card['meta'] and 'verification_pending' not in card['meta']
    payload = {'from': 'admin@example.invalid', 'subject': 'Priyo verification ' + verified['code'],
               'body': 'checking', 'message_id': '<verify2@example.invalid>'}
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(created['signing_secret'].encode(), raw, hashlib.sha256).hexdigest()
    hook = '/cx/channel-platform/hooks/forwarding/' + created['id']
    assert client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                    'X-Priyo-Signature': signature}).status_code == 200
    card = _card(client, created['id'])
    assert 'test_code' not in card['meta'] and 'verification_pending' not in card['meta']
    with sessions() as db:  # pending flag cleared internally too, not just hidden
        meta = platform.get_connection(db, created['id'])['meta']
        assert not meta.get('verification_pending')
    # A later message carrying the same code is the test return, not a
    # second verification ticket.
    payload['message_id'] = '<verify3@example.invalid>'
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(created['signing_secret'].encode(), raw, hashlib.sha256).hexdigest()
    assert client.post(hook, content=raw, headers={'Content-Type': 'application/json',
                                                    'X-Priyo-Signature': signature}).status_code == 200
    assert [t for _, t in _tickets(sessions)].count('Forwarding verification') == 1
    # Reconnect rotates the secret AND resets the tests (must retest).
    client.post('%s/%s/test' % (BASE, created['id']), json={}, headers=WRITE)
    assert _card(client, created['id'])['status'] == 'connected'
    reconnected = client.post('%s/%s/reconnect' % (BASE, created['id']), json={}, headers=WRITE)
    assert reconnected.status_code == 200, reconnected.text
    card = _card(client, created['id'])
    assert card['status'] == 'not_live'
    assert card['test']['inbound'] is False and card['test']['outbound'] is False


# ------------------------------------------------------------------ gap-fix final (retester remainders)

@pytest.mark.parametrize('payload', [
    {'value': 'x'}, {'value': 123}, {'value': ['x']}, {'value': [None]},
    {'value': [{'resourceData': 'x'}]}, ['x'], 'x', 123, None,
])
def test_microsoft_malformed_notification_is_plain_400_and_files_nothing(desk, payload):
    """Retester remainder 1: malformed ``value`` crashed the hook with an
    unhandled AttributeError (500) before verification ran."""
    client, sessions, group_id, _, microsoft, _ = desk
    connection_id = _connect_oauth(client, 'microsoft', group_id)
    microsoft.seed(subject='Forged bait', body='x', message_id='<bait@example.invalid>')
    response = client.post('/cx/channel-platform/hooks/microsoft/' + connection_id, json=payload)
    assert response.status_code == 400, response.text
    assert 'Forged bait' not in [t for _, t in _tickets(sessions)]


@pytest.mark.parametrize('data', [[1, 2], 'x', 123, None])
def test_google_pubsub_malformed_envelope_is_plain_400_and_files_nothing(desk, data):
    """Sibling audit: a Pub/Sub envelope whose decoded data is not an
    object crashed on ``data.get`` after JWT verification."""
    client, sessions, group_id, google, _, _ = desk
    _connect_oauth(client, 'google', group_id)
    google.seed(subject='Pubsub bait', body='x', message_id='<pubsub-bait@example.invalid>')
    envelope = {'message': {'data': base64.b64encode(json.dumps(data).encode()).decode(),
                            'messageId': 'pubsub-malformed'}}
    audience = ORIGIN + '/cx/channel-platform/hooks/google-pubsub'
    response = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope,
                           headers={'Authorization': 'Bearer ' + google.sign_jwt(audience)})
    assert response.status_code == 400, response.text
    assert 'Pubsub bait' not in [t for _, t in _tickets(sessions)]


@pytest.mark.parametrize('envelope', [[1], 'x', 123, {'message': 'x'},
                                      {'message': {'data': 123}},
                                      {'message': {'data': '!!!not-base64-json!!!'}}])
def test_google_pubsub_malformed_envelope_shapes_are_400(desk, envelope):
    client, sessions, group_id, google, _, _ = desk
    _connect_oauth(client, 'google', group_id)
    audience = ORIGIN + '/cx/channel-platform/hooks/google-pubsub'
    response = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope,
                           headers={'Authorization': 'Bearer ' + google.sign_jwt(audience)})
    assert response.status_code == 400, response.text


@pytest.mark.parametrize('header,claims', [
    ([1], {'iss': 'accounts.google.com'}), ({'alg': 'RS256'}, [1]),
    ({'alg': 'RS256'}, {'iss': 'accounts.google.com', 'aud': 'x', 'exp': 'soon'}),
    ('x', 'y'),
])
def test_google_pubsub_malformed_jwt_is_401_not_500(desk, header, claims):
    """Sibling audit: non-object JWT header/claims or a non-numeric exp
    crashed verify_pubsub_jwt before any signature check."""
    client, sessions, group_id, google, _, _ = desk
    _connect_oauth(client, 'google', group_id)
    encode = lambda part: base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip('=')
    token = '%s.%s.sig' % (encode(header), encode(claims))
    envelope = {'message': {'data': base64.b64encode(b'{}').decode(), 'messageId': 'm1'}}
    response = client.post('/cx/channel-platform/hooks/google-pubsub', json=envelope,
                           headers={'Authorization': 'Bearer ' + token})
    assert response.status_code == 401, response.text


@pytest.mark.parametrize('payload', [[1], 'x', 123, {'from': ['a@example.invalid']},
                                     {'from': 'a@example.invalid', 'subject': ['x']},
                                     {'from': 'a@example.invalid', 'message_id': ['x']}])
def test_forwarding_malformed_payload_is_plain_400_and_files_nothing(desk, payload):
    """Sibling audit: a signed-but-malformed forwarding payload crashed
    on ``payload.get`` (500) instead of a plain 400."""
    client, sessions, group_id, *_ = desk
    created = client.post(BASE + '/forwarding', headers=WRITE,
                          json={'group_id': group_id, 'from_address': 'help@example.invalid'}).json()
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(created['signing_secret'].encode(), raw, hashlib.sha256).hexdigest()
    response = client.post('/cx/channel-platform/hooks/forwarding/' + created['id'], content=raw,
                           headers={'Content-Type': 'application/json',
                                    'X-Priyo-Signature': signature})
    assert response.status_code == 400, response.text
    assert _tickets(sessions) == []


def test_google_reply_refused_while_watch_missing_then_allowed_when_live(desk):
    """Minor remainder: platform /reply sent (200) while the Google card
    was degraded/not-live for a missing Pub/Sub watch. The outbound test
    send must still work (that is how the card proves sending); a real
    reply must refuse plainly until the watch makes it live."""
    client, sessions, group_id, google, _, _ = desk
    client.app.state.config.google_pubsub_topic = ''
    connection_id = _connect_oauth(client, 'google', group_id)
    tested = client.post('%s/%s/test' % (BASE, connection_id), json={}, headers=WRITE)
    assert tested.status_code == 200, tested.text  # test send still allowed
    card = _card(client, connection_id)
    assert card['status'] == 'not_live' and card['health'] == 'degraded' and card['live'] is False
    sent_before = len(google.sent)
    reply = client.post('%s/%s/reply' % (BASE, connection_id), headers=WRITE, json={
        'to': 'customer@example.invalid', 'subject': 'Re: Help', 'body': 'Answer.'})
    assert reply.status_code == 422, reply.text
    assert 'watch_not_configured' in reply.text
    assert 'BRIDGE_GOOGLE_PUBSUB_TOPIC' in reply.text
    assert len(google.sent) == sent_before  # nothing sent while not live
    # Configure the topic and renew: watch starts, card goes live, reply works.
    client.app.state.config.google_pubsub_topic = 'projects/test/topics/helpdesk'
    client.post(BASE + '/maintenance/renew', json={}, headers=WRITE)
    assert _card(client, connection_id)['live'] is True
    reply = client.post('%s/%s/reply' % (BASE, connection_id), headers=WRITE, json={
        'to': 'customer@example.invalid', 'subject': 'Re: Help', 'body': 'Answer.'})
    assert reply.status_code == 200, reply.text
    assert len(google.sent) == sent_before + 1
