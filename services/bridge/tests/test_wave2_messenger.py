"""Wave 2 E4: Connect Facebook (Login for Business -> Page picker) for Messenger + Instagram.

Fake Meta transport only; no real Page, token or network. Covers code exchange + Page
list/pick, vaulted token, automatic webhook subscription, signed inbound DM -> conversation,
idempotent duplicates, 24h window + tag policy, comment private reply, Instagram DM,
signature rejection, disconnect stopping the flow and reconnect restoring it.
"""
import hashlib
import hmac
import json
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.core import channels as ch
from priyo_bridge.core import messenger as ms
from priyo_bridge.core.models import (CoreChannelAccount, CoreChannelContact, CoreMessage,
                                      CoreTicket)
from priyo_bridge.core import auth as core_auth
from priyo_bridge.db import utcnow

from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401

KEY = 'k' * 40
APP_SECRET = 'fake-app-secret'
PAGE_TOKEN = 'PAGE-TOKEN-SECRET'


class FakeMeta:
    def __init__(self):
        self.requests = []
        self.subscribed = True
        self.app_subscriptions = {}  # object -> form data; Meta keeps ONE callback per object
        self.subscribed_pages = set()
        self.sent_count = 0

    def __call__(self, request):
        self.requests.append(request)
        path, params = request.url.path, dict(request.url.params)
        auth = request.headers.get('authorization', '')
        if path.endswith('/oauth/access_token'):
            from urllib.parse import parse_qs as _parse_qs
            form = {k: v[0] for k, v in _parse_qs(request.content.decode()).items()}
            assert request.method == 'POST' and APP_SECRET not in str(request.url)
            if form.get('grant_type') == 'fb_exchange_token':
                assert form['fb_exchange_token'] == 'SHORT-USER-TOKEN'
                return httpx.Response(200, json={'access_token': 'LONG-USER-TOKEN', 'expires_in': 5184000})
            assert form['code'] == 'AUTH-CODE' and form['client_secret'] == APP_SECRET
            return httpx.Response(200, json={'access_token': 'SHORT-USER-TOKEN'})
        if path.endswith('/me/accounts'):
            assert auth == 'Bearer LONG-USER-TOKEN'
            return httpx.Response(200, json={'data': [
                {'id': '9090', 'name': 'Priyo', 'access_token': PAGE_TOKEN, 'tasks': ['MANAGE', 'MODERATE'],
                 'instagram_business_account': {'id': '1784', 'username': 'priyo.bd', 'name': 'Priyo'}},
                {'id': '7070', 'name': 'Second Page', 'access_token': 'PAGE2-TOKEN',
                 'tasks': ['MANAGE']},
                {'id': '8080', 'name': 'Other Page', 'access_token': 'OTHER-TOKEN', 'tasks': ['ANALYZE']}]})
        if path.endswith('/debug_token'):
            assert params['input_token'] in (PAGE_TOKEN, 'PAGE2-TOKEN')
            assert auth.startswith('Bearer 123456|') and 'access_token' not in params
            return httpx.Response(200, json={'data': {'is_valid': True, 'expires_at': 0,
                                                      'scopes': ms.SCOPES}})
        if path.endswith('/subscriptions'):
            assert auth == f'Bearer 123456|{APP_SECRET}' and 'access_token' not in params
            from urllib.parse import parse_qs
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.app_subscriptions[form['object']] = form  # overwrites, like Meta
            return httpx.Response(200, json={'success': True})
        if path.endswith('/subscribed_apps'):
            if request.method == 'GET':
                fields = ms.PAGE_FIELDS + ['feed'] if self.subscribed else []
                return httpx.Response(200, json={'data': [{'id': '123456', 'subscribed_fields': fields}]})
            page_id = path.rstrip('/').split('/')[-2]
            if request.method == 'DELETE':
                self.subscribed = False
                self.subscribed_pages.discard(page_id)
            elif request.method == 'POST':
                self.subscribed_pages.add(page_id)
            return httpx.Response(200, json={'success': True})
        if path.endswith('/me/permissions'):
            return httpx.Response(200, json={'success': True})
        if path.endswith('/me'):
            pages = {PAGE_TOKEN: ('9090', 'Priyo'), 'PAGE2-TOKEN': ('7070', 'Second Page')}
            assert auth.removeprefix('Bearer ') in pages
            page_id, name = pages[auth.removeprefix('Bearer ')]
            return httpx.Response(200, json={'id': page_id, 'name': name})
        if path.endswith('/messages'):
            assert auth in (f'Bearer {PAGE_TOKEN}', 'Bearer PAGE2-TOKEN')
            body = json.loads(request.content)
            self.sent_count += 1
            return httpx.Response(200, json={'recipient_id': '5150',
                                             'message_id': 'm_OUT%d' % self.sent_count})
        if path.endswith('/5150'):
            return httpx.Response(200, json={'first_name': 'Sumi', 'last_name': 'Akter'})
        if path.endswith('/6262'):
            return httpx.Response(200, json={'name': 'Rafi', 'username': 'rafi.bd'})
        return httpx.Response(404, json={'error': {'code': 100, 'message': 'unknown ' + path}})

    def sent_bodies(self):
        return [json.loads(r.content) for r in self.requests if r.url.path.endswith('/messages')]


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def desk(core, monkeypatch):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    monkeypatch.setenv('BRIDGE_META_APP_ID', '123456')
    monkeypatch.setenv('BRIDGE_META_APP_SECRET', APP_SECRET)
    monkeypatch.setenv('BRIDGE_META_LOGIN_CONFIG_ID', 'config-42')
    provider = FakeMeta()
    ch.http_transport = httpx.MockTransport(provider)
    ms._pending.clear(); ms._states.clear()
    yield client, sessions, provider
    ch.http_transport = None


def _connect(client, page_id='9090', reconnect_id=None):
    started = client.post('/cx/core/messenger/start', headers=WRITE,
                          json={'group_id': 1, 'comments_enabled': True,
                                'reconnect_account_id': reconnect_id})
    assert started.status_code == 200, started.text
    url = started.json()['authorize_url']
    assert 'facebook.com' in url and 'config_id=config-42' in url and PAGE_TOKEN not in url
    state = parse_qs(urlparse(url).query)['state'][0]
    callback = client.get('/cx/core/messenger/oauth/callback',
                          params={'code': 'AUTH-CODE', 'state': state})
    assert callback.status_code == 200, callback.text
    selection_id = re.search(r'"selection_id": "([^"]+)"', callback.text).group(1)
    pending = client.get(f'/cx/core/messenger/pending/{selection_id}')
    assert pending.status_code == 200, pending.text
    assert PAGE_TOKEN not in pending.text and 'OTHER-TOKEN' not in pending.text
    pages = pending.json()['pages']
    assert [p['page_name'] for p in pages] == ['Priyo', 'Second Page', 'Other Page']
    assert pages[0]['instagram']['username'] == 'priyo.bd'
    connected = client.post('/cx/core/messenger/connect', headers=WRITE,
                            json={'selection_id': selection_id, 'page_id': page_id,
                                  'include_instagram': True})
    return connected


def _account(sessions, channel='messenger'):
    with sessions() as db:
        return db.scalar(select(CoreChannelAccount).where(CoreChannelAccount.channel == channel))


def _hook(client, account, payload, secret=APP_SECRET):
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post('/cx/messenger/hooks/' + account.webhook_key, content=raw,
                       headers={'X-Hub-Signature-256': signature, 'Content-Type': 'application/json'})


def _dm(mid='m_1', sender='5150', text='My card is blocked'):
    return {'object': 'page', 'entry': [{'id': '9090', 'messaging': [
        {'sender': {'id': sender}, 'recipient': {'id': '9090'}, 'timestamp': 1765800000000,
         'message': {'mid': mid, 'text': text}}]}]}


def test_connect_facebook_page_picker_vaults_token_and_subscribes(desk):
    client, sessions, provider = desk
    status = client.get('/cx/core/messenger/status').json()
    assert status['configured'] is True and status['connections'] == []
    connected = _connect(client)
    assert connected.status_code == 200, connected.text
    body = connected.json()
    assert PAGE_TOKEN not in connected.text and APP_SECRET not in connected.text
    record = body['connection']
    assert record['kind'] == 'messenger' and record['status'] == 'connected_not_live'
    assert record['live'] is False and record['active'] is False  # active only when live
    assert record['identity']['page_name'] == 'Priyo'
    assert record['identity']['instagram_username'] == 'priyo.bd'
    assert body['instagram_connection']['kind'] == 'instagram'
    assert 'not live yet' in body['notice']
    subscribed = [r for r in provider.requests if r.url.path.endswith('/9090/subscribed_apps')]
    assert subscribed and 'messages' in subscribed[0].url.params['subscribed_fields']
    assert 'feed' in subscribed[0].url.params['subscribed_fields']
    assert 'messaging_postbacks' in subscribed[0].url.params['subscribed_fields']
    account = _account(sessions)
    assert PAGE_TOKEN.encode() not in (account.secret or b'')
    with sessions() as db:
        row = db.get(CoreChannelAccount, account.id)
        assert ch.read_secrets(row, KEY)['page_access_token'] == PAGE_TOKEN
        assert row.settings['connection']['connected_via'] == 'facebook_login'
        assert row.settings['audit'][-1]['action'] == 'connected'
    # Selection is one-time: tokens leave memory.
    assert ms._pending == {}


def test_not_page_admin_is_refused_plainly(desk):
    client, sessions, _ = desk
    refused = _connect(client, page_id='8080')
    assert refused.status_code == 403
    detail = refused.json()['detail']
    assert 'admin access' in detail['message'] and detail['fix']


def test_unconfigured_meta_app_is_honest(desk, monkeypatch):
    client, _, _ = desk
    monkeypatch.delenv('BRIDGE_META_APP_ID'); monkeypatch.delenv('BRIDGE_META_APP_SECRET')
    status = client.get('/cx/core/messenger/status').json()
    assert status['configured'] is False and 'not configured' in status['blocker']
    started = client.post('/cx/core/messenger/start', headers=WRITE, json={'group_id': 1})
    assert started.status_code == 503
    assert 'BRIDGE_META_APP_ID' in started.json()['detail']['fix']


def test_inbound_dm_creates_conversation_once_and_marks_inbound_test(desk):
    client, sessions, _ = desk
    _connect(client)
    account = _account(sessions)
    assert _hook(client, account, _dm()).json()['stored'] == 1
    assert _hook(client, account, _dm()).json()['stored'] == 0  # duplicate: idempotent
    with sessions() as db:
        tickets = list(db.scalars(select(CoreTicket)))
        assert len(tickets) == 1 and tickets[0].channel == 'facebook direct-message'
        contact = db.scalar(select(CoreChannelContact))
        assert contact.external_id == '5150' and contact.display_name == 'Sumi Akter'  # PSID resolved
        messages = list(db.scalars(select(CoreMessage).where(CoreMessage.kind == 'customer')))
        assert len(messages) == 1 and messages[0].body_text == 'My card is blocked'
    record = client.get('/cx/core/messenger/status').json()['connections'][0]
    assert record['test']['inbound_at'] and record['status'] == 'connected_not_live'  # outbound still owed
    # Outbound test inside the window completes the gate -> live.
    sent = client.post(f"/cx/core/messenger/{account.id}/test-message", headers=WRITE,
                       json={'recipient_id': '5150'})
    assert sent.status_code == 200, sent.text
    assert sent.json()['connection']['status'] == 'live' and sent.json()['connection']['live'] is True


def test_signature_failure_rejected_and_nothing_filed(desk):
    client, sessions, _ = desk
    _connect(client)
    account = _account(sessions)
    assert _hook(client, account, _dm(), secret='wrong-secret').status_code == 401
    with sessions() as db:
        assert db.scalar(select(CoreTicket.id)) is None


def test_outbound_window_and_tag_policy(desk):
    client, sessions, provider = desk
    _connect(client)
    account = _account(sessions)
    _hook(client, account, _dm())
    with sessions() as db:
        row = db.get(CoreChannelAccount, account.id)
        contact = db.scalar(select(CoreChannelContact))
        assert ms.send_policy(row, contact) == ('RESPONSE', None)
        contact.last_inbound_at = utcnow() - timedelta(hours=30)
        db.commit()
        with pytest.raises(ms.MessengerError) as refused:
            ms.send_policy(row, contact)
        assert refused.value.code == 'outside_window' and '24 hours' in refused.value.message
        assert ms.send_policy(row, contact, tag='HUMAN_AGENT') == ('MESSAGE_TAG', 'HUMAN_AGENT')
        with pytest.raises(ms.MessengerError):
            ms.send_policy(row, contact, tag='PROMOTIONAL')
        # Human Agent setting on: 30h reply is tagged, in-window reply is not.
        row.settings = {**row.settings, 'human_agent_tag': True}
        db.commit()
        assert ms.send_policy(row, contact) == ('MESSAGE_TAG', 'HUMAN_AGENT')
        contact.last_inbound_at = utcnow()
        assert ms.send_policy(row, contact) == ('RESPONSE', None)
    # Go live first: agent replies queue only when live (inbound + outbound tests passed).
    sent = client.post(f"/cx/core/messenger/{account.id}/test-message", headers=WRITE,
                       json={'recipient_id': '5150'})
    assert sent.status_code == 200 and sent.json()['connection']['status'] == 'live'
    # The outbox path records the tag only outside the window (channels.queue_reply/transmit).
    with sessions() as db:
        row = db.get(CoreChannelAccount, account.id)
        contact = db.scalar(select(CoreChannelContact))
        contact.last_inbound_at = utcnow() - timedelta(hours=30)
        db.commit()
        ticket = db.scalar(select(CoreTicket))
        assert ch.reply_check(db, ticket) is None  # 7-day Human Agent window
        message = CoreMessage(ticket_id=ticket.id, kind='reply', channel='facebook direct-message',
                              body='Still looking into it.', body_text='Still looking into it.',
                              content_type='text/plain', sender='', to='', cc='', bcc='',
                              delivery='queued', in_reply_to='', preferences={})
        db.add(message); db.flush()
        ch.queue_reply(db, message, ticket)
        assert message.preferences['messenger_tag'] == 'HUMAN_AGENT'
        db.commit()
    assert ch.send_due(sessions, KEY)['sent'] == 1
    assert provider.sent_bodies()[-1]['messaging_type'] == 'MESSAGE_TAG'
    assert provider.sent_bodies()[-1]['tag'] == 'HUMAN_AGENT'


def test_comment_opens_conversation_and_private_reply(desk):
    client, sessions, provider = desk
    _connect(client)
    account = _account(sessions)
    _hook(client, account, _dm())  # inbound test
    sent = client.post(f"/cx/core/messenger/{account.id}/test-message", headers=WRITE,
                       json={'recipient_id': '5150'})
    assert sent.json()['connection']['status'] == 'live'  # outbound test: now live
    payload = {'object': 'page', 'entry': [{'id': '9090', 'changes': [{'field': 'feed', 'value': {
        'item': 'comment', 'verb': 'add', 'comment_id': '9090_111', 'post_id': '9090_100',
        'from': {'id': '5150', 'name': 'Sumi Akter'}, 'message': 'Why is my withdrawal late?',
        'created_time': 1765800000}}]}]}
    assert _hook(client, account, payload).json()['stored'] == 1
    assert _hook(client, account, payload).json()['stored'] == 0
    with sessions() as db:
        message = db.scalar(select(CoreMessage).where(
            CoreMessage.kind == 'customer', CoreMessage.body_text == 'Why is my withdrawal late?'))
        assert message.preferences['comment_id'] == '9090_111'
        assert message.preferences['source'] == 'comment'
        ticket_id = message.ticket_id
    reply = client.post(f'/cx/core/messenger/{account.id}/private-reply', headers=WRITE,
                        json={'comment_id': '9090_111', 'text': 'Sorry for the delay — checking now.'})
    assert reply.status_code == 200, reply.text
    assert provider.sent_bodies()[-1]['recipient'] == {'comment_id': '9090_111'}
    # Gap fix: Meta allows ONE private reply per comment. The second is refused
    # plainly, state is recorded, and nothing is sent again.
    sent_before = len(provider.sent_bodies())
    again = client.post(f'/cx/core/messenger/{account.id}/private-reply', headers=WRITE,
                        json={'comment_id': '9090_111', 'text': 'One more thing…'})
    assert again.status_code == 409, again.text
    assert 'one private reply' in again.json()['detail']['message']
    assert len(provider.sent_bodies()) == sent_before
    state = client.get(f'/cx/core/messenger/conversations/{ticket_id}/private-reply').json()
    assert state['available'] is False and state['already_replied'] is True
    thread_again = client.post(f'/cx/core/messenger/conversations/{ticket_id}/private-reply',
                               headers=WRITE, json={'text': 'One more thing…'})
    assert thread_again.status_code == 409
    assert len(provider.sent_bodies()) == sent_before
    with sessions() as db:
        row = db.get(CoreChannelAccount, account.id)
        recorded = row.settings.get('private_replies') or []
        assert [r['comment_id'] for r in recorded] == ['9090_111']


def test_instagram_dm_same_connection_and_receipts(desk):
    client, sessions, provider = desk
    _connect(client)
    account = _account(sessions)  # one callback serves Page + linked Instagram
    payload = {'object': 'instagram', 'entry': [{'id': '1784', 'messaging': [
        {'sender': {'id': '6262'}, 'recipient': {'id': '1784'}, 'timestamp': 1765800000000,
         'message': {'mid': 'ig_1', 'text': 'Price please'}}]}]}
    assert _hook(client, account, payload).json()['stored'] == 1
    with sessions() as db:
        ig_id = db.scalar(select(CoreChannelAccount.id).where(
            CoreChannelAccount.channel == 'instagram'))
    sent = client.post(f'/cx/core/messenger/{ig_id}/test-message', headers=WRITE,
                       json={'recipient_id': '6262'})
    assert sent.status_code == 200 and sent.json()['connection']['status'] == 'live'
    with sessions() as db:
        ticket = db.scalar(select(CoreTicket))
        assert ticket.channel == 'instagram direct-message'
        ig = db.scalar(select(CoreChannelAccount).where(CoreChannelAccount.channel == 'instagram'))
        contact = db.scalar(select(CoreChannelContact).where(CoreChannelContact.account_id == ig.id))
        assert contact.display_name == 'rafi.bd'
        # Outbound IG reply + delivery/read receipts move forwards only.
        message_id = ms.send_message(db, ig, KEY, '6262', 'Here it is', contact=contact)
        assert message_id == 'm_OUT2'
    assert provider.requests[-1].url.path.endswith('/9090/messages')
    for status_name in ('delivered', 'read'):
        receipt = {'object': 'page', 'entry': [{'id': '9090', 'messaging': [
            {'sender': {'id': '5150'}, 'recipient': {'id': '9090'}, 'timestamp': 1765800100000,
             status_name if status_name == 'read' else 'delivery':
             {'mid': 'm_OUT2'} if status_name == 'read' else {'mids': ['m_OUT2']}}]}]}
        _hook(client, account, receipt)


def test_postback_becomes_a_message(desk):
    client, sessions, _ = desk
    _connect(client)
    account = _account(sessions)
    payload = {'object': 'page', 'entry': [{'id': '9090', 'messaging': [
        {'sender': {'id': '5150'}, 'recipient': {'id': '9090'}, 'timestamp': 1765800000000,
         'postback': {'mid': 'pb_1', 'title': 'Talk to support', 'payload': 'SUPPORT'}}]}]}
    assert _hook(client, account, payload).json()['stored'] == 1
    with sessions() as db:
        assert db.scalar(select(CoreMessage).where(CoreMessage.kind == 'customer')).body_text == 'Talk to support'


def test_test_card_disconnect_stops_flow_and_reconnect_restores(desk):
    client, sessions, provider = desk
    _connect(client)
    account = _account(sessions)
    tested = client.post(f'/cx/core/messenger/{account.id}/test', headers=WRITE, json={})
    assert tested.json()['ok'] is True and 'Priyo' in tested.json()['detail']
    _hook(client, account, _dm())
    gone = client.post(f'/cx/core/messenger/{account.id}/disconnect', headers=WRITE, json={})
    assert gone.status_code == 200, gone.text
    assert all(step['ok'] for step in gone.json()['steps'])
    assert gone.json()['connection']['status'] == 'disconnected'
    assert any(r.method == 'DELETE' and r.url.path.endswith('/subscribed_apps') for r in provider.requests)
    # Per-Page disconnect must not revoke the app for other Pages/numbers.
    assert not any(r.method == 'DELETE' and r.url.path.endswith('/me/permissions')
                   for r in provider.requests)
    with sessions() as db:
        row = db.get(CoreChannelAccount, account.id)
        assert row.active is False and row.secret is None  # vault revoked
        ig = db.scalar(select(CoreChannelAccount).where(CoreChannelAccount.channel == 'instagram'))
        assert ig.active is False and ig.secret is None
    # Flow stopped: webhook acknowledged, nothing kept; sends refused.
    account = _account(sessions)
    assert _hook(client, account, _dm(mid='m_2')).json()['stored'] == 0
    refused = client.post(f'/cx/core/messenger/{account.id}/test-message', headers=WRITE,
                          json={'recipient_id': '5150'})
    assert refused.status_code == 409
    # Reconnect the same Page restores token, subscription and inbound flow.
    provider.subscribed = True
    again = _connect(client, reconnect_id=account.id)
    assert again.status_code == 200, again.text
    assert again.json()['connection']['status'] == 'connected_not_live'
    assert again.json()['connection']['active'] is False
    assert again.json()['connection']['test'] == {'inbound_at': None, 'outbound_at': None}
    account = _account(sessions)
    assert _hook(client, account, _dm(mid='m_3', text='Back again')).json()['stored'] == 1
    with sessions() as db:
        assert ch.read_secrets(db.get(CoreChannelAccount, account.id), KEY)['page_access_token'] == PAGE_TOKEN


def test_manual_advanced_fallback_field_errors_and_masked_secret(desk):
    client, sessions, _ = desk
    bad = client.post('/cx/core/messenger/manual/test', headers=WRITE,
                      json={'group_id': 1, 'page_id': 'priyo', 'page_access_token': 'has space'})
    assert bad.status_code == 422
    errors = bad.json()['detail']['field_errors']
    assert 'page_id' in errors and 'page_access_token' in errors
    ok = client.post('/cx/core/messenger/manual', headers=WRITE,
                     json={'group_id': 1, 'page_id': '9090', 'page_access_token': PAGE_TOKEN})
    assert ok.status_code == 200, ok.text
    assert PAGE_TOKEN not in ok.text
    assert ok.json()['connection']['connected_via'] == 'manual_advanced'
    assert ok.json()['connection']['status'] == 'connected_not_live'


# ------------------------------------------------------------------ gap fixes F2

def _shared_hook(client, payload, secret=APP_SECRET):
    raw = json.dumps(payload).encode()
    signature = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post('/cx/messenger/hooks/shared', content=raw,
                       headers={'X-Hub-Signature-256': signature,
                                'Content-Type': 'application/json'})


def _page_dm(page_id, mid, sender='5150', text='Help please'):
    return {'object': 'page', 'entry': [{'id': page_id, 'messaging': [
        {'sender': {'id': sender}, 'recipient': {'id': page_id}, 'timestamp': 1765800000000,
         'message': {'mid': mid, 'text': text}}]}]}


def test_gapfix_reconnect_not_live_tests_reset_active_only_when_live(desk):
    client, sessions, provider = desk
    connected = _connect(client).json()
    record = connected['connection']
    assert record['status'] == 'connected_not_live' and record['active'] is False
    assert record['live'] is False
    account = _account(sessions)
    assert _hook(client, account, _dm()).json()['stored'] == 1  # inbound test only
    with sessions() as db:  # agent replies cannot queue before the outbound test passes
        ticket = db.scalar(select(CoreTicket))
        problem = ch.reply_check(db, ticket)
        assert problem and 'not live' in problem
    sent = client.post(f"/cx/core/messenger/{account.id}/test-message", headers=WRITE,
                       json={'recipient_id': '5150'})
    live = sent.json()['connection']
    assert live['status'] == 'live' and live['active'] is True and live['live'] is True
    gone = client.post(f"/cx/core/messenger/{account.id}/disconnect", headers=WRITE, json={})
    assert gone.json()['connection']['test'] == {'inbound_at': None, 'outbound_at': None}
    again = _connect(client, reconnect_id=account.id)
    assert again.status_code == 200, again.text
    body = again.json()
    # Notice and state agree: reconnect is NOT live, tests reset, not active.
    assert 'not live yet' in body['notice']
    assert body['connection']['status'] == 'connected_not_live'
    assert body['connection']['live'] is False and body['connection']['active'] is False
    assert body['connection']['test'] == {'inbound_at': None, 'outbound_at': None}
    account = _account(sessions)
    assert _hook(client, account, _dm(mid='m_9', text='Back again')).json()['stored'] == 1
    record = client.get('/cx/core/messenger/status').json()['connections'][0]
    assert record['status'] == 'connected_not_live' and record['active'] is False  # retest owed
    sent = client.post(f"/cx/core/messenger/{account.id}/test-message", headers=WRITE,
                       json={'recipient_id': '5150'})
    assert sent.json()['connection']['status'] == 'live'
    assert sent.json()['connection']['active'] is True


def test_gapfix_two_pages_shared_callback_both_stay_subscribed(desk):
    client, sessions, provider = desk
    first = _connect(client, page_id='9090')
    assert first.status_code == 200, first.text
    callback_a = provider.app_subscriptions['page']['callback_url']
    assert callback_a.endswith('/cx/messenger/hooks/shared')  # one shared app callback
    second = _connect(client, page_id='7070')
    assert second.status_code == 200, second.text
    # Connecting Page B must not overwrite Page A's callback or subscription.
    assert provider.app_subscriptions['page']['callback_url'] == callback_a
    assert provider.subscribed_pages == {'9090', '7070'}
    assert 'feed' in provider.app_subscriptions['page']['fields']
    records = {r['identity']['page_id']: r for r in
               client.get('/cx/core/messenger/status').json()['connections']
               if r['kind'] == 'messenger'}
    assert set(records) == {'9090', '7070'}
    for page_id in ('9090', '7070'):  # per-Page subscription state recorded
        subscription = records[page_id]['subscription']
        assert subscription['callback_url'] == callback_a
        assert 'messages' in subscription['page_fields']
        assert subscription['subscribed_at']
    # Both Pages deliver through the shared callback, routed by Page id.
    assert _shared_hook(client, _page_dm('9090', 'm_a1')).json()['stored'] == 1
    assert _shared_hook(client, _page_dm('7070', 'm_b1', sender='5151')).json()['stored'] == 1
    with sessions() as db:
        assert len(list(db.scalars(select(CoreTicket)))) == 2
    # Disconnecting Page B leaves Page A subscribed and working.
    page_b = records['7070']['id']
    gone = client.post(f'/cx/core/messenger/{page_b}/disconnect', headers=WRITE, json={})
    assert gone.status_code == 200, gone.text
    assert provider.subscribed_pages == {'9090'}
    assert not any(r.method == 'DELETE' and r.url.path.endswith('/me/permissions')
                   for r in provider.requests)
    assert _shared_hook(client, _page_dm('9090', 'm_a2', text='Still here')).json()['stored'] == 1
    assert _shared_hook(client, _page_dm('7070', 'm_b2', sender='5151')).json()['stored'] == 0


# ------------------------------------------------------------------ gap-fix final (retester remainders)

def test_gapfix_final_no_meta_secret_in_request_urls(desk, caplog):
    """Retester remainder 3: app token/secret travelled as URL query
    params. Code exchange is a POST form body; subscription and
    debug_token authorisation ride the Authorization header.
    ``input_token`` is the one documented exception (Meta defines it
    only as a query parameter on GET /debug_token); no secret in logs."""
    import logging
    client, sessions, provider = desk
    with caplog.at_level(logging.DEBUG):
        assert _connect(client).status_code == 200
    for request in provider.requests:
        url = str(request.url)
        assert APP_SECRET not in url, url
        assert 'AUTH-CODE' not in url and 'SHORT-USER-TOKEN' not in url, url
        assert 'access_token=' not in url and 'client_secret=' not in url, url
        assert 'fb_exchange_token=' not in url, url
    exchanges = [r for r in provider.requests if r.url.path.endswith('/oauth/access_token')]
    assert len(exchanges) == 2 and all(r.method == 'POST' for r in exchanges)
    forms = [{k: v[0] for k, v in parse_qs(r.content.decode()).items()} for r in exchanges]
    assert forms[0]['client_secret'] == APP_SECRET and forms[0]['code'] == 'AUTH-CODE'
    assert forms[1]['fb_exchange_token'] == 'SHORT-USER-TOKEN'
    subscriptions = [r for r in provider.requests if r.url.path.endswith('/subscriptions')]
    assert subscriptions and all(
        r.headers['authorization'] == f'Bearer 123456|{APP_SECRET}' for r in subscriptions)
    debug = next(r for r in provider.requests if r.url.path.endswith('/debug_token'))
    assert debug.headers['authorization'] == f'Bearer 123456|{APP_SECRET}'
    assert set(debug.url.params) == {'input_token'}  # documented Meta exception only
    assert APP_SECRET not in caplog.text and PAGE_TOKEN not in caplog.text


@pytest.mark.parametrize('payload', [
    [1], 'x', 123,
    {'object': 'page', 'entry': 'x'},
    {'object': 'page', 'entry': ['x']},
    {'object': 'page', 'entry': [{'id': '9090', 'messaging': 'x'}]},
    {'object': 'page', 'entry': [{'id': '9090', 'changes': [{'field': 'feed', 'value': 'x'}]}]},
])
def test_gapfix_final_malformed_messenger_webhook_is_not_500(desk, payload):
    """Sibling audit: the shared callback routed on the payload before
    signature verification, so malformed shapes crashed it (500) for an
    unauthenticated caller. Plain 400 / stored-0, nothing filed."""
    client, sessions, provider = desk
    assert _connect(client).status_code == 200
    response = _shared_hook(client, payload)
    assert response.status_code in (200, 400), response.text
    if response.status_code == 200:
        assert response.json()['stored'] == 0
    with sessions() as db:
        assert list(db.scalars(select(CoreTicket))) == []
    # Unsigned malformed shapes must not 500 either.
    raw = json.dumps(payload).encode()
    unsigned = client.post('/cx/messenger/hooks/shared', content=raw,
                           headers={'Content-Type': 'application/json'})
    assert unsigned.status_code in (200, 400, 401), unsigned.text


def test_gapfix_final_malformed_per_page_webhook_is_not_500(desk):
    client, sessions, provider = desk
    assert _connect(client).status_code == 200
    account = _account(sessions)
    for payload in ([1], 'x', {'object': 'page', 'entry': ['x']}):
        response = _hook(client, account, payload)
        assert response.status_code in (200, 400), response.text
    with sessions() as db:
        assert list(db.scalars(select(CoreTicket))) == []
