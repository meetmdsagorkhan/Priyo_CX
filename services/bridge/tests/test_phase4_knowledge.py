"""Phase 4 — knowledge authoring + real multilingual qualification.

Local-only: the native Zammad API is replaced by a delegating test
double (``kb_transport``) that implements the native contract as
Zammad 7.3.0 actually serves it — the ``/api/v1/knowledge_bases/init``
bundle carries the ``KnowledgeBase::Locale`` rows (ids, no codes),
``GET /help`` redirects to the primary locale's help root
(``/help/{code}``), and ``POST /api/v1/knowledge_bases/search``
resolves a locale code server-side and returns the KB-name
translation detail the bundle maps to the kb-locale id — plus
``POST .../answers`` to create, ``POST .../answers/{id}/has_publishing_update``
to set ``published_at`` / ``internal_at`` / ``archived_at``
(``'--now--'`` for the target timestamp, ``null`` for the other two),
and ``PATCH .../answers/{id}`` for content edits only (a
timestamp-only PATCH is refused, as live Zammad 7.3.0 refused it in
CI run 5, 2026-12-05) — against the same in-memory ``state`` the
agent library, insertion and widget search read from. A single state
mutation (archiving) therefore has to disappear from *both* the agent
library and the public portal search, which is what the revocation
tests assert.

What these tests do NOT prove: that a live Zammad 7.3.0 accepts
this exact content-edit PATCH payload, or that its search backend
matches a KB-name title the way the double does. That is the
``scripts/test_native.py`` publish/revoke probe, deferred to CI at
the final push.
"""
import base64
import json
from datetime import datetime, timezone

import httpx
import pytest

from test_inbox import desk  # noqa: F401

from priyo_bridge.knowledge_publish import (
    NativeKnowledgeError,
    resolve_locale_ids,
    set_answer_visibility,
    verify_visibility,
)

EN_TITLE = 'Payment help'
BN_TITLE = 'পেমেন্ট সহায়তা'
EN_BODY = '<p>Check the settlement batch and confirm clearing status.</p>'
BN_BODY = '<p>সেটেলমেন্ট ব্যাচ যাচাই করুন এবং ক্লিয়ারিং স্থিতি নিশ্চিত করুন।</p>'

# The double's internal locale-code map: real Zammad knows each
# kb-locale's code server-side (the ``locales`` table); no bridge read
# returns it. The double keeps it internal, exactly as native does —
# the bridge must discover codes from the /help redirect and the
# search, never from this map.
_KB_LOCALE_CODES = {1: 'en-us', 2: 'bn'}


def install_kb(desk_fixture):
    """Swap the native transport for a delegating double (KB paths here, rest to the desk fixture handler)."""
    c, h, state, as_user, *_ = desk_fixture
    base_handler = c.app.state.native_transport.handler
    c.app.state.native_transport = httpx.MockTransport(
        lambda request, _b=base_handler: _dispatch(request, state, _b))
    return c, h, state, as_user


def _dispatch(request, state, base_handler):
    path = request.url.path
    if path == '/help' and request.method == 'GET':
        # Real Zammad redirects /help to the primary locale's help root
        # (KnowledgeBase::Public::CategoriesController#forward_root).
        locales = state['knowledge_assets'].get('KnowledgeBase::Locale', {})
        primary = next((row for row in locales.values() if row.get('primary') is True), None)
        code = _KB_LOCALE_CODES.get(primary.get('id')) if isinstance(primary, dict) else None
        if not code:
            return httpx.Response(404)
        return httpx.Response(302, headers={'Location': f'/help/{code}'})
    if path == '/api/v1/knowledge_bases/1/answers' and request.method == 'POST':
        data = json.loads(request.content)
        answer_id = state.get('kb_next_answer', 50)
        state['kb_next_answer'] = answer_id + 1
        assets = state['knowledge_assets']
        answers = assets.setdefault('KnowledgeBase::Answer', {})
        translations = assets.setdefault('KnowledgeBase::Answer::Translation', {})
        contents = state['knowledge_contents'].setdefault(
            'KnowledgeBase::Answer::Translation::Content', {})
        answers[str(answer_id)] = {'id': answer_id, 'category_id': data['category_id'],
                                   'published_at': None, 'internal_at': None, 'archived_at': None}
        created = []
        for index, item in enumerate(data['translations_attributes']):
            tid, cid = answer_id + 100 + index, answer_id + 200 + index
            translations[str(tid)] = {'id': tid, 'answer_id': answer_id, 'content_id': cid,
                                     'kb_locale_id': item['kb_locale_id'], 'title': item['title']}
            contents[str(cid)] = {'id': cid, 'body': item['content_attributes']['body']}
            created.append({'id': tid})
        return httpx.Response(201, json={'id': answer_id, 'translations_attributes': created})
    if path.startswith('/api/v1/knowledge_bases/1/answers/') and request.method == 'POST' and path.endswith('/has_publishing_update'):
        # The dedicated visibility endpoint (Zammad 7.3.0
        # HasPublishing#has_publishing_update): only the four timestamp
        # fields are permitted; '--now--' means now on the server.
        if state.get('kb_patch_status'):
            return httpx.Response(state['kb_patch_status'], json={'error': 'Synthetic native failure'})
        answer_id = int(path.rsplit('/', 2)[1])
        answer = state['knowledge_assets']['KnowledgeBase::Answer'][str(answer_id)]
        payload = json.loads(request.content)
        now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        for field in ('published_at', 'internal_at', 'archived_at'):
            value = payload.get(field)
            answer[field] = now if value == '--now--' else value
        return httpx.Response(200, json=dict(answer))
    if path.startswith('/api/v1/knowledge_bases/1/answers/') and request.method == 'PATCH':
        if state.get('kb_patch_status'):
            return httpx.Response(state['kb_patch_status'], json={'error': 'Synthetic native failure'})
        answer_id = int(path.rsplit('/', 1)[1])
        answer = state['knowledge_assets']['KnowledgeBase::Answer'][str(answer_id)]
        payload = json.loads(request.content)
        # Live Zammad 7.3.0 refuses a timestamp-only PATCH (CI run 5,
        # 2026-12-05): visibility goes through has_publishing_update;
        # PATCH is for content edits (translations, category).
        if (not payload.get('translations_attributes') and not payload.get('category_id')
                and any(key in payload for key in ('published_at', 'internal_at', 'archived_at'))):
            return httpx.Response(422, json={'error': 'Visibility changes use has_publishing_update.'})
        answer.update(payload)
        return httpx.Response(200, json=dict(answer))
    if path == '/api/v1/knowledge_bases/search' and request.method == 'POST':
        data = json.loads(request.content)
        if data.get('index') == 'KnowledgeBase::Translation':
            # Locale resolution (see knowledge_publish._derive_locale_id):
            # the server resolves the requested code and returns the
            # KB-name translation detail for that locale only.
            code = data.get('locale')
            query = data.get('query', '').casefold()
            details = []
            for row in state['knowledge_assets'].get('KnowledgeBase::Translation', {}).values():
                if _KB_LOCALE_CODES.get(row.get('kb_locale_id')) != code:
                    continue
                if query and query not in row.get('title', '').casefold():
                    continue
                details.append({'id': row['id'], 'type': 'KnowledgeBase::Translation',
                                'title': row['title'], 'url': f'/help/{code}',
                                'body': row.get('footer_note', '') or ''})
            return httpx.Response(200, json={
                'result': [{'type': 'KnowledgeBase::Translation', 'id': d['id']} for d in details],
                'details': details})
        query = data.get('query', '').casefold()
        details = []
        assets = state['knowledge_assets']
        answers = assets.get('KnowledgeBase::Answer', {})
        contents = state['knowledge_contents'].get('KnowledgeBase::Answer::Translation::Content', {})
        for row in assets.get('KnowledgeBase::Answer::Translation', {}).values():
            answer = answers.get(str(row['answer_id']), {})
            from priyo_bridge.knowledge_visibility import effective_visibility
            if effective_visibility(answer) != 'public':
                continue
            if query and query not in row.get('title', '').casefold():
                continue
            body = (contents.get(str(row['content_id'])) or {}).get('body', '')
            details.append({'type': 'KnowledgeBase::Answer::Translation', 'title': row['title'],
                            'body': body, 'url': f"/help/en-us/20/{row['answer_id']}"})
        return httpx.Response(200, json={'details': details})
    return base_handler(request)


def seed_category(state):
    state['knowledge_assets'] = {
        'KnowledgeBase::Answer': {},
        'KnowledgeBase::Category': {'20': {'id': 20}},
        'KnowledgeBase::Category::Translation': {
            '1': {'category_id': 20, 'kb_locale_id': 1, 'title': 'Payments'},
            '2': {'category_id': 20, 'kb_locale_id': 2, 'title': 'পেমেন্ট'}},
        'KnowledgeBase::Answer::Translation': {},
        # Real Zammad init-bundle shape: locale rows carry ids and the
        # primary flag, no codes; the KB-name translation exists for
        # every configured locale.
        'KnowledgeBase::Locale': {
            '1': {'id': 1, 'knowledge_base_id': 1, 'system_locale_id': 1, 'primary': True, 'active': True},
            '2': {'id': 2, 'knowledge_base_id': 1, 'system_locale_id': 2, 'primary': False, 'active': True}},
        'KnowledgeBase::Translation': {
            '1': {'id': 1, 'kb_locale_id': 1, 'title': 'Priyo Knowledge Base', 'footer_note': '© Priyo'},
            '2': {'id': 2, 'kb_locale_id': 2, 'title': 'প্রিয় জ্ঞানভাণ্ডার', 'footer_note': '© Priyo'}},
    }
    state['knowledge_contents'] = {}


def seed_published_article(state):
    seed_category(state)
    state['knowledge_assets']['KnowledgeBase::Answer'] = {
        '10': {'id': 10, 'category_id': 20, 'published_at': '2026-11-20T00:00:00Z'}}
    state['knowledge_assets']['KnowledgeBase::Answer::Translation'] = {
        '11': {'id': 11, 'answer_id': 10, 'content_id': 31, 'kb_locale_id': 1, 'title': EN_TITLE},
        '12': {'id': 12, 'answer_id': 10, 'content_id': 32, 'kb_locale_id': 2, 'title': BN_TITLE}}
    state['knowledge_contents'] = {'KnowledgeBase::Answer::Translation::Content': {
        '31': {'id': 31, 'body': EN_BODY}, '32': {'id': 32, 'body': BN_BODY}}}


def set_editor(state, on=True):
    if on:
        state['session_role'] = {'active': True, 'permissions': ['ticket.agent', 'admin', 'knowledge_base.editor']}
    else:
        state.pop('session_role', None)


def enable_widget(c, h, state):
    settings = c.get('/cx/widget/settings').json()
    saved = c.put('/cx/widget/settings', headers=h, json={
        'version': settings['version'],
        'settings': settings['settings'] | {'enabled': True, 'knowledge_base': 1}})
    assert saved.status_code == 200, saved.text


def draft_payload(**overrides):
    payload = {'group_id': 1, 'title': EN_TITLE, 'body': 'Check the settlement batch and confirm clearing status.',
               'audience': 'public', 'locale': 'en-us', 'category_id': 20,
               'translations': [{'locale': 'bn', 'title': BN_TITLE,
                                 'body': 'সেটেলমেন্ট ব্যাচ যাচাই করুন এবং ক্লিয়ারিং স্থিতি নিশ্চিত করুন।'}],
               'review_at': '2999-06-01', 'expires_at': '2999-12-31', 'related_article_ids': []}
    payload.update(overrides)
    return payload


def create_draft(c, h, **overrides):
    response = c.post('/cx/desk/knowledge/drafts', headers=h, json=draft_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def approve_and_publish(c, h, state, draft_id):
    set_editor(state, True)
    assert c.post(f'/cx/desk/knowledge/drafts/{draft_id}/approve', headers=h, json={}).status_code == 200
    published = c.post(f'/cx/desk/knowledge/drafts/{draft_id}/publish', headers=h, json={})
    assert published.status_code == 200, published.text
    return published.json()


def test_draft_governance_validation(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    as_user(7)
    assert c.post('/cx/desk/knowledge/drafts', headers=h, json=draft_payload(review_at='2999-12-31', expires_at='2999-06-01')).status_code == 422
    assert c.post('/cx/desk/knowledge/drafts', headers=h, json=draft_payload(review_at='31 June 2999')).status_code == 422
    assert c.post('/cx/desk/knowledge/drafts', headers=h, json=draft_payload(review_at='2999-02-30')).status_code == 422
    assert c.post('/cx/desk/knowledge/drafts', headers=h,
                  json=draft_payload(translations=[{'locale': 'en-us', 'title': 'Duplicate locale', 'body': 'Duplicate locale body.'}])).status_code == 422
    assert c.post('/cx/desk/knowledge/drafts', headers=h,
                  json=draft_payload(related_article_ids=list(range(1, 12)))).status_code == 422
    assert c.post('/cx/desk/knowledge/drafts', headers=h,
                  json=draft_payload(related_article_ids=[3, 3, 1])).status_code == 201
    draft = create_draft(c, h, review_at='2000-01-01', expires_at='2000-06-01')
    assert draft['review_overdue'] is True and draft['expired'] is True
    assert draft['translations'][0]['locale'] == 'bn' and draft['category_id'] == 20


def test_approve_requires_a_different_supervisor(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    as_user(7)
    draft = create_draft(c, h)
    # Author (7) is not a supervisor at all.
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 403
    as_user(3)
    approved = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={})
    assert approved.status_code == 200 and approved.json()['status'] == 'approved'
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 409
    # A supervisor who authored the draft cannot approve it.
    as_user(3)
    own = create_draft(c, h)
    assert c.post(f"/cx/desk/knowledge/drafts/{own['id']}/approve", headers=h, json={}).status_code == 403


def test_publish_requires_approval_then_editor_permission(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    # Approval is a separate step: publish before approve is refused.
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={}).status_code == 409
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 200
    # Supervisor without the native knowledge_base.editor permission.
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={}).status_code == 403
    set_editor(state, True)
    published = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={})
    assert published.status_code == 200, published.text
    assert published.json()['status'] == 'published'
    assert published.json()['native_answer_id'] == 50
    assert published.json()['native_translation_ids'] == {'1': 150, '2': 151}
    # Publishing twice is refused: the draft is no longer approved.
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={}).status_code == 409


def test_multilingual_publish_create_approve_publish_readback(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    assert published['status'] == 'published' and published['native_answer_id'] == 50
    # Agent library: the same answer in both languages, category in both languages.
    listing = c.get('/cx/desk/knowledge').json()['items']
    by_locale = {row['locale_id']: row for row in listing}
    assert by_locale[1]['title'] == EN_TITLE and by_locale[1]['category'] == 'Payments'
    assert by_locale[2]['title'] == BN_TITLE and by_locale[2]['category'] == 'পেমেন্ট'
    assert by_locale[1]['visibility'] == 'public' and by_locale[2]['visibility'] == 'public'
    # Content qualification, not just category association: read both bodies back.
    assert c.get('/cx/desk/knowledge/150').json()['body'] == 'Check the settlement batch and confirm clearing status.'
    assert 'সেটেলমেন্ট ব্যাচ যাচাই করুন' in c.get('/cx/desk/knowledge/151').json()['body']
    # Bengali search finds the Bengali row only.
    assert [r['id'] for r in c.get('/cx/desk/knowledge?q=পেমেন্ট').json()['items']] == [151]


def test_publish_without_category_is_refused(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h, category_id=None)
    as_user(3)
    set_editor(state, True)
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 200
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={}).status_code == 409
    assert c.get('/cx/desk/knowledge/drafts').json()['items'][0]['status'] == 'approved'


def test_native_publish_failure_leaves_draft_approved(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    set_editor(state, True)
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 200
    state['kb_patch_status'] = 500
    failed = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={})
    assert failed.status_code == 502, failed.text
    assert 'not published' in failed.json()['detail'].lower() or 'did not complete' in failed.json()['detail']
    assert c.get('/cx/desk/knowledge/drafts').json()['items'][0]['status'] == 'approved'
    assert not state['knowledge_assets']['KnowledgeBase::Answer']['50'].get('published_at')
    del state['kb_patch_status']
    published = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={})
    assert published.status_code == 200 and published.json()['status'] == 'published'


def test_publish_reports_unresolvable_related_articles(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h, related_article_ids=[999])
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    assert published['related_article_ids'] == []
    assert published['related_unresolved'] == [999]


def test_internal_audience_publish_stays_out_of_public_search(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h, audience='internal')
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    assert published['status'] == 'published'
    listing = c.get('/cx/desk/knowledge').json()['items']
    assert all(row['visibility'] == 'internal' for row in listing)
    enable_widget(c, h, state)
    assert c.get('/cx/widget/knowledge?q=Payment').json() == {'items': []}
    assert [r['id'] for r in c.get('/cx/desk/tickets/101/knowledge-inserts?mode=note').json()['items']] == [150, 151]
    assert c.get('/cx/desk/tickets/101/knowledge-inserts?mode=email').json()['items'] == []


def test_draft_attachments_are_scan_gated_and_downloadable(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    as_user(7)
    draft = create_draft(c, h)
    data = base64.b64encode(b'procedure notes').decode()
    added = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments", headers=h,
                   json={'filename': 'notes.txt', 'data': data})
    assert added.status_code == 201, added.text
    assert added.json() == {'filename': 'notes.txt', 'size': 15, 'mime-type': 'text/plain'}
    assert scanned == [b'procedure notes']
    assert c.get('/cx/desk/knowledge/drafts').json()['items'][0]['attachments'] == [
        {'filename': 'notes.txt', 'size': 15, 'mime-type': 'text/plain'}]
    download = c.get(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments/notes.txt")
    assert download.status_code == 200 and download.content == b'procedure notes'
    assert c.get(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments/missing.txt").status_code == 404

    from fastapi import HTTPException as _HTTPException

    def blocked(content):
        raise _HTTPException(422, 'Blocked by scanner.')
    c.app.state.attachment_scanner = blocked
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments", headers=h,
                  json={'filename': 'more.txt', 'data': data}).status_code == 422
    c.app.state.attachment_scanner = scanned.append
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments", headers=h,
                  json={'filename': 'evil.exe', 'data': data}).status_code == 422
    for name in ('a.txt', 'b.txt'):
        assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments", headers=h,
                      json={'filename': name, 'data': data}).status_code == 201
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/attachments", headers=h,
                  json={'filename': 'fourth.txt', 'data': data}).status_code == 409


def test_revoked_article_disappears_from_agent_library_and_portal(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(3)
    enable_widget(c, h, state)
    # Both sides see it before revocation.
    assert {r['id'] for r in c.get('/cx/desk/knowledge').json()['items']} == {11, 12}
    assert c.get('/cx/desk/knowledge/11').status_code == 200
    assert [row['title'] for row in c.get('/cx/widget/knowledge?q=Payment').json()['items']] == [EN_TITLE]
    assert [r['id'] for r in c.get('/cx/desk/tickets/101/knowledge-inserts?mode=email').json()['items']] == [11, 12]
    set_editor(state, True)
    revoked = c.post('/cx/desk/knowledge/11/revoke', headers=h, json={})
    assert revoked.status_code == 200 and revoked.json() == {'id': 11, 'answer_id': 10, 'status': 'revoked'}
    # Both sides lose it after revocation; the Bengali translation goes with the answer.
    assert c.get('/cx/desk/knowledge').json()['items'] == []
    assert c.get('/cx/desk/knowledge/11').status_code == 404
    assert c.get('/cx/desk/knowledge/12').status_code == 404
    assert c.get('/cx/widget/knowledge?q=Payment').json() == {'items': []}
    assert c.get('/cx/desk/tickets/101/knowledge-inserts?mode=email').json()['items'] == []
    assert c.post('/cx/desk/knowledge/11/revoke', headers=h, json={}).status_code == 409


def test_draft_revoke_flow_removes_published_article_everywhere(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    enable_widget(c, h, state)
    published = approve_and_publish(c, h, state, draft['id'])
    assert [row['title'] for row in c.get('/cx/widget/knowledge?q=Payment').json()['items']] == [EN_TITLE]
    revoked = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/revoke", headers=h, json={})
    assert revoked.status_code == 200 and revoked.json()['status'] == 'revoked'
    assert c.get('/cx/desk/knowledge').json()['items'] == []
    assert c.get('/cx/widget/knowledge?q=Payment').json() == {'items': []}
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/revoke", headers=h, json={}).status_code == 409


def test_archived_articles_are_excluded_from_agent_library(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    state['knowledge_assets']['KnowledgeBase::Answer']['20'] = {
        'id': 20, 'category_id': 20, 'published_at': '2026-01-01T00:00:00Z', 'archived_at': '2026-02-01T00:00:00Z'}
    state['knowledge_assets']['KnowledgeBase::Answer::Translation']['21'] = {
        'id': 21, 'answer_id': 20, 'content_id': 41, 'kb_locale_id': 1, 'title': 'Old article'}
    as_user(3)
    assert {r['id'] for r in c.get('/cx/desk/knowledge').json()['items']} == {11, 12}
    assert c.get('/cx/desk/knowledge/21').status_code == 404


def test_native_publisher_helpers_fail_closed():
    from priyo_bridge.knowledge_publish import resolve_locale_ids as resolve

    # No kb-locale rows in the init bundle: nothing to resolve.
    def no_locales(request):
        if request.url.path == '/api/v1/knowledge_bases/init':
            return httpx.Response(200, json={})
        return httpx.Response(404)
    client = httpx.Client(transport=httpx.MockTransport(no_locales), base_url='http://native.invalid')
    with pytest.raises(NativeKnowledgeError):
        resolve(client)

    def bundle(request):
        return httpx.Response(200, json={'KnowledgeBase::Locale': {
            '1': {'id': 1, 'knowledge_base_id': 1, 'system_locale_id': 1, 'primary': True, 'active': True}}})

    # A bundle with a primary locale but no help redirect: the primary
    # code cannot be proven, so resolution fails closed.
    def no_redirect(request):
        if request.url.path == '/api/v1/knowledge_bases/init':
            return bundle(request)
        return httpx.Response(404)
    client = httpx.Client(transport=httpx.MockTransport(no_redirect), base_url='http://native.invalid')
    with pytest.raises(NativeKnowledgeError):
        resolve(client)

    # Primary resolution from the bundle plus the help redirect.
    def primary_only(request):
        if request.url.path == '/api/v1/knowledge_bases/init':
            return bundle(request)
        if request.url.path == '/help':
            return httpx.Response(302, headers={'Location': '/help/en-us'})
        return httpx.Response(404)
    client = httpx.Client(transport=httpx.MockTransport(primary_only), base_url='http://native.invalid')
    assert resolve(client) == {'en-us': 1}
    with pytest.raises(NativeKnowledgeError):
        set_answer_visibility(client, kb_id=1, answer_id=99, visibility='public')
    assert verify_visibility({'KnowledgeBaseAnswer': {'1': {'id': 1, 'published_at': None}}}, 1, 'public') is False
    assert verify_visibility(
        {'KnowledgeBaseAnswer': {'1': {'id': 1, 'published_at': '2026-01-01T00:00:00Z'}}}, 1, 'public') is True


def test_visibility_change_uses_the_dedicated_publishing_endpoint():
    """Regression for PR #6 CI run 5 (2026-12-05): the bridge changed
    visibility with a plain ``PATCH`` carrying only the visibility
    timestamps, and live Zammad 7.3.0 refused it ("The native
    knowledge service refused the visibility change."). Zammad exposes
    visibility through ``HasPublishing#has_publishing_update``
    (``app/controllers/concerns/has_publishing.rb``,
    ``config/routes/knowledge_base.rb``), which permits exactly the
    four timestamp fields and converts ``'--now--'`` to server time.
    This mock is shaped like real Zammad 7.3.0 on both points: it
    refuses a timestamp-only PATCH and honours the dedicated endpoint.
    """
    seen = []

    def real_zammad(request):
        if request.method == 'PATCH' and request.url.path.endswith('/answers/10'):
            seen.append(('PATCH', json.loads(request.content)))
            return httpx.Response(422, json={'error': 'Unprocessable Content'})
        if request.method == 'POST' and request.url.path.endswith('/answers/10/has_publishing_update'):
            payload = json.loads(request.content)
            seen.append(('POST', payload))
            record = {'id': 10, 'category_id': 20,
                      'published_at': None, 'internal_at': None, 'archived_at': None}
            for field in ('published_at', 'internal_at', 'archived_at'):
                if payload.get(field) == '--now--':
                    record[field] = '2026-12-05T10:00:00Z'
            return httpx.Response(200, json=record)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(real_zammad), base_url='http://native.invalid')
    # The endpoint the old code used is refused by real Zammad.
    refused = client.patch('/api/v1/knowledge_bases/1/answers/10', json={
        'published_at': '2026-12-05T10:00:00Z', 'internal_at': None, 'archived_at': None})
    assert refused.status_code == 422
    # The bridge now uses the dedicated endpoint for publish...
    record = set_answer_visibility(client, kb_id=1, answer_id=10, visibility='public')
    assert record['published_at'] == '2026-12-05T10:00:00Z'
    assert record['internal_at'] is None and record['archived_at'] is None
    assert seen[-1][0] == 'POST' and seen[-1][1]['published_at'] == '--now--'
    # ...and for revoke (archived).
    record = set_answer_visibility(client, kb_id=1, answer_id=10, visibility='archived')
    assert record['archived_at'] == '2026-12-05T10:00:00Z'
    assert record['published_at'] is None and record['internal_at'] is None
    assert seen[-1][1]['archived_at'] == '--now--'

    # A refusal now carries the status and the native body, so the
    # next failure is diagnosable instead of a bare sentence.
    def refusing(request):
        return httpx.Response(403, json={'error': 'Forbidden'})

    failing = httpx.Client(transport=httpx.MockTransport(refusing), base_url='http://native.invalid')
    with pytest.raises(NativeKnowledgeError) as excinfo:
        set_answer_visibility(failing, kb_id=1, answer_id=10, visibility='public')
    assert 'HTTP 403' in str(excinfo.value)
    assert 'Forbidden' in str(excinfo.value)
    assert 'refused the visibility change' in str(excinfo.value)


def test_publish_with_unconfigured_locale_fails_closed(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h, translations=[{'locale': 'fr', 'title': 'Aide', 'body': 'Contenu en français.'}])
    as_user(3)
    set_editor(state, True)
    assert c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/approve", headers=h, json={}).status_code == 200
    failed = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/publish", headers=h, json={})
    assert failed.status_code == 502, failed.text
    assert "No native locale is configured for 'fr'" in failed.json()['detail']
    assert c.get('/cx/desk/knowledge/drafts').json()['items'][0]['status'] == 'approved'
