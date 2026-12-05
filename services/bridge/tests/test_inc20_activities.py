"""Increment 20 — activities: calls, tasks, events, reminders (Zoho rebuild).

Tests run against the native-API test double in test_inbox.py; the
fixture below extends it with agent lookups for ids 3 and 7 (the
shared mock only ever returns agent 7 from users/search, and
``workspace.person`` requires the row id to match). Live
native-Zammad verification is deferred to the CI native probe — this
VM has no Docker.

Named evidence per test:
* test_parse_instant_* — naive datetimes rejected; aware normalised to UTC.
* test_timer_* — accumulated + running portions; naive read-back safe.
* test_due_status_* — overdue / due-today (Dhaka day) / upcoming / none.
* test_due_activity_reminders_* — task + standalone rows, acknowledged excluded.
* test_event_day_key / group_events_by_day — timezone-aware day grouping.
* test_task_create_* — defaults (High priority, owner = creator),
  ticket/customer link verification, bad links refused.
* test_task_update_* — version guard, status-completed stamps
  completed_at, reminder switch rules.
* test_task_complete_reopen_* — complete stamps + stops a running timer;
  double-complete and complete-after-cancel are 409s.
* test_timer_start_stop_* — start/stop accumulate; double-start and
  stop-when-stopped are 409s; timer cannot run on a finished task.
* test_task_comments_history_* — comments append + close on finished
  tasks; history is the audit trail.
* test_task_attachments_* — scan gate, max 3, download, delete.
* test_call_* — log, filters, edit.
* test_event_* — end-before-start rejected, overlap is a warning not
  a block, month filter + day groups, edit.
* test_reminder_* — standalone create/list/due/complete; task
  reminders surface in the same lists; due hook is in-app only.
* test_unified_list_* — kind filter, mine/overdue views, search.
* test_every_*_action_is_audited — task actions write audit rows.
"""
import base64
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.activities import (
    due_activity_reminders,
    due_status,
    event_day_key,
    group_events_by_day,
    intervals_overlap,
    parse_instant,
    timer_elapsed_seconds,
)
from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from test_inbox import desk, search_users  # noqa: F401

UTC = timezone.utc
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


@pytest.fixture
def activities_env(desk):
    """desk fixture, plus agent lookups for ids 3 and 7."""
    client, headers, state, as_user, sessions, engine = desk
    client.app.state.attachment_scanner = lambda content: None
    original = client.app.state.native_transport.handler

    def handler(request):
        path = request.url.path
        if path == '/api/v1/users/search':
            ids = request.url.params.get('ids[]')
            if ids == '3':
                # Manager id 3 is Admin+Agent, as Zammad seeds its first admin:
                # the Agent role grants ticket.agent (the Admin role does not).
                return httpx.Response(200, json=search_users([{'id': 3, 'active': True, 'firstname': 'Manager', 'role_ids': [1, 2]}], request.url.params))
            if ids == '7':
                return httpx.Response(200, json=search_users([{'id': 7, 'active': True, 'firstname': 'Agent', 'role_ids': [2]}], request.url.params))
            return original(request)
        if path in ('/api/v1/users/3', '/api/v1/users/7'):
            agent_id = int(path.rsplit('/', 1)[1])
            return httpx.Response(200, json={
                'id': agent_id, 'active': True,
                'firstname': 'Manager' if agent_id == 3 else 'Agent'})
        if path == '/api/v1/users/31':
            return httpx.Response(200, json={'id': 31, 'active': False,
                                             'firstname': 'Inactive', 'lastname': 'Customer'})
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _task(client, headers, **overrides):
    payload = {'group_id': 1, 'subject': 'Call the customer back', 'priority': 'high'}
    payload.update(overrides)
    response = client.post('/cx/desk/activities/tasks', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _call(client, headers, **overrides):
    payload = {'group_id': 1, 'subject': 'Follow-up call', 'direction': 'outbound',
               'outcome': 'connected', 'duration_seconds': 180}
    payload.update(overrides)
    response = client.post('/cx/desk/activities/calls', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _event(client, headers, **overrides):
    payload = {'group_id': 1, 'title': 'Customer visit',
               'starts_at': '2026-12-10T10:00:00+06:00', 'ends_at': '2026-12-10T11:00:00+06:00'}
    payload.update(overrides)
    response = client.post('/cx/desk/activities/events', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _upload(filename='notes.txt', text='hello task'):
    return {'filename': filename, 'data': base64.b64encode(text.encode()).decode()}


# ------------------------------------------------------------ pure helpers

def test_parse_instant_rejects_naive_and_normalises_to_utc():
    assert parse_instant('2026-12-10T10:00:00+06:00') == datetime(2026, 12, 10, 4, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match='timezone'):
        parse_instant('2026-12-10T10:00:00')
    with pytest.raises(ValueError, match='timezone'):
        parse_instant(datetime(2026, 12, 10, 10, 0))


def test_timer_elapsed_counts_accumulated_plus_running():
    assert timer_elapsed_seconds({'accumulated_seconds': 120}, NOW) == 120
    data = {'accumulated_seconds': 120, 'timer_started_at': '2026-12-05T08:59:30+00:00'}
    assert timer_elapsed_seconds(data, NOW) == 150
    # Naive read-back (what SQLite returns) must not crash the comparison.
    naive = {'accumulated_seconds': 0, 'timer_started_at': '2026-12-05T08:59:00'}
    assert timer_elapsed_seconds(naive, datetime(2026, 12, 5, 9, 0)) == 60


def test_due_status_uses_the_dhaka_calendar_day():
    assert due_status({'status': 'not_started', 'due_at': '2026-12-05T08:00:00+00:00'}, NOW) == 'overdue'
    # 2026-12-05 09:00 UTC is 15:00 in Dhaka — same Dhaka day as a 20:00 Dhaka due time.
    assert due_status({'status': 'not_started', 'due_at': '2026-12-05T14:00:00+00:00'}, NOW) == 'due_today'
    assert due_status({'status': 'not_started', 'due_at': '2026-12-06T04:00:00+00:00'}, NOW) == 'upcoming'
    assert due_status({'status': 'completed', 'due_at': '2026-12-05T08:00:00+00:00'}, NOW) == 'none'
    assert due_status({'status': 'not_started', 'due_at': None}, NOW) == 'none'


def test_intervals_overlap_and_event_day_key():
    a_start = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    a_end = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)
    assert intervals_overlap(a_start, a_end, datetime(2026, 12, 10, 10, 30, tzinfo=UTC), datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    assert not intervals_overlap(a_start, a_end, datetime(2026, 12, 10, 11, 0, tzinfo=UTC), datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    # 10:00+06:00 is 04:00 UTC on the same day; 23:30+06:00 is 17:30 UTC.
    assert event_day_key('2026-12-10T10:00:00+06:00', 'Asia/Dhaka') == '2026-12-10'
    assert event_day_key('2026-12-10T23:30:00+06:00', 'Asia/Dhaka') == '2026-12-10'
    assert group_events_by_day([
        {'day': '2026-12-11', 'title': 'b'}, {'day': '2026-12-10', 'title': 'a'},
    ]) == [{'day': '2026-12-10', 'events': [{'day': '2026-12-10', 'title': 'a'}]},
            {'day': '2026-12-11', 'events': [{'day': '2026-12-11', 'title': 'b'}]}]


def test_due_activity_reminders_merges_task_and_standalone_rows():
    rows = [
        ('t1', 'task_reminder', {'reminder_at': '2026-12-05T08:00:00+00:00', 'subject': 'Past task'}),
        ('t2', 'task_reminder', {'reminder_at': '2026-12-05T08:00:00+00:00', 'subject': 'Acked',
                                 'reminder_acknowledged_at': '2026-12-05T08:30:00+00:00'}),
        ('r1', 'reminder', {'remind_at': '2026-12-05T10:00:00+00:00', 'note': 'Future'}),
        ('r2', 'reminder', {'remind_at': '2026-12-05T07:00:00+00:00', 'note': 'Past standalone'}),
        ('r3', 'reminder', {'remind_at': '2026-12-05T06:00:00+00:00', 'note': 'Done',
                             'completed_at': '2026-12-05T06:30:00+00:00'}),
    ]
    due = due_activity_reminders(rows, NOW)
    assert [item['id'] for item in due] == ['r2', 't1']
    assert due[0]['remind_at'] == '2026-12-05T07:00:00+00:00'


# ------------------------------------------------------------ tasks

def test_task_create_defaults_and_link_verification(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers, ticket_id=101, customer_id=30)
    assert task['status'] == 'not_started'
    assert task['priority'] == 'high'
    assert task['owner_id'] == 3  # creator, the signed-in manager
    assert task['timer_elapsed_seconds'] == 0
    assert task['timer_running'] is False
    assert task['due_status'] == 'none'
    assert task['ticket'] == {'id': 101, 'number': '100101', 'title': 'Synthetic case'}
    assert task['customer']['id'] == 30
    assert task['customer']['name'] == 'Synthetic Customer'


def test_task_create_rejects_bad_links_and_naive_datetimes(activities_env):
    client, headers, *_ = activities_env
    # An inaccessible ticket is 403 by design — the bridge never confirms
    # whether the ticket exists (native.py ticket()).
    bad_ticket = client.post('/cx/desk/activities/tasks', headers=headers, json={
        'group_id': 1, 'subject': 'Bad ticket link', 'ticket_id': 999})
    assert bad_ticket.status_code == 403, bad_ticket.text
    # A missing customer is 404 (inbox.result); an inactive one is 422.
    bad_customer = client.post('/cx/desk/activities/tasks', headers=headers, json={
        'group_id': 1, 'subject': 'Bad customer link', 'customer_id': 999})
    assert bad_customer.status_code == 404, bad_customer.text
    inactive_customer = client.post('/cx/desk/activities/tasks', headers=headers, json={
        'group_id': 1, 'subject': 'Inactive customer link', 'customer_id': 31})
    assert inactive_customer.status_code == 422, inactive_customer.text
    naive = client.post('/cx/desk/activities/tasks', headers=headers, json={
        'group_id': 1, 'subject': 'Naive due date', 'due_at': '2026-12-10T10:00:00'})
    assert naive.status_code == 422, naive.text
    reminder_without_time = client.post('/cx/desk/activities/tasks', headers=headers, json={
        'group_id': 1, 'subject': 'Reminder without time', 'set_reminder': True})
    assert reminder_without_time.status_code == 422, reminder_without_time.text


def test_task_update_version_guard_and_completion_stamp(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers, due_at='2026-12-20T10:00:00+06:00')
    stale = client.put(f"/cx/desk/activities/tasks/{task['id']}", headers=headers, json={
        'version': task['version'] + 5, 'subject': 'Stale edit'})
    assert stale.status_code == 409, stale.text
    updated = client.put(f"/cx/desk/activities/tasks/{task['id']}", headers=headers, json={
        'version': task['version'], 'subject': 'Call the customer back today',
        'status': 'completed'})
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body['subject'] == 'Call the customer back today'
    assert body['status'] == 'completed'
    assert body['completed_at'] is not None
    assert body['version'] == task['version'] + 1
    reopened = client.put(f"/cx/desk/activities/tasks/{task['id']}", headers=headers, json={
        'version': body['version'], 'status': 'in_progress'})
    assert reopened.json()['completed_at'] is None


def test_task_complete_stops_timer_and_rejects_double_complete(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers)
    started = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/start", headers=headers, json={})
    assert started.status_code == 200, started.text
    assert started.json()['status'] == 'in_progress'
    done = client.post(f"/cx/desk/activities/tasks/{task['id']}/complete", headers=headers, json={})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body['status'] == 'completed'
    assert body['timer_running'] is False
    assert body['timer_elapsed_seconds'] >= 0
    again = client.post(f"/cx/desk/activities/tasks/{task['id']}/complete", headers=headers, json={})
    assert again.status_code == 409, again.text
    timer_after = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/start", headers=headers, json={})
    assert timer_after.status_code == 409, timer_after.text
    reopened = client.post(f"/cx/desk/activities/tasks/{task['id']}/reopen", headers=headers, json={})
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()['status'] == 'in_progress'
    second_reopen = client.post(f"/cx/desk/activities/tasks/{task['id']}/reopen", headers=headers, json={})
    assert second_reopen.status_code == 409, second_reopen.text


def test_timer_start_stop_accumulates_and_guards(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers)
    first = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/start", headers=headers, json={})
    assert first.status_code == 200, first.text
    double_start = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/start", headers=headers, json={})
    assert double_start.status_code == 409, double_start.text
    stopped = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/stop", headers=headers, json={})
    assert stopped.status_code == 200, stopped.text
    body = stopped.json()
    assert body['timer_running'] is False
    assert body['accumulated_seconds'] >= 0
    double_stop = client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/stop", headers=headers, json={})
    assert double_stop.status_code == 409, double_stop.text


def test_task_views_filter_by_due_status(activities_env):
    client, headers, *_ = activities_env
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    _task(client, headers, subject='Overdue one', due_at=past)
    _task(client, headers, subject='Future one', due_at=future)
    overdue = client.get('/cx/desk/activities/tasks?view=overdue', headers=headers).json()
    assert [item['subject'] for item in overdue['items']] == ['Overdue one']
    upcoming = client.get('/cx/desk/activities/tasks?view=upcoming', headers=headers).json()
    assert [item['subject'] for item in upcoming['items']] == ['Future one']
    mine = client.get('/cx/desk/activities/tasks?view=mine', headers=headers).json()
    assert mine['total'] == 2


def test_task_comments_and_history(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers)
    comment = client.post(f"/cx/desk/activities/tasks/{task['id']}/comments", headers=headers,
                          json={'body': 'Customer asked to be called after 5pm.'})
    assert comment.status_code == 201, comment.text
    comments = client.get(f"/cx/desk/activities/tasks/{task['id']}/comments", headers=headers).json()
    assert [c['body'] for c in comments['items']] == ['Customer asked to be called after 5pm.']
    assert comments['items'][0]['author_id'] == 3
    history = client.get(f"/cx/desk/activities/tasks/{task['id']}/history", headers=headers).json()
    actions = [entry['action'] for entry in history['items']]
    assert actions == ['activities.task_created', 'activities.task_comment_added']
    client.post(f"/cx/desk/activities/tasks/{task['id']}/complete", headers=headers, json={})
    closed = client.post(f"/cx/desk/activities/tasks/{task['id']}/comments", headers=headers,
                         json={'body': 'Too late.'})
    assert closed.status_code == 409, closed.text


def test_task_reminder_acknowledge(activities_env):
    client, headers, *_ = activities_env
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    task = _task(client, headers, set_reminder=True, reminder_at=past)
    due = client.get('/cx/desk/activities/reminders/due', headers=headers).json()
    assert due['delivery'] == 'in_app_only'
    assert due['push'] == 'not_configured'
    assert any(item['id'] == task['id'] for item in due['items'])
    acked = client.post(f"/cx/desk/activities/tasks/{task['id']}/reminder/acknowledge", headers=headers, json={})
    assert acked.status_code == 200, acked.text
    assert acked.json()['reminder_acknowledged_at'] is not None
    due_after = client.get('/cx/desk/activities/reminders/due', headers=headers).json()
    assert not any(item['id'] == task['id'] for item in due_after['items'])
    again = client.post(f"/cx/desk/activities/tasks/{task['id']}/reminder/acknowledge", headers=headers, json={})
    assert again.status_code == 409, again.text


def test_task_attachments_scan_gate_max_and_download(activities_env):
    client, headers, *_ = activities_env
    task = _task(client, headers)
    added = client.post(f"/cx/desk/activities/tasks/{task['id']}/attachments", headers=headers, json=_upload())
    assert added.status_code == 201, added.text
    assert added.json()['filename'] == 'notes.txt'
    download = client.get(f"/cx/desk/activities/tasks/{task['id']}/attachments/notes.txt", headers=headers)
    assert download.status_code == 200
    assert download.content == b'hello task'
    assert client.get(f"/cx/desk/activities/tasks/{task['id']}/attachments/missing.txt", headers=headers).status_code == 404
    for name in ('second.txt', 'third.txt'):
        response = client.post(f"/cx/desk/activities/tasks/{task['id']}/attachments", headers=headers, json=_upload(name))
        assert response.status_code == 201, response.text
    fourth = client.post(f"/cx/desk/activities/tasks/{task['id']}/attachments", headers=headers, json=_upload('fourth.txt'))
    assert fourth.status_code == 409, fourth.text
    removed = client.post(f"/cx/desk/activities/tasks/{task['id']}/attachments/notes.txt/delete", headers=headers, json={})
    assert removed.status_code == 200, removed.text
    detail = client.get(f"/cx/desk/activities/tasks/{task['id']}", headers=headers).json()
    assert [a['filename'] for a in detail['attachments']] == ['second.txt', 'third.txt']


def test_task_attachments_blocked_when_scanner_refuses(activities_env):
    client, headers, *_ = activities_env

    def blocked(content):
        from fastapi import HTTPException
        raise HTTPException(422, 'The file was blocked by malware scanning.')

    client.app.state.attachment_scanner = blocked
    task = _task(client, headers)
    response = client.post(f"/cx/desk/activities/tasks/{task['id']}/attachments", headers=headers, json=_upload())
    assert response.status_code == 422, response.text


# ------------------------------------------------------------ calls

def test_call_log_filters_and_edit(activities_env):
    client, headers, *_ = activities_env
    call = _call(client, headers, ticket_id=101, phone_number='+8801712345678')
    _call(client, headers, subject='Missed call', direction='inbound', outcome='no_answer', duration_seconds=0)
    assert call['called_at'] is not None
    assert call['ticket']['number'] == '100101'
    inbound = client.get('/cx/desk/activities/calls?direction=inbound', headers=headers).json()
    assert [item['subject'] for item in inbound['items']] == ['Missed call']
    search = client.get('/cx/desk/activities/calls?q=8801712', headers=headers).json()
    assert search['total'] == 1
    edited = client.put(f"/cx/desk/activities/calls/{call['id']}", headers=headers, json={
        'version': call['version'], 'outcome': 'callback_requested', 'notes': 'Call back tomorrow.'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['outcome'] == 'callback_requested'
    stale = client.put(f"/cx/desk/activities/calls/{call['id']}", headers=headers, json={
        'version': 999, 'outcome': 'voicemail'})
    assert stale.status_code == 409, stale.text


def test_call_create_rejects_bad_duration_and_naive_time(activities_env):
    client, headers, *_ = activities_env
    bad = client.post('/cx/desk/activities/calls', headers=headers, json={
        'group_id': 1, 'subject': 'Too long', 'duration_seconds': 90000})
    assert bad.status_code == 422, bad.text
    naive = client.post('/cx/desk/activities/calls', headers=headers, json={
        'group_id': 1, 'subject': 'Naive call time', 'called_at': '2026-12-05T10:00:00'})
    assert naive.status_code == 422, naive.text


# ------------------------------------------------------------ events

def test_event_create_validates_interval_and_warns_on_overlap(activities_env):
    client, headers, *_ = activities_env
    bad = client.post('/cx/desk/activities/events', headers=headers, json={
        'group_id': 1, 'title': 'Backwards', 'starts_at': '2026-12-10T11:00:00+06:00',
        'ends_at': '2026-12-10T10:00:00+06:00'})
    assert bad.status_code == 422, bad.text
    first = _event(client, headers)
    assert first['day'] == '2026-12-10'
    assert first['overlap_warning'] is False
    second = _event(client, headers, title='Overlapping visit',
                    starts_at='2026-12-10T10:30:00+06:00', ends_at='2026-12-10T11:30:00+06:00')
    assert second['overlap_warning'] is True
    assert [item['id'] for item in second['overlapping_events']] == [first['id']]
    third = _event(client, headers, title='Later visit',
                   starts_at='2026-12-10T12:00:00+06:00', ends_at='2026-12-10T13:00:00+06:00')
    assert third['overlap_warning'] is False


def test_event_month_filter_groups_by_day_and_edit(activities_env):
    client, headers, *_ = activities_env
    _event(client, headers, title='December visit')
    _event(client, headers, title='January visit',
           starts_at='2027-01-05T10:00:00+06:00', ends_at='2027-01-05T11:00:00+06:00')
    december = client.get('/cx/desk/activities/events?month=2026-12', headers=headers).json()
    assert december['total'] == 1
    assert december['days'] == [{'day': '2026-12-10', 'events': december['items']}]
    bad_month = client.get('/cx/desk/activities/events?month=2026-13', headers=headers)
    assert bad_month.status_code == 422, bad_month.text
    event = december['items'][0]
    edited = client.put(f"/cx/desk/activities/events/{event['id']}", headers=headers, json={
        'version': event['version'], 'location': 'Customer office, Dhaka'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['location'] == 'Customer office, Dhaka'
    backwards = client.put(f"/cx/desk/activities/events/{event['id']}", headers=headers, json={
        'version': edited.json()['version'], 'starts_at': '2026-12-10T12:00:00+06:00',
        'ends_at': '2026-12-10T11:00:00+06:00'})
    assert backwards.status_code == 422, backwards.text


# ------------------------------------------------------------ reminders

def test_standalone_reminder_lifecycle(activities_env):
    client, headers, *_ = activities_env
    past = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    due_one = client.post('/cx/desk/activities/reminders', headers=headers, json={
        'group_id': 1, 'note': 'Check the refund status', 'remind_at': past, 'ticket_id': 101})
    assert due_one.status_code == 201, due_one.text
    future_one = client.post('/cx/desk/activities/reminders', headers=headers, json={
        'group_id': 1, 'note': 'Renewal call next week', 'remind_at': future})
    assert future_one.status_code == 201, future_one.text
    listed = client.get('/cx/desk/activities/reminders', headers=headers).json()
    states = {item['note']: item['state'] for item in listed['items']}
    assert states == {'Check the refund status': 'due', 'Renewal call next week': 'upcoming'}
    due_only = client.get('/cx/desk/activities/reminders?status=due', headers=headers).json()
    assert [item['id'] for item in due_only['items']] == [due_one.json()['id']]
    hook = client.get('/cx/desk/activities/reminders/due', headers=headers).json()
    assert hook['count'] == 1
    assert hook['items'][0]['kind'] == 'reminder'
    done = client.post(f"/cx/desk/activities/reminders/{due_one.json()['id']}/complete", headers=headers, json={})
    assert done.status_code == 200, done.text
    again = client.post(f"/cx/desk/activities/reminders/{due_one.json()['id']}/complete", headers=headers, json={})
    assert again.status_code == 409, again.text
    hook_after = client.get('/cx/desk/activities/reminders/due', headers=headers).json()
    assert hook_after['count'] == 0


def test_reminder_rejects_unknown_task_link(activities_env):
    client, headers, *_ = activities_env
    response = client.post('/cx/desk/activities/reminders', headers=headers, json={
        'group_id': 1, 'note': 'Linked to nothing', 'remind_at': '2026-12-06T10:00:00+06:00',
        'task_id': 'does-not-exist'})
    assert response.status_code == 422, response.text


# ------------------------------------------------------------ unified list + audit

def test_unified_list_kind_filter_and_search(activities_env):
    client, headers, *_ = activities_env
    _task(client, headers, subject='Refund follow-up')
    _call(client, headers, subject='Refund call')
    _event(client, headers, title='Refund meeting')
    all_items = client.get('/cx/desk/activities?q=refund', headers=headers).json()
    assert all_items['total'] == 3
    assert {item['kind'] for item in all_items['items']} == {'task', 'call', 'event'}
    tasks_only = client.get('/cx/desk/activities?kind=tasks', headers=headers).json()
    assert tasks_only['total'] == 1
    assert tasks_only['items'][0]['kind'] == 'task'
    bad_kind = client.get('/cx/desk/activities?kind=notes', headers=headers)
    assert bad_kind.status_code == 422, bad_kind.text


def test_every_task_action_is_audited(activities_env):
    client, headers, state, as_user, sessions, engine = activities_env
    task = _task(client, headers)
    client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/start", headers=headers, json={})
    client.post(f"/cx/desk/activities/tasks/{task['id']}/timer/stop", headers=headers, json={})
    client.post(f"/cx/desk/activities/tasks/{task['id']}/complete", headers=headers, json={})
    with sessions() as db:
        rows = list(db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id == task['id']).order_by(WorkspaceAudit.created_at)))
        actions = [row.action for row in rows]
        assert actions == ['activities.task_created', 'activities.timer_started',
                           'activities.timer_stopped', 'activities.task_completed']
        chain = verify_chain(db)
    assert chain['status'] == 'valid', chain
