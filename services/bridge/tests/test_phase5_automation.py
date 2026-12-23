"""Phase 5 — automation, routing, SLA clocks, approval enforcement.

Local-only tests against the native-API test double in test_inbox.py.
Live native-Zammad verification (native SLA with all three timers,
native routing/approval behaviour) is deferred to the CI native probe
in scripts/test_native.py — this VM has no Docker.

Named evidence per test:
* test_business_clock_* — exact business-minute counts across a
  holiday, a timezone/weekend boundary, and a pause window.
* test_sla_breach_* — endpoint breach status, update clock, pause freeze.
* test_routing_* — skill/capacity/availability picks, fallback queue,
  round-robin advance, concurrent allocation (one native PUT).
* test_approval_* — refused transition (409 + audit), approved-then-
  consumed transition, rejected approval, bulk refusal.
* test_every_*_action_is_audited — allocation / refusal / policy audit rows.
"""
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from priyo_bridge.sla_clocks import (
    BusinessCalendar, add_business_minutes, business_minutes_between,
    evaluate_update_clock,
)
from test_inbox import desk, search_users  # noqa: F401

# Dhaka = UTC+06:00. Wed 2026-11-25 09:00 Dhaka == 03:00 UTC.
WED_0900_DHAKA = '2026-11-25T03:00:00Z'
WED_1100_DHAKA = '2026-11-25T05:00:00Z'
THU_0900_DHAKA = '2026-11-26T03:00:00Z'


@pytest.fixture
def phase5(desk):
    """desk fixture, plus a users/search answer for supervisor id 3.

    The shared desk mock only ever returns agent 7 from users/search,
    so no manager other than the author could pass the supervisor
    check or decide an approval. This patch answers id 3 only and
    delegates everything else to the original handler.
    """
    client, headers, state, as_user, sessions, engine = desk
    original = client.app.state.native_transport.handler

    def handler(request):
        if (request.url.path == '/api/v1/users/search'
                and request.url.params.get('ids[]') == '3'):
            # Supervisor id 3 is Admin+Agent, as Zammad seeds its first admin:
            # the Agent role grants ticket.agent (the Admin role does not), so
            # the approver passes the agent check, and the Admin role grants
            # admin.role, so it passes the supervisor check. Filtered through
            # search_users so the double enforces the permissions[] filter the
            # way real Zammad does instead of returning the row unconditionally.
            return httpx.Response(200, json=search_users([{
                'id': 3, 'active': True, 'firstname': 'Supervisor',
                'role_ids': [1, 2]}], request.url.params))
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _cal(holidays=()):
    return BusinessCalendar(holidays=holidays)


def _dt(value):
    from datetime import datetime, timezone
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


# ---------------------------------------------------------------- clocks

def test_business_clock_skips_weekend_and_holiday():
    cal = _cal()
    # Wed 09:00 Dhaka -> Sun 09:00 Dhaka: Wed + Thu business days.
    assert business_minutes_between(
        _dt(WED_0900_DHAKA), _dt('2026-11-29T03:00:00Z'), cal) == 1080.0
    # Thursday 2026-11-26 is a holiday: only Wednesday counts.
    assert business_minutes_between(
        _dt(WED_0900_DHAKA), _dt('2026-11-29T03:00:00Z'),
        _cal(holidays=['2026-11-26'])) == 540.0


def test_business_clock_timezone_and_weekend_boundary():
    cal = _cal()
    # Created Thu 2026-12-31 18:00 UTC == Fri 2027-01-01 00:00 Dhaka:
    # Friday is weekend, so nothing ticks until Sunday 09:00 Dhaka.
    assert business_minutes_between(
        _dt('2026-12-31T18:00:00Z'), _dt('2027-01-03T03:00:00Z'), cal) == 0.0
    # …and one full Sunday business day later it is 540 minutes.
    assert business_minutes_between(
        _dt('2026-12-31T18:00:00Z'), _dt('2027-01-04T03:00:00Z'), cal) == 540.0
    # A 60-minute deadline from Wed 17:00 Dhaka lands Thu 10:00 Dhaka.
    assert add_business_minutes(
        _dt('2026-11-25T11:00:00Z'), 120, cal) == _dt('2026-11-26T04:00:00Z')


def test_business_clock_pause_window_is_excluded():
    cal = _cal()
    pause = [(_dt(WED_0900_DHAKA), _dt('2026-11-25T04:00:00Z'))]
    # Wed 09:00–12:00 Dhaka is 180 business minutes; the first 60 are paused.
    assert business_minutes_between(
        _dt(WED_0900_DHAKA), _dt('2026-11-25T06:00:00Z'), cal, pause) == 120.0


def test_update_clock_modes():
    cal = _cal()
    created = _dt(WED_0900_DHAKA)
    now = _dt('2026-11-25T06:00:00Z')  # Wed 12:00 Dhaka
    # Between-agent-updates: no agent reply yet, so the clock runs from creation.
    result = evaluate_update_clock(
        created=created, now=now, last_agent=None, last_customer=None,
        target_minutes=60, mode='between_agent_updates', warn_percent=80,
        calendar=cal)
    assert result['elapsed_minutes'] == 180.0 and result['status'] == 'breached'
    # For-agent-to-respond: no outstanding customer reply, clock waits.
    result = evaluate_update_clock(
        created=created, now=now, last_agent=None, last_customer=None,
        target_minutes=60, mode='for_agent_to_respond', warn_percent=80,
        calendar=cal)
    assert result['status'] == 'waiting_customer' and result['elapsed_minutes'] == 0.0
    # …but a customer reply after the last agent response starts it.
    result = evaluate_update_clock(
        created=created, now=now, last_agent=_dt(WED_0900_DHAKA),
        last_customer=_dt('2026-11-25T04:30:00Z'),
        target_minutes=60, mode='for_agent_to_respond', warn_percent=80,
        calendar=cal)
    assert result['elapsed_minutes'] == 90.0 and result['status'] == 'breached'


# ---------------------------------------------------------------- SLA endpoint

def _sla_policy(client, headers, **extra):
    payload = {'group_id': 1, 'name': 'Phase 5 SLA',
               'first_response_minutes': 30, 'resolution_minutes': 240,
               'warn_percent': 80}
    payload.update(extra)
    response = client.post('/cx/desk/sla-policies', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_sla_breach_across_holiday_with_update_clock(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(3)
    _sla_policy(client, headers, update_minutes=60)
    holiday = client.post('/cx/desk/sla-holidays', headers=headers,
                          json={'group_id': 1, 'date': '2026-11-26',
                                'name': 'Test holiday'})
    assert holiday.status_code == 201, holiday.text
    state['ticket']['created_at'] = WED_0900_DHAKA
    state['ticket']['updated_at'] = WED_0900_DHAKA
    state['articles'] = []
    body = client.get('/cx/desk/tickets/101/sla').json()['policy']
    assert body['name'] == 'Phase 5 SLA'
    # No agent reply ever: first response, update and resolution all breached.
    assert body['first_response']['status'] == 'breached'
    assert body['update']['status'] == 'breached'
    assert body['update']['mode'] == 'between_agent_updates'
    assert body['resolution']['status'] == 'breached'
    assert body['escalation']['breached'] is True
    assert body['escalation']['action'] == 'escalate_to_supervisor'
    # One native SLA carries all three timers (resolved gap, ZD-022).
    assert body['native_mirror'] == {
        'native_sla': 'single',
        'timers': ['first_response', 'update', 'solution'],
        'note': 'Mirror this policy to one Priyo Helpdesk SLA with the same timers and calendar.'}
    assert body['calendar']['timezone'] == 'Asia/Dhaka'
    assert body['calendar']['holidays'] == ['2026-11-26']
    assert body['calendar']['business_days'] == [0, 1, 2, 3, 6]


def test_sla_clock_freezes_while_ticket_is_pending(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(3)
    _sla_policy(client, headers, first_response_minutes=10080,
                resolution_minutes=43200)
    # Created Wed 09:00 Dhaka, moved to pending reminder Wed 11:00 Dhaka.
    # The clock froze at the move: 120 business minutes, however old
    # the ticket is now (the real "now" is 2026-12-04).
    state['ticket']['created_at'] = WED_0900_DHAKA
    state['ticket']['updated_at'] = WED_1100_DHAKA
    state['ticket']['state'] = 'pending reminder'
    state['articles'] = []
    body = client.get('/cx/desk/tickets/101/sla').json()['policy']
    assert body['first_response']['elapsed_minutes'] == 120.0
    assert body['first_response']['status'] == 'on_track'
    assert body['resolution']['elapsed_minutes'] == 120.0


def test_sla_update_clock_waits_for_customer_reply(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(3)
    _sla_policy(client, headers, update_minutes=60,
                update_mode='for_agent_to_respond')
    state['ticket']['created_at'] = WED_0900_DHAKA
    state['ticket']['updated_at'] = WED_0900_DHAKA
    state['articles'] = [{'id': 1, 'ticket_id': 101, 'sender': 'Agent',
                          'internal': False, 'created_at': WED_1100_DHAKA,
                          'body': 'Working on it.'}]
    body = client.get('/cx/desk/tickets/101/sla').json()['policy']
    assert body['update']['status'] == 'waiting_customer'


def test_sla_holiday_duplicate_is_rejected(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(3)
    payload = {'group_id': 1, 'date': '2026-12-25', 'name': 'Christmas'}
    assert client.post('/cx/desk/sla-holidays', headers=headers, json=payload).status_code == 201
    assert client.post('/cx/desk/sla-holidays', headers=headers, json=payload).status_code == 409
    assert client.post('/cx/desk/sla-holidays', headers=headers,
                       json={'group_id': 1, 'date': '25-12-2026', 'name': 'Bad'}).status_code == 422


# ---------------------------------------------------------------- routing

def _capacity(sessions, agent_id, skills, max_open, available=True):
    with sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=f'cap-{agent_id}', kind='agent_capacity', group_id=1,
            ticket_id=None, author_id=3,
            data={'agent_id': agent_id, 'max_open_tickets': max_open,
                  'skills': skills, 'available_for_routing': available}))


def _leave(sessions, agent_id, starts_at, ends_at):
    with sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=f'leave-{agent_id}', kind='agent_leave', group_id=1,
            ticket_id=None, author_id=3,
            data={'agent_id': agent_id, 'starts_at': starts_at,
                  'ends_at': ends_at, 'reason': 'Test leave'}))


def _routing_rule(client, headers, **extra):
    payload = {'group_id': 1, 'name': 'Phase 5 routing', 'keyword': '',
               'active': True}
    payload.update(extra)
    response = client.post('/cx/desk/routing-rules', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _route(client, headers):
    return client.post('/cx/desk/tickets/101/route', headers=headers, json={})


def test_routing_least_busy_prefers_skilled_agent_with_capacity(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7, 11]}}}}}
    # Agent 7 already owns the open fixture ticket (1 open); agent 11 has none.
    _capacity(sessions, 7, ['payments', 'billing'], 5)
    _capacity(sessions, 11, ['payments'], 5)
    _routing_rule(client, headers, mode='least_busy', required_skills=['payments'])
    routed = _route(client, headers)
    assert routed.status_code == 200, routed.text
    assert routed.json()['applied'] is True
    assert routed.json()['owner_id'] == 11
    assert state['writes'][-1]['owner_id'] == 11
    assert routed.json()['allocation_id']
    activity = client.get('/cx/record/' + routed.json()['allocation_id'] + '/activity').json()
    assert any(event['action'] == 'routing.assigned' for event in activity)


def test_routing_skill_filter_excludes_unskilled_agent(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7, 11]}}}}}
    _capacity(sessions, 7, ['payments', 'billing'], 5)
    _capacity(sessions, 11, ['payments'], 5)
    _routing_rule(client, headers, mode='skill', required_skills=['billing'])
    routed = _route(client, headers)
    assert routed.status_code == 200, routed.text
    assert routed.json()['owner_id'] == 7


def test_routing_skips_on_leave_and_capped_agents_then_falls_back(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7, 11]}}}}}
    # Agent 7 is at cap (1 open / max 1); agent 11 is on leave right now.
    _capacity(sessions, 7, ['payments'], 1)
    _capacity(sessions, 11, ['payments'], 5)
    _leave(sessions, 11, '2026-11-01T00:00:00Z', '2027-06-01T00:00:00Z')
    _routing_rule(client, headers, mode='least_busy', required_skills=['payments'],
                  fallback_owner_id=7)
    routed = _route(client, headers)
    assert routed.status_code == 200, routed.text
    assert routed.json()['applied'] is True
    assert routed.json()['fallback'] is True
    assert routed.json()['owner_id'] == 7
    assert state['writes'][-1]['owner_id'] == 7


def test_routing_fallback_queue_when_nobody_can_take_it(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    writes_before = len(state['writes'])
    _capacity(sessions, 7, ['payments'], 1)  # at cap: owns the open fixture ticket
    _routing_rule(client, headers, mode='least_busy', required_skills=['payments'])
    routed = _route(client, headers)
    assert routed.status_code == 200, routed.text
    assert routed.json()['applied'] is False
    assert routed.json()['fallback'] is True
    assert routed.json()['queue'] == 'unassigned'
    assert routed.json()['reason'] == 'no_available_agent'
    assert len(state['writes']) == writes_before  # no native write happened
    activity = client.get('/cx/record/' + routed.json()['allocation_id'] + '/activity').json()
    assert any(event['action'] == 'routing.fallback' for event in activity)


def test_routing_fallback_reuses_its_row_while_the_ticket_is_unchanged(phase5):
    """The sweep retries a queued ticket every tick; it must not add a row and an audit entry each time."""
    from sqlalchemy import func, select

    from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord

    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    _capacity(sessions, 7, ['payments'], 1)
    _routing_rule(client, headers, mode='least_busy', required_skills=['payments'])
    first = _route(client, headers).json()
    second = _route(client, headers).json()
    assert first['fallback'] is True and second['fallback'] is True
    assert second['allocation_id'] == first['allocation_id']
    with sessions() as db:
        rows = db.scalar(select(func.count()).select_from(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'routing_allocations'))
        audits = db.scalar(select(func.count()).select_from(WorkspaceAudit).where(
            WorkspaceAudit.action == 'routing.fallback'))
    assert rows == 1 and audits == 1


def test_routing_round_robin_advances_one_agent_per_ticket_state(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7, 11]}}}}}
    _capacity(sessions, 7, ['payments'], 5)
    _capacity(sessions, 11, ['payments'], 5)
    _routing_rule(client, headers, mode='round_robin', required_skills=['payments'])
    first = _route(client, headers)
    assert first.json()['owner_id'] == 7
    # A later ticket state (simulated native change) routes to the next agent.
    state['ticket']['updated_at'] = '2026-11-25T15:00:00Z'
    second = _route(client, headers)
    assert second.json()['owner_id'] == 11
    assert second.json()['allocation_id'] != first.json()['allocation_id']


def test_routing_concurrent_allocations_assign_ticket_once(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    state['assignee_meta'] = {'form_meta': {'dependencies': {'group_id': {'1': {'owner_id': [7]}}}}}
    state['bump_updated_at'] = True
    _capacity(sessions, 7, ['payments'], 5)
    _routing_rule(client, headers, mode='least_busy', required_skills=['payments'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _route(client, headers), range(2)))
    assert sorted(r.status_code for r in results) == [200, 200]
    assert sorted(r.json()['owner_id'] for r in results) == [7, 7]
    # Exactly one native PUT, however the two calls interleaved.
    assert len(state['writes']) == 1
    assert sum(1 for r in results if r.json().get('duplicate')) == 1
    with sessions() as db:
        assigned = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'routing_allocations',
            WorkspaceRecord.ticket_id == 101)))
    assert sum(1 for row in assigned if row.data.get('outcome') == 'assigned') == 1


# ---------------------------------------------------------------- approvals

def _approval(client, headers, gated_state_id=4, approver_ids=(3,)):
    response = client.post('/cx/records/approvals', headers=headers, json={
        'group_id': 1, 'ticket_id': 101,
        'data': {'title': 'Close approval', 'reason': 'Close after refund verified.',
                 'approver_ids': list(approver_ids),
                 'gated_state_id': gated_state_id,
                 'gated_state_name': 'closed'}})
    assert response.status_code == 201, response.text
    return response.json()


def _change_state(client, headers, state, state_id):
    return client.put('/cx/desk/tickets/101', headers=headers, json={
        'updated_at': state['ticket']['updated_at'], 'state_id': state_id})


def test_approval_refuses_unapproved_close_and_records_refusal(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(7)  # agent authors the approval; supervisor 3 must approve it
    approval = _approval(client, headers)
    as_user(3)
    writes_before = len(state['writes'])
    refused = _change_state(client, headers, state, 4)
    assert refused.status_code == 409, refused.text
    detail = refused.json()['detail']
    assert detail['code'] == 'approval_required'
    assert detail['approval_id'] == approval['id']
    assert detail['ticket_id'] == 101 and detail['state_id'] == 4
    assert len(state['writes']) == writes_before  # no native write happened
    activity = client.get('/cx/record/' + detail['refusal_id'] + '/activity').json()
    assert any(event['action'] == 'transition.refused' for event in activity)


def test_approval_allows_close_once_then_requires_a_fresh_approval(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(7)
    approval = _approval(client, headers)
    as_user(3)
    decision = client.post('/cx/approvals/' + approval['id'] + '/decision',
                           headers=headers, json={
                               'version': 1, 'decision': 'approved',
                               'comment': 'Refund verified.'})
    assert decision.status_code == 200, decision.text
    assert decision.json()['data']['status'] == 'approved'
    # The approved transition now goes through…
    state['bump_updated_at'] = True
    allowed = _change_state(client, headers, state, 4)
    assert allowed.status_code == 200, allowed.text
    assert state['writes'][-1]['state_id'] == 4
    record = client.get('/cx/record/' + approval['id']).json()
    assert record['data']['status'] == 'applied'
    # …but the same approval does not authorise a second close.
    refused = _change_state(client, headers, state, 4)
    assert refused.status_code == 409
    assert refused.json()['detail']['code'] == 'approval_required'


def test_approval_rejected_transition_stays_refused_and_other_states_pass(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(7)
    approval = _approval(client, headers)
    as_user(3)
    decision = client.post('/cx/approvals/' + approval['id'] + '/decision',
                           headers=headers, json={
                               'version': 1, 'decision': 'rejected',
                               'comment': 'Refund not verified.'})
    assert decision.status_code == 200, decision.text
    assert _change_state(client, headers, state, 4).status_code == 409
    # A state the approval does not gate is unaffected.
    assert _change_state(client, headers, state, 2).status_code == 200


def test_approval_bulk_close_is_refused_per_ticket(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(7)
    _approval(client, headers)
    as_user(3)
    bulk = client.post('/cx/desk/tickets/bulk', headers=headers, json={
        'ticket_ids': [101], 'state_id': 4})
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()['updated'] == []
    assert len(bulk.json()['failed']) == 1
    assert bulk.json()['failed'][0]['code'] == 'approval_required'
    assert not state['writes']


def test_approval_gated_state_must_be_a_real_native_state(phase5):
    client, headers, state, as_user, *_ = phase5
    as_user(7)
    response = client.post('/cx/records/approvals', headers=headers, json={
        'group_id': 1, 'ticket_id': 101,
        'data': {'title': 'Bad gate', 'reason': 'No such state.',
                 'approver_ids': [3], 'gated_state_id': 999}})
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------- auditability

def test_every_phase5_action_is_audited(phase5):
    client, headers, state, as_user, sessions, _ = phase5
    as_user(3)
    policy = _sla_policy(client, headers)
    activity = client.get('/cx/record/' + policy['id'] + '/activity').json()
    assert any(event['action'] == 'sla_policy.created' for event in activity)
    rule = _routing_rule(client, headers, mode='direct', target_owner_id=7)
    activity = client.get('/cx/record/' + rule['id'] + '/activity').json()
    assert any(event['action'] == 'routing_rule.created' for event in activity)
    routed = client.post('/cx/desk/tickets/101/auto-route', headers=headers, json={})
    assert routed.status_code == 200, routed.text
    assert routed.json().get('allocation_id')
    activity = client.get('/cx/record/' + routed.json()['allocation_id'] + '/activity').json()
    assert any(event['action'] == 'routing.assigned' for event in activity)
    with sessions() as db:
        audits = list(db.scalars(select(WorkspaceAudit)))
    actions = {row.action for row in audits}
    assert {'sla_policy.created', 'routing_rule.created', 'routing.assigned'} <= actions
