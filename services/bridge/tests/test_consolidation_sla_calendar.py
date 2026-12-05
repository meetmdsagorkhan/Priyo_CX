"""Consolidation regression tests — sla_routing `_policy_calendar` fix.

The per-ticket SLA endpoint (`sla_routing.py`) used `or` fallbacks for the
business hours, so an all-day policy (start hour 0) was evaluated as
starting at 09:00 and an end hour of 24 risked the `time(24)` crash that
increment 24 fixed in `sla_clocks.py`. The consolidation replaced them
with explicit `None` checks, mirroring increment 24's
`_load_policy_calendars` in `reports_analytics.py`.

These tests are pure computation (no database, no native calls) and pin
the fixed behaviour: start 0 stays 0, end 24 stays 24, and the clocks
count business minutes from midnight for an all-day policy.
"""
from datetime import datetime, timezone

from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.sla_routing import _policy_calendar, compute_ticket_sla


def _dt(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


def _policy_row(data):
    return WorkspaceRecord(id='pol-consol', kind='sla_policies', group_id=1,
                           ticket_id=None, author_id=3, data=data)


def _sla_data(**extra):
    data = {'name': 'All day', 'first_response_minutes': 30,
            'resolution_minutes': 240, 'warn_percent': 80,
            'update_minutes': 60, 'update_mode': 'between_agent_updates',
            'timezone': 'Asia/Dhaka', 'business_days': [6, 0, 1, 2, 3],
            'business_start_hour': 0, 'business_end_hour': 24,
            'pause_states': ['pending reminder', 'pending close', 'closed']}
    data.update(extra)
    return data


def test_policy_calendar_keeps_all_day_hours():
    calendar = _policy_calendar(_sla_data(), set())
    assert calendar.start_hour == 0
    assert calendar.end_hour == 24


def test_policy_calendar_defaults_only_when_missing():
    calendar = _policy_calendar({'name': 'Bare'}, set())
    assert calendar.start_hour == 9
    assert calendar.end_hour == 18


def test_all_day_policy_counts_minutes_from_midnight():
    # Created Wed 08:00 Dhaka, now Wed 09:00 Dhaka: 60 business minutes.
    # With the old `or` fallback the calendar started at 09:00 and the
    # same window counted 0 minutes.
    policy = _policy_row(_sla_data())
    ticket = {'id': 101, 'group_id': 1, 'priority_id': 2, 'state': 'open',
              'created_at': '2026-11-25T02:00:00Z',
              'updated_at': '2026-11-25T02:00:00Z'}
    result = compute_ticket_sla(
        policy=policy, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-25T03:00:00Z'))
    assert result['policy']['first_response']['elapsed_minutes'] == 60.0
    assert result['policy']['first_response']['status'] == 'breached'


def test_all_day_policy_deadline_lands_inside_the_day():
    # Created Wed 00:30 Dhaka; a 30-minute first-response target is due
    # Wed 01:00 Dhaka, not the next morning — end hour 24 must not crash
    # the deadline arithmetic (the time(24) trap increment 24 fixed).
    policy = _policy_row(_sla_data())
    ticket = {'id': 101, 'group_id': 1, 'priority_id': 2, 'state': 'open',
              'created_at': '2026-11-24T18:30:00Z',
              'updated_at': '2026-11-24T18:30:00Z'}
    result = compute_ticket_sla(
        policy=policy, holidays=set(), pause_windows=[], ticket=ticket,
        articles=[], now=_dt('2026-11-24T19:00:00Z'))
    assert result['policy']['first_response']['elapsed_minutes'] == 30.0
    assert result['policy']['first_response']['deadline'] == '2026-11-24T19:00:00Z'
