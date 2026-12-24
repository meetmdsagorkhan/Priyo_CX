"""Increment 29 — audit-supplement closers: KB Gallery, KB Insights
(parity), SalesIQ operator parity, one-click chat -> ticket, unified
presence.

Uses the Phase 4 native test double (``install_kb``) for KB reads and
the ``desk`` fixture's fake native for ticket/customer creation. No
live Zammad, no live model.
"""
import base64

from priyo_bridge.chat_ops import _conversion_id
from test_inbox import desk  # noqa: F401
from test_phase4_knowledge import install_kb, seed_published_article


def _agent(c, h, state, as_user):
    state['chat_permission'] = True
    as_user(3)


def _chat(c, h, state, as_user, messages=('Hello, I need help with a refund.',)):
    _agent(c, h, state, as_user)
    created = c.post('/cx/chat/sessions', json={'visitor_id': 'visitor-1'}).json()
    session_id = created['id']
    for body in messages:
        response = c.post(f'/cx/chat/sessions/{session_id}/messages', headers=h,
                          json={'sender': 'visitor', 'body': body})
        assert response.status_code == 201, response.text
    assert c.post(f'/cx/chat/sessions/{session_id}/accept', headers=h, json={}).status_code == 200
    response = c.post(f'/cx/chat/sessions/{session_id}/messages', headers=h,
                      json={'sender': 'agent', 'body': 'I can help with that refund.'})
    assert response.status_code == 201, response.text
    return session_id


# --------------------------------------------------------------------------
# KB Gallery
# --------------------------------------------------------------------------

def test_gallery_folder_item_tabs_search_and_favorites(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # Gallery uploads go through the same scan gate as attachments:
    # without a scanner nothing is stored (fix2 A2-D-9/D-15).
    png0 = base64.b64encode(b'\x89PNG fake').decode()
    assert c.post('/cx/desk/knowledge/gallery/items', headers=h, json={
        'group_id': 1, 'name': 'unscanned.png', 'mime': 'image/png',
        'content_b64': png0}).status_code == 424
    c.app.state.attachment_scanner = lambda content: None
    folder = c.post('/cx/desk/knowledge/gallery/folders', headers=h,
                    json={'group_id': 1, 'name': 'Refunds'}).json()
    assert folder['name'] == 'Refunds'
    png = base64.b64encode(b'\x89PNG fake').decode()
    pdf = base64.b64encode(b'%PDF fake').decode()
    image = c.post('/cx/desk/knowledge/gallery/items', headers=h, json={
        'group_id': 1, 'folder_id': folder['id'], 'name': 'refund-steps.png',
        'mime': 'image/png', 'content_b64': png})
    assert image.status_code == 201, image.text
    doc = c.post('/cx/desk/knowledge/gallery/items', headers=h, json={
        'group_id': 1, 'folder_id': folder['id'], 'name': 'refund-policy.pdf',
        'mime': 'application/pdf', 'content_b64': pdf})
    assert doc.status_code == 201, doc.text
    assert c.post('/cx/desk/knowledge/gallery/items', headers=h, json={
        'group_id': 1, 'name': 'notes.exe', 'mime': 'application/x-msdownload',
        'content_b64': pdf}).status_code == 422
    all_items = c.get('/cx/desk/knowledge/gallery/items', headers=h).json()
    assert len(all_items['items']) == 2
    images = c.get('/cx/desk/knowledge/gallery/items?tab=images', headers=h).json()
    assert [i['name'] for i in images['items']] == ['refund-steps.png']
    pdfs = c.get('/cx/desk/knowledge/gallery/items?tab=pdf', headers=h).json()
    assert [i['name'] for i in pdfs['items']] == ['refund-policy.pdf']
    found = c.get('/cx/desk/knowledge/gallery/items?q=POLICY', headers=h).json()
    assert [i['name'] for i in found['items']] == ['refund-policy.pdf']
    item_id = image.json()['id']
    assert c.post(f'/cx/desk/knowledge/gallery/items/{item_id}/favorite', headers=h, json={}).json()['favorite'] is True
    favorites = c.get('/cx/desk/knowledge/gallery/items?favorites=true', headers=h).json()
    assert [i['name'] for i in favorites['items']] == ['refund-steps.png']
    fetched = c.get(f'/cx/desk/knowledge/gallery/items/{item_id}', headers=h).json()
    assert base64.b64decode(fetched['content_b64']) == b'\x89PNG fake'
    assert c.post(f'/cx/desk/knowledge/gallery/folders/{folder["id"]}/delete', headers=h, json={}).status_code == 409
    assert c.post(f'/cx/desk/knowledge/gallery/items/{doc.json()["id"]}/delete', headers=h, json={}).status_code == 200
    assert c.post(f'/cx/desk/knowledge/gallery/items/{item_id}/delete', headers=h, json={}).status_code == 200
    assert c.post(f'/cx/desk/knowledge/gallery/folders/{folder["id"]}/delete', headers=h, json={}).status_code == 200


def test_gallery_recent_lists_latest_first(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    c.app.state.attachment_scanner = lambda content: None
    content = base64.b64encode(b'x').decode()
    for name in ('a.png', 'b.png'):
        assert c.post('/cx/desk/knowledge/gallery/items', headers=h, json={
            'group_id': 1, 'name': name, 'mime': 'image/png',
            'content_b64': content}).status_code == 201
    recent = c.get('/cx/desk/knowledge/gallery/recent', headers=h).json()
    assert [i['name'] for i in recent['items']] == ['b.png', 'a.png']


# --------------------------------------------------------------------------
# KB Insights (parity)
# --------------------------------------------------------------------------

def test_insights_counts_live_never_nan_and_view_events_split_audience(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(3)
    before = c.get('/cx/desk/knowledge/insights?range=7d', headers=h).json()
    assert before['cards']['articles'] == 1
    assert before['cards']['articles_new_in_range'] == 0
    assert before['cards']['article_usage_views_in_range'] == 0
    assert before['keyword_search_stats'] == {
        'total_searches': 0, 'failed_searches': 0, 'failed_pct': None, 'popular': []}
    assert before['time_to_revisit_days'] is None
    assert before['article_effectiveness']['helpfulness_pct'] is None
    assert 'no sync delay' in before['counting']
    assert c.post('/cx/desk/knowledge/search-log', headers=h, json={
        'query': 'Refund', 'results_count': 0}).status_code == 201
    assert c.post('/cx/desk/knowledge/search-log', headers=h, json={
        'query': 'refund', 'results_count': 2}).status_code == 201
    assert c.post('/cx/desk/knowledge/articles/11/view-event', headers=h, json={
        'audience': 'registered', 'source': 'help_center'}).status_code == 200
    assert c.post('/cx/desk/knowledge/articles/11/view-event', headers=h, json={
        'audience': 'anonymous', 'source': 'widget'}).status_code == 200
    assert c.post('/cx/desk/knowledge/articles/11/view-event', headers=h, json={
        'audience': 'registered', 'source': 'chat'}).status_code == 200
    after = c.get('/cx/desk/knowledge/insights?range=7d', headers=h).json()
    assert after['cards']['article_usage_views_in_range'] == 3
    assert after['cards']['article_usage_views_total'] == 3
    assert after['keyword_search_stats']['total_searches'] == 2
    assert after['keyword_search_stats']['failed_searches'] == 1
    assert after['keyword_search_stats']['failed_pct'] == 50
    assert after['keyword_search_stats']['popular'] == [
        {'query': 'refund', 'searches': 2, 'failed': 1}]
    day = after['article_views_series'][-1]
    assert day['all'] == 3 and day['registered'] == 2 and day['anonymous'] == 1
    assert {s['source']: s['views'] for s in after['views_by_source']}['chat'] == 1
    assert after['time_to_revisit_days'] == 0.0
    assert after['most_used'][0]['article_id'] == 11
    assert after['most_used'][0]['views_total'] == 3
    assert after['trending']['by_views'][0]['article_id'] == 11
    assert c.get('/cx/desk/knowledge/insights?range=24h', headers=h).status_code == 200
    assert c.get('/cx/desk/knowledge/insights?range=custom', headers=h).status_code == 422
    assert c.get('/cx/desk/knowledge/insights?range=custom&from_iso=2026-12-01T00:00:00Z&to_iso=2026-12-02T00:00:00Z', headers=h).status_code == 200


def test_insights_without_native_articles_still_returns_zeros(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # The desk double answers the native KB read with empty assets,
    # so the read succeeds and the KB is simply empty — not
    # unavailable. Counts are still 0, never undefined or NaN.
    data = c.get('/cx/desk/knowledge/insights?range=7d', headers=h).json()
    assert data['native_unavailable'] is False
    assert data['cards']['articles'] == 0
    assert data['cards']['likes_total'] == 0
    assert data['article_effectiveness']['helpfulness_pct'] is None
    # When the native KB read itself fails, the dashboard says so
    # instead of inventing numbers.
    state['knowledge_status'] = 503
    failed = c.get('/cx/desk/knowledge/insights?range=7d', headers=h).json()
    assert failed['native_unavailable'] is True
    assert failed['cards']['articles'] == 0


# --------------------------------------------------------------------------
# Unified presence
# --------------------------------------------------------------------------

def test_presence_is_one_record_and_operators_panel_counts_available(desk):
    c, h, state, as_user, *_ = desk
    _agent(c, h, state, as_user)
    # D25 one-record truth: never-set reads Available (set=False) on the
    # chat surface exactly as on the status menu — not Offline on one
    # surface and Available on the other.
    never_set = c.get('/cx/chat/presence/me', headers=h).json()
    assert never_set['status'] == 'available' and never_set['set'] is False
    assert c.get('/cx/desk/me/status', headers=h).json()['status'] == 'available'
    mine = c.post('/cx/chat/presence', headers=h, json={'status': 'available'}).json()
    assert mine['status'] == 'available' and mine['agent_id'] == 3 and mine['set'] is True
    listed = c.get('/cx/chat/presence', headers=h).json()
    assert listed['available_count'] == 1
    assert listed['available_operators'] == [3]
    assert listed['operators'][0]['active_chats'] == 0
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'busy'}).json()['status'] == 'busy'
    assert c.get('/cx/chat/presence', headers=h).json()['available_count'] == 0
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'away'}).status_code == 422


def test_routing_only_offers_available_agents_least_loaded_first(desk):
    c, h, state, as_user, *_ = desk
    _agent(c, h, state, as_user)
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'available'}).status_code == 200
    as_user(7)
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'available'}).status_code == 200
    as_user(3)
    assert c.post('/cx/chat/routing-rules', headers=h, json={
        'group_id': 1, 'name': 'Least loaded', 'kind': 'chat',
        'audience': {'field': 'page_title', 'operator': 'is', 'value': 'Pricing'},
        'target': 'all_available', 'routing_type': 'least_loaded'}).status_code == 201
    decision = c.post('/cx/chat/routing/evaluate', headers=h, json={
        'page_title': 'Pricing', 'kind': 'chat'}).json()
    assert decision['routing_type'] == 'least_loaded'
    assert decision['agent_ids'] == [3, 7]
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'break'}).status_code == 200
    decision = c.post('/cx/chat/routing/evaluate', headers=h, json={
        'page_title': 'Pricing', 'kind': 'chat'}).json()
    assert decision['agent_ids'] == [7]
    no_match = c.post('/cx/chat/routing/evaluate', headers=h, json={
        'page_title': 'Other', 'kind': 'chat'}).json()
    assert no_match['rule_id'] is None and no_match['agent_ids'] == [7]


# --------------------------------------------------------------------------
# Departments, canned replies, triggers, visitors, feedback, console
# --------------------------------------------------------------------------

def test_departments_canned_replies_and_console(desk):
    c, h, state, as_user, *_ = desk
    _agent(c, h, state, as_user)
    department = c.post('/cx/chat/departments', headers=h, json={
        'group_id': 1, 'name': 'Support', 'operator_ids': [3],
        'notify_transcript': True, 'notify_feedback': True, 'notify_missed': True})
    assert department.status_code == 201, department.text
    seeded = c.post('/cx/chat/canned-replies/seed-defaults', headers=h, json={}).json()
    assert seeded == {'created': 6, 'total_defaults': 6}
    again = c.post('/cx/chat/canned-replies/seed-defaults', headers=h, json={}).json()
    assert again['created'] == 0
    replies = c.get('/cx/chat/canned-replies?q=greeting', headers=h).json()
    assert sorted(r['title'] for r in replies['items']) == ['Greeting']
    assert c.post('/cx/chat/presence', headers=h, json={'status': 'available'}).status_code == 200
    session_id = _chat(c, h, state, as_user)
    console = c.get('/cx/chat/console', headers=h).json()
    assert console['queues']['active'] == 1
    assert console['queues']['active_over_5_mins'] == 0
    assert console['available_count'] == 1
    assert console['operators'][0]['active_chats'] == 1
    assert c.post(f'/cx/chat/sessions/{session_id}/close', headers=h, json={}).status_code == 200
    feedback = c.post(f'/cx/chat/sessions/{session_id}/feedback', headers=h, json={
        'rating': 'good', 'comment': 'Great service, very quick reply.'})
    assert feedback.status_code == 201, feedback.text
    listed = c.get('/cx/chat/feedback?rating=good', headers=h).json()
    assert listed['count'] == 1
    assert listed['items'][0]['comment'] == 'Great service, very quick reply.'
    assert c.post(f'/cx/chat/sessions/{session_id}/feedback', headers=h, json={
        'rating': 'bad', 'comment': 'Changed my mind.'}).status_code == 201
    assert c.get('/cx/chat/feedback', headers=h).json()['count'] == 1
    reopened = c.post(f'/cx/chat/sessions/{session_id}/reopen', headers=h, json={}).json()
    assert reopened['state'] == 'waiting'
    console = c.get('/cx/chat/console', headers=h).json()
    assert console['queues']['reopened'] == 1


def test_triggers_fire_only_after_delay_and_on_audience(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    trigger = c.post('/cx/chat/triggers', headers=h, json={
        'group_id': 1, 'name': 'Welcome invite', 'action': 'invite',
        'delay_seconds': 10, 'greeting': 'Hi there! How can I help?',
        'audience': {'field': 'page_title', 'operator': 'is', 'value': 'Pricing'}})
    assert trigger.status_code == 201, trigger.text
    too_early = c.post('/cx/chat/triggers/evaluate', headers=h, json={
        'page_title': 'Pricing', 'seconds_on_page': 5}).json()
    assert too_early['fire'] is False
    wrong_page = c.post('/cx/chat/triggers/evaluate', headers=h, json={
        'page_title': 'Home', 'seconds_on_page': 30}).json()
    assert wrong_page['fire'] is False
    fires = c.post('/cx/chat/triggers/evaluate', headers=h, json={
        'page_title': 'Pricing', 'seconds_on_page': 10}).json()
    assert fires['fire'] is True
    assert fires['greeting'] == 'Hi there! How can I help?'


def test_visitors_split_leads_from_users(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    assert c.post('/cx/chat/visitors', headers=h, json={
        'name': 'Anonymous', 'origin': 'https://example.invalid/'}).status_code == 201
    assert c.post('/cx/chat/visitors', headers=h, json={
        'name': 'Mina', 'email': 'mina@example.invalid', 'verified': True}).status_code == 201
    assert c.get('/cx/chat/visitors?kind=leads', headers=h).json()['count'] == 1
    assert c.get('/cx/chat/visitors?kind=users', headers=h).json()['count'] == 1
    assert c.get('/cx/chat/visitors', headers=h).json()['count'] == 2


# --------------------------------------------------------------------------
# Answer Hub + bots
# --------------------------------------------------------------------------

def test_answer_hub_articles_are_the_live_kb_not_a_copy(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(3)
    faq = c.post('/cx/chat/answer-hub/faqs', headers=h, json={
        'group_id': 1, 'question': 'How do I start a chat?',
        'answer': 'Open the chat button on any help page.', 'category': 'General'})
    assert faq.status_code == 201, faq.text
    hub = c.get('/cx/chat/answer-hub/articles', headers=h).json()
    assert hub['synced_from'] == 'knowledge_base'
    # One row per translation, as the KB itself lists them.
    assert sorted(a['title'] for a in hub['items']) == ['Payment help', 'পেমেন্ট সহায়তা']
    assert c.get('/cx/chat/answer-hub/articles?q=payment', headers=h).json()['items']
    assert c.get('/cx/chat/answer-hub/articles?q=nothing-matches', headers=h).json()['items'] == []


def test_bot_builder_validates_flow_and_answers_from_kb(desk):
    c, h, state, as_user, *_ = install_kb(desk)
    seed_published_article(state)
    as_user(3)
    bad = c.post('/cx/chat/bots', headers=h, json={
        'group_id': 1, 'name': 'Broken',
        'steps': [{'id': 'a', 'kind': 'message', 'next': 'missing'}]})
    assert bad.status_code == 422
    loop = c.post('/cx/chat/bots', headers=h, json={
        'group_id': 1, 'name': 'Loopy',
        'steps': [{'id': 'a', 'kind': 'message', 'next': 'a'}]})
    assert loop.status_code == 422
    bot = c.post('/cx/chat/bots', headers=h, json={
        'group_id': 1, 'name': 'Help bot',
        'steps': [{'id': 'greet', 'kind': 'message', 'text': 'Hello!', 'next': 'search'},
                  {'id': 'search', 'kind': 'kb_search', 'next': 'ticket'},
                  {'id': 'ticket', 'kind': 'create_ticket', 'next': 'end'},
                  {'id': 'end', 'kind': 'end'}]})
    assert bot.status_code == 201, bot.text
    bot_id = bot.json()['id']
    assert c.post(f'/cx/chat/bots/{bot_id}/run', headers=h, json={
        'message': 'Payment help please'}).status_code == 409
    assert c.post(f'/cx/chat/bots/{bot_id}/publish', headers=h, json={}).status_code == 200
    answer = c.post(f'/cx/chat/bots/{bot_id}/run', headers=h, json={
        'message': 'Payment help please'}).json()
    assert answer['answered_by'] == 'keyword_match'
    assert answer['sources'][0]['title'] == 'Payment help'
    assert answer['create_ticket'] is not None
    assert answer['create_ticket']['prefill'] is True
    fallback = c.post(f'/cx/chat/bots/{bot_id}/run', headers=h, json={
        'message': 'Something entirely unrelated to anything'}).json()
    assert fallback['answered_by'] == 'provider'
    assert fallback['provider'] == 'deterministic'


# --------------------------------------------------------------------------
# One-click chat -> ticket conversion
# --------------------------------------------------------------------------

def test_convert_to_ticket_creates_ticket_with_transcript_and_is_idempotent(desk):
    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user)
    assert c.post(f'/cx/chat/sessions/{session_id}/close', headers=h, json={}).status_code == 200
    first = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json={
        'group_id': 1, 'visitor_name': 'Muse Test',
        'visitor_email': 'muse-test@example.invalid'})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body['ticket_id'] == 201 and body['ticket_number'] == '100201'
    assert body['duplicate'] is False
    created = state['created'][0]
    assert created['customer_id'] == 301
    assert created['group_id'] == 1 and created['state'] == 'open'
    assert 'Live chat transcript' in created['article']['body']
    assert 'Hello, I need help with a refund.' in created['article']['body']
    assert 'I can help with that refund.' in created['article']['body']
    assert state['customer_posts'][0]['email'] == 'muse-test@example.invalid'
    second = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json={
        'group_id': 1, 'visitor_name': 'Muse Test',
        'visitor_email': 'muse-test@example.invalid'})
    assert second.status_code == 200
    again = second.json()
    assert again['ticket_id'] == 201 and again['ticket_number'] == '100201'
    assert again['duplicate'] is True and again['already_converted'] is True
    assert len(state['created']) == 1
    status = c.get(f'/cx/chat/sessions/{session_id}/conversion', headers=h).json()
    assert status == {'session_id': session_id, 'converted': True, 'ticket_id': 201,
                      'ticket_number': '100201', 'customer_id': 301, 'converted_by': 3}
    linked = c.get(f'/cx/chat/sessions/{session_id}', headers=h).json()
    assert linked['ticket_id'] == 201


def test_convert_with_existing_customer_and_without_email(desk):
    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user)
    converted = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json={
        'group_id': 1, 'customer_id': 30, 'visitor_name': 'Synthetic Customer',
        'title': 'Refund question from chat'})
    assert converted.status_code == 200, converted.text
    assert converted.json()['ticket_id'] == 201
    assert state['created'][0]['customer_id'] == 30
    assert state['created'][0]['title'] == 'Refund question from chat'
    assert state['customer_posts'] == []
    session_id2 = _chat(c, h, state, as_user)
    missing = c.post(f'/cx/chat/sessions/{session_id2}/convert-to-ticket', headers=h, json={
        'group_id': 1, 'visitor_name': 'No Email'})
    assert missing.status_code == 422
    assert 'no email' in missing.json()['detail']
    assert c.get(f'/cx/chat/sessions/{session_id2}/conversion', headers=h).json() == {
        'session_id': session_id2, 'converted': False, 'ticket_id': None}


def test_convert_needs_chat_agent_permission(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    created = c.post('/cx/chat/sessions', json={'visitor_id': 'visitor-9'}).json()
    assert c.post(f"/cx/chat/sessions/{created['id']}/convert-to-ticket", headers=h, json={
        'group_id': 1, 'customer_id': 30}).status_code == 403


def test_conversion_id_fits_varchar_32_and_stays_deterministic():
    # CI run 3 (PR #6): 'chat-conversion-' + the 32-hex-char session
    # id is 48 chars and Postgres rejects it (varchar(32)); SQLite
    # does not enforce the length, so the two convert tests only
    # failed under test_postgres.py.
    session_id = 'a' * 32  # longest possible session id (token_hex(16))
    conversion_id = _conversion_id(session_id)
    assert len(conversion_id) <= 32
    assert _conversion_id(session_id) == conversion_id  # deterministic
    assert _conversion_id('b' * 32) != conversion_id  # distinct per session


def test_an_unconfirmed_conversion_never_creates_a_second_ticket(desk):
    """A timeout on the ticket POST may still have made the ticket: a retry must not post another."""
    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user)
    body = {'group_id': 1, 'customer_id': 30, 'visitor_name': 'Synthetic Customer'}
    state['timeout'] = True
    assert c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json=body).status_code == 409
    assert len(state['created']) == 1
    assert f'[priyo-chat-session:{session_id}]' in state['created'][0]['article']['body']
    state['timeout'] = False
    again = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json=body)
    assert again.status_code == 409, again.text
    assert len(state['created']) == 1
    assert c.get(f'/cx/chat/sessions/{session_id}/conversion', headers=h).json()['converted'] is False


def test_a_ticket_an_unconfirmed_conversion_made_is_adopted(desk, monkeypatch):
    from priyo_bridge import chat_ops

    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user)
    body = {'group_id': 1, 'customer_id': 30, 'visitor_name': 'Synthetic Customer'}
    state['timeout'] = True
    assert c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json=body).status_code == 409
    state['timeout'] = False
    found = {'id': 201, 'number': '100201', 'customer_id': 30, 'group_id': 1}
    monkeypatch.setattr(chat_ops, '_recover_converted_ticket', lambda user, sid, marker: found)
    adopted = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h, json=body)
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()['ticket_id'] == 201 and adopted.json()['duplicate'] is True
    assert len(state['created']) == 1
    status = c.get(f'/cx/chat/sessions/{session_id}/conversion', headers=h).json()
    assert status['converted'] is True and status['ticket_id'] == 201


def test_a_conversion_refused_before_the_ticket_post_can_be_retried(desk):
    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user)
    missing = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h,
                     json={'group_id': 1, 'visitor_name': 'No Email'})
    assert missing.status_code == 422
    retried = c.post(f'/cx/chat/sessions/{session_id}/convert-to-ticket', headers=h,
                     json={'group_id': 1, 'customer_id': 30, 'visitor_name': 'Synthetic Customer'})
    assert retried.status_code == 200, retried.text
    assert len(state['created']) == 1
