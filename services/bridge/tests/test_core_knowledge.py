"""Phase 4 of the lightweight core: knowledge base storage and the public help centre, no Zammad.

The bridge's own publishing functions (knowledge_publish), the desk's
knowledge list and the portal help check run against the local core.
"""
import httpx
import pytest

from priyo_bridge import knowledge_publish as kp
from priyo_bridge.core import auth as core_auth
from priyo_bridge.core.transport import local_transport

from test_core_accounts import ORIGIN, WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def kb(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    cookie = 'priyo_session=' + client.cookies['priyo_session']
    native = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app), headers={'Cookie': cookie})
    guest = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app))
    yield client, native, guest
    native.close()
    guest.close()


def _publish(native, title='Resetting your PIN', body='<p>Open the app <script>x()</script>and tap <b>Reset PIN</b>.</p>', visibility='public'):
    locales = kp.resolve_locale_ids(native, locales=['en-us', 'bn'])
    assert locales == {'en-us': 1, 'bn': 2}
    answer_id = kp.create_native_answer(native, kb_id=1, category_id=1, locale_ids=locales,
                                        translations=[{'locale': 'en-us', 'title': title, 'body': body}])
    kp.set_answer_visibility(native, kb_id=1, answer_id=answer_id, visibility=visibility)
    assets = native.post('/api/v1/knowledge_bases/init', json={}).json()
    assert kp.verify_visibility(assets, answer_id, visibility)
    return answer_id


def test_publish_flow_of_the_bridge_works_on_the_core(kb):
    client, native, guest = kb
    answer_id = _publish(native)
    items = client.get('/cx/desk/knowledge').json()['items']
    assert [(i['title'], i['visibility']) for i in items] == [('Resetting your PIN', 'public')]
    article = client.get(f'/cx/desk/knowledge/{items[0]["id"]}').json()
    assert 'Reset PIN' in article['body'] and 'x()' not in article['body']  # sanitised when saved
    # Re-publish after an edit updates the same answer.
    ids = kp.translation_ids_for_answer(native.post('/api/v1/knowledge_bases/init', json={}).json(), answer_id)
    kp.update_native_answer(native, kb_id=1, answer_id=answer_id, category_id=1, locale_ids={'en-us': 1},
                            translations=[{'locale': 'en-us', 'title': 'Resetting your app PIN', 'body': '<p>New steps.</p>'}],
                            translation_ids={'en-us': ids[1]})
    assert [i['title'] for i in client.get('/cx/desk/knowledge').json()['items']] == ['Resetting your app PIN']
    # Revoke: archived articles leave the help centre.
    kp.set_answer_visibility(native, kb_id=1, answer_id=answer_id, visibility='archived')
    assert guest.get(f'/help/en-us/1/{answer_id}').status_code == 404


def test_public_help_centre_shows_only_public_articles(kb):
    client, native, guest = kb
    public = _publish(native)
    staff = _publish(native, title='Internal refund checklist', body='<p>Staff only.</p>', visibility='internal')
    root = guest.get('/help')
    assert root.status_code == 302 and root.headers['location'] == '/help/en-us'
    index = guest.get('/help/en-us')
    assert index.status_code == 200 and 'Resetting your PIN' in index.text and 'Internal refund' not in index.text
    page = guest.get(f'/help/en-us/1/{public}')
    assert '<div class="article-content">' in page.text and 'script' not in page.text
    assert guest.get(f'/help/en-us/1/{staff}').status_code == 404
    # Browsers get the same pages from the bridge.
    assert client.get('/help', follow_redirects=False).headers['location'] == '/help/en-us'
    assert 'Resetting your PIN' in client.get('/help/en-us?q=pin').text
    assert client.get('/help/assets/help.css').headers['content-type'].startswith('text/css')
    assert client.get('/cx/portal/help').json() == {'available': True}


def test_search_scopes(kb):
    _, native, guest = kb
    _publish(native)
    _publish(native, title='Internal refund checklist', body='<p>Staff only.</p>', visibility='internal')
    public = guest.post('/api/v1/knowledge_bases/search', json={'query': 'refund', 'flavor': 'public', 'locale': 'en-us'}).json()
    assert public == {'details': []}
    agent = native.post('/api/v1/knowledge_bases/search', json={'query': 'refund', 'flavor': 'agent', 'locale': 'en-us'}).json()
    assert [d['title'] for d in agent['details']] == ['Internal refund checklist']
    assert guest.post('/api/v1/knowledge_bases/search', json={'query': 'x', 'flavor': 'agent'}).status_code == 403
    found = guest.post('/api/v1/knowledge_bases/search', json={'query': 'pin', 'flavor': 'public', 'locale': 'en-us'}).json()['details']
    assert found[0]['url'].startswith('/help/en-us/1/')


def test_only_editors_write_and_drafts_stay_hidden(kb):
    client, native, guest = kb
    draft = kp.create_native_answer(native, kb_id=1, category_id=1, locale_ids={'en-us': 1},
                                    translations=[{'locale': 'en-us', 'title': 'Draft', 'body': '<p>Not ready</p>'}])
    assert guest.post('/api/v1/knowledge_bases/init', json={}).status_code == 401
    assert guest.post('/api/v1/knowledge_bases/1/answers', json={}).status_code == 401
    assert guest.get(f'/help/en-us/1/{draft}').status_code == 404
    # An agent (reader) does not see drafts and cannot publish.
    agent = native.post('/api/v1/users', json={'firstname': 'Reader', 'email': 'reader@priyo.example', 'role_ids': [2],
                                               'group_ids': {'1': ['full']}}).json()
    with client.app.state.sessions() as db:
        from priyo_bridge.core.models import CoreUser
        link = core_auth.issue_reset(db, db.get(CoreUser, agent['id']), ORIGIN, purpose='invite')
        db.commit()
    client.post('/cx/auth/logout', headers=WRITE)
    _activate(client, link, 'quiet meadow 4411')
    assert _login(client, 'reader@priyo.example', 'quiet meadow 4411').status_code == 200
    reader = httpx.Client(base_url='http://core.invalid', transport=local_transport(client.app),
                          headers={'Cookie': 'priyo_session=' + client.cookies['priyo_session']})
    assert reader.post('/api/v1/knowledge_bases/init', json={}).json()['KnowledgeBaseAnswer'] == {}
    assert reader.post(f'/api/v1/knowledge_bases/1/answers/{draft}/has_publishing_update', json={'published_at': '--now--'}).status_code == 403
    reader.close()


def test_chat_report_reads_the_bridges_own_chat_sessions(kb):
    client, native, _ = kb
    created = client.post('/cx/chat/sessions', json={'visitor_id': 'visitor-1'}, headers=WRITE)
    assert created.status_code == 201, created.text
    report = client.get('/cx/desk/reports/chat', params={'days': 7})
    assert report.status_code == 200, report.text
    assert report.json()['totals']['started'] == 1 and report.json()['totals']['waiting_now'] == 1
