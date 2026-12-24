"""Wave 3 G3: D27 public help centre, portal privacy, attachments
scanner honesty, onboarding checklist, Bangla search (fixtures only)."""
import base64
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from priyo_bridge import knowledge_publish as kp
from priyo_bridge.attachments import Upload, prepare_uploads, scanner_status
from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.knowledge import _dhaka_date
from priyo_bridge.core.transport import local_transport
from priyo_bridge.portal import public_articles

from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def kb(core):  # noqa: F811
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    native = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app),
                          headers={'Cookie': cookie})
    guest = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app))
    yield client, native, guest
    native.close()
    guest.close()


def _publish(native, translations, visibility='public'):
    locales = kp.resolve_locale_ids(native, locales=['en-us', 'bn'])
    answer_id = kp.create_native_answer(
        native, kb_id=1, category_id=1, locale_ids=locales, translations=translations)
    kp.set_answer_visibility(native, kb_id=1, answer_id=answer_id, visibility=visibility)
    return answer_id


def test_d27_help_centre_is_branded_public_first_with_paths_and_footer(kb):
    client, native, guest = kb
    answer_id = _publish(native, [
        {'locale': 'en-us', 'title': 'Resetting your PIN', 'body': '<p>Tap Reset PIN.</p>'},
        {'locale': 'bn', 'title': 'পিন রিসেট করা', 'body': '<p>পিন রিসেট বোতামে চাপ দিন।</p>'},
    ])
    # Guest (no sign-in) reads index, category and article.
    index = guest.get('/help/en-us')
    assert index.status_code == 200
    for marker in ('Priyo Help Centre', 'help-header', 'help-logo', 'Categories',
                   'Resetting your PIN', 'My requests', 'Staff sign-in',
                   'New support request', 'help-footer', 'Asia/Dhaka',
                   'role="search"', '/help/bn'):
        assert marker in index.text, marker
    assert guest.get('/help/en-us/1').status_code == 200
    article = guest.get(f'/help/en-us/1/{answer_id}')
    assert article.status_code == 200 and 'Tap Reset PIN' in article.text
    assert 'Last updated:' in article.text and 'Back to help home' in article.text
    # Bangla chrome + Bangla article + Bangla search.
    bn = guest.get('/help/bn')
    assert 'প্রিয় সহায়তা কেন্দ্র' in bn.text and 'পিন রিসেট করা' in bn.text
    assert 'কর্মী সাইন-ইন' in bn.text
    found = guest.get('/help/bn', params={'q': 'পিন'})
    assert 'পিন রিসেট করা' in found.text
    api_found = guest.post('/api/v1/knowledge_bases/search',
                           json={'query': 'পিন রিসেট', 'flavor': 'public', 'locale': 'bn'}).json()
    assert [d['title'] for d in api_found['details']] == ['পিন রিসেট করা']
    # 404 keeps brand, nav and a route back.
    missing = guest.get('/help/en-us/1/999999')
    assert missing.status_code == 404
    assert 'Priyo Help Centre' in missing.text and 'Back to help home' in missing.text
    css = guest.get('/help/assets/help.css').text
    assert '#063e2d' in css and '#196e4b' in css  # evergreen rail/primary


def test_d27_empty_help_centre_is_honest_with_contact_path(kb):
    _, _, guest = kb
    index = guest.get('/help/en-us')
    assert 'No articles have been published yet.' in index.text
    assert 'new support request' in index.text.lower()
    assert '/priyo/workspace/#portal?new=1' in index.text


def test_portal_public_articles_never_include_private_notes():
    rows = [
        {'id': 1, 'ticket_id': 7, 'internal': False, 'body': 'public reply'},
        {'id': 2, 'ticket_id': 7, 'internal': True, 'body': 'PRIVATE NOTE SECRET'},
        {'id': 3, 'ticket_id': 7, 'body': 'missing visibility'},
        {'id': 4, 'ticket_id': 8, 'internal': False, 'body': 'other ticket'},
    ]
    user = SimpleNamespace()
    import priyo_bridge.portal as portal
    original = portal.ticket_articles
    portal.ticket_articles = lambda u, tid: rows
    try:
        shown = public_articles(user, 7)
    finally:
        portal.ticket_articles = original
    assert [r['id'] for r in shown] == [1]
    assert 'PRIVATE' not in str(shown)


def test_attachment_validation_and_scanner_honesty():
    def upload(name, content):
        return Upload(filename=name, data=base64.b64encode(content).decode())
    assert prepare_uploads([upload('a.txt', b'hello')])[0][0]['mime-type'] == 'text/plain'
    with pytest.raises(HTTPException) as bad_type:
        prepare_uploads([upload('a.exe', b'MZ....')])
    assert bad_type.value.status_code == 422
    with pytest.raises(HTTPException) as mismatch:
        prepare_uploads([upload('a.pdf', b'not a pdf')])
    assert mismatch.value.status_code == 422
    with pytest.raises(HTTPException) as too_many:
        prepare_uploads([upload(f'f{i}.txt', b'x') for i in range(4)])
    assert too_many.value.status_code == 413
    with pytest.raises(HTTPException) as empty:
        prepare_uploads([SimpleNamespace(filename='a.txt', data='')])
    assert empty.value.status_code in (413, 422)

    def request(configured):
        config = SimpleNamespace(clamd_host='scanner' if configured else '')
        return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(config=config)))
    absent = scanner_status(request(False))
    assert absent['configured'] is False and absent['state'] == 'unavailable'
    assert 'never accepted unscanned' in absent['detail']
    ready = scanner_status(request(True))
    assert ready['configured'] is True and 'before download' in ready['detail']


def test_onboarding_checklist_reflects_real_state(kb):
    client, _, _ = kb
    data = client.get('/cx/desk/onboarding').json()
    assert [s['key'] for s in data['steps']] == ['channel', 'team', 'test', 'live']
    by_key = {s['key']: s for s in data['steps']}
    # Fresh fixture: no live channel, one admin, nothing live yet.
    assert by_key['channel']['status'] == 'todo'
    assert by_key['team']['status'] == 'todo'
    assert by_key['live']['status'] == 'todo'
    assert data['complete'] is False and data['total'] == 4
    assert any(g['href'] == '/help' for g in data['guides'])
    # Guest cannot read it.
    client.post('/cx/auth/logout', headers=WRITE)
    client.cookies.clear()
    assert client.get('/cx/desk/onboarding').status_code in (401, 403)


def test_dhaka_date_is_dd_mmm_yyyy():
    assert _dhaka_date('2026-12-23T20:30:00Z') == '24 Dec 2026'  # +06 crosses midnight
    assert _dhaka_date('2026-01-05T00:00:00Z') == '05 Jan 2026'
    assert _dhaka_date(None) == ''
