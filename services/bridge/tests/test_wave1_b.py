"""Wave 1 Engineer B regressions: counts, notifications, channel contract,
automation tick, presence/audit, mailbox idempotency, SLA seed."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from priyo_bridge import agent_status, core_events
from priyo_bridge.automation import run_due
from priyo_bridge.core.models import CoreTicket, CoreTicketEvent, CoreUser
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.inbox import TICKET_SOURCES
from priyo_bridge.notification_prefs import DEFAULTS, KINDS
from priyo_bridge.sla_scheduler import run_scheduled_tick
from priyo_bridge.sla_routing import DEFAULT_SLA_POLICIES, ensure_default_sla_policies

from test_core_accounts import ORIGIN, WRITE, _activate, _login, core  # noqa: F401
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401  (fixtures)
from test_core_events import _agent, _bell, _put, _tick
from test_core_mail import mailroom  # noqa: F401  (fixture)


def _rid():
    return str(uuid.uuid4())


def test_channel_contract_backend_accepts_instagram_and_team_bucket():
    assert TICKET_SOURCES['instagram'] == ('instagram direct-message',)
    assert TICKET_SOURCES['team'] == ('note',)  # agent/note-created bucket (HQ only)
    for unavailable in ('line', 'wechat', 'wecom', 'discord'):
        assert unavailable not in TICKET_SOURCES


def test_notification_defaults_are_not_silent():
    for kind in ('assigned', 'mention', 'customer_reply', 'snooze_ended',
                 'new_ticket', 'status_changed', 'email_failed'):
        assert kind in KINDS, kind
        assert DEFAULTS[kind]['bell'] is True, kind


def test_create_assign_status_notify_other_agent_not_self(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    ticket = _new_ticket(client, customer_id)
    _tick(client)
    # Create: department colleague hears about the new unassigned ticket; creator does not.
    assert 'new_ticket' in [i['kind'] for i in _bell(rafi)]
    assert 'new_ticket' not in [i['kind'] for i in _bell(client)]
    # Assign to another agent: assignee notified with ticket link.
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    _tick(client)
    assigned = [i for i in _bell(rafi) if i['kind'] == 'assigned']
    assert assigned and assigned[0]['href'] == f"#tickets?ticket={ticket['id']}"
    centre = rafi.get('/cx/hq/notifications/centre')
    assert centre.status_code == 200 and centre.json()['unread_count'] >= 1
    # Status change by someone else notifies the owner; self status change does not.
    states = client.get('/cx/desk/options').json()['states']
    closed = next(s['id'] for s in states if s['name'] == 'closed')
    assert _put(client, ticket['id'], state_id=closed).status_code == 200
    _tick(client)
    assert 'status_changed' in [i['kind'] for i in _bell(rafi)]


def test_email_failure_notifies_owner(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    _tick(client)
    with sessions() as db:
        db.add(CoreTicketEvent(ticket_id=ticket['id'], actor_id=None, action='delivery',
                               field='message', old_value='999999', new_value='failed'))
        db.commit()
    _tick(client)
    assert 'email_failed' in [i['kind'] for i in _bell(rafi)]


def test_due_schedule_runs_in_background_tick_without_manual_run(desk):
    client, portal, sessions, customer_id = desk
    _tick(client)
    with sessions() as db:
        db.add(WorkspaceRecord(
            id='wave1b-schedule', kind='schedules', group_id=1, ticket_id=None, author_id=2,
            data={'name': 'Wave1B due', 'function_name': 'automation_log_digest', 'active': True,
                  'next_run_at': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
                  'frequency': 'daily', 'time_of_day': '09:00', 'window_days': 7}))
        db.commit()
    summary = _tick(client)
    assert summary['schedules']['ran'] == 1
    with sessions() as db:
        row = db.get(WorkspaceRecord, 'wave1b-schedule')
        assert row.data['last_run_at']
        runs = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'automation_runs')))
        assert any((r.data or {}).get('rule_id') == 'wave1b-schedule' for r in runs)


def test_default_sla_policies_seed_once_per_group(desk):
    client, portal, sessions, customer_id = desk
    targets = {(p['priority_id'], p['first_response_minutes'], p['resolution_minutes'])
               for p in DEFAULT_SLA_POLICIES}
    # Priyo model: Urgent 15m/6h, High 30m/12h, Normal 1h/24h, Low 2h/48h.
    assert targets == {(4, 15, 360), (3, 30, 720), (2, 60, 1440), (1, 120, 2880)}
    ticket = _new_ticket(client, customer_id)
    sla = client.get(f"/cx/desk/tickets/{ticket['id']}/sla")
    assert sla.status_code == 200, sla.text
    assert sla.json()['policy'] is not None
    with sessions() as db:
        again = ensure_default_sla_policies(db, [ticket['group_id']])
        db.commit()
    assert again == 0  # seeded once, never duplicated


def test_presence_never_set_consistent_and_heartbeat_hysteresis(desk):
    client, portal, sessions, customer_id = desk
    me = client.get('/cx/desk/me/status').json()
    assert me['status'] == 'available' and me['set'] is False
    chat_me = client.get('/cx/chat/presence/me')
    if chat_me.status_code == 200:
        assert chat_me.json()['status'] == 'available'
    # Heartbeat alone must not turn "never set" into "set".
    client.post('/cx/desk/me/heartbeat', json={'idle_seconds': 0}, headers=WRITE)
    me = client.get('/cx/desk/me/status').json()
    assert me['set'] is False and me['status'] == 'available'
    # Flap guard: away -> back within the hysteresis window is held,
    # and auto transitions do not spam the audit log.
    with sessions() as db:
        user = db.scalars(select(CoreUser).where(CoreUser.email.is_not(None))).first()
        uid = user.id
    class U:  # minimal identity for heartbeat()
        id = uid
    now = datetime.now(timezone.utc)
    with sessions() as db:
        away = agent_status.heartbeat(db, U(), 16 * 60, now=now)
        db.commit()
    assert away['changed'] == 'away'
    with sessions() as db:
        back = agent_status.heartbeat(db, U(), 0, now=now + timedelta(seconds=30))
        db.commit()
    assert back['changed'] == 'back'
    # Auto transitions write no audit rows (hysteresis band + no spam).
    from priyo_bridge.db import WorkspaceAudit
    with sessions() as db:
        actions = [r.action for r in db.scalars(select(WorkspaceAudit))]
    assert 'agent.status_auto_away' not in actions
    assert 'agent.status_back' not in actions


def test_audit_log_human_labels_and_presence_filter(desk):
    client, portal, sessions, customer_id = desk
    groups = client.get('/cx/desk/options')
    gid = 1
    plain = client.get(f'/cx/desk/setup/privacy/audit-log?group_id={gid}')
    assert plain.status_code == 200, plain.text
    for item in plain.json()['items']:
        assert 'label' in item and 'category' in item
        assert item['category'] != 'presence'  # collapsed out by default
    with_presence = client.get(
        f'/cx/desk/setup/privacy/audit-log?group_id={gid}&include_presence=true')
    assert with_presence.status_code == 200


def test_mailbox_retry_and_unsaved_check(mailroom):
    from test_core_mail import MAILBOX, FakeIMAP, FakeSMTP
    client, sessions, _ = mailroom
    # Retry of the same create (lost response) updates, never 409s/duplicates.
    retry = client.post('/cx/core/mail/accounts',
                        json={**MAILBOX, 'display_name': 'Priyo Support'}, headers=WRITE)
    assert retry.status_code == 200, retry.text
    assert len(client.get('/cx/core/mail/accounts').json()['items']) == 1
    # Pre-save test connection with unsaved settings saves nothing.
    client.app.state.core_mail_connectors = (FakeSMTP(), FakeIMAP({}))
    checked = client.post('/cx/core/mail/accounts/check',
                          json={**MAILBOX, 'email': 'other@priyo.example'}, headers=WRITE)
    assert checked.status_code == 200 and checked.json() == {'imap': 'ok', 'smtp': 'ok'}
    assert len(client.get('/cx/core/mail/accounts').json()['items']) == 1
    # 422 detail is structured (the UI turns it into field messages).
    bad = client.post('/cx/core/mail/accounts/check',
                      json={**MAILBOX, 'email': 'not-an-email'}, headers=WRITE)
    assert bad.status_code == 422
    assert isinstance(bad.json()['detail'], list)


def test_channel_filter_contract_and_internal_notes_only(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)  # agent/note-created
    assert client.get('/cx/desk/tickets/counts?source=instagram').status_code == 200
    assert client.get('/cx/desk/tickets?view=all&source=instagram').status_code == 200
    assert client.get('/cx/desk/tickets/counts?source=discord').status_code == 422
    detail = client.get(f"/cx/desk/tickets/{ticket['id']}").json()
    # No sending mailbox in this workspace: no public reply is implied.
    assert detail['can_reply_email'] is False
    reply = client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                        json={'request_id': _rid(), 'mode': 'email', 'body': 'Hello'},
                        headers=WRITE)
    assert reply.status_code == 409
    assert 'Internal notes only — no sending channel connected' in reply.text
