"""Round 2.7: one agent status, automatic Away when idle, and assignment that respects the status."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from priyo_bridge import agent_status
from priyo_bridge.core.models import CoreUser
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.inbox_assignment import unavailable_agents

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_mail import _file, _fresh_rate_limit, _mail, mailroom  # noqa: F401  (fixtures)


def _admin_id(sessions):
    with sessions() as db:
        return db.scalars(select(CoreUser.id).where(CoreUser.email == 'admin@priyo.example')).one()


def _set(client, key, value):
    saved = client.put(f'/cx/core/config/{key}', json={'value': value}, headers=WRITE)
    assert saved.status_code == 200, saved.text


def _beat(client, idle):
    answer = client.post('/cx/desk/me/heartbeat', json={'idle_seconds': idle}, headers=WRITE)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_status_is_set_and_idle_agents_go_away_and_come_back(mailroom):
    client, sessions, _ = mailroom
    me = client.get('/cx/desk/me/status').json()
    assert me['status'] == 'available' and me['set'] is False and me['routing_by_status'] is False and me['auto_away_minutes'] == 15
    assert client.put('/cx/desk/me/status', json={'status': 'lunch'}, headers=WRITE).status_code == 422
    assert client.put('/cx/desk/me/status', json={'status': 'busy', 'note': 'On a call'}, headers=WRITE).json()['status'] == 'busy'
    # Busy is a choice: idleness never changes it
    assert _beat(client, 3600)['status'] == 'busy'
    client.put('/cx/desk/me/status', json={'status': 'available'}, headers=WRITE)
    assert _beat(client, 60)['changed'] is None
    away = _beat(client, 16 * 60)
    assert away['changed'] == 'away' and away['status'] == 'offline' and away['auto_away'] is True
    back = _beat(client, 5)
    assert back['changed'] == 'back' and back['status'] == 'available' and back['auto_away'] is False
    # an agent who chose Offline is not brought back by activity
    client.put('/cx/desk/me/status', json={'status': 'offline'}, headers=WRITE)
    assert _beat(client, 0)['status'] == 'offline'
    # 0 minutes: never Away
    client.put('/cx/desk/me/status', json={'status': 'available'}, headers=WRITE)
    _set(client, 'agent_auto_away_minutes', 0)
    assert _beat(client, 99999)['status'] == 'available'


def test_background_sets_away_when_no_tab_was_seen(mailroom):
    client, sessions, _ = mailroom
    admin = _admin_id(sessions)
    client.put('/cx/desk/me/status', json={'status': 'available'}, headers=WRITE)
    _beat(client, 0)
    assert agent_status.sweep(sessions) == {'away': 0}
    later = datetime.now(timezone.utc) + timedelta(minutes=20)
    assert agent_status.sweep(sessions, now=later) == {'away': 1}
    with sessions() as db:
        row = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'chat_presence', WorkspaceRecord.author_id == admin)).one()
        assert row.data['status'] == 'offline' and row.data['auto_away'] is True
    assert _beat(client, 0)['status'] == 'available'


def test_assignment_skips_agents_who_are_not_available_only_when_switched_on(mailroom):
    client, sessions, _ = mailroom
    admin = _admin_id(sessions)
    client.put('/cx/desk/me/status', json={'status': 'break'}, headers=WRITE)
    with sessions() as db:
        assert admin not in unavailable_agents(db, 1)  # switch off: status is only shown
    _set(client, 'routing_by_status', True)
    with sessions() as db:
        assert admin in unavailable_agents(db, 1)
        assert 424242 not in agent_status.not_available(db)  # never set a status: counts as Available
    client.put('/cx/desk/me/status', json={'status': 'available'}, headers=WRITE)
    with sessions() as db:
        assert admin not in unavailable_agents(db, 1)


def test_team_board_lists_agents_with_status_and_load(mailroom):
    client, sessions, _ = mailroom
    admin = _admin_id(sessions)
    [(_, _, ticket_id)] = _file(sessions, _mail())
    ticket = client.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']
    assert client.put(f'/cx/desk/tickets/{ticket_id}', json={'owner_id': admin, 'updated_at': ticket['updated_at']}, headers=WRITE).status_code == 200
    client.put('/cx/desk/me/status', json={'status': 'busy', 'note': 'Training'}, headers=WRITE)
    board = client.get('/cx/desk/agent-statuses').json()
    assert board['local_core'] is True
    row = next(i for i in board['items'] if i['agent_id'] == admin)
    assert row['status'] == 'busy' and row['note'] == 'Training' and row['open_tickets'] == 1 and row['active_chats'] == 0
    assert 1 in row['group_ids']
