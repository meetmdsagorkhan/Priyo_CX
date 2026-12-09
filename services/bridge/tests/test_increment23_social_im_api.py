"""Increment 23: Social + IM — endpoint tests.

Runs against the test app (``desk`` fixture from ``test_inbox``),
on the test transport only. No test contacts a provider, holds a
credential, or claims a live connection.

These tests need the ``social`` and ``im_hub`` routers registered in
``api.py`` (push-time wiring item 1 in increment-23/README.md). They
were written and run with that wiring applied in the scratch tree;
in the delta the wiring is still a push-time step, so CI runs them
after the wiring lands.

RUN — see increment-23/TESTS-TO-RUN.md for the recorded results.
"""
import hashlib
import hmac

from test_inbox import desk  # noqa: F401



def _connect(c, h, channel, webhook=False):
    response = c.post('/cx/connections/%s/connect' % channel, headers=h,
                      json={'transport': 'test-fake', 'account_label': 'Test %s' % channel,
                            'webhook_configured': webhook})
    assert response.status_code == 200, (channel, response.text)
    return response.json()


def _brand(c, h, name='Priyo', channels=('facebook',), keywords=()):
    response = c.post('/cx/social/brands', headers=h,
                      json={'name': name, 'channels': list(channels), 'keywords': list(keywords)})
    assert response.status_code == 201, response.text
    return response.json()


def _link(c, h, brand_id, channel, label='Test account'):
    response = c.post('/cx/social/brands/%s/accounts' % brand_id, headers=h,
                      json={'channel': channel, 'account_label': label, 'webhook_configured': True})
    assert response.status_code == 201, response.text
    return response.json()


def _signed(raw, secret):
    return {'X-Hub-Signature-256': 'sha256=' + hmac.new(secret, raw, hashlib.sha256).hexdigest()}


# --- Social: brands, accounts, stream ---------------------------------------


def test_social_brands_create_list_and_stream_empty(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h, channels=('facebook', 'x'), keywords=['refund'])
    assert brand['name'] == 'Priyo'
    assert brand['keywords'] == ['refund']
    assert brand['status'] == 'active'
    listed = c.get('/cx/social', headers=h).json()
    assert [item['id'] for item in listed['items']] == [brand['id']]
    assert listed['transport'] == 'test-fake'
    stream = c.get('/cx/social/brands/%s/stream' % brand['id'], headers=h).json()
    assert stream['items'] == []
    assert c.get('/cx/social/brands/nope', headers=h).status_code == 404


def test_social_link_requires_test_connected_then_allows_one_account(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h)
    refused = c.post('/cx/social/brands/%s/accounts' % brand['id'], headers=h,
                     json={'channel': 'facebook', 'account_label': 'Test Page'})
    assert refused.status_code == 422
    _connect(c, h, 'facebook')
    account = _link(c, h, brand['id'], 'facebook', 'Priyo — Facebook Page')
    assert account['status'] == 'linked'
    assert account['secret_ref'] is None
    duplicate = c.post('/cx/social/brands/%s/accounts' % brand['id'], headers=h,
                       json={'channel': 'facebook', 'account_label': 'Second Page'})
    assert duplicate.status_code == 409


def test_social_live_request_stays_pending_and_cannot_link(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h, channels=('x',))
    live = c.post('/cx/connections/x/connect', headers=h,
                  json={'transport': 'live', 'account_label': 'Live X'})
    assert live.status_code == 501
    assert c.get('/cx/connections/x', headers=h).json()['status'] == 'pending_live'
    refused = c.post('/cx/social/brands/%s/accounts' % brand['id'], headers=h,
                     json={'channel': 'x', 'account_label': 'Live X'})
    assert refused.status_code == 422


def test_social_post_reply_convert_flow(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h)
    _connect(c, h, 'facebook')
    _link(c, h, brand['id'], 'facebook')
    post = c.post('/cx/social/brands/%s/posts' % brand['id'], headers=h,
                  json={'channel': 'facebook', 'text': 'Our delivery times have improved.'})
    assert post.status_code == 201, post.text
    assert post.json()['kind'] == 'post'
    assert post.json()['delivery_state'] == 'transport_accepted'
    assert post.json()['provider_message_id'].startswith('fb.test-')
    reply = c.post('/cx/social/posts/%s/reply' % post.json()['id'], headers=h,
                   json={'body': 'Thanks for letting us know!'})
    assert reply.status_code == 201, reply.text
    assert reply.json()['kind'] == 'reply'
    assert reply.json()['parent_provider_id'] == post.json()['provider_message_id']
    converted = c.post('/cx/social/posts/%s/convert' % post.json()['id'], headers=h,
                       json={'group_id': 1})
    assert converted.status_code == 201, converted.text
    assert converted.json()['already_converted'] is False
    payload = converted.json()['ticket_payload']
    assert payload['title'].startswith('[Facebook]')
    assert payload['group_id'] == 1
    assert payload['kind'] == 'note'
    assert payload['customer'] is None
    again = c.post('/cx/social/posts/%s/convert' % post.json()['id'], headers=h,
                   json={'group_id': 1})
    assert again.json()['already_converted'] is True
    stream = c.get('/cx/social/brands/%s/stream' % brand['id'], headers=h).json()
    assert len(stream['items']) == 2  # post + reply, no ticket created


def test_social_x_post_limit_is_280(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h, channels=('x',))
    _connect(c, h, 'x')
    _link(c, h, brand['id'], 'x')
    too_long = c.post('/cx/social/brands/%s/posts' % brand['id'], headers=h,
                      json={'channel': 'x', 'text': 'x' * 281})
    assert too_long.status_code == 422
    ok = c.post('/cx/social/brands/%s/posts' % brand['id'], headers=h,
                json={'channel': 'x', 'text': 'x' * 280})
    assert ok.status_code == 201


def test_social_ingest_matches_keywords_and_dedups(desk):
    c, h, state, *_ = desk
    brand = _brand(c, h, keywords=['refund'])
    _connect(c, h, 'facebook')
    event = {'channel': 'facebook', 'provider_message_id': 'fb-evt-1',
             'from_handle': 'Ayesha', 'type': 'text',
             'body': 'Where is my REFUND? It is late.'}
    first = c.post('/cx/social/brands/%s/ingest' % brand['id'], headers=h, json=event)
    assert first.status_code == 201, first.text
    assert first.json()['accepted'] is True
    assert first.json()['item']['matched_keywords'] == ['refund']
    assert first.json()['item']['kind'] == 'inbound'
    again = c.post('/cx/social/brands/%s/ingest' % brand['id'], headers=h, json=event)
    assert again.json() == {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                            'provider_message_id': 'fb-evt-1'}
    matched = c.get('/cx/social/brands/%s/stream?matched_only=true' % brand['id'], headers=h).json()
    assert len(matched['items']) == 1


# --- IM hub -----------------------------------------------------------------


def test_im_channels_lists_seven_without_business_messaging(desk):
    c, h, state, *_ = desk
    body = c.get('/cx/im/channels', headers=h).json()
    assert {item['channel'] for item in body['items']} == {
        'whatsapp', 'telegram', 'line', 'wechat', 'wecom', 'messenger', 'instagram'}
    assert 'business_messaging' not in {item['channel'] for item in body['items']}
    assert all(item['connection']['live_qualified'] is False for item in body['items'])


def test_im_ingest_creates_conversation_and_unread_counts(desk):
    c, h, state, *_ = desk
    _connect(c, h, 'whatsapp')
    event = {'channel': 'whatsapp', 'provider_message_id': 'wamid-1',
             'from_handle': '+15550001111', 'type': 'text', 'body': 'Hello, I need help.'}
    first = c.post('/cx/im/ingest', headers=h, json=event)
    assert first.status_code == 201, first.text
    assert first.json()['accepted'] is True
    conversation = first.json()['conversation']
    assert conversation['sender'] == '+15550001111'
    assert conversation['state'] == 'open'
    assert conversation['unread'] == 1
    listed = c.get('/cx/im/conversations', headers=h).json()
    assert len(listed['items']) == 1
    assert listed['items'][0]['last_message']['body'] == 'Hello, I need help.'
    detail = c.get('/cx/im/conversations/%s' % conversation['id'], headers=h).json()
    assert len(detail['messages']) == 1
    assert detail['messages'][0]['state'] == 'received'
    again = c.post('/cx/im/ingest', headers=h, json=event)
    assert again.json()['duplicate'] is True
    detail = c.get('/cx/im/conversations/%s' % conversation['id'], headers=h).json()
    assert len(detail['messages']) == 1
    assert c.get('/cx/im/conversations?channel=line', headers=h).json()['items'] == []


def test_im_agent_open_whatsapp_needs_a_customer_message_first(desk):
    c, h, state, *_ = desk
    _connect(c, h, 'whatsapp')
    _connect(c, h, 'telegram')
    refused = c.post('/cx/im/conversations', headers=h,
                     json={'channel': 'whatsapp', 'sender': '+15550009999', 'body': 'Hello first.'})
    assert refused.status_code == 422
    opened = c.post('/cx/im/conversations', headers=h,
                    json={'channel': 'telegram', 'sender': 'tg-user-1', 'body': 'Hello from Priyo.'})
    assert opened.status_code == 201, opened.text
    assert opened.json()['conversation']['state'] == 'open'


def test_im_reply_receipt_close_and_reopen(desk):
    c, h, state, *_ = desk
    _connect(c, h, 'whatsapp')
    c.post('/cx/im/ingest', headers=h, json={
        'channel': 'whatsapp', 'provider_message_id': 'wamid-2',
        'from_handle': '+15550002222', 'type': 'text', 'body': 'My order is late.'})
    conversation = c.get('/cx/im/conversations', headers=h).json()['items'][0]
    cid = conversation['id']
    reply = c.post('/cx/im/conversations/%s/messages' % cid, headers=h,
                   json={'body': 'Sorry to hear that — checking now.'})
    assert reply.status_code == 201, reply.text
    assert reply.json()['state'] == 'transport_accepted'
    assert reply.json()['provider_message_id'] is not None
    provider_id = reply.json()['provider_message_id']
    unknown = c.post('/cx/im/conversations/%s/receipts' % cid, headers=h,
                     json={'provider_message_id': 'wamid-nope', 'provider_status': 'delivered'})
    assert unknown.status_code == 404
    delivered = c.post('/cx/im/conversations/%s/receipts' % cid, headers=h,
                       json={'provider_message_id': provider_id, 'provider_status': 'delivered'})
    assert delivered.json()['delivery'] == 'delivered'
    assert delivered.json()['auto_retry'] is False
    read = c.post('/cx/im/conversations/%s/receipts' % cid, headers=h,
                  json={'provider_message_id': provider_id, 'provider_status': 'read'})
    assert read.json()['delivery'] == 'read'
    closed = c.post('/cx/im/conversations/%s/close' % cid, headers=h, json={})
    assert closed.json()['state'] == 'closed'
    refused = c.post('/cx/im/conversations/%s/messages' % cid, headers=h,
                     json={'body': 'Too late.'})
    assert refused.status_code == 409
    reopened = c.post('/cx/im/ingest', headers=h, json={
        'channel': 'whatsapp', 'provider_message_id': 'wamid-3',
        'from_handle': '+15550002222', 'type': 'text', 'body': 'Still waiting.'})
    assert reopened.json()['conversation']['state'] == 'open'


# --- Webhook receiver for a new channel --------------------------------------


def test_webhook_line_verifies_and_accepts_on_test_transport(desk):
    c, h, state, *_ = desk
    import json
    raw = json.dumps({'provider_message_id': 'line-1', 'from': 'u123',
                      'type': 'text', 'body': 'Hi from LINE'}).encode()
    # Not connected yet: refused before any signature work.
    assert c.post('/cx/webhooks/line', content=raw, headers=_signed(raw, b'anything')).status_code == 409
    _connect(c, h, 'line', webhook=True)
    assert c.post('/cx/webhooks/line', content=raw).status_code == 401  # no signature
    # Sign with the secret the test app itself was configured with
    # (as test_phase12_connections does); a hardcoded secret is wrong.
    secret = c.app.state.config.webhook_secret.get_secret_value().encode()
    first = c.post('/cx/webhooks/line', content=raw, headers=_signed(raw, secret))
    assert first.status_code == 202, first.text
    assert first.json()['accepted'] is True
    assert first.json()['article']['type'] == 'line message'
    again = c.post('/cx/webhooks/line', content=raw, headers=_signed(raw, secret))
    assert again.json()['duplicate'] is True
