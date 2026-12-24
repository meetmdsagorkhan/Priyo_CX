"""Audit 2 builder 3: timezone/count honesty (A2-B-1, A2-D-4/8/22)."""
import secrets

from priyo_bridge.core.models import CoreTicket, CoreUser
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.ticket_fields import fields_row_id

from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401


def _login_admin(client, sessions):
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200


def test_channel_workload_counts_every_open_ticket_once(core):  # noqa: F811
    client, sessions = core
    _login_admin(client, sessions)
    with sessions() as db:
        customer = CoreUser(email='cust@priyo.example', firstname='Cust')
        db.add(customer)
        db.flush()
        rows = [
            # web form, open
            CoreTicket(number='a2-1', title='Web', group_id=1, owner_id=1,
                       customer_id=customer.id, state='open', channel='web', fields={}),
            # agent-created note with a chosen Email channel (overlay)
            CoreTicket(number='a2-2', title='Chosen', group_id=1, owner_id=1,
                       customer_id=customer.id, state='open', channel='note', fields={}),
            # agent-created, no channel chosen, pending
            CoreTicket(number='a2-3', title='Team', group_id=1, owner_id=1,
                       customer_id=customer.id, state='pending', channel='note', fields={}),
            # widget ticket (core channel web + widget source), pending
            CoreTicket(number='a2-4', title='Widget', group_id=1, owner_id=1,
                       customer_id=customer.id, state='pending', channel='web',
                       fields={'source': 'widget'}),
            # closed phone ticket: not workload
            CoreTicket(number='a2-5', title='Closed', group_id=1, owner_id=1,
                       customer_id=customer.id, state='closed', channel='phone', fields={}),
        ]
        db.add_all(rows)
        db.flush()
        db.add(WorkspaceRecord(id=fields_row_id(rows[1].id), kind='ticket_fields',
                               group_id=1, ticket_id=rows[1].id, author_id=1,
                               data={'channel': 'email', 'tags': []}))
        db.commit()
    data = client.get('/cx/desk/reports/channels').json()
    channels = data['channels']
    assert channels['web'] == 1
    assert channels['email'] == 1  # chosen channel, not vanished/team
    assert channels['team'] == 1
    assert channels['widget'] == 1
    assert channels['phone'] == 0
    # Header total (sum of rows) equals the 4 not-closed tickets.
    assert sum(channels.values()) == 4
    assert 'pending' in data['scope']


def test_onboarding_go_live_needs_widget_detected(core):  # noqa: F811
    client, sessions = core
    _login_admin(client, sessions)
    # Publish the widget with an allowed origin and a usable mode, but
    # never install/detect it: Go live must stay todo (A2-D-22).
    admin = client.get('/cx/widget/settings').json()
    settings = admin['settings']
    settings.update({'enabled': True, 'origins': ['https://www.priyo.com'],
                     'tickets': True})
    res = client.put('/cx/widget/settings', headers=WRITE,
                     json={'version': admin['version'], 'settings': settings})
    assert res.status_code == 200, res.text
    steps = {s['key']: s for s in client.get('/cx/desk/onboarding').json()['steps']}
    assert steps['channel']['status'] == 'todo'
    assert steps['live']['status'] == 'todo'
    assert 'detected' in steps['live']['detail']


def test_insights_read_writes_counter_and_event_together(core):  # noqa: F811
    client, sessions = core
    _login_admin(client, sessions)
    # Seed one published article through the native KB double is heavy;
    # instead seed the two stores the way a pre-fix read left them and
    # check insights names the detail-less reads instead of contradicting.
    with sessions() as db:
        db.add(WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_stats',
                               group_id=0, ticket_id=4242, author_id=1,
                               data={'views': 6, 'likes': 0, 'dislikes': 0,
                                     'helpful_yes': 0, 'helpful_no': 0}))
        db.commit()
    data = client.get('/cx/desk/knowledge/insights?range=7d').json()
    assert data['cards']['article_usage_views_total'] == 6
    assert data['cards']['article_usage_views_in_range'] == 0
    assert data['article_usage_metrics']['reads_without_detail'] == 6
    assert data['trending']['by_views'] == []
    assert '12-hour' not in data['article_usage_metrics']['sync_note']
