"""Audit wave 1 widget: guest submission, thread visibility, diagnostics,
readiness (D55/D61-D67) on the local core.

Guest is the primary widget route because the signed-in cookie is
SameSite=Lax and never reaches a cross-site iframe. Tickets are tagged
fields.source='widget' (+ 'widget' tag) while the channel stays 'web'
so the desk's public-reply path keeps working.
"""
import uuid

import pytest
from sqlalchemy import select

from priyo_bridge import widget as widget_module
from priyo_bridge.core.models import CoreMessage, CoreTag, CoreTicket, CoreTicketTag
from test_core_accounts import ORIGIN, WRITE, _activate, _admin, _login, core  # noqa: F401

SHOP = 'https://shop.example'
GUEST_WRITE = {'X-Priyo-Request': '1'}


@pytest.fixture(autouse=True)
def _fresh_limits():
    widget_module._guest_hits.clear()
    widget_module._ping_hits.clear()
    yield
    widget_module._guest_hits.clear()
    widget_module._ping_hits.clear()


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    return client, sessions


def publish(client, **overrides):
    settings = client.get('/cx/widget/settings').json()
    payload = settings['settings'] | {'enabled': True, 'origins': [SHOP], 'tickets': True} | overrides
    saved = client.put('/cx/widget/settings', headers=WRITE,
                       json={'version': settings['version'], 'settings': payload})
    assert saved.status_code == 200, saved.text
    return saved.json()


def guest_payload(**overrides):
    return {'request_id': str(uuid.uuid4()), 'name': 'Guest Visitor',
            'email': 'guest@example.invalid', 'subject': 'Payment help',
            'message': 'My payment has not arrived.', 'origin': SHOP, 'website': ''} | overrides


def test_guest_submit_creates_source_widget_ticket_and_thread_shows_public_reply_only(desk):
    client, sessions = desk
    publish(client)
    created = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=guest_payload())
    assert created.status_code == 200, created.text
    body = created.json()
    ticket_id, token = body['ticket']['id'], body['token']
    assert body['ticket']['source'] == 'widget' and body['duplicate'] is False
    with sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        assert ticket.fields['source'] == 'widget'
        assert ticket.fields['guest_email'] == 'guest@example.invalid'
        assert ticket.channel == 'web'  # desk public-reply path keys off this
        tag = db.scalar(select(CoreTag).where(CoreTag.name == 'widget'))
        assert db.get(CoreTicketTag, (ticket_id, tag.id)) is not None
    # Ticket is visible in the workspace list with its source.
    rows = client.get('/cx/desk/tickets', params={'tag': 'widget'}).json()
    items = rows['items'] if isinstance(rows, dict) else rows
    assert any(row['id'] == ticket_id for row in items), rows
    # Agent public reply through the real desk route; private note must not leak.
    reply = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'web', 'body': 'We found your payment.'})
    assert reply.status_code == 200, reply.text
    note = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Internal: check ledger.'})
    assert note.status_code == 200, note.text
    thread = client.get(f'/cx/widget/guest/tickets/{ticket_id}', params={'origin': SHOP},
                        headers={'X-Priyo-Guest-Token': token})
    assert thread.status_code == 200, thread.text
    messages = thread.json()['messages']
    assert [m['from'] for m in messages] == ['you', 'support']
    assert 'We found your payment.' in messages[1]['body']
    assert all('Internal' not in m['body'] for m in messages)
    # Guest follow-up lands on the same ticket.
    follow = client.post(f'/cx/widget/guest/tickets/{ticket_id}/messages',
                         headers=GUEST_WRITE | {'X-Priyo-Guest-Token': token},
                         json={'message': 'Thank you!', 'origin': SHOP, 'website': ''})
    assert follow.status_code == 200, follow.text
    assert follow.json()['messages'][-1]['body'] == 'Thank you!'


def test_guest_route_origin_honeypot_header_and_token_guards(desk):
    client, _ = desk
    publish(client)
    wrong = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE,
                        json=guest_payload(origin='https://evil.example'))
    assert wrong.status_code == 403 and 'not on the support widget allowed-origins list' in wrong.json()['detail']
    assert client.post('/cx/widget/guest/tickets', json=guest_payload()).status_code == 403  # no custom header
    honeypot = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE,
                           json=guest_payload(website='https://spam.example'))
    assert honeypot.status_code == 422
    bad_email = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE,
                            json=guest_payload(email='not-an-email'))
    assert bad_email.status_code == 422
    created = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=guest_payload())
    ticket_id = created.json()['ticket']['id']
    forged = client.get(f'/cx/widget/guest/tickets/{ticket_id}', params={'origin': SHOP},
                        headers={'X-Priyo-Guest-Token': 'v1.9999999999.' + '0' * 64})
    assert forged.status_code == 404
    wrong_origin_thread = client.get(f'/cx/widget/guest/tickets/{ticket_id}',
                                     params={'origin': 'https://evil.example'},
                                     headers={'X-Priyo-Guest-Token': created.json()['token']})
    assert wrong_origin_thread.status_code == 403


def test_guest_idempotent_retry_and_rate_limit(desk):
    client, sessions = desk
    publish(client)
    payload = guest_payload()
    first = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=payload)
    again = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=payload)
    assert first.json()['ticket']['id'] == again.json()['ticket']['id']
    assert again.json()['duplicate'] is True
    with sessions() as db:
        assert len(db.scalars(select(CoreTicket)).all()) == 1
    # Per-email limit: 5/hour (the duplicate above also counted).
    statuses = [client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE,
                            json=guest_payload(subject=f'Request {i}')).status_code for i in range(6)]
    assert 429 in statuses, statuses


def test_unpublished_or_tickets_off_guest_route_is_honest(desk):
    client, _ = desk
    unpublished = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=guest_payload())
    assert unpublished.status_code == 404 and 'not published' in unpublished.json()['detail']
    publish(client, tickets=False)
    off = client.post('/cx/widget/guest/tickets', headers=GUEST_WRITE, json=guest_payload())
    assert off.status_code == 403 and 'switched off' in off.json()['detail']


def test_detection_ping_readiness_and_resolved_config(desk):
    client, _ = desk
    saved = publish(client, knowledge_base=1)
    # Knowledge set but nothing published: resolved config hides the tab,
    # readiness says why (empty KB is not a broken tab).
    assert saved['public']['knowledge_published'] is False
    items = {item['key']: item for item in saved['readiness']['items']}
    assert items['knowledge']['ok'] is False and 'no published articles' in items['knowledge']['detail']
    assert items['origins']['ok'] is True and items['modes']['ok'] is True
    assert client.get('/cx/widget/config').json()['knowledge_published'] is False
    # Loader ping from allowed and wrong origins both become visible.
    assert client.get('/cx/widget/ping.gif', params={'origin': SHOP, 'state': 'loaded'}).status_code == 204
    assert client.get('/cx/widget/ping.gif', params={'origin': 'https://wrong.example'}).status_code == 204
    assert client.post('/cx/widget/ping', json={'origin': SHOP, 'state': 'ready'}).json() == {'recorded': True}
    settings = client.get('/cx/widget/settings').json()
    detections = {row['origin']: row for row in settings['detections']}
    assert detections[SHOP]['state'] == 'ready' and detections[SHOP]['last_seen']
    assert 'https://wrong.example' in detections
    detected = {i['key']: i for i in settings['readiness']['items']}['detected']
    assert detected['ok'] is True and SHOP in detected['detail']


def test_publish_warnings_for_zero_origins_or_modes(desk):
    client, _ = desk
    settings = client.get('/cx/widget/settings').json()
    saved = client.put('/cx/widget/settings', headers=WRITE, json={
        'version': settings['version'],
        'settings': settings['settings'] | {'enabled': True, 'origins': [], 'tickets': False,
                                            'chat_topic': None, 'knowledge_base': None}})
    assert saved.status_code == 200, saved.text
    readiness = saved.json()['readiness']
    assert readiness['can_publish'] is False
    assert readiness['warnings'] and 'Published but not usable' in readiness['warnings'][0]
