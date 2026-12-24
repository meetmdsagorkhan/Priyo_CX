"""Wave 1 Engineer A: D35/D36/D38/D50/D51/D52/D53 backend behaviour."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge.db import WorkspaceAudit
from priyo_bridge.inbox import body_text
from test_core_accounts import ORIGIN, WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401


def _rid():
    return str(uuid.uuid4())


def _detail(client, ticket_id):
    response = client.get(f'/cx/desk/tickets/{ticket_id}')
    assert response.status_code == 200, response.text
    return response.json()


def _change(client, ticket_id, updated_at, **change):
    return client.put(f'/cx/desk/tickets/{ticket_id}',
                      json={'updated_at': updated_at, **change}, headers=WRITE)


# ---------------------------------------------------------------- D52 tokens
def test_api_token_scopes_expiry_and_revoke(desk):
    client, _, sessions, customer_id = desk
    made = client.post('/cx/desk/me/api-tokens', headers=WRITE,
                       json={'name': 'Read only sync', 'scopes': ['read'], 'expires_in_days': 30})
    assert made.status_code == 200, made.text
    body = made.json()
    assert body['scopes'] == ['read'] and body['expires_at']
    token = body['token']
    outside = TestClient(client.app, base_url=ORIGIN)
    auth = {'Authorization': f'Token token={token}'}
    assert outside.get('/cx/api/v1/users/me', headers=auth).status_code == 200
    assert outside.get('/cx/api/v1/users/me',
                       headers={'Authorization': 'Token token=wrong-token-value'}).status_code == 401
    denied = outside.post('/cx/api/v1/tickets', headers=auth,
                          json={'title': 'Nope', 'group_id': 1, 'customer_id': customer_id,
                                'article': {'type': 'note', 'internal': True, 'body': 'x'}})
    assert denied.status_code == 403, denied.text
    listed = client.get('/cx/desk/me/api-tokens').json()['items']
    assert listed[0]['scopes'] == ['read'] and listed[0]['expires_at']
    assert client.post(f"/cx/desk/me/api-tokens/{listed[0]['id']}/revoke",
                       json={}, headers=WRITE).status_code == 200
    assert outside.get('/cx/api/v1/users/me', headers=auth).status_code == 401
    with sessions() as db:
        actions = [a.action for a in db.scalars(select(WorkspaceAudit))]
    assert 'api_token.revoked' in actions and 'api_token.created' in actions


def test_expired_api_token_is_rejected(desk):
    client, _, sessions, _ = desk
    made = client.post('/cx/desk/me/api-tokens', headers=WRITE,
                       json={'name': 'Short lived', 'scopes': ['read', 'write'], 'expires_in_days': 1})
    assert made.status_code == 200, made.text
    from datetime import timedelta
    from priyo_bridge.core.models import CoreApiToken
    from priyo_bridge.db import utcnow
    with sessions() as db:
        row = db.scalars(select(CoreApiToken).where(CoreApiToken.name == 'Short lived')).one()
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    outside = TestClient(client.app, base_url=ORIGIN)
    assert outside.get('/cx/api/v1/users/me',
                       headers={'Authorization': f"Token token={made.json()['token']}"}).status_code == 401


# ---------------------------------------------------------------- D35
def test_urgent_priority_and_real_pending_status(desk):
    client, _, _, customer_id = desk
    options = client.get('/cx/desk/options').json()
    assert [p['name'] for p in options['priorities']] == ['1 low', '2 normal', '3 high', '4 urgent']
    assert 'pending' in [s['name'] for s in options['states']]
    ticket = _new_ticket(client, customer_id)
    current = _detail(client, ticket['id'])['ticket']
    changed = _change(client, ticket['id'], current['updated_at'], priority_id=4, state_id=8)
    assert changed.status_code == 200, changed.text
    assert changed.json()['priority'] == '4 urgent' and changed.json()['state'] == 'pending'
    assert changed.json()['pending_time'] is None  # Pending is a status, not a snooze
    pending = client.get('/cx/desk/tickets', params={'view': 'pending'}).json()['items']
    assert [row['id'] for row in pending] == [ticket['id']]
    counts = client.get('/cx/desk/tickets/counts').json()['counts']
    assert counts['pending'] == 1
    # Urgent counts as high-priority work once it is back in the open queue
    # (the high-priority view is new/open only, like its count).
    reopened = _detail(client, ticket['id'])['ticket']
    assert _change(client, ticket['id'], reopened['updated_at'], state_id=2).status_code == 200
    high = client.get('/cx/desk/tickets', params={'view': 'high_priority'}).json()['items']
    assert ticket['id'] in [row['id'] for row in high]
    assert client.get('/cx/desk/tickets/counts').json()['counts']['high_priority'] >= 1


# ---------------------------------------------------------------- D36
def test_own_consecutive_edits_never_conflict_but_second_user_does(desk):
    client, _, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    snapshot = _detail(client, ticket['id'])['ticket']['updated_at']
    # Ten own edits, every one sent with the original (stale) snapshot,
    # as happens when the UI has not reloaded between edits.
    for index in range(10):
        response = _change(client, ticket['id'], snapshot,
                           priority_id=1 + (index % 4))
        assert response.status_code == 200, (index, response.text)
    # An own note in between also must not cause a conflict.
    note = client.post(f"/cx/desk/tickets/{ticket['id']}/messages", headers=WRITE,
                       json={'request_id': _rid(), 'mode': 'note', 'body': 'Own note'})
    assert note.status_code == 200, note.text
    assert _change(client, ticket['id'], snapshot, state_id=2).status_code == 200
    # A second user's edit, then our stale edit of the same field: one clear conflict.
    _, other = _agent(client, sessions)
    fresh = _detail(other, ticket['id'])['ticket']
    assert _change(other, ticket['id'], fresh['updated_at'], priority_id=3).status_code == 200
    conflict = _change(client, ticket['id'], snapshot, priority_id=1)
    assert conflict.status_code == 409, conflict.text
    detail = conflict.json()['detail']
    assert detail['code'] == 'ticket_conflict'
    assert detail['changed_by'] and 'priority_id' in detail['changed_fields']
    assert detail['changed_at_human']


def test_idempotent_change_with_stale_snapshot_succeeds(desk):
    client, _, _, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    snapshot = _detail(client, ticket['id'])['ticket']['updated_at']
    assert _change(client, ticket['id'], snapshot, priority_id=3).status_code == 200
    again = _change(client, ticket['id'], snapshot, priority_id=3)
    assert again.status_code == 200, again.text
    assert again.json()['priority_id'] == 3


# ---------------------------------------------------------------- D50 merge
def test_merge_carries_conversation_and_redirects(desk):
    client, _, _, customer_id = desk
    survivor = _new_ticket(client, customer_id, title='Survivor', body='First message')
    duplicate = _new_ticket(client, customer_id, title='Duplicate', body='আমার পেমেন্ট আসেনি')
    note = client.post(f"/cx/desk/tickets/{duplicate['id']}/messages", headers=WRITE,
                       json={'request_id': _rid(), 'mode': 'note', 'body': 'Checked duplicate'})
    assert note.status_code == 200, note.text
    before_all = client.get('/cx/desk/tickets/counts').json()['counts']['all']
    merged = client.post(f"/cx/desk/tickets/{survivor['id']}/merge", headers=WRITE,
                         json={'request_id': _rid(), 'target_ticket_id': duplicate['id']})
    assert merged.status_code == 200, merged.text
    assert merged.json()['messages_carried'] == 2
    detail = _detail(client, survivor['id'])
    bodies = [m['body'] for m in detail['messages']]
    assert 'আমার পেমেন্ট আসেনি' in bodies and 'Checked duplicate' in bodies
    carried = [m for m in detail['messages'] if m.get('merged_from')]
    assert carried and carried[0]['merged_from']['ticket_id'] == duplicate['id']
    gone = _detail(client, duplicate['id'])
    assert gone['ticket']['state'] == 'merged'
    assert gone['merged_into']['id'] == survivor['id']
    assert gone['can_write'] is False
    after_all = client.get('/cx/desk/tickets/counts').json()['counts']['all']
    assert after_all == before_all - 1
    listed = client.get('/cx/desk/tickets', params={'view': 'all'}).json()['items']
    assert duplicate['id'] not in [row['id'] for row in listed]


# ---------------------------------------------------------------- D51 delete
def test_delete_recycles_restores_and_purges_only_from_bin(desk):
    client, _, _, customer_id = desk
    ticket = _new_ticket(client, customer_id, title='Delete me')
    before = client.get('/cx/desk/tickets/counts').json()['counts']['all']
    deleted = client.post(f"/cx/desk/tickets/{ticket['id']}/delete", json={}, headers=WRITE)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()['status'] == 'recycled' and deleted.json()['clear_selection'] is True
    assert client.get(f"/cx/desk/tickets/{ticket['id']}").status_code == 404
    assert client.get('/cx/desk/tickets/counts').json()['counts']['all'] == before - 1
    bin_items = client.get('/cx/desk/ticket-recycle-bin').json()['items']
    assert [row['id'] for row in bin_items] == [ticket['id']]
    # Purge needs an explicit confirm.
    refused = client.post(f"/cx/desk/tickets/{ticket['id']}/purge", json={}, headers=WRITE)
    assert refused.status_code == 422
    restored = client.post(f"/cx/desk/tickets/{ticket['id']}/restore", json={}, headers=WRITE)
    assert restored.status_code == 200, restored.text
    assert _detail(client, ticket['id'])['ticket']['title'] == 'Delete me'
    assert client.get('/cx/desk/tickets/counts').json()['counts']['all'] == before
    client.post(f"/cx/desk/tickets/{ticket['id']}/delete", json={}, headers=WRITE)
    purged = client.post(f"/cx/desk/tickets/{ticket['id']}/purge",
                         json={'confirm': True}, headers=WRITE)
    assert purged.status_code == 200, purged.text
    assert client.get('/cx/desk/ticket-recycle-bin').json()['items'] == []


# ---------------------------------------------------------------- D53 knowledge
def test_sole_manager_can_self_approve_publish_and_unpublish(desk):
    client, _, _, _ = desk
    categories = client.get('/cx/desk/knowledge/categories').json()['items']
    assert categories, 'category picker must never be empty on the local core'
    draft = client.post('/cx/desk/knowledge/drafts', headers=WRITE, json={
        'group_id': 1, 'title': 'How to reset your password',
        'body': '<p>Open settings and choose a new password.</p>',
        'audience': 'public', 'bridge_category_id': categories[0]['id']})
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()['id']
    assert draft.json()['category_name'] == categories[0]['name']
    # Self-approval without the explicit acknowledgement is refused.
    refused = client.post(f'/cx/desk/knowledge/drafts/{draft_id}/approve', json={}, headers=WRITE)
    assert refused.status_code == 403
    approved = client.post(f'/cx/desk/knowledge/drafts/{draft_id}/approve', headers=WRITE,
                           json={'self_approve': True, 'acknowledge': True})
    assert approved.status_code == 200, approved.text
    assert approved.json()['self_approved'] is True
    published = client.post(f'/cx/desk/knowledge/drafts/{draft_id}/publish', json={}, headers=WRITE)
    assert published.status_code == 200, published.text
    assert published.json()['status'] == 'published'
    help_page = client.get('/help/en-us')
    assert help_page.status_code == 200 and 'How to reset your password' in help_page.text
    revoked = client.post(f'/cx/desk/knowledge/drafts/{draft_id}/revoke', json={}, headers=WRITE)
    assert revoked.status_code == 200, revoked.text
    assert 'How to reset your password' not in client.get('/help/en-us').text


# ---------------------------------------------------------------- D38
def test_body_text_preserves_lists_paragraphs_and_bangla():
    html = ('<p>প্রথম অনুচ্ছেদ।</p><ol><li>প্রথম ধাপ</li><li>দ্বিতীয় ধাপ</li></ol>'
            '<ul><li>একটি বিষয়</li></ul><p>Last paragraph.</p>')
    text = body_text({'body': html, 'content_type': 'text/html'})
    assert 'প্রথম অনুচ্ছেদ।' in text
    assert '1. প্রথম ধাপ' in text and '2. দ্বিতীয় ধাপ' in text
    assert '• একটি বিষয়' in text
    assert '\n\n' in text and text.rstrip().endswith('Last paragraph.')
