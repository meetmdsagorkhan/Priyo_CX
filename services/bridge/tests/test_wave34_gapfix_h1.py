"""Wave 3+4 gap-fix H1: tester defects D-T1..D-T8 (backend security/RBAC).

Each test is the failing-before / passing-after proof for one defect,
on the shared ``world`` fixture (Admin/Lead/Agent/Agent2/Viewer/
outsider-Lead(Billing)/customer, separate real sessions, local core).
"""
import csv
import io

from sqlalchemy import select

from priyo_bridge.core.models import (CoreMessage, CoreTicket, CoreUser,
                                      CoreUserRole)
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_wave3_g2 import _client, _person, world  # noqa: F401  (fixture)


def _ticket(sessions, *, title, group_id, customer_id, number, body='same body text here'):
    with sessions() as db:
        ticket = CoreTicket(number=number, title=title, group_id=group_id, owner_id=1,
                            customer_id=customer_id, state='open', priority=2,
                            channel='email', fields={}, search_text=title.casefold())
        db.add(ticket)
        db.flush()
        db.add(CoreMessage(ticket_id=ticket.id, kind='customer', body_text=body,
                           body=body, author_id=customer_id))
        ticket_id = ticket.id
        db.commit()
        return ticket_id


# ------------------------------------------------------------------ D-T1
def test_d_t1_duplicates_never_leak_across_departments(world):
    _, sessions, ids, _t, _b, billing, clients = world
    title = 'Card payment declined at checkout'
    mine = _ticket(sessions, title=title, group_id=1, customer_id=ids['customer'], number='91001')
    same_dept = _ticket(sessions, title=title, group_id=1, customer_id=ids['customer'], number='91002')
    theirs = _ticket(sessions, title=title, group_id=billing, customer_id=ids['customer'], number='91003')
    theirs2 = _ticket(sessions, title=title, group_id=billing, customer_id=ids['customer'], number='91004')

    agent_items = clients['agent'].get(f'/cx/desk/tickets/{mine}/duplicates').json()['items']
    assert [i['ticket_id'] for i in agent_items] == [same_dept]  # same dept still suggested

    outsider_items = clients['outsider_lead'].get(
        f'/cx/desk/tickets/{theirs}/duplicates').json()['items']
    assert [i['ticket_id'] for i in outsider_items] == [theirs2]  # no group-1 leak back


# ------------------------------------------------------------------ D-T2
def test_d_t2_scheduled_reports_require_export_permission(world):
    _, sessions, ids, _t, _b, billing, clients = world
    lead, agent, viewer, outsider = (clients['lead'], clients['agent'],
                                     clients['viewer'], clients['outsider_lead'])
    payload = {'report_id': 'overview', 'name': 'Daily overview', 'cadence': 'daily',
               'recipients': ['lead@example.invalid']}  # staff recipient
    for who in (agent, viewer):
        assert who.post('/cx/desk/reports/schedules', headers=WRITE, json=payload).status_code == 403
        assert who.get('/cx/desk/reports/schedules').status_code == 403
        assert who.get('/cx/desk/reports/exports').status_code == 403

    created = lead.post('/cx/desk/reports/schedules', headers=WRITE, json=payload)
    assert created.status_code == 201, created.text
    schedule_id = created.json()['id']
    for who in (agent, viewer):
        assert who.post(f'/cx/desk/reports/schedules/{schedule_id}/run-now',
                        headers=WRITE, json={}).status_code == 403
    ran = lead.post(f'/cx/desk/reports/schedules/{schedule_id}/run-now', headers=WRITE, json={})
    assert ran.status_code == 200, ran.text
    export_id = ran.json()['export_id']
    for who in (agent, viewer):
        assert who.get(f'/cx/desk/reports/exports/{export_id}.csv').status_code == 403
    # Another department's manager: scoped out at download/list time.
    assert outsider.get(f'/cx/desk/reports/exports/{export_id}.csv').status_code == 404
    assert outsider.get('/cx/desk/reports/exports').json()['items'] == []
    assert lead.get(f'/cx/desk/reports/exports/{export_id}.csv').status_code == 200

    # External / customer recipients need explicit manager approval, audited.
    external = {**payload, 'name': 'External digest', 'recipients': ['outside@example.invalid']}
    assert lead.post('/cx/desk/reports/schedules', headers=WRITE, json=external).status_code == 422
    customer = {**payload, 'name': 'Customer digest', 'recipients': ['customer@example.invalid']}
    assert lead.post('/cx/desk/reports/schedules', headers=WRITE, json=customer).status_code == 422
    approved = lead.post('/cx/desk/reports/schedules', headers=WRITE,
                         json={**external, 'allow_external_recipients': True})
    assert approved.status_code == 201, approved.text
    with sessions() as db:
        audits = [a for a in db.scalars(select(WorkspaceAudit))
                  if a.action == 'report_schedule.created']
    assert any((a.detail or {}).get('external_recipients') == ['outside@example.invalid']
               and (a.detail or {}).get('external_approved_by') == ids['lead'] for a in audits)


# ------------------------------------------------------------------ D-T3
def test_d_t3_csv_formula_cells_are_neutralised_everywhere(world):
    from priyo_bridge.csv_safe import safe_csv_cell

    for raw in ('=2+5', '+2+5', '-2+5', '@SUM(A1)', '\t=2+5', '\r=2+5'):
        assert safe_csv_cell(raw) == "'" + raw
    assert safe_csv_cell('plain') == 'plain'
    assert safe_csv_cell(42) == 42
    assert safe_csv_cell(-5) == -5  # real numbers stay numbers

    _, sessions, ids, _t, _b, _billing, clients = world
    lead = clients['lead']
    _ticket(sessions, title='=2+5+cmd|calc formula title', group_id=1,
            customer_id=ids['customer'], number='92001')
    rows = list(csv.DictReader(io.StringIO(lead.get('/cx/desk/tickets/export?format=csv').text)))
    assert [r['title'] for r in rows if 'formula' in r['title']] == ["'=2+5+cmd|calc formula title"]

    schedule = lead.post('/cx/desk/reports/schedules', headers=WRITE, json={
        'report_id': 'overview', 'name': 'Daily', 'cadence': 'daily',
        'recipients': ['lead@example.invalid']})
    ran = lead.post(f"/cx/desk/reports/schedules/{schedule.json()['id']}/run-now",
                    headers=WRITE, json={})
    download = lead.get(f"/cx/desk/reports/exports/{ran.json()['export_id']}.csv")
    report_rows = list(csv.DictReader(io.StringIO(download.text)))
    assert [r['title'] for r in report_rows if 'formula' in r['title']] == \
        ["'=2+5+cmd|calc formula title"]

    with sessions() as db:
        person = CoreUser(email='formula@example.invalid', firstname='=cmd',
                          lastname='Person', active=True, extra={})
        db.add(person)
        db.flush()
        db.add(CoreUserRole(user_id=person.id, role_id=3))
        # A2-F-5: customer export is department-scoped (see fix2 tests).
        from priyo_bridge.core.models import CoreTicket
        db.add(CoreTicket(number='92002', title='Formula customer ticket', group_id=1,
                          owner_id=1, customer_id=person.id, state='open', priority=2,
                          channel='email', fields={}, search_text='formula'))
        db.add(WorkspaceRecord(id='e' * 32, kind='setup_roles', group_id=1,
                               author_id=ids['lead'], data={}))
        db.flush()
        db.add(WorkspaceAudit(id='f' * 32, record_id='e' * 32, actor_id=ids['lead'],
                              action='=cmd', detail={}))
        db.commit()
    customers = list(csv.DictReader(io.StringIO(
        lead.get('/cx/desk/customer-directory/export?format=csv').text)))
    assert [r['firstname'] for r in customers if r['email'] == 'formula@example.invalid'] == ["'=cmd"]
    audit_csv = lead.get('/cx/desk/setup/privacy/audit-log/export?group_id=1&format=csv').text
    assert "'=cmd" in audit_csv and '\n=cmd,' not in audit_csv.replace('\r\n', '\n')


# ------------------------------------------------------------------ D-T4
def test_d_t4_export_rate_limit_ignores_forged_ip_headers(world):
    lead = world[6]['lead']
    statuses = [lead.get('/cx/desk/tickets/export?format=json',
                         headers={'x-real-ip': f'10.0.0.{n}',
                                  'x-forwarded-for': f'10.0.1.{n}'}).status_code
                for n in range(31)]
    assert statuses[:30] == [200] * 30 and statuses[30] == 429


def test_d_t4_listing_and_refused_exports_do_not_burn_quota(world):
    lead, agent = world[6]['lead'], world[6]['agent']
    for _ in range(35):
        assert agent.get('/cx/desk/tickets/export').status_code == 403
        assert lead.get('/cx/desk/reports/exports').status_code == 200
        assert lead.get('/cx/desk/reports/schedules').status_code == 200
    assert lead.get('/cx/desk/tickets/export?format=json').status_code == 200


# ------------------------------------------------------------------ D-T5
def test_d_t5_bulk_mixed_fresh_and_stale_writes_nothing(world):
    _, sessions, ids, _t, _b, _billing, clients = world
    agent = clients['agent']
    fresh_id = _ticket(sessions, title='Bulk fresh case', group_id=1,
                       customer_id=ids['customer'], number='93001')
    stale_id = _ticket(sessions, title='Bulk stale case', group_id=1,
                       customer_id=ids['customer'], number='93002')
    version = agent.get(f'/cx/desk/tickets/{fresh_id}').json()['ticket']['updated_at']
    result = agent.post('/cx/desk/tickets/bulk', headers=WRITE, json={
        'ticket_ids': [fresh_id, stale_id], 'priority_id': 4,
        'expected_updated_at': {str(fresh_id): version, str(stale_id): '2000-01-01T00:00:00Z'}})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body['updated'] == []
    codes = {f['ticket_id']: f.get('code') for f in body['failed']}
    assert codes == {fresh_id: 'bulk_aborted', stale_id: 'ticket_conflict'}
    with sessions() as db:
        assert db.get(CoreTicket, fresh_id).priority == 2  # untouched
        assert db.get(CoreTicket, stale_id).priority == 2


# ------------------------------------------------------------------ D-T6
def test_d_t6_viewer_presence_is_viewing_only_and_viewer_cap_wins(world):
    admin, sessions, ids, ticket_id, _b, _billing, clients = world
    viewer, agent = clients['viewer'], clients['agent']
    heartbeat = viewer.post(f'/cx/desk/tickets/{ticket_id}/presence',
                            headers=WRITE, json={'mode': 'typing'})
    assert heartbeat.status_code == 200, heartbeat.text
    assert heartbeat.json()['mode'] == 'viewing' and heartbeat.json()['typing'] is False
    seen = agent.get(f'/cx/desk/tickets/{ticket_id}/presence').json()
    assert seen['collision_warning'] is None
    assert all(p['mode'] == 'viewing' and not p['typing'] for p in seen['present'])

    # Lead + Viewer: the read-only Viewer cap wins for writes AND exports.
    both_id = _person(sessions, 'leadviewer@example.invalid', [4, 5], {1: 'full'})
    both = _client(admin.app, None, sessions, both_id)
    current = both.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']
    assert both.put(f'/cx/desk/tickets/{ticket_id}', headers=WRITE,
                    json={'updated_at': current['updated_at'], 'priority_id': 3}).status_code == 403
    assert both.get('/cx/desk/tickets/export').status_code == 403
    assert both.get('/cx/desk/customer-directory/export').status_code == 403
    assert both.get('/cx/desk/reports/schedules').status_code == 403
    assert both.post('/cx/desk/reports/schedules', headers=WRITE, json={
        'report_id': 'overview', 'name': 'Nope', 'cadence': 'daily',
        'recipients': ['lead@example.invalid']}).status_code == 403


# ------------------------------------------------------------------ D-T7
def test_d_t7_custom_role_cannot_carry_admin_user(world):
    admin = world[0]
    for permissions in (['ticket.agent', 'admin.user'], ['admin.user'], ['admin']):
        refused = admin.post('/cx/core/roles', headers=WRITE,
                             json={'name': 'Sneaky role', 'permissions': permissions})
        assert refused.status_code == 422, (permissions, refused.text)
    listed = admin.get('/cx/core/roles').json()
    assert 'admin.user' not in listed['custom_permissions']
    assert 'admin' not in listed['custom_permissions']


# ------------------------------------------------------------------ D-T8
def test_d_t8_search_like_wildcards_are_literal(world):
    admin, sessions, ids, _t, _b, _billing, clients = world
    percent = _ticket(sessions, title='100% refund promised', group_id=1,
                      customer_id=ids['customer'], number='94001')
    _ticket(sessions, title='1000 refund promised', group_id=1,
            customer_id=ids['customer'], number='94002')
    underscore = _ticket(sessions, title='order_42 missing', group_id=1,
                         customer_id=ids['customer'], number='94003')
    _ticket(sessions, title='orderX42 missing', group_id=1,
            customer_id=ids['customer'], number='94004')

    lead = clients['lead']
    found = lead.get('/cx/desk/tickets', params={'view': 'all', 'q': '%'}).json()['items']
    assert [row['id'] for row in found] == [percent]
    found = lead.get('/cx/desk/tickets', params={'view': 'all', 'q': 'order_42'}).json()['items']
    assert [row['id'] for row in found] == [underscore]

    customer = _client(admin.app, None, sessions, ids['customer'])
    own = customer.get('/cx/portal/tickets', params={'q': '%'}).json()['items']
    assert [row['id'] for row in own] == [percent]
