"""Wave 3 G1: routing, automation triggers, SLA alerts, duplicates, CSAT/reports, email quality, import.

Everything local with fakes/fixtures: 3 test agents, fake SMTP, fake Zendesk,
fake webhook receiver. No production, no priyo.com.
"""
import csv
import email
import io
import socket
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import httpx
import pytest
from sqlalchemy import func, select

from priyo_bridge import reports_analytics, webhooks_out
from priyo_bridge.core import mail as core_mail
from priyo_bridge.core import zendesk
from priyo_bridge.core.models import (CoreImportLink, CoreMessage, CoreOutbox, CoreTicket,
                                      CoreUser)
from priyo_bridge.db import CustomerSatisfaction, WorkspaceRecord, utcnow
from priyo_bridge.inbox_assignment import auto_assign
from priyo_bridge.ticket_duplicates import similarity

from test_core_accounts import ORIGIN, WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent, _bell, _put, _tick
from test_core_mail import KEY as MAIL_KEY, FakeSMTP, _file, _mail, mailroom  # noqa: F401  (fixture)
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401  (fixtures)
from test_core_zendesk import TOKEN as ZD_TOKEN, FakeZendesk


def _rid():
    return str(uuid.uuid4())


def _rule(client, trigger, agent_id, name):
    made = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': name, 'trigger': trigger,
        'actions': [{'kind': 'alert_agent', 'agent_id': agent_id, 'message': name}]})
    assert made.status_code == 201, made.text
    return made.json()


def _alerts(sessions, message=None):
    with sessions() as db:
        rows = db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'automation_alerts')).all()
        return [r.data for r in rows if message is None or r.data.get('message') == message]


# ------------------------------------------------------------------ 1 routing

def test_routing_round_robin_three_agents_capacity_availability_audit_notification(mailroom):
    client, sessions, _ = mailroom
    agents = [_agent(client, sessions, email=f'agent{n}@priyo.example', name=f'Agent {n}')
              for n in (1, 2, 3)]
    ids = [a for a, _ in agents]
    _tick(client)
    set_inbox = client.put('/cx/core/inboxes/mail/1', headers=WRITE, json={'settings': {
        'auto_assign': True, 'agents': ids, 'max_open': 2}})
    assert set_inbox.status_code == 200, set_inbox.text
    # Agent 2 is at their capacity cap already (1 open, cap 1): skipped.
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id=f'cap-{ids[1]}', kind='agent_capacity', group_id=1, ticket_id=None,
                               author_id=1, data={'agent_id': ids[1], 'skills': [],
                                                  'max_open_tickets': 1, 'available_for_routing': True}))
    owners = []
    for n in range(4):
        [(_, _, ticket_id)] = _file(sessions, _mail(
            sender=f'Customer {n} <cust{n}@example.invalid>', subject=f'Help {n}'))
        outcome = _tick(client)
        assert outcome['events']['failed'] == 0, outcome
        with sessions() as db:
            owners.append(db.get(CoreTicket, ticket_id).owner_id)
        if n == 0:
            # Give agent 2 a ticket so their cap of 1 is reached before ticket 2.
            with sessions.begin() as db:
                db.get(CoreTicket, ticket_id).owner_id = ids[1]
            owners[0] = ids[1]
    # Rotation skips capped agent 2; nobody exceeds the inbox limit of 2.
    assert owners[1] in (ids[0], ids[2]) and owners[1] != ids[1]
    assert owners[2] != ids[1] and owners[3] != ids[1]
    assert len(set(owners[1:])) == 2  # both available agents take turns
    with sessions() as db:
        allocations = db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'routing_allocations')).all()
        assert len(allocations) >= 3
        assert all(a.data['mode'] == 'round_robin' for a in allocations)
    _tick(client)  # owner-change events notify
    told = [i for _, agent_client in agents for i in _bell(agent_client) if i['kind'] == 'assigned']
    assert len(told) >= 3
    # Race safety: a second assign attempt on an owned ticket changes nothing.
    with sessions() as db:
        owned = db.scalars(select(CoreTicket).where(CoreTicket.owner_id > 1)).first()
        owned_id, owner_before = owned.id, owned.owner_id
    result = auto_assign(sessions, type('U', (), {'id': 1})(), owned_id)
    assert result == {'attempted': False, 'reason': 'not_unassigned'}
    with sessions() as db:
        assert db.get(CoreTicket, owned_id).owner_id == owner_before


def test_routing_rule_round_robin_without_capacity_profiles(desk):
    client, portal, sessions, customer_id = desk
    rafi, _ = _agent(client, sessions)
    nadia, _ = _agent(client, sessions, email='nadia@priyo.example', name='Nadia Islam')
    _tick(client)
    rule = client.post('/cx/desk/routing-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'Everyone in turn', 'keyword': '', 'priority_id': None,
        'target_owner_id': None, 'set_priority_id': None, 'active': True,
        'mode': 'round_robin', 'required_skills': [], 'fallback_owner_id': None})
    assert rule.status_code == 201, rule.text
    owners = []
    for n in range(2):
        created = portal.post('/cx/portal/tickets', headers=WRITE, json={
            'request_id': _rid(), 'title': f'Portal help {n}', 'body': 'Please help.', 'group_id': 1})
        assert created.status_code in (200, 201), created.text
        outcome = _tick(client)
        assert outcome['events']['failed'] == 0, outcome
        with sessions() as db:
            owners.append(db.scalars(select(CoreTicket).where(
                CoreTicket.title == f'Portal help {n}')).one().owner_id)
    assert owners[0] > 1 and owners[1] > 1 and owners[0] != owners[1]
    assert set(owners) <= {rafi, nadia, 2}  # admin (2) is also a department agent


# ------------------------------------------------------------------ 2 automation

def test_workflow_triggers_created_field_change_unassigned(desk):
    client, portal, sessions, customer_id = desk
    rafi, _ = _agent(client, sessions)
    _tick(client)
    _rule(client, 'ticket_created', rafi, 'created watch')
    _rule(client, 'ticket_field_changed', rafi, 'field watch')
    _rule(client, 'ticket_unassigned', rafi, 'unassigned watch')
    created = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Trigger me', 'body': 'Body', 'group_id': 1})
    assert created.status_code in (200, 201), created.text
    _tick(client)
    assert len(_alerts(sessions, 'created watch')) == 1
    with sessions() as db:
        ticket_id = db.scalars(select(CoreTicket).where(CoreTicket.title == 'Trigger me')).one().id
    assert _put(client, ticket_id, owner_id=rafi).status_code == 200
    _tick(client)
    assert len(_alerts(sessions, 'field watch')) >= 1
    assert _put(client, ticket_id, owner_id=1).status_code == 200
    _tick(client)
    assert len(_alerts(sessions, 'unassigned watch')) == 1
    _tick(client)  # replay: no second run of any rule
    assert len(_alerts(sessions, 'created watch')) == 1
    assert len(_alerts(sessions, 'unassigned watch')) == 1


def test_intake_form_submit_creates_ticket_and_rule_fires(desk):
    client, portal, sessions, customer_id = desk
    rafi, _ = _agent(client, sessions)
    _tick(client)
    _rule(client, 'ticket_created', rafi, 'intake watch')
    form = client.post('/cx/records/forms', headers=WRITE, json={
        'group_id': 1, 'data': {
            'title': 'Refund intake', 'description': 'Tell us', 'status': 'published',
            'audience': 'customer',
            'fields': [{'key': 'reference', 'label': 'Payment reference', 'type': 'text',
                        'required': True, 'options': [], 'visible_if': None}]}})
    assert form.status_code in (200, 201), form.text
    form_id, version = form.json()['id'], form.json()['version']
    options = portal.get('/cx/portal/request-options')
    assert options.status_code == 200, options.text
    assert any(f['id'] == form_id for f in options.json()['forms'])
    created = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Refund please', 'body': 'Money back', 'group_id': 1,
        'form': {'id': form_id, 'version': version, 'values': {'reference': 'TX-123'}}})
    assert created.status_code in (200, 201), created.text
    _tick(client)
    with sessions() as db:
        ticket = db.scalars(select(CoreTicket).where(CoreTicket.title == 'Refund please')).one()
        bodies = [m.body_text for m in db.scalars(select(CoreMessage).where(
            CoreMessage.ticket_id == ticket.id))]
    assert any('TX-123' in b for b in bodies)
    assert len(_alerts(sessions, 'intake watch')) == 1


def test_macro_apply_end_to_end(mailroom):
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    macro = client.post('/cx/desk/macros', headers=WRITE, json={
        'group_id': 1, 'title': 'Refund done', 'add_labels': ['refund'],
        'priority_id': 3, 'owner': 'me'})
    assert macro.status_code == 201, macro.text
    applied = client.post(f'/cx/desk/tickets/{ticket_id}/macros/{macro.json()["id"]}',
                          headers=WRITE, json={'request_id': _rid()})
    assert applied.status_code == 200, applied.text
    with sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        assert ticket.priority == 3 and ticket.owner_id > 1


def test_webhook_test_event_delivery_log_and_retry(desk, monkeypatch):
    client, portal, sessions, customer_id = desk
    calls, answers = [], [503, 200]

    def handle(request):
        calls.append(request)
        return httpx.Response(answers.pop(0) if answers else 200, json={})
    monkeypatch.setattr(webhooks_out, 'http_transport', httpx.MockTransport(handle))
    monkeypatch.setattr(webhooks_out, 'resolve',
                        lambda host, port, proto=0: [(socket.AF_INET, 1, 6, '', ('93.184.216.34', port))])
    assert client.put('/cx/core/config/webhooks_enabled', json={'value': True},
                      headers=WRITE).status_code == 200
    sub = client.post('/cx/desk/setup/dev/webhooks/subscriptions', headers=WRITE, json={
        'group_id': 1, 'name': 'Billing', 'url': 'https://hooks.example.com/priyo',
        'events': ['ticket.created']})
    assert sub.status_code == 201, sub.text
    sub_id = sub.json()['id']
    ping = client.post(f'/cx/desk/setup/dev/webhooks/subscriptions/{sub_id}/test',
                       json={'group_id': 1}, headers=WRITE).json()
    assert ping['test'] == 'queued' and ping['delivered'] is False
    assert webhooks_out.send_due(sessions, 'k' * 40)['retry'] == 1  # 503: will retry
    log = client.get(f'/cx/desk/setup/dev/webhooks/subscriptions/{sub_id}/deliveries?group_id=1').json()['items']
    assert log[0]['event'] == 'ping' and log[0]['status'] == 'queued' and log[0]['attempts'] == 1
    from priyo_bridge.core.models import CoreJob
    with sessions.begin() as db:
        for job in db.scalars(select(CoreJob)):
            job.run_at = job.run_at.replace(year=2000)
    assert webhooks_out.send_due(sessions, 'k' * 40)['sent'] == 1
    log = client.get(f'/cx/desk/setup/dev/webhooks/subscriptions/{sub_id}/deliveries?group_id=1').json()['items']
    assert log[0]['status'] == 'sent' and log[0]['attempts'] == 2 and len(calls) == 2


def test_import_dry_run_counts_reconcile_no_writes_then_rollback(core, monkeypatch):
    client, sessions = core
    from test_core_accounts import _activate, _admin, _login
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    fake = FakeZendesk()
    monkeypatch.setattr(zendesk, 'http_transport', httpx.MockTransport(fake))
    monkeypatch.setattr(zendesk.Zendesk, '_wait', lambda self, export: None)  # no rate-limit sleep in tests
    saved = client.put('/cx/core/imports/zendesk', headers=WRITE, json={
        'url': 'https://priyo-test.zendesk.com', 'email': 'zd-admin@priyo.example',
        'token': ZD_TOKEN, 'default_group_id': 1, 'group_map': {'7': 1}})
    assert saved.status_code == 200, saved.text
    source_id = saved.json()['id']
    assert client.post(f'/cx/core/imports/{source_id}/check', json={}, headers=WRITE).json()['ok']
    with sessions() as db:
        before = (db.scalar(select(func.count(CoreTicket.id))),
                  db.scalar(select(func.count(CoreUser.id))),
                  db.scalar(select(func.count(CoreImportLink.id))))
    preview = client.post(f'/cx/core/imports/{source_id}/dry-run', json={}, headers=WRITE)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data['dry_run'] and data['writes'] == 0 and data['reconciled']
    assert data['tickets']['seen'] == 3 and data['tickets']['create'] == 3
    assert data['users']['seen'] == 4 and data['organizations']['seen'] == 1
    assert {m['zendesk_group_id'] for m in data['group_mapping']} == {7, 99}
    assert all(m['department'] for m in data['group_mapping'])
    with sessions() as db:
        after = (db.scalar(select(func.count(CoreTicket.id))),
                 db.scalar(select(func.count(CoreUser.id))),
                 db.scalar(select(func.count(CoreImportLink.id))))
    assert before == after  # dry run wrote nothing
    # Crisp mapping preview, also no writes.
    crisp = client.post('/cx/core/imports/crisp/dry-run', headers=WRITE, json={
        'conversations': [
            {'session_id': 's1', 'state': 'unresolved', 'meta': {'email': 'a@example.invalid'}},
            {'session_id': 's2', 'state': 'resolved', 'meta': {'email': 'b@example.invalid'}},
            {'state': 'unresolved'}],
        'people': [{'email': 'a@example.invalid'}]})
    assert crisp.status_code == 200, crisp.text
    assert crisp.json()['reconciled'] and crisp.json()['conversations']['create'] == 2
    # Real import, then rollback removes what it created.
    assert client.post(f'/cx/core/imports/{source_id}/start', json={}, headers=WRITE).status_code == 200
    for _ in range(30):
        zendesk.run_round(sessions, 'k' * 40)
        with sessions() as db:
            from priyo_bridge.core.models import CoreImportSource
            if db.get(CoreImportSource, source_id).state in ('done', 'failed'):
                break
    with sessions() as db:
        assert db.scalar(select(func.count(CoreTicket.id))) == 3
    rolled = client.post(f'/cx/core/imports/{source_id}/rollback', json={}, headers=WRITE)
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()['removed']['tickets'] == 3
    with sessions() as db:
        assert db.scalar(select(func.count(CoreTicket.id))) == 0
        assert db.scalar(select(func.count(CoreImportLink.id))) == 0
        # The matched staff account (admin) was never deleted.
        assert db.scalars(select(CoreUser).where(CoreUser.email == 'admin@priyo.example')).first()


# ------------------------------------------------------------------ 3 SLA

def _sla_policy(client):
    made = client.post('/cx/desk/sla-policies', headers=WRITE, json={
        'group_id': 1, 'name': 'Wave3 all-hours', 'priority_id': 2,
        'first_response_minutes': 60, 'resolution_minutes': 600, 'warn_percent': 50,
        'timezone': 'UTC', 'business_days': [0, 1, 2, 3, 4, 5, 6],
        'business_start_hour': 0, 'business_end_hour': 24})
    assert made.status_code in (200, 201), made.text
    return made.json()


def test_sla_warning_breach_notifications_indicator_and_rules(desk):
    client, portal, sessions, customer_id = desk
    rafi, rafi_client = _agent(client, sessions)
    _tick(client)
    _sla_policy(client)
    _rule(client, 'sla_warning', rafi, 'sla warning watch')
    _rule(client, 'sla_breach', rafi, 'sla breach watch')
    warn_ticket = _new_ticket(client, customer_id, title='At risk ticket')
    breach_ticket = _new_ticket(client, customer_id, title='Breached ticket')
    now = utcnow()
    with sessions.begin() as db:
        for ticket_id, age in ((warn_ticket['id'], 40), (breach_ticket['id'], 180)):
            ticket = db.get(CoreTicket, ticket_id)
            ticket.owner_id = rafi
            ticket.priority = 2
            ticket.state = 'open'
            ticket.created_at = now - timedelta(minutes=age)
            ticket.updated_at = now - timedelta(minutes=age)
    sweep = client.post('/cx/desk/sla-sweep', json={}, headers=WRITE)
    assert sweep.status_code == 200, sweep.text
    assert sweep.json()['escalated'] >= 1 and sweep.json()['watched'] >= 1
    kinds = [i['kind'] for i in _bell(rafi_client)]
    assert 'sla_warning' in kinds and 'sla_breach' in kinds
    assert len(_alerts(sessions, 'sla warning watch')) >= 1
    assert len(_alerts(sessions, 'sla breach watch')) >= 1
    # Indicator states on read.
    warn_sla = client.get(f'/cx/desk/tickets/{warn_ticket["id"]}/sla').json()
    breach_sla = client.get(f'/cx/desk/tickets/{breach_ticket["id"]}/sla').json()
    assert warn_sla['policy']['indicator'] == 'at-risk'
    assert breach_sla['policy']['indicator'] == 'breached'
    fresh = _new_ticket(client, customer_id, title='Fresh ticket')
    with sessions.begin() as db:
        db.get(CoreTicket, fresh['id']).priority = 2
    fresh_sla = client.get(f'/cx/desk/tickets/{fresh["id"]}/sla').json()
    assert fresh_sla['policy']['indicator'] == 'on-track'
    # Re-sweep: no duplicate notifications.
    before = len(_bell(rafi_client))
    client.post('/cx/desk/sla-sweep', json={}, headers=WRITE)
    assert len(_bell(rafi_client)) == before


def test_sla_business_hours_and_pending_pause():
    from priyo_bridge.sla_clocks import BusinessCalendar, business_minutes_between
    calendar = BusinessCalendar(timezone_name='Asia/Dhaka', business_days=(6, 0, 1, 2, 3),
                                start_hour=9, end_hour=18)
    # Thursday 17:00 Dhaka -> Sunday 10:00 Dhaka: 60 + 60 business minutes.
    start = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)   # Thu 17:00 Dhaka
    end = datetime(2026, 12, 27, 4, 0, tzinfo=timezone.utc)      # Sun 10:00 Dhaka
    assert business_minutes_between(start, end, calendar) == 120
    # A Pending pause window removes its business minutes.
    pause = [(datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc),
              datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc))]
    assert business_minutes_between(start, end, calendar, pause) == 60


# ------------------------------------------------------------------ 4 duplicates

def test_duplicate_suggestions_preview_and_one_click_merge(desk):
    client, portal, sessions, customer_id = desk
    first = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Card payment declined at checkout',
        'body': 'My card payment was declined at checkout twice today.', 'group_id': 1})
    second = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Card payment declined checkout again',
        'body': 'Card payment declined at checkout again, same card.', 'group_id': 1})
    other = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Change my email address',
        'body': 'Please update the email on my account.', 'group_id': 1})
    assert first.status_code in (200, 201) and second.status_code in (200, 201)
    with sessions() as db:
        by_title = {t.title: t.id for t in db.scalars(select(CoreTicket))}
    first_id = by_title['Card payment declined at checkout']
    second_id = by_title['Card payment declined checkout again']
    suggestions = client.get(f'/cx/desk/tickets/{first_id}/duplicates')
    assert suggestions.status_code == 200, suggestions.text
    items = suggestions.json()['items']
    assert [i['ticket_id'] for i in items] == [second_id]
    assert items[0]['score'] >= 0.35
    assert items[0]['merge_preview']['messages_carried'] >= 1
    assert 'merged' in items[0]['merge_preview']['effect']
    assert similarity('a b', '', 'x y', '') == 0
    merged = client.post(f'/cx/desk/tickets/{first_id}/merge', headers=WRITE, json={
        'request_id': _rid(), 'target_ticket_id': second_id})
    assert merged.status_code == 200, merged.text
    assert merged.json()['messages_carried'] >= 1
    with sessions() as db:
        gone = db.get(CoreTicket, second_id)
        assert gone.state == 'merged' and gone.merged_into_id == first_id
    assert client.get(f'/cx/desk/tickets/{first_id}/duplicates').json()['items'] == []


# ------------------------------------------------------------------ 5 CSAT + reports

def test_csat_send_fake_transport_respond_and_report(mailroom):
    client, sessions, native = mailroom
    from priyo_bridge import csat_email
    [(_, _, ticket_id)] = _file(sessions, _mail())
    assert client.put('/cx/core/config/csat_email_enabled', json={'value': True},
                      headers=WRITE).status_code == 200
    assert csat_email.send_due(sessions, public_origin=ORIGIN) == {'queued': 0, 'skipped': 0}
    assert native.put(f'/api/v1/tickets/{ticket_id}', json={'state': 'closed'}).status_code == 200
    assert csat_email.send_due(sessions, public_origin=ORIGIN) == {'queued': 1, 'skipped': 0}
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, MAIL_KEY, connect=smtp)['sent'] >= 1
    csat_mail = [m for m in smtp.sent if '/priyo/cx/csat/' in m.get_content()]
    assert len(csat_mail) == 1 and csat_mail[0]['To'] == 'rahim@example.invalid'
    link = next(line for line in csat_mail[0].get_content().splitlines()
                if '/priyo/cx/csat/' in line).strip()
    path = link[len(ORIGIN) + len('/priyo'):]
    rated = client.post(path, content='rating=5&comment=Great',
                        headers={'Content-Type': 'application/x-www-form-urlencoded', 'Origin': ORIGIN})
    assert rated.status_code == 200
    report = client.get('/cx/desk/reports/csat')
    assert report.status_code == 200, report.text
    assert report.json()['total_responses'] == 1 and report.json()['average_rating'] == 5.0


def test_scheduled_report_fires_in_tick_and_csv_is_correct(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id, title='Report me')
    schedule = client.post('/cx/desk/reports/schedules', headers=WRITE, json={
        'report_id': 'overview', 'name': 'Daily overview', 'cadence': 'daily',
        'recipients': ['lead@example.invalid'], 'allow_external_recipients': True})
    assert schedule.status_code == 201, schedule.text
    schedule_id = schedule.json()['id']
    assert schedule.json()['data']['next_run_at']
    # Not due yet: tick fires nothing.
    assert reports_analytics.run_due_reports(sessions)['fired'] == 0
    with sessions.begin() as db:
        row = db.get(WorkspaceRecord, schedule_id)
        row.data = {**row.data, 'next_run_at': (utcnow() - timedelta(minutes=1)).isoformat()}
    outcome = _tick(client)
    assert outcome['reports']['fired'] == 1, outcome
    exports = client.get('/cx/desk/reports/exports').json()['items']
    assert len(exports) == 1 and exports[0]['rows'] >= 1
    download = client.get(f"/cx/desk/reports/exports/{exports[0]['id']}.csv")
    assert download.status_code == 200
    rows = list(csv.DictReader(io.StringIO(download.text)))
    assert any(r['title'] == 'Report me' and r['number'] == ticket['number'] for r in rows)
    # Fires once per due instant; next run is in the future.
    assert reports_analytics.run_due_reports(sessions)['fired'] == 0
    with sessions() as db:
        data = db.get(WorkspaceRecord, schedule_id).data
        assert data['last_export_id'] == exports[0]['id']
        assert datetime.fromisoformat(data['next_run_at']) > utcnow() - timedelta(days=1)
    # Run-now produces its own export without disturbing the schedule.
    ran = client.post(f'/cx/desk/reports/schedules/{schedule_id}/run-now', json={}, headers=WRITE)
    assert ran.status_code == 200 and ran.json()['rows'] >= 1


# ------------------------------------------------------------------ 6 email quality

def _bounce(original_message_id, recipient='farhan@example.invalid'):
    raw = (
        "From: Mail Delivery System <MAILER-DAEMON@example.invalid>\r\n"
        "To: cx@priyo.example\r\n"
        "Subject: Delivery Status Notification (Failure)\r\n"
        f"Message-ID: <bounce-{uuid.uuid4().hex}@example.invalid>\r\n"
        'Content-Type: multipart/report; report-type=delivery-status; boundary="b1"\r\n'
        "\r\n--b1\r\nContent-Type: text/plain\r\n\r\nDelivery failed.\r\n"
        "--b1\r\nContent-Type: message/delivery-status\r\n\r\n"
        f"Final-Recipient: rfc822; {recipient}\r\nAction: failed\r\nStatus: 5.1.1\r\n"
        "--b1\r\nContent-Type: message/rfc822\r\n\r\n"
        f"Message-ID: {original_message_id}\r\nSubject: Re: Refund\r\n\r\nWe are on it.\r\n"
        "--b1--\r\n")
    return email.message_from_bytes(raw.encode())


def test_email_threading_cc_bcc_forwarded_spam_bounce_suppression_loop(mailroom):
    client, sessions, native = mailroom
    first = _mail(Cc='helper@example.invalid', Bcc='audit@example.invalid')
    [(state, _, ticket_id)] = _file(sessions, first)
    assert state == 'filed'
    with sessions() as db:
        message = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id)).first()
        assert 'helper@example.invalid' in message.cc
        assert 'audit@example.invalid' in message.bcc
        assert message.preferences['cc'] == ['helper@example.invalid']
    # Reply threading by In-Reply-To stays in the ticket.
    reply = _mail(subject='Re: Card not working', body='Still declined.',
                  In_Reply_To=first['Message-ID'], References=first['Message-ID'])
    [(state, _, same_ticket)] = _file(sessions, reply)
    assert (state, same_ticket) == ('filed', ticket_id)
    # CC'd helper replying with the ticket number also threads in.
    with sessions() as db:
        number = db.get(CoreTicket, ticket_id).number
    cc_reply = _mail(sender='Helper <helper@example.invalid>',
                     subject=f'Re: Card not working [#{number}]', body='I saw this too.')
    [(state, _, same_ticket)] = _file(sessions, cc_reply)
    assert (state, same_ticket) == ('filed', ticket_id)
    # Forwarded mail: clean title, marked forwarded.
    [(state, _, fwd_ticket)] = _file(sessions, _mail(
        sender='Mina <mina@example.invalid>', subject='Fwd: Invoice copy',
        body='Forwarding the invoice.'))
    assert state == 'filed'
    with sessions() as db:
        forwarded = db.get(CoreTicket, fwd_ticket)
        assert forwarded.title == 'Invoice copy'
        msg = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == fwd_ticket)).first()
        assert msg.preferences.get('forwarded') is True
    # Spam never opens a ticket.
    [(state, reason, spam_ticket)] = _file(sessions, _mail(
        sender='Prize <prize@example.invalid>', subject='You won', X_Spam_Flag='YES'))
    assert state == 'ignored' and 'spam' in reason and spam_ticket is None
    # Auto-reply loop prevention: automatic mail and our own mail open nothing.
    [(state, reason, auto_ticket)] = _file(sessions, _mail(
        sender='Auto <auto@example.invalid>', subject='Out of office',
        Auto_Submitted='auto-replied'))
    assert state == 'ignored' and auto_ticket is None
    [(state, reason, own_ticket)] = _file(sessions, _mail(
        sender='Priyo Support <cx@priyo.example>', subject='Re: Card not working'))
    assert state == 'ignored' and own_ticket is None
    # Bounce: original marked failed, ticket note, address suppressed, no resend.
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan',
                                                  'email': 'farhan@example.invalid'}).json()
    ticket = native.post('/api/v1/tickets', json={
        'title': 'Refund', 'group_id': 1, 'customer_id': customer['id'],
        'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()
    article = native.post('/api/v1/ticket_articles', json={
        'ticket_id': ticket['id'], 'type': 'email', 'internal': False, 'sender': 'Agent',
        'to': 'farhan@example.invalid', 'subject': 'Re: Refund', 'body': 'We are on it.'}).json()
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, MAIL_KEY, connect=smtp)['sent'] >= 1
    with sessions() as db:
        original_id = db.get(CoreMessage, article['id']).mail_message_id
    [(state, reason, bounce_ticket)] = _file(sessions, _bounce(original_id))
    assert (state, reason, bounce_ticket) == ('filed', 'bounce', ticket['id'])
    with sessions() as db:
        original = db.get(CoreMessage, article['id'])
        assert original.delivery == 'failed'
        notes = [m for m in db.scalars(select(CoreMessage).where(
            CoreMessage.ticket_id == ticket['id'], CoreMessage.kind == 'note'))
            if 'bounced' in m.body_text]
        assert len(notes) == 1 and 'suppressed' in notes[0].body_text
        assert core_mail.is_suppressed(db, 'farhan@example.invalid')
    # A later send to the suppressed address fails plainly and is never transmitted.
    native.post('/api/v1/ticket_articles', json={
        'ticket_id': ticket['id'], 'type': 'email', 'internal': False, 'sender': 'Agent',
        'to': 'farhan@example.invalid', 'subject': 'Re: Refund', 'body': 'Again.'})
    before = len(smtp.sent)
    core_mail.send_due(sessions, MAIL_KEY, connect=smtp)
    assert len(smtp.sent) == before
    with sessions() as db:
        failed = [r for r in db.scalars(select(CoreOutbox).where(CoreOutbox.state == 'failed'))
                  if r.last_error == 'recipient_suppressed']
        assert len(failed) == 1
