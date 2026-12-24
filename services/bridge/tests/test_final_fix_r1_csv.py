"""Final fix R1: CSV formula bypass via leading whitespace / full-width.

Retester repro (wave34-retester.md R1): a ticket titled ``" =2+5 …"``
or ``"\\n=2+5 …"`` exported raw from ticket, scheduled-report,
customer and audit CSVs. Spreadsheets trim leading whitespace before
formula parsing, and full-width triggers (＝＋－＠) are on the
OWASP/CWE-1236 list, so neutralisation must key on the first
non-whitespace character. Real numbers stay numbers.
"""
import csv
import io

from priyo_bridge.core.models import CoreTicket, CoreUser, CoreUserRole
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_wave3_g2 import world  # noqa: F401  (fixture)

PAYLOADS = (
    ' =2+5', '\n=2+5', '\r=2+5', '\t=2+5', '  +2+5', ' -2+5',
    ' @SUM(A1)', '\n\t =2+5',
    '＝2+5', '＋2+5', '－2+5', '＠SUM(A1)', ' ＝2+5', '\n＠SUM(A1)',
)


def test_r1_safe_csv_cell_first_non_whitespace_trigger():
    from priyo_bridge.csv_safe import safe_csv_cell

    for raw in PAYLOADS:
        assert safe_csv_cell(raw) == "'" + raw, repr(raw)
    # Plain text, even indented, is untouched.
    for raw in ('plain', ' hello', '\thello', '\nhello', '', '   ', 'a=b'):
        assert safe_csv_cell(raw) == raw, repr(raw)
    # Numbers untouched (only strings are prefixed).
    assert safe_csv_cell(42) == 42
    assert safe_csv_cell(-5) == -5
    assert safe_csv_cell(0) == 0
    assert safe_csv_cell(-2.5) == -2.5
    assert safe_csv_cell(None) is None


def _ticket(sessions, *, title, customer_id, number):
    with sessions() as db:
        ticket = CoreTicket(number=number, title=title, group_id=1, owner_id=1,
                            customer_id=customer_id, state='open', priority=2,
                            channel='email', fields={}, search_text=title.casefold())
        db.add(ticket)
        db.commit()
        return ticket.id


def test_r1_whitespace_and_fullwidth_inert_in_all_csv_writers(world):
    _, sessions, ids, _t, _b, _billing, clients = world
    lead = clients['lead']
    titles = [' =2+5 formula space', '\n=2+5 formula lf', '＝2+5 formula fullwidth']
    for index, title in enumerate(titles):
        _ticket(sessions, title=title, customer_id=ids['customer'],
                number=f'9400{index}')
    expected = sorted("'" + title for title in titles)

    rows = list(csv.DictReader(io.StringIO(
        lead.get('/cx/desk/tickets/export?format=csv').text)))
    assert sorted(r['title'] for r in rows if 'formula' in r['title']) == expected

    schedule = lead.post('/cx/desk/reports/schedules', headers=WRITE, json={
        'report_id': 'overview', 'name': 'Daily', 'cadence': 'daily',
        'recipients': ['lead@example.invalid']})
    ran = lead.post(f"/cx/desk/reports/schedules/{schedule.json()['id']}/run-now",
                    headers=WRITE, json={})
    download = lead.get(f"/cx/desk/reports/exports/{ran.json()['export_id']}.csv")
    report_rows = list(csv.DictReader(io.StringIO(download.text)))
    assert sorted(r['title'] for r in report_rows if 'formula' in r['title']) == expected

    with sessions() as db:
        person = CoreUser(email='r1formula@example.invalid', firstname=' =cmd',
                          lastname='＠Person', active=True, extra={})
        db.add(person)
        db.flush()
        db.add(CoreUserRole(user_id=person.id, role_id=3))
        # A2-F-5: customer export is department-scoped; give them a
        # group-1 ticket so the group-1 lead may export them.
        db.add(CoreTicket(number='94010', title='Formula customer ticket', group_id=1,
                          owner_id=1, customer_id=person.id, state='open', priority=2,
                          channel='email', fields={}, search_text='formula'))
        db.add(WorkspaceRecord(id='a' * 32, kind='setup_roles', group_id=1,
                               author_id=ids['lead'], data={}))
        db.flush()
        db.add(WorkspaceAudit(id='b' * 32, record_id='a' * 32, actor_id=ids['lead'],
                              action='\n=cmd', detail={}))
        db.commit()
    customers = list(csv.DictReader(io.StringIO(
        lead.get('/cx/desk/customer-directory/export?format=csv').text)))
    mine = [r for r in customers if r['email'] == 'r1formula@example.invalid']
    assert [(r['firstname'], r['lastname']) for r in mine] == [("' =cmd", "'＠Person")]

    audit_rows = list(csv.DictReader(io.StringIO(
        lead.get('/cx/desk/setup/privacy/audit-log/export?group_id=1&format=csv').text)))
    assert [r['action'] for r in audit_rows if 'cmd' in r['action']] == ["'\n=cmd"]
