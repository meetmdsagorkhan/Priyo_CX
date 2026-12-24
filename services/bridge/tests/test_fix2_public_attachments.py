"""Fix round 2, builder 2: attachments end to end, public KB reader
interaction, portal guest + email honesty (A2-A-1, A2-D-1/2/3/5/6/9/
10/11/15).

Local core only, synthetic data. The scanner is a test callable on
app.state (the production path is the bundled clamd service, which
compose now starts by default — asserted below from the file).
"""
import base64
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge import knowledge_publish as kp
from priyo_bridge.core import auth as core_auth
from priyo_bridge.core import knowledge as core_knowledge
from priyo_bridge.core.models import CoreMailAccount, CoreOutbox, CoreTicket
from priyo_bridge.core.transport import local_transport
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge import portal_create
from test_core_accounts import ORIGIN, PASSWORD, WRITE, _activate, _admin, _login, core  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
TXT = base64.b64encode(b'hello attachment').decode()
WRITE_GUEST = {'X-Priyo-Request': '1'}


@pytest.fixture(autouse=True)
def _fresh_limits():
    core_knowledge._reader_hits.clear()
    portal_create._portal_guest_hits.clear()
    core_auth._attempts.clear()
    yield
    core_knowledge._reader_hits.clear()
    portal_create._portal_guest_hits.clear()
    core_auth._attempts.clear()


@pytest.fixture
def desk(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    native = httpx.Client(base_url='http://core.invalid',
                          transport=local_transport(client.app),
                          headers={'Cookie': cookie})
    yield client, sessions, native
    native.close()


def publish_article(native, title='Resetting your PIN', visibility='public'):
    locales = kp.resolve_locale_ids(native, locales=['en-us', 'bn'])
    answer_id = kp.create_native_answer(
        native, kb_id=1, category_id=1, locale_ids=locales,
        translations=[{'locale': 'en-us', 'title': title, 'body': '<p>Steps.</p>'}])
    kp.set_answer_visibility(native, kb_id=1, answer_id=answer_id, visibility=visibility)
    return answer_id


def enable_registration(client):
    """Local signshow reads settings; turn customer signup on."""
    from priyo_bridge.core.models import CoreSetting
    with client.app.state.sessions.begin() as db:
        for key in ('user_create_account', 'user_lost_password'):
            row = db.get(CoreSetting, key)
            if row is None:
                db.add(CoreSetting(key=key, value={'value': True}))
            else:
                row.value = {'value': True}


def add_mail_sender(sessions):
    with sessions.begin() as db:
        db.add(CoreMailAccount(email='support@example.invalid', group_id=1,
                               username='support@example.invalid',
                               smtp_host='smtp.example.invalid',
                               active=True, mode='live'))


# ---------------------------------------------------------------- scanner wiring

def test_scanner_is_default_stack_not_opt_in():
    compose = (ROOT / 'deploy/compose.priyo.yml').read_text()
    assert 'profiles:' not in compose
    assert 'BRIDGE_CLAMD_HOST: ${BRIDGE_CLAMD_HOST:-priyo-clamd}' in compose
    assert 'priyo-clamd:' in compose


# ---------------------------------------------------------------- public KB

def test_public_comment_pending_then_approved_visible_and_helpful_vote(desk):
    client, sessions, native = desk
    answer_id = publish_article(native)
    page = client.get(f'/help/en-us/1/{answer_id}')
    assert page.status_code == 200
    assert 'Was this article helpful?' in page.text
    assert 'Add a comment' in page.text and 'No comments yet' in page.text

    posted = client.post(f'/help/en-us/1/{answer_id}/comments',
                         data={'name': 'Reader One', 'body': 'This helped, thanks!', 'website': ''},
                         follow_redirects=False)
    assert posted.status_code == 303, posted.text
    page = client.get(f'/help/en-us/1/{answer_id}')
    assert 'This helped, thanks!' not in page.text  # pending, not shown

    queue = client.get('/cx/desk/knowledge/moderation').json()
    assert len(queue['waiting']) == 1
    comment_id = queue['waiting'][0]['id']
    assert client.post(f'/cx/desk/knowledge/moderation/{comment_id}/approve',
                       headers=WRITE, json={}).status_code == 200
    page = client.get(f'/help/en-us/1/{answer_id}')
    assert 'This helped, thanks!' in page.text and 'Reader One' in page.text
    assert 'Comments (1)' in page.text

    voted = client.post(f'/help/en-us/1/{answer_id}/feedback',
                        data={'helpful': 'yes', 'comment': 'Clear steps', 'website': ''},
                        follow_redirects=False)
    assert voted.status_code == 303
    page = client.get(f'/help/en-us/1/{answer_id}')
    assert '1 of 1 readers found this article helpful.' in page.text
    with sessions() as db:
        feedback = db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_feedback')).all()
        assert len(feedback) == 1 and feedback[0].data['helpful'] is True


def test_public_comment_honeypot_and_internal_article_refused(desk):
    client, sessions, native = desk
    answer_id = publish_article(native)
    assert client.post(f'/help/en-us/1/{answer_id}/comments',
                       data={'name': 'Bot', 'body': 'spam spam', 'website': 'x'},
                       follow_redirects=False).status_code == 422
    staff = publish_article(native, title='Internal checklist', visibility='internal')
    assert client.get(f'/help/en-us/1/{staff}').status_code == 404
    assert client.post(f'/help/en-us/1/{staff}/comments',
                       data={'name': 'Reader', 'body': 'hello there', 'website': ''},
                       follow_redirects=False).status_code == 404


def test_disabled_category_hides_publicly_and_reenable_restores(desk):
    client, sessions, native = desk
    answer_id = publish_article(native)
    assert 'Resetting your PIN' in client.get('/help/en-us').text
    categories = client.get('/cx/desk/knowledge/categories?include_inactive=true').json()['items']
    general = next(c for c in categories if c['native_category_id'] == 1)
    assert client.post(f"/cx/desk/knowledge/categories/{general['id']}/disable",
                       headers=WRITE, json={}).status_code == 200
    assert 'Resetting your PIN' not in client.get('/help/en-us').text
    assert client.get('/help/en-us/1').status_code == 404
    assert client.get(f'/help/en-us/1/{answer_id}').status_code == 404
    assert 'Resetting your PIN' not in client.get('/help/en-us?q=Resetting').text
    # Desk still sees it, so it can be managed and re-enabled.
    assert client.get('/cx/desk/knowledge').json()['items']
    assert client.post(f"/cx/desk/knowledge/categories/{general['id']}/enable",
                       headers=WRITE, json={}).status_code == 200
    assert client.get(f'/help/en-us/1/{answer_id}').status_code == 200


def test_public_article_attachment_scan_gated(desk):
    client, sessions, native = desk
    answer_id = publish_article(native)
    items = client.get('/cx/desk/knowledge').json()['items']
    translation_id = items[0]['id']
    # No scanner: upload refused honestly, nothing stored.
    refused = client.post(f'/cx/desk/knowledge/articles/{translation_id}/attachments',
                          headers=WRITE, json={'filename': 'guide.txt', 'data': TXT})
    assert refused.status_code == 424, refused.text
    client.app.state.attachment_scanner = lambda content: None
    uploaded = client.post(f'/cx/desk/knowledge/articles/{translation_id}/attachments',
                           headers=WRITE, json={'filename': 'guide.txt', 'data': TXT})
    assert uploaded.status_code == 201, uploaded.text
    page = client.get(f'/help/en-us/1/{answer_id}')
    assert 'guide.txt' in page.text and 'Attachments' in page.text
    got = client.get(f'/help/en-us/1/{answer_id}/attachments/guide.txt')
    assert got.status_code == 200 and got.content == b'hello attachment'
    # Scanner disappears: download refuses, no bytes.
    del client.app.state.attachment_scanner
    assert client.get(f'/help/en-us/1/{answer_id}/attachments/guide.txt').status_code == 424
    assert client.get(
        f'/cx/desk/knowledge/articles/{translation_id}/attachments/guide.txt').status_code == 424
    # Remove (manager) works without releasing bytes.
    removed = client.post(
        f'/cx/desk/knowledge/articles/{translation_id}/attachments/guide.txt/delete',
        headers=WRITE, json={})
    assert removed.status_code == 200, removed.text
    listing = client.get(f'/cx/desk/knowledge/articles/{translation_id}/attachments').json()
    assert listing['items'] == [] and listing['attachment_uploads'] is False


# ---------------------------------------------------------------- drafts honesty

def draft_payload(**overrides):
    payload = {'group_id': 1, 'title': 'Payment help', 'body': 'Check the batch.',
               'audience': 'public', 'locale': 'en-us'}
    payload.update(overrides)
    return payload


def test_audience_visible_contradiction_refused(desk):
    client, sessions, native = desk
    bad = client.post('/cx/desk/knowledge/drafts', headers=WRITE,
                      json=draft_payload(visible_to='agents'))
    assert bad.status_code == 422, bad.text
    bad2 = client.post('/cx/desk/knowledge/drafts', headers=WRITE,
                       json=draft_payload(audience='internal', visible_to='public'))
    assert bad2.status_code == 422
    ok = client.post('/cx/desk/knowledge/drafts', headers=WRITE, json=draft_payload())
    assert ok.status_code == 201, ok.text
    assert ok.json()['visible_to'] == 'public'  # default mirrors audience
    patched = client.patch(f"/cx/desk/knowledge/drafts/{ok.json()['id']}",
                           headers=WRITE, json={'visible_to': 'departments',
                                                'visible_group_ids': [1]})
    assert patched.status_code == 422


def test_internal_publication_label_and_other_managers_flag(desk):
    client, sessions, native = desk
    created = client.post('/cx/desk/knowledge/drafts', headers=WRITE,
                          json=draft_payload(audience='internal', title='Staff steps'))
    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft['publication_label'] is None
    listed = client.get('/cx/desk/knowledge/drafts').json()['items']
    mine = next(d for d in listed if d['id'] == draft['id'])
    assert mine['other_managers_exist'] is False  # sole manager so far
    # A second active manager appears: the UI must stop offering self-approve.
    _admin(sessions, email='second@priyo.example')
    listed = client.get('/cx/desk/knowledge/drafts').json()['items']
    mine = next(d for d in listed if d['id'] == draft['id'])
    assert mine['other_managers_exist'] is True
    # Server enforcement unchanged.
    refused = client.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve",
                          headers=WRITE, json={'self_approve': True, 'acknowledge': True})
    assert refused.status_code == 403


def test_gallery_upload_and_download_scan_gated(desk):
    client, sessions, native = desk
    png = base64.b64encode(b'\x89PNG fake').decode()
    refused = client.post('/cx/desk/knowledge/gallery/items', headers=WRITE, json={
        'group_id': 1, 'name': 'steps.png', 'mime': 'image/png', 'content_b64': png})
    assert refused.status_code == 424
    client.app.state.attachment_scanner = lambda content: None
    created = client.post('/cx/desk/knowledge/gallery/items', headers=WRITE, json={
        'group_id': 1, 'name': 'steps.png', 'mime': 'image/png', 'content_b64': png})
    assert created.status_code == 201, created.text
    item_id = created.json()['id']
    listing = client.get('/cx/desk/knowledge/gallery/items').json()
    assert listing['attachment_uploads'] is True and len(listing['items']) == 1
    del client.app.state.attachment_scanner
    assert client.get(f'/cx/desk/knowledge/gallery/items/{item_id}').status_code == 424


# ---------------------------------------------------------------- portal guest

def guest_payload(**overrides):
    payload = {'request_id': str(uuid.uuid4()), 'name': 'Guest Reader',
               'email': 'guest@example.invalid', 'subject': 'Payment help',
               'message': 'My payment has not arrived.', 'website': ''}
    payload.update(overrides)
    return payload


def test_portal_guest_create_thread_reply_and_attachment(desk):
    client, sessions, native = desk
    options = client.get('/cx/portal/account-options').json()
    assert options['guest_requests'] is True
    assert options['email_configured'] is False
    assert options['attachment_uploads'] is False

    # Attachment without scanner: honest refusal, no ticket.
    refused = client.post('/cx/portal/guest/tickets', headers=WRITE_GUEST,
                          json=guest_payload(attachments=[{'filename': 'proof.txt', 'data': TXT}]))
    assert refused.status_code == 424, refused.text

    client.app.state.attachment_scanner = lambda content: None
    created = client.post('/cx/portal/guest/tickets', headers=WRITE_GUEST,
                          json=guest_payload(attachments=[{'filename': 'proof.txt', 'data': TXT}]))
    assert created.status_code == 200, created.text
    ticket_id, token = created.json()['ticket']['id'], created.json()['token']
    assert created.json()['ticket']['source'] == 'portal'
    with sessions() as db:
        assert db.get(CoreTicket, ticket_id).fields['source'] == 'portal'

    headers = {'X-Priyo-Guest-Token': token}
    thread = client.get(f'/cx/portal/guest/tickets/{ticket_id}', headers=headers).json()
    assert thread['ticket']['source'] == 'portal'
    attachment = thread['messages'][0]['attachments'][0]
    assert attachment['filename'] == 'proof.txt'

    # Agent public reply + private note: only the reply reaches the guest.
    assert client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'web', 'body': 'We found it.'}).status_code == 200
    assert client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Internal ledger note.'}).status_code == 200
    thread = client.get(f'/cx/portal/guest/tickets/{ticket_id}', headers=headers).json()
    bodies = [m['body'] for m in thread['messages']]
    assert 'We found it.' in bodies and 'Internal ledger note.' not in bodies

    got = client.get(f"/cx/portal/guest/tickets/{ticket_id}/attachments/{attachment['id']}",
                     headers=headers)
    assert got.status_code == 200 and got.content == b'hello attachment'
    removed = client.post(
        f"/cx/portal/guest/tickets/{ticket_id}/attachments/{attachment['id']}/delete",
        headers={**headers, **WRITE_GUEST}, json={})
    assert removed.status_code == 200, removed.text
    thread = client.get(f'/cx/portal/guest/tickets/{ticket_id}', headers=headers).json()
    assert thread['messages'][0]['attachments'] == []

    reply = client.post(f'/cx/portal/guest/tickets/{ticket_id}/messages',
                        headers={**headers, **WRITE_GUEST},
                        json={'message': 'Thank you, it arrived.', 'website': ''})
    assert reply.status_code == 200, reply.text
    assert 'Thank you, it arrived.' in [m['body'] for m in reply.json()['messages']]
    # Wrong token sees nothing.
    assert client.get(f'/cx/portal/guest/tickets/{ticket_id}',
                      headers={'X-Priyo-Guest-Token': 'wrong'}).status_code == 404


def test_ticket_attachment_list_scanner_and_visibility(desk):
    client, sessions, native = desk
    created = client.post('/cx/portal/guest/tickets', headers=WRITE_GUEST, json=guest_payload())
    ticket_id = created.json()['ticket']['id']
    listing = client.get(f'/cx/desk/tickets/{ticket_id}/attachments').json()
    assert listing['attachment_uploads'] is False
    assert listing['attachment_scanner']['configured'] is False
    client.app.state.attachment_scanner = lambda content: None
    note = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE, json={
        'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Files attached: proof.txt',
        'attachments': [{'filename': 'proof.txt', 'data': TXT}]})
    assert note.status_code == 200, note.text
    listing = client.get(f'/cx/desk/tickets/{ticket_id}/attachments').json()
    assert listing['attachment_uploads'] is True
    assert listing['items'][0]['visibility'] == 'private'


# ---------------------------------------------------------------- email honesty

def register_payload(email='new@example.invalid'):
    return {'firstname': 'Test', 'lastname': 'Customer', 'email': email,
            'password': 'priyo2026!'}


def test_registration_without_mail_is_unconfirmed_and_signin_works(desk):
    client, sessions, native = desk
    enable_registration(client)
    # Sign out the admin so registration is the public flow.
    client.post('/cx/auth/logout', headers=WRITE, json={})
    created = client.post('/cx/portal/register', headers=WRITE_GUEST, json=register_payload())
    assert created.status_code == 201, created.text
    body = created.json()
    assert body['confirmation_required'] is False and body['email_confirmed'] is False
    assert 'not confirmed' in body['message'] and 'Check your email' not in body['message']
    with sessions() as db:
        assert db.scalar(select(CoreOutbox).where(
            CoreOutbox.purpose == 'registration_confirmation')) is None
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'test_mail_outbox')) is None
        row = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_registrations'))
        assert row.data['status'] == 'unconfirmed_no_mail' and row.data['token_hash'] is None
    signed_in = client.post('/cx/auth/login', headers=WRITE,
                            json={'email': 'new@example.invalid', 'password': 'priyo2026!'})
    assert signed_in.status_code == 200, signed_in.text


def test_registration_with_mail_confirms_before_signin(desk):
    client, sessions, native = desk
    enable_registration(client)
    add_mail_sender(sessions)
    client.post('/cx/auth/logout', headers=WRITE, json={})
    created = client.post('/cx/portal/register', headers=WRITE_GUEST, json=register_payload())
    assert created.status_code == 201, created.text
    assert created.json()['confirmation_required'] is True
    with sessions() as db:
        queued = db.scalar(select(CoreOutbox).where(
            CoreOutbox.purpose == 'registration_confirmation'))
        assert queued is not None and queued.recipient == 'new@example.invalid'
        body = queued.payload['body']
    blocked = client.post('/cx/auth/login', headers=WRITE,
                          json={'email': 'new@example.invalid', 'password': 'priyo2026!'})
    assert blocked.status_code == 403, blocked.text
    assert 'Confirm your email' in blocked.text
    token = body.split('#portal?verify=')[1].split()[0]
    verified = client.post('/cx/portal/register/verify', headers=WRITE_GUEST, json={'token': token})
    assert verified.status_code == 200, verified.text
    signed_in = client.post('/cx/auth/login', headers=WRITE,
                            json={'email': 'new@example.invalid', 'password': 'priyo2026!'})
    assert signed_in.status_code == 200, signed_in.text


def test_recovery_without_mail_is_honest_503(desk):
    client, sessions, native = desk
    enable_registration(client)
    refused = client.post('/cx/portal/recover', headers=WRITE_GUEST,
                          json={'email': 'someone@example.invalid'})
    assert refused.status_code == 503, refused.text
    assert 'cannot be sent' in refused.text
    with sessions() as db:
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'portal_recovery_requests')) is None
        assert db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'test_mail_outbox')) is None
