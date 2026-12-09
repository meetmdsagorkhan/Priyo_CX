"""Failure and honesty boundaries missed by the initial catalogue happy paths."""
from uuid import uuid4

from test_inbox import desk  # noqa: F401
from priyo_bridge.db import CustomerSatisfaction, NativeAction, WorkspaceRecord


def topic(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    response = c.post('/cx/portal/community', headers=h, json={
        'title': 'Community invoice question', 'body': 'Please help with the invoice download.',
    })
    # Fixture topics use the native customer fixture (30) for staff escalation.
    with desk[4].begin() as db:
        row = db.get(WorkspaceRecord, response.json()['id'])
        row.author_id = 30
    as_user(7)
    return response.json()['id']


def test_community_uncertain_escalation_never_replays(desk):
    c, h, state, *_ = desk
    tid = topic(desk)
    state['timeout'] = True
    path = f'/cx/desk/community/{tid}/escalate'
    assert c.post(path, headers=h, json={'group_id': 1}).status_code == 409
    state['timeout'] = False
    assert c.post(path, headers=h, json={'group_id': 1}).status_code == 409
    assert len(state['created']) == 1
    assert state['created'][0]['article']['internal'] is True
    assert state['created'][0]['article']['sender'] == 'Agent'
    assert state['created'][0]['state'] == 'new'


def test_community_saved_ticket_rechecks_current_group(desk):
    c, h, state, *_ = desk
    tid = topic(desk)
    path = f'/cx/desk/community/{tid}/escalate'
    saved = c.post(path, headers=h, json={'group_id': 1})
    assert saved.status_code == 201
    state['created'][0]['group_id'] = 2
    assert c.post(path, headers=h, json={'group_id': 1}).status_code == 403
    assert len(state['created']) == 1


def test_macro_uncertain_reservation_cannot_replay_or_cross_actor(desk):
    c, h, state, as_user, sessions, *_ = desk
    macro = c.post('/cx/desk/macros', headers=h, json={
        'group_id': 1, 'title': 'Private followup', 'note_body': 'Internal followup only',
    }).json()
    request_id = str(uuid4())
    path = f"/cx/desk/tickets/101/macros/{macro['id']}"
    payload = {'request_id': request_id}
    assert c.post(path, headers=h, json=payload).status_code == 200
    with sessions.begin() as db:
        db.get(NativeAction, request_id).status = 'unknown'
    before = len(state['writes'])
    assert c.post(path, headers=h, json=payload).status_code == 409
    as_user(7)
    assert c.post(path, headers=h, json=payload).status_code == 409
    assert len(state['writes']) == before


def test_erasure_executes_bridge_scope_and_reports_native_pending(desk):
    """Phase 7: erasure is implemented for bridge-held data and verified
    by absence — but it must never claim the native side is done. The
    CSAT row is actually gone after execution, the request is executed,
    and the response still reports native erasure as pending a native
    admin (it is not claimed complete)."""
    c, h, state, as_user, sessions, *_ = desk
    req = c.post('/cx/desk/privacy/erasure-requests', headers=h, json={
        'group_id': 1, 'customer_id': 30, 'reason': 'Verify erasure boundary',
    }).json()
    with sessions.begin() as db:
        row = db.get(WorkspaceRecord, req['id'])
        row.author_id = 700  # Another supervisor requested it.
        db.add(CustomerSatisfaction(ticket_id=101, customer_id=30, group_id=1, rating=4, comment='Must remain unchanged'))
    executed = c.post(f"/cx/desk/privacy/erasure-requests/{req['id']}/execute", headers=h, json={})
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body['status'] == 'executed'
    assert body['bridge_erased']['csat_responses'] == 1
    # Native scope is explicitly NOT claimed: it stays pending.
    assert body['native_erasure_required'] is True
    assert body['native_erasure'] == 'pending_native_admin'
    assert 'native' not in str(body.get('bridge_erased', {}))
    with sessions() as db:
        assert db.get(WorkspaceRecord, req['id']).data['status'] == 'executed'
        # Verified by absence, not by the 200: the row is gone.
        assert db.get(CustomerSatisfaction, 101) is None


def test_migration_live_import_rejected_without_job(desk):
    c, h, *_ = desk
    response = c.post('/cx/desk/migrations/import', headers=h, json={
        'group_id': 1, 'source': 'csv', 'dry_run': False,
        'records': [{'external_id': 'x', 'subject': 'Example', 'requester_email': 'sample@example.invalid', 'status': 'open', 'comment_count': 1}],
    })
    assert response.status_code == 501
    assert c.get('/cx/desk/migrations/jobs').json()['items'] == []


def test_macro_response_loss_after_commit_never_replays(desk):
    import httpx
    c, h, state, *_ = desk
    macro = c.post('/cx/desk/macros', headers=h, json={
        'group_id': 1, 'title': 'Atomic private update', 'state_id': 4, 'note_body': 'Internal only',
    }).json()
    original = c.app.state.native_transport
    def lost_response(request):
        response = original.handle_request(request)
        if request.method == 'PUT' and request.url.path == '/api/v1/tickets/101':
            raise httpx.ReadTimeout('Committed but response lost', request=request)
        return response
    c.app.state.native_transport = httpx.MockTransport(lost_response)
    rid = str(uuid4())
    path = f"/cx/desk/tickets/101/macros/{macro['id']}"
    assert c.post(path, headers=h, json={'request_id': rid}).status_code == 409
    c.app.state.native_transport = original
    assert c.get(f'/cx/desk/tickets/101/messages/{rid}').json()['status'] == 'unknown'
    assert c.post(path, headers=h, json={'request_id': rid}).status_code == 409
    assert len(state['writes']) == 1
    assert state['writes'][0]['article']['internal'] is True


def test_due_reminders_are_actor_private_and_recheck_native_access(desk):
    from datetime import datetime, timedelta, timezone
    c, h, state, as_user, *_ = desk
    as_user(7)
    created = c.post('/cx/desk/tickets/101/reminders', headers=h, json={
        'remind_at': (datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),
        'note': 'Due private follow-up',
    })
    rid = created.json()['id']
    notification = c.get('/cx/desk/notifications').json()['items']
    assert len(notification) == 1 and notification[0]['kind'] == 'reminder'
    assert notification[0]['href'] == '#tickets?ticket=101'
    as_user(3)
    assert c.get('/cx/desk/notifications').json()['items'] == []
    as_user(7)
    state['deny'] = True
    assert c.get('/cx/desk/notifications').json()['items'] == []
    state['deny'] = False
    assert c.post(f'/cx/desk/tickets/101/reminders/{rid}/complete', headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/notifications').json()['items'] == []


def test_privacy_export_excludes_csat_in_unreadable_department(desk):
    c, h, _, _, sessions, *_ = desk
    with sessions.begin() as db:
        db.add(CustomerSatisfaction(ticket_id=202, customer_id=30, group_id=2, rating=1, comment='Restricted team comment'))
    response = c.get('/cx/desk/privacy/export/30')
    assert response.status_code == 200 and response.json()['csat_responses'] == []
