"""Increment 25 — automation full (Zoho rebuild).

Tests run against the native-API test double in test_inbox.py (the
``desk`` fixture: manager uid 3, agent uid 7, ticket 101 in group 1).
Live native-Zammad verification is deferred to the CI native probe.

Named evidence per test:
* test_condition_matches_* — every operator/field, unknown fields
  never match.
* test_match_* — trigger gating, inactive rules, keyword/priority
  assignment matching.
* test_compute_next_run_* — daily / weekly / interval, all from a
  fixed aware ``now`` (SQLite drops tzinfo — comparisons use
  ``workspace.timestamp`` / aware datetimes throughout).
* test_validate_blueprint_* — unknown transition refused, mandatory
  fields enforced, entry (from=None) transitions.
* test_evaluate_supervisor_* — unassigned/waiting thresholds,
  closed tickets never trigger, naive-vs-aware safety.
* test_idempotency_key_* — same inputs, same key; different event,
  different key.
* test_workflow_crud_* — create/list/delete, validation errors,
  non-manager refused, audit rows.
* test_assignment_crud_* — direct needs a target, round robin
  refuses one, fallback must differ.
* test_workflow_event_* — alert + task + set_field fire on
  ticket.created; a replay returns the recorded run (duplicate)
  with no second native write; a non-matching rule stays silent.
* test_assignment_apply_* — direct assigns agent 7; round robin
  cycles; replay is a duplicate with no second native PUT;
  no-rule ticket is untouched.
* test_blueprint_* — CRUD, transition refuses missing mandatory
  field, succeeds with it and writes the native state change.
* test_schedule_* — create computes next run, run-now executes the
  digest function, run-due only runs due schedules, contract
  function reports skipped until increment 22 lands.
* test_supervisor_* — CRUD, unassigned ticket triggers a notify
  action, a second evaluate is a duplicate.
* test_overview_log_* — overview counts, log filter by outcome.
* test_every_*_action_is_audited — create/delete/run audit rows.
"""
from datetime import datetime, timedelta, timezone
import sys

import pytest
from sqlalchemy import select

from priyo_bridge.automation import (
    FUNCTIONS,
    compute_next_run,
    condition_matches,
    evaluate_supervisor_rule,
    idempotency_key,
    match_assignment_rule,
    match_workflow_rule,
    validate_blueprint_transition,
)
from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from test_inbox import desk  # noqa: F401

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
TICKET = {'id': 101, 'number': '100101', 'title': 'Refund is stuck',
          'group_id': 1, 'owner_id': 7, 'customer_id': 30, 'state_id': 2,
          'priority_id': 2, 'state': 'open',
          'created_at': '2026-11-25T13:00:00Z',
          'updated_at': '2026-11-25T14:00:00Z'}


def _post(c, h, path, payload):
    return c.post('/cx/desk' + path, json=payload, headers=h)


# ------------------------------------------------------------ pure helpers

def test_condition_matches_every_operator():
    assert condition_matches({'field': 'status', 'operator': 'equals', 'value': 'open'}, TICKET)
    assert not condition_matches({'field': 'status', 'operator': 'equals', 'value': 'closed'}, TICKET)
    assert condition_matches({'field': 'status', 'operator': 'not_equals', 'value': 'closed'}, TICKET)
    assert condition_matches({'field': 'priority_id', 'operator': 'equals', 'value': '2'}, TICKET)
    assert condition_matches({'field': 'subject_contains', 'operator': 'contains', 'value': 'refund'}, TICKET)
    assert not condition_matches({'field': 'subject_contains', 'operator': 'contains', 'value': 'invoice'}, TICKET)
    assert condition_matches({'field': 'owner_id', 'operator': 'is_set'}, TICKET)
    assert condition_matches({'field': 'channel', 'operator': 'is_not_set'}, TICKET)
    assert condition_matches({'field': 'channel', 'operator': 'contains', 'value': 'mail'},
                             {**TICKET, 'channel': 'email'})


def test_condition_matches_unknown_field_never_matches():
    assert not condition_matches({'field': 'secret', 'operator': 'equals', 'value': 'x'}, TICKET)
    assert not condition_matches({'field': 'status', 'operator': 'near', 'value': 'open'}, TICKET)


def test_match_workflow_rule_trigger_and_active():
    rule = {'active': True, 'trigger': 'ticket_created',
            'conditions': [{'field': 'priority_id', 'operator': 'equals', 'value': '2'}]}
    assert match_workflow_rule(rule, 'ticket_created', TICKET)
    assert not match_workflow_rule(rule, 'ticket_updated', TICKET)
    assert not match_workflow_rule({**rule, 'active': False}, 'ticket_created', TICKET)
    assert not match_workflow_rule({**rule, 'conditions': [
        {'field': 'status', 'operator': 'equals', 'value': 'closed'}]},
        'ticket_created', TICKET)


def test_match_assignment_rule_keyword_and_priority():
    rule = {'active': True, 'keyword': 'refund', 'priority_id': 2}
    assert match_assignment_rule(rule, TICKET)
    assert not match_assignment_rule({**rule, 'keyword': 'invoice'}, TICKET)
    assert not match_assignment_rule({**rule, 'priority_id': 3}, TICKET)
    assert match_assignment_rule({'active': True, 'keyword': '', 'priority_id': None}, TICKET)


def test_compute_next_run_daily_weekly_interval():
    assert compute_next_run({'frequency': 'daily', 'time_of_day': '09:00'}, NOW) == datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)
    assert compute_next_run({'frequency': 'daily', 'time_of_day': '10:00'}, NOW) == datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
    # 2026-12-05 is a Saturday; next Monday (weekday 0) at 09:00.
    assert compute_next_run({'frequency': 'weekly', 'weekday': 0, 'time_of_day': '09:00'}, NOW) == datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    assert compute_next_run({'frequency': 'interval_minutes', 'interval_minutes': 30}, NOW) == NOW + timedelta(minutes=30)


def test_validate_blueprint_transition():
    blueprint = {'transitions': [
        {'from_state_id': None, 'to_state_id': 4, 'required_fields': ['note']},
        {'from_state_id': 2, 'to_state_id': 3, 'required_fields': ['owner_id', 'priority_id']}]}
    ok, err = validate_blueprint_transition(blueprint, 2, 4, {'note': 'Done'})
    assert ok and err is None
    ok, err = validate_blueprint_transition(blueprint, 2, 4, {'note': '  '})
    assert not ok and 'note' in err
    ok, err = validate_blueprint_transition(blueprint, 2, 3, {'owner_id': 7})
    assert not ok and 'priority_id' in err
    ok, err = validate_blueprint_transition(blueprint, 2, 3, {'owner_id': 7, 'priority_id': 3})
    assert ok
    ok, err = validate_blueprint_transition(blueprint, 4, 3, {'owner_id': 7, 'priority_id': 3})
    assert not ok  # no 4 -> 3 transition listed


def test_evaluate_supervisor_rule_thresholds():
    view = {'owner_id': 1, 'priority_id': 2, 'state': 'open',
            'created_at': NOW - timedelta(hours=3),
            'updated_at': NOW - timedelta(hours=3)}
    triggered, reason = evaluate_supervisor_rule(
        {'active': True, 'condition': {'kind': 'unassigned_for_minutes', 'minutes': 60}},
        view, NOW)
    assert triggered and 'unassigned' in reason
    triggered, _ = evaluate_supervisor_rule(
        {'active': True, 'condition': {'kind': 'unassigned_for_minutes', 'minutes': 60}},
        {**view, 'owner_id': 7}, NOW)
    assert not triggered
    triggered, reason = evaluate_supervisor_rule(
        {'active': True, 'condition': {'kind': 'waiting_for_agent_minutes', 'minutes': 120}},
        {**view, 'owner_id': 7}, NOW)
    assert triggered and 'no agent activity' in reason
    triggered, _ = evaluate_supervisor_rule(
        {'active': True, 'condition': {'kind': 'waiting_for_agent_minutes', 'minutes': 120}},
        {**view, 'owner_id': 7, 'state': 'closed'}, NOW)
    assert not triggered
    # ISO-string timestamps (as read back from storage) compare safely.
    triggered, _ = evaluate_supervisor_rule(
        {'active': True, 'condition': {'kind': 'unassigned_for_minutes', 'minutes': 60}},
        {**view, 'created_at': (NOW - timedelta(hours=3)).isoformat(),
         'updated_at': (NOW - timedelta(hours=3)).isoformat()}, NOW)
    assert triggered


def test_idempotency_key_stable_and_scoped():
    key = idempotency_key('workflow_rule', 'r1', 101, 'ticket.created', 'alert_agent', '{}')
    assert key == idempotency_key('workflow_rule', 'r1', 101, 'ticket.created', 'alert_agent', '{}')
    assert key != idempotency_key('workflow_rule', 'r1', 101, 'ticket.updated', 'alert_agent', '{}')
    assert key != idempotency_key('workflow_rule', 'r2', 101, 'ticket.created', 'alert_agent', '{}')


# ------------------------------------------------------------ workflow CRUD

def test_workflow_crud_and_validation(desk):
    c, h, state, as_user, *_ = desk
    bad = _post(c, h, '/workflow-rules', {'group_id': 1, 'name': 'X', 'trigger': 'nope',
                                          'actions': [{'kind': 'alert_agent', 'agent_id': 7, 'message': 'hi'}]})
    assert bad.status_code == 422
    bad = _post(c, h, '/workflow-rules', {'group_id': 1, 'name': 'Bad action', 'trigger': 'ticket_created',
                                          'actions': [{'kind': 'run_function', 'function_name': 'nope'}]})
    assert bad.status_code == 422
    res = _post(c, h, '/workflow-rules', {'group_id': 1, 'name': 'High priority watch', 'trigger': 'ticket_created',
                                          'conditions': [{'field': 'priority_id', 'operator': 'equals', 'value': '3'}],
                                          'actions': [{'kind': 'alert_agent', 'agent_id': 7, 'message': 'High priority ticket created.'}]})
    assert res.status_code == 201, res.text
    rule_id = res.json()['id']
    items = c.get('/cx/desk/workflow-rules', headers=h).json()['items']
    assert any(r['id'] == rule_id for r in items)
    as_user(7)
    assert _post(c, h, '/workflow-rules', {'group_id': 1, 'name': 'Agent rule', 'trigger': 'ticket_created',
                                           'actions': [{'kind': 'alert_agent', 'agent_id': 7, 'message': 'x'}]}).status_code == 403
    as_user(3)
    assert _post(c, h, f'/workflow-rules/{rule_id}/delete', {}).status_code == 200
    assert all(r['id'] != rule_id for r in c.get('/cx/desk/workflow-rules', headers=h).json()['items'])


def test_assignment_crud_validation(desk):
    c, h, state, as_user, *_ = desk
    assert _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'No target', 'mode': 'direct'}).status_code == 422
    assert _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'RR with target', 'mode': 'round_robin',
                                             'target_owner_id': 7}).status_code == 422
    assert _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'Same fallback', 'mode': 'direct',
                                             'target_owner_id': 7, 'fallback_owner_id': 7}).status_code == 422
    res = _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'Refunds to agent', 'mode': 'direct',
                                            'keyword': 'refund', 'target_owner_id': 7})
    assert res.status_code == 201, res.text
    rule_id = res.json()['id']
    assert _post(c, h, f'/assignment-rules/{rule_id}/delete', {}).status_code == 200


# ------------------------------------------------------------ event dispatch

def _workflow_rule(c, h, name='Refund watch', actions=None, conditions=None):
    res = _post(c, h, '/workflow-rules', {
        'group_id': 1, 'name': name, 'trigger': 'ticket_created',
        'conditions': conditions or [],
        'actions': actions or [{'kind': 'alert_agent', 'agent_id': 7, 'message': 'New refund ticket.'}]})
    assert res.status_code == 201, res.text
    return res.json()['id']


def test_workflow_event_fires_actions_and_replay_is_duplicate(desk):
    c, h, state, as_user, *_ = desk
    writes_before = len(state['writes'])
    _workflow_rule(c, h, actions=[
        {'kind': 'alert_agent', 'agent_id': 7, 'message': 'New refund ticket.'},
        {'kind': 'create_task', 'title': 'Check refund', 'due_minutes': 60},
        {'kind': 'set_field', 'field': 'priority_id', 'value': 3}])
    _workflow_rule(c, h, name='Silent rule', conditions=[
        {'field': 'status', 'operator': 'equals', 'value': 'closed'}])
    first = _post(c, h, '/automation/events', {'event': 'ticket_created', 'ticket_id': 101})
    assert first.status_code == 200, first.text
    body = first.json()
    assert len(body['workflow_results']) == 3
    assert all(r['outcome'] == 'completed' for r in body['workflow_results'])
    assert all(not r['duplicate'] for r in body['workflow_results'])
    assert len(state['writes']) == writes_before + 1  # one native PUT (set_field)
    assert state['writes'][-1] == {'priority_id': 3}
    alerts = c.get('/cx/desk/automation/alerts?agent_id=7', headers=h).json()['items']
    assert len(alerts) == 1 and alerts[0]['message'] == 'New refund ticket.'
    tasks = c.get('/cx/desk/automation/tasks', headers=h).json()['items']
    assert len(tasks) == 1 and tasks[0]['title'] == 'Check refund'
    # Replay: same event, same ticket state — recorded runs, no new writes.
    second = _post(c, h, '/automation/events', {'event': 'ticket_created', 'ticket_id': 101})
    assert all(r['duplicate'] for r in second.json()['workflow_results'])
    assert len(state['writes']) == writes_before + 1
    log = c.get('/cx/desk/automation/log', headers=h).json()['items']
    assert len(log) == 3
    assert all(item['outcome'] == 'completed' for item in log)


def test_workflow_event_unknown_event_refused(desk):
    c, h, state, as_user, *_ = desk
    assert _post(c, h, '/automation/events', {'event': 'ticket.exploded', 'ticket_id': 101}).status_code == 422


def test_assignment_apply_direct_and_replay(desk):
    c, h, state, as_user, *_ = desk
    state['ticket']['title'] = 'Refund is stuck'
    res = _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'Refunds to agent', 'mode': 'direct',
                                            'keyword': 'refund', 'target_owner_id': 7})
    assert res.status_code == 201, res.text
    writes_before = len(state['writes'])
    first = _post(c, h, '/tickets/101/assign', {})
    assert first.status_code == 200, first.text
    assert first.json() == {'matched': 'Refunds to agent', 'applied': True, 'fallback': False,
                            'owner_id': 7, 'allocation_id': first.json()['allocation_id']}
    assert len(state['writes']) == writes_before + 1
    assert state['writes'][-1] == {'owner_id': 7}
    second = _post(c, h, '/tickets/101/assign', {})
    assert second.json()['duplicate'] is True
    assert len(state['writes']) == writes_before + 1


def test_assignment_apply_round_robin_and_no_rule(desk):
    c, h, state, as_user, *_ = desk
    res = _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'Round robin', 'mode': 'round_robin'})
    assert res.status_code == 201, res.text
    first = _post(c, h, '/tickets/101/assign', {})
    assert first.json()['applied'] is True
    assert first.json()['owner_id'] == 7  # only eligible agent in the double
    # A ticket with no matching rule is untouched.
    res = _post(c, h, '/assignment-rules', {'group_id': 1, 'name': 'Invoice only', 'mode': 'direct',
                                            'keyword': 'invoice', 'target_owner_id': 7})
    assert res.status_code == 201
    # The round-robin rule matches everything and was created first,
    # so it still wins; delete it and the invoice rule must not match.
    rr_id = c.get('/cx/desk/assignment-rules', headers=h).json()['items'][1]['id']
    assert _post(c, h, f'/assignment-rules/{rr_id}/delete', {}).status_code == 200
    state['ticket']['title'] = 'Refund is stuck'
    assert _post(c, h, '/tickets/101/assign', {}).json() == {'matched': None, 'applied': False}


# ------------------------------------------------------------ blueprint

def test_blueprint_crud_and_transition(desk):
    c, h, state, as_user, *_ = desk
    res = _post(c, h, '/blueprints', {'group_id': 1, 'name': 'Refund process',
                                      'states': [{'state_id': 2, 'label': 'Open'}, {'state_id': 4, 'label': 'Closed'}],
                                      'transitions': [{'from_state_id': 2, 'to_state_id': 4, 'required_fields': ['note']}]})
    assert res.status_code == 201, res.text
    blueprint_id = res.json()['id']
    bad = _post(c, h, '/blueprints', {'group_id': 1, 'name': 'Broken',
                                      'states': [{'state_id': 2, 'label': 'Open'}],
                                      'transitions': [{'from_state_id': 2, 'to_state_id': 9, 'required_fields': []}]})
    assert bad.status_code == 422
    # Missing the mandatory note: refused, no native write.
    writes_before = len(state['writes'])
    refused = _post(c, h, '/tickets/101/blueprint-transition',
                    {'blueprint_id': blueprint_id, 'to_state_id': 4, 'note': ''})
    assert refused.status_code == 422
    assert 'note' in refused.json()['detail']
    assert len(state['writes']) == writes_before
    ok = _post(c, h, '/tickets/101/blueprint-transition',
               {'blueprint_id': blueprint_id, 'to_state_id': 4, 'note': 'Refund sent.'})
    assert ok.status_code == 200, ok.text
    assert ok.json()['applied'] is True
    assert state['writes'][-1]['state_id'] == 4
    assert _post(c, h, f'/blueprints/{blueprint_id}/delete', {}).status_code == 200


# ------------------------------------------------------------ schedules

def test_schedule_create_run_now_and_run_due(desk):
    c, h, state, as_user, *_ = desk
    assert 'automation_log_digest' in FUNCTIONS
    assert 'contract_expiry_check' in FUNCTIONS
    res = _post(c, h, '/schedules', {'group_id': 1, 'name': 'Daily digest',
                                     'function_name': 'automation_log_digest', 'frequency': 'daily',
                                     'time_of_day': '09:00'})
    assert res.status_code == 201, res.text
    schedule = res.json()
    assert schedule['next_run_at'] is not None
    assert schedule['last_status'] is None
    ran = _post(c, h, f"/schedules/{schedule['id']}/run-now", {})
    assert ran.status_code == 200, ran.text
    assert ran.json()['outcome'] == 'completed'
    assert ran.json()['detail']['runs_last_24h'] >= 0
    # run-now advanced the next run, so run-due must find nothing due.
    due = _post(c, h, '/automation/schedules/run-due', {})
    assert due.json()['ran'] == 0
    assert _post(c, h, f"/schedules/{schedule['id']}/delete", {}).status_code == 200


def test_schedule_contract_function_skips_without_contracts_module(desk, monkeypatch):
    # Consolidation: increment 22 has landed in this tree, so the
    # contracts module is installed and the function would run for
    # real. Simulate its absence so this test still covers the skip
    # branch (a None entry makes the lazy import raise ImportError).
    monkeypatch.setitem(sys.modules, 'priyo_bridge.contracts', None)
    c, h, state, as_user, *_ = desk
    res = _post(c, h, '/schedules', {'group_id': 1, 'name': 'Contract expiry loop',
                                     'function_name': 'contract_expiry_check', 'frequency': 'daily',
                                     'time_of_day': '08:00', 'window_days': 30})
    assert res.status_code == 201, res.text
    ran = _post(c, h, f"/schedules/{res.json()['id']}/run-now", {})
    assert ran.status_code == 200
    assert ran.json()['outcome'] == 'skipped'
    assert 'increment 22' in ran.json()['detail']['reason']


def test_schedule_validation(desk):
    c, h, state, as_user, *_ = desk
    assert _post(c, h, '/schedules', {'group_id': 1, 'name': 'Bad fn',
                                      'function_name': 'explode', 'frequency': 'daily'}).status_code == 422
    assert _post(c, h, '/schedules', {'group_id': 1, 'name': 'Bad weekly',
                                      'function_name': 'automation_log_digest',
                                      'frequency': 'weekly'}).status_code == 422
    assert _post(c, h, '/schedules', {'group_id': 1, 'name': 'Bad time',
                                      'function_name': 'automation_log_digest',
                                      'frequency': 'daily', 'time_of_day': '25:00'}).status_code == 422


# ------------------------------------------------------------ supervisor

def test_supervisor_rule_triggers_and_is_idempotent(desk):
    c, h, state, as_user, *_ = desk
    res = _post(c, h, '/supervisor-rules', {'group_id': 1, 'name': 'Unassigned too long',
                                            'condition_kind': 'unassigned_for_minutes', 'minutes': 60,
                                            'action_kind': 'notify_supervisor', 'notify_agent_id': 7})
    assert res.status_code == 201, res.text
    assert _post(c, h, '/supervisor-rules', {'group_id': 1, 'name': 'Bad action',
                                             'condition_kind': 'unassigned_for_minutes', 'minutes': 60,
                                             'action_kind': 'notify_supervisor'}).status_code == 422
    # Ticket 101 is owned by 7 in the double, so force it unassigned
    # and old: the view is built from the native ticket.
    state['ticket']['owner_id'] = 1
    state['ticket']['created_at'] = '2026-11-25T13:00:00Z'
    first = _post(c, h, '/automation/events', {'event': 'ticket_unassigned', 'ticket_id': 101})
    assert first.status_code == 200, first.text
    sup = first.json()['supervisor_results']
    assert len(sup) == 1
    assert sup[0]['outcome'] == 'completed' and not sup[0]['duplicate']
    alerts = c.get('/cx/desk/automation/alerts?agent_id=7', headers=h).json()['items']
    assert len(alerts) == 1 and 'unassigned' in alerts[0]['message']
    second = _post(c, h, '/automation/events', {'event': 'ticket_unassigned', 'ticket_id': 101})
    assert second.json()['supervisor_results'][0]['duplicate'] is True
    assert len(c.get('/cx/desk/automation/alerts?agent_id=7', headers=h).json()['items']) == 1


# ------------------------------------------------------------ studio

def test_overview_and_log_filters(desk):
    c, h, state, as_user, *_ = desk
    _workflow_rule(c, h)
    _post(c, h, '/automation/events', {'event': 'ticket_created', 'ticket_id': 101})
    overview = c.get('/cx/desk/automation/overview', headers=h).json()
    assert overview['counts']['workflow_rules']['total'] == 1
    assert overview['counts']['workflow_rules']['active'] == 1
    assert len(overview['recent_runs']) == 1
    log = c.get('/cx/desk/automation/log?outcome=completed', headers=h).json()['items']
    assert len(log) == 1
    assert c.get('/cx/desk/automation/log?outcome=failed', headers=h).json()['items'] == []
    funcs = c.get('/cx/desk/automation/functions', headers=h).json()['items']
    assert {f['name'] for f in funcs} == {'automation_log_digest', 'contract_expiry_check'}


def test_every_automation_action_is_audited(desk):
    c, h, state, as_user, sessions, engine = desk
    rule_id = _workflow_rule(c, h)
    _post(c, h, '/automation/events', {'event': 'ticket_created', 'ticket_id': 101})
    _post(c, h, f'/workflow-rules/{rule_id}/delete', {})
    with sessions() as db:
        actions = [row.action for row in db.scalars(select(WorkspaceAudit))]
        assert 'workflow_rule.created' in actions
        assert 'workflow_rule.deleted' in actions
        runs = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'automation_runs')))
        assert len(runs) == 1
        assert (runs[0].data or {}).get('outcome') == 'completed'
        assert runs[0].author_id == 3
        assert verify_chain(db)
