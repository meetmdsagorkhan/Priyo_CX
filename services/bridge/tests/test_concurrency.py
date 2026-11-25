from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import func, select
from priyo_bridge.db import InboxEvent, TicketProjection
from priyo_bridge.events import normalize
from priyo_bridge.worker import run_once


def test_postgres_workers_claim_each_event_once(system):
    _, config, engine, sessions = system
    if engine.dialect.name != 'postgresql':
        pytest.skip('PostgreSQL row-lock behavior requires PRIYO_TEST_DATABASE_URL.')
    with sessions.begin() as db:
        for number in range(40):
            ticket = {'ticket': {'id': number + 1, 'updated_at': '2026-11-25T14:00:00Z', 'state_id': 2}}
            id, metadata = normalize(ticket)
            db.add(InboxEvent(id=id, ticket_id=number + 1, source_updated_at=metadata['updated_at'], metadata_json=metadata))
    def work():
        count = 0
        while run_once(sessions, config):
            count += 1
        return count
    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(lambda _: work(), range(4)))
    assert sum(counts) == 40
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(TicketProjection)) == 40
        events = list(db.scalars(select(InboxEvent)))
        assert all(event.status == 'processed' and event.attempts == 1 for event in events)


def test_production_database_operations_need_no_superuser_privileges(system):
    _, _, engine, sessions = system
    if engine.dialect.name != 'postgresql':
        pytest.skip('PostgreSQL role validation requires PRIYO_TEST_DATABASE_URL.')
    from sqlalchemy import text
    with sessions() as db:
        role = db.execute(text('SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls FROM pg_roles WHERE rolname=current_user')).one()
        assert not any(role)
