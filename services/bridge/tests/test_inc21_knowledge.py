"""Increment 21 — Knowledge Base depth: categories, templates, moderation,
recycle bin, article interaction, dashboard, guided conversations.

Uses the Phase 4 native test double (``install_kb``) — no live Zammad.
"""
import base64

from fastapi import HTTPException

from test_inbox import desk  # noqa: F401
from test_phase4_knowledge import (
    approve_and_publish,
    create_draft,
    install_kb,
    seed_category,
    seed_published_article,
    set_editor,
)

from priyo_bridge.knowledge_manage import MAX_ARTICLE_ATTACHMENT_BYTES


def _manager(c, h, state, as_user):
    as_user(3)
    set_editor(state, True)


def _category(c, h, **overrides):
    payload = {'group_id': 1, 'name': 'Payments', 'native_category_id': 20, 'departments': [1]}
    payload.update(overrides)
    response = c.post('/cx/desk/knowledge/categories', headers=h, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _template(c, h, **overrides):
    payload = {'group_id': 1, 'title': 'Refund steps', 'body': '<p>Step one: check the payment.</p>',
               'locale': 'en-us', 'tags': ['refund'], 'seo_title': 'Refunds',
               'seo_keywords': 'refund', 'seo_description': 'How refunds work.'}
    payload.update(overrides)
    response = c.post('/cx/desk/knowledge/templates', headers=h, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_categories_crud_sort_disable_and_recycle(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    _manager(c, h, state, as_user)
    first = _category(c, h, name='Payments')
    second = _category(c, h, name='Accounts', native_category_id=21)
    listed = c.get('/cx/desk/knowledge/categories', headers=h).json()
    assert [item['name'] for item in listed['items']] == ['Payments', 'Accounts']
    renamed = c.patch(f"/cx/desk/knowledge/categories/{first['id']}", headers=h,
                      json={'name': 'Billing'}).json()
    assert renamed['name'] == 'Billing'
    assert c.post(f"/cx/desk/knowledge/categories/{second['id']}/disable", headers=h,
                  json={}).status_code == 200
    visible = c.get('/cx/desk/knowledge/categories', headers=h).json()
    assert [item['name'] for item in visible['items']] == ['Billing']
    assert c.post('/cx/desk/knowledge/categories/sort', headers=h,
                  json={'ordered_ids': [second['id'], first['id']]}).status_code == 200
    ordered = c.get('/cx/desk/knowledge/categories?include_inactive=true', headers=h).json()
    assert [item['name'] for item in ordered['items']] == ['Accounts', 'Billing']
    deleted = c.post(f"/cx/desk/knowledge/categories/{second['id']}/delete", headers=h, json={}).json()
    assert deleted['status'] == 'recycled'
    recycled = c.get('/cx/desk/knowledge/recycle', headers=h).json()
    assert [item['title'] for item in recycled['items']] == ['Accounts']
    assert c.post(f"/cx/desk/knowledge/recycle/{deleted['recycle_id']}/restore",
                  headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/knowledge/recycle', headers=h).json() == {'items': []}
    assert c.get('/cx/desk/knowledge/categories', headers=h).json()['items'][1]['name'] == 'Accounts'


def test_templates_draft_publish_and_delete(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    _manager(c, h, state, as_user)
    template = _template(c, h)
    assert c.get('/cx/desk/knowledge/templates?status=published', headers=h).json() == {'items': []}
    published = c.post(f"/cx/desk/knowledge/templates/{template['id']}/publish",
                       headers=h, json={}).json()
    assert published['status'] == 'published' and published['tags'] == ['refund']
    assert len(c.get('/cx/desk/knowledge/templates?status=published', headers=h).json()['items']) == 1
    edited = c.patch(f"/cx/desk/knowledge/templates/{template['id']}", headers=h,
                     json={'seo_title': 'Refunds and returns'}).json()
    assert edited['seo_title'] == 'Refunds and returns'
    assert c.post(f"/cx/desk/knowledge/templates/{template['id']}/delete", headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/knowledge/templates', headers=h).json() == {'items': []}


def test_draft_seo_tags_visibility_and_edit_versions(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    as_user(7)
    response = c.post('/cx/desk/knowledge/drafts', headers=h, json={
        'group_id': 1, 'title': 'Tag check', 'body': 'Tag check body text.',
        'audience': 'internal', 'locale': 'en-us', 'tags': ['x' * 41]})
    assert response.status_code == 422
    response = c.post('/cx/desk/knowledge/drafts', headers=h, json={
        'group_id': 1, 'title': 'Visibility check', 'body': 'Visibility check body text.',
        'audience': 'internal', 'locale': 'en-us', 'visible_to': 'departments',
        'visible_group_ids': []})
    assert response.status_code == 422
    # Department visibility is an internal-audience setting; a public
    # audience with restricted visibility is refused (fix2 A2-D-5).
    draft = create_draft(c, h, audience='internal', tags=['billing', 'refund'], seo_title='Billing help',
                         seo_description='How billing works.', visible_to='departments',
                         visible_group_ids=[1], add_as_feedback=True)
    assert draft['tags'] == ['billing', 'refund'] and draft['seo_title'] == 'Billing help'
    assert draft['visible_to'] == 'departments' and draft['add_as_feedback'] is True
    edited = c.patch(f"/cx/desk/knowledge/drafts/{draft['id']}", headers=h,
                     json={'title': 'Billing help, revised'}).json()
    assert edited['title'] == 'Billing help, revised'
    # The version snapshot holds the PRE-patch title ('Payment help' is
    # draft_payload()'s default); the patched title is 'Billing help, revised'.
    assert len(edited['versions']) == 1 and edited['versions'][0]['title'] == 'Payment help'
    assert c.patch(f"/cx/desk/knowledge/drafts/{draft['id']}", headers=h,
                   json={'review_at': '2999-12-31', 'expires_at': '2999-01-01'}).status_code == 422


def test_edit_draft_republishes_the_same_native_answer(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    answer_id = published['native_answer_id']
    translation_id = published['native_translation_ids']['1']
    as_user(7)
    set_editor(state, True)
    edit = c.post(f'/cx/desk/knowledge/{translation_id}/edit-draft', headers=h,
                  json={'group_id': 1})
    assert edit.status_code == 201, edit.text
    assert edit.json()['native_answer_id'] == answer_id
    assert edit.json()['status'] == 'draft'
    as_user(3)
    assert c.post(f"/cx/desk/knowledge/drafts/{edit.json()['id']}/approve",
                  headers=h, json={}).status_code == 200
    set_editor(state, True)
    republished = c.post(f"/cx/desk/knowledge/drafts/{edit.json()['id']}/publish",
                         headers=h, json={})
    # Publish needs a category: the edit draft carries none, so it is refused
    # until the editor picks one again (documented behaviour).
    assert republished.status_code == 409
    patched = c.patch(f"/cx/desk/knowledge/drafts/{edit.json()['id']}", headers=h,
                      json={'category_id': 20})
    assert patched.status_code == 200, patched.text
    republished = c.post(f"/cx/desk/knowledge/drafts/{edit.json()['id']}/publish",
                         headers=h, json={})
    assert republished.status_code == 200, republished.text
    assert republished.json()['native_answer_id'] == answer_id
    assert republished.json()['status'] == 'published'


def test_comments_moderation_flow(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(7)
    comment = c.post('/cx/desk/knowledge/articles/11/comments', headers=h,
                     json={'body': 'This helped, but step two is unclear.'})
    assert comment.status_code == 201, comment.text
    assert comment.json()['status'] == 'pending'
    assert c.get('/cx/desk/knowledge/articles/11/comments', headers=h).json() == {'items': []}
    as_user(3)
    queue = c.get('/cx/desk/knowledge/moderation', headers=h).json()
    assert len(queue['waiting']) == 1 and queue['moderated'] == []
    assert c.post(f"/cx/desk/knowledge/moderation/{comment.json()['id']}/approve",
                  headers=h, json={}).status_code == 200
    visible = c.get('/cx/desk/knowledge/articles/11/comments', headers=h).json()
    assert len(visible['items']) == 1
    as_user(7)
    second = c.post('/cx/desk/knowledge/articles/11/comments', headers=h,
                    json={'body': 'Spam comment.'}).json()
    as_user(3)
    assert c.post(f"/cx/desk/knowledge/moderation/{second['id']}/reject",
                  headers=h, json={}).status_code == 200
    assert len(c.get('/cx/desk/knowledge/articles/11/comments', headers=h).json()['items']) == 1


def test_views_votes_insights_and_feedback(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(7)
    assert c.post('/cx/desk/knowledge/articles/11/view', headers=h, json={}).json()['views'] == 1
    assert c.post('/cx/desk/knowledge/articles/11/view', headers=h, json={}).json()['views'] == 2
    assert c.post('/cx/desk/knowledge/articles/11/vote', headers=h,
                  json={'vote': 'like'}).json()['likes'] == 1
    assert c.post('/cx/desk/knowledge/articles/11/vote', headers=h,
                  json={'vote': 'dislike'}).json()['dislikes'] == 1
    assert c.post('/cx/desk/knowledge/articles/11/vote', headers=h,
                  json={'vote': 'meh'}).status_code == 422
    feedback = c.post('/cx/desk/knowledge/articles/11/feedback', headers=h,
                      json={'helpful': True, 'comment': 'Clear and short.'})
    assert feedback.status_code == 201, feedback.text
    insights = c.get('/cx/desk/knowledge/articles/11/insights', headers=h).json()
    assert insights['views'] == 2 and insights['likes'] == 1 and insights['dislikes'] == 1
    assert insights['helpfulness_pct'] == 100 and insights['feedback_count'] == 1
    assert insights['comments_count'] == 0
    listed = c.get('/cx/desk/knowledge/articles/11/feedback', headers=h).json()
    assert listed['items'][0]['comment'] == 'Clear and short.'


def test_article_attachments_are_scan_gated_and_capped_at_20mb(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    assert MAX_ARTICLE_ATTACHMENT_BYTES == 20 * 1024 * 1024
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    as_user(7)
    payload = {'filename': 'notes.txt',
               'data': base64.b64encode(b'procedure notes').decode('ascii')}
    added = c.post('/cx/desk/knowledge/articles/11/attachments', headers=h, json=payload)
    assert added.status_code == 201, added.text
    assert added.json()['size'] == 15 and scanned == [b'procedure notes']
    assert len(c.get('/cx/desk/knowledge/articles/11/attachments', headers=h).json()['items']) == 1
    download = c.get('/cx/desk/knowledge/articles/11/attachments/notes.txt', headers=h)
    assert download.status_code == 200 and download.content == b'procedure notes'

    def blocked(content):
        raise HTTPException(422, 'Blocked by scanner.')

    c.app.state.attachment_scanner = blocked
    assert c.post('/cx/desk/knowledge/articles/11/attachments', headers=h,
                  json={'filename': 'bad.txt',
                        'data': base64.b64encode(b'bad').decode('ascii')}).status_code in (422, 424)
    c.app.state.attachment_scanner = scanned.append


def test_recycle_article_restore_and_purge(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    as_user(3)
    set_editor(state, True)
    recycled = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/recycle", headers=h, json={})
    assert recycled.status_code == 200, recycled.text
    recycle_id = recycled.json()['recycle_id']
    assert c.get('/cx/desk/knowledge/drafts', headers=h).json() == {'items': []}
    assert c.post(f'/cx/desk/knowledge/recycle/{recycle_id}/restore', headers=h,
                  json={}).status_code == 200
    drafts = c.get('/cx/desk/knowledge/drafts', headers=h).json()
    assert len(drafts['items']) == 1 and drafts['items'][0]['status'] == 'published'
    recycled = c.post(f"/cx/desk/knowledge/drafts/{draft['id']}/recycle", headers=h, json={})
    assert c.post(f"/cx/desk/knowledge/recycle/{recycled.json()['recycle_id']}/purge",
                  headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/knowledge/recycle', headers=h).json() == {'items': []}
    assert c.get('/cx/desk/knowledge/drafts', headers=h).json() == {'items': []}


def test_dashboard_counts(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(7)
    create_draft(c, h)
    c.post('/cx/desk/knowledge/articles/11/comments', headers=h, json={'body': 'Needs review.'})
    c.post('/cx/desk/knowledge/articles/11/view', headers=h, json={})
    dashboard = c.get('/cx/desk/knowledge/dashboard', headers=h).json()
    assert dashboard['native_unavailable'] is False
    assert dashboard['articles_by_visibility']['public'] == 1
    assert dashboard['drafts_by_status']['draft'] == 1
    assert dashboard['comments_pending'] == 1 and dashboard['total_views'] == 1
    assert dashboard['top_articles'][0]['article_id'] == 11
    assert dashboard['top_articles'][0]['title'] == 'Payment help'


def test_history_lists_editorial_events(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_category(state)
    as_user(7)
    draft = create_draft(c, h)
    as_user(3)
    published = approve_and_publish(c, h, state, draft['id'])
    translation_id = published['native_translation_ids']['1']
    history = c.get(f'/cx/desk/knowledge/articles/{translation_id}/history', headers=h).json()
    actions = [event['action'] for event in history['events']]
    assert 'knowledge.approved' in actions and 'knowledge.published' in actions


def test_access_rules(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    _manager(c, h, state, as_user)
    category = _category(c, h)
    assert c.put(f"/cx/desk/knowledge/access/{category['id']}", headers=h, json={
        'group_ids': [], 'roles': ['agent'], 'audience': 'departments'}).status_code == 422
    saved = c.put(f"/cx/desk/knowledge/access/{category['id']}", headers=h, json={
        'group_ids': [1], 'roles': ['agent', 'manager'], 'audience': 'departments'})
    assert saved.status_code == 200, saved.text
    assert saved.json()['group_ids'] == [1] and saved.json()['audience'] == 'departments'
    listed = c.get('/cx/desk/knowledge/access', headers=h).json()
    assert len(listed['items']) == 1


def test_guided_templates_and_run(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    templates = c.get('/cx/desk/knowledge/guided/templates', headers=h).json()
    assert len(templates['items']) == 10
    categories = {item['category'] for item in templates['items']}
    assert {'Account Management', 'Order Management', 'Subscription Management'} <= categories
    _manager(c, h, state, as_user)
    flow = c.post('/cx/desk/knowledge/guided/templates/account-reset-password/use',
                  headers=h, json={'group_id': 1})
    assert flow.status_code == 201, flow.text
    flow = flow.json()
    assert flow['status'] == 'draft' and len(flow['steps']) == 5
    assert c.post(f"/cx/desk/knowledge/guided/flows/{flow['id']}/publish",
                  headers=h, json={}).status_code == 200
    as_user(7)
    run = c.post(f"/cx/desk/knowledge/guided/flows/{flow['id']}/start", headers=h, json={})
    assert run.status_code == 201, run.text
    run = run.json()
    assert run['current_step']['kind'] == 'question'
    answered = c.post(f"/cx/desk/knowledge/guided/runs/{run['id']}/answer",
                      headers=h, json={'choice': 0})
    assert answered.status_code == 200, answered.text
    answered = answered.json()
    assert answered['current_step']['kind'] == 'kb_search'
    assert answered['current_step']['articles'] == []
    finished = c.post(f"/cx/desk/knowledge/guided/runs/{run['id']}/answer",
                      headers=h, json={})
    assert finished.json()['status'] == 'completed'
    assert finished.json()['current_step']['kind'] == 'end'
    assert c.post(f"/cx/desk/knowledge/guided/runs/{run['id']}/answer",
                  headers=h, json={}).status_code == 409


def test_guided_flow_graph_validation(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    _manager(c, h, state, as_user)
    loop = {'group_id': 1, 'title': 'Loop', 'description': '', 'steps': [
        {'id': 'a', 'kind': 'message', 'title': 'A', 'text': 'A', 'next': 'b'},
        {'id': 'b', 'kind': 'message', 'title': 'B', 'text': 'B', 'next': 'a'},
        {'id': 'c', 'kind': 'end', 'title': 'C', 'text': 'C'}]}
    assert c.post('/cx/desk/knowledge/guided/flows', headers=h, json=loop).status_code == 422
    unreachable = {'group_id': 1, 'title': 'Unreachable', 'description': '', 'steps': [
        {'id': 'a', 'kind': 'end', 'title': 'A', 'text': 'A'},
        {'id': 'b', 'kind': 'end', 'title': 'B', 'text': 'B'}]}
    assert c.post('/cx/desk/knowledge/guided/flows', headers=h, json=unreachable).status_code == 422
    valid = {'group_id': 1, 'title': 'Simple', 'description': '', 'steps': [
        {'id': 'a', 'kind': 'message', 'title': 'A', 'text': 'A', 'next': 'b'},
        {'id': 'b', 'kind': 'end', 'title': 'B', 'text': 'B'}]}
    assert c.post('/cx/desk/knowledge/guided/flows', headers=h, json=valid).status_code == 201


def test_guided_ticket_step_returns_prefill_without_creating_a_ticket(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    _manager(c, h, state, as_user)
    flow = c.post('/cx/desk/knowledge/guided/templates/account-close/use',
                  headers=h, json={'group_id': 1}).json()
    assert c.post(f"/cx/desk/knowledge/guided/flows/{flow['id']}/publish",
                  headers=h, json={}).status_code == 200
    as_user(7)
    run = c.post(f"/cx/desk/knowledge/guided/flows/{flow['id']}/start", headers=h, json={}).json()
    answered = c.post(f"/cx/desk/knowledge/guided/runs/{run['id']}/answer",
                      headers=h, json={'choice': 0}).json()
    assert answered['current_step']['kind'] == 'create_ticket'
    assert answered['current_step']['ticket_prefill']['subject'] == 'Account closure request'
    assert state['created'] == []
