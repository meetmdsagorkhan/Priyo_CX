"""Explicit initial migration. The API never creates production tables implicitly."""
from sqlalchemy import inspect, select, text
from .db import Base, SchemaRevision, connect
from . import core  # noqa: F401  (core tables, revisions 7 to 11)
from .settings import settings

REVISION = 11
OLDER = ([1], [2], [3], [4], [5], [6], [7], [8], [9], [10])

# Revision 8 adds columns to revision-7 tables (create_all only creates missing tables).
ADDED_COLUMNS = [
    ('core_outbox', 'channel', "VARCHAR(32) DEFAULT 'email' NOT NULL"),
    ('core_mail_accounts', 'smtp_username', "VARCHAR(254) DEFAULT '' NOT NULL"),
    ('core_mail_accounts', 'smtp_secret', 'BYTEA'),
    # Revision 11: API token scopes/expiry and the ticket recycle bin.
    # Existing tokens keep read+write (what they could do before); admin is never granted by migration.
    ('core_api_tokens', 'scopes', "JSON DEFAULT '[\"read\", \"write\"]' NOT NULL"),
    ('core_api_tokens', 'expires_at', 'TIMESTAMP WITH TIME ZONE'),
    ('core_tickets', 'deleted_at', 'TIMESTAMP WITH TIME ZONE'),
    ('core_tickets', 'deleted_by_id', 'INTEGER REFERENCES core_users(id)'),
]


CHANNEL_KINDS = ('whatsapp', 'messenger', 'instagram', 'telegram', 'api')


def widen_channel_kinds(connection, dialect):
    """Revision 10: the channel-kind check allows every kind in CHANNEL_KINDS (PostgreSQL; production).

    SQLite cannot change a check in place: a SQLite database made before revision 10 keeps the old rule
    (local preview data only; a new one gets the new rule from the model). Existing rows are untouched.
    """
    if dialect != 'postgresql':
        return False
    current = connection.scalar(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                     "WHERE conname = 'ck_core_channel_kind' AND conrelid = 'core_channel_accounts'::regclass"))
    if current is not None and all(f"'{kind}'" in current for kind in CHANNEL_KINDS):
        return False
    allowed = ', '.join(f"'{kind}'" for kind in CHANNEL_KINDS)
    connection.execute(text('ALTER TABLE core_channel_accounts DROP CONSTRAINT IF EXISTS ck_core_channel_kind'))
    connection.execute(text(f'ALTER TABLE core_channel_accounts ADD CONSTRAINT ck_core_channel_kind CHECK (channel IN ({allowed}))'))
    return True


TICKET_STATES_11 = ('new', 'open', 'pending', 'pending reminder', 'pending close', 'closed', 'merged')


def widen_ticket_checks(connection, dialect):
    """Revision 11: plain 'pending' state and priority 4 (urgent) (PostgreSQL; production).

    SQLite cannot change a check in place: a SQLite database made before revision 11 keeps the old
    rules (local preview data only; a new one gets the new rules from the model). Rows are untouched.
    """
    if dialect != 'postgresql':
        return False
    changed = False
    current = connection.scalar(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                     "WHERE conname = 'ck_core_ticket_state' AND conrelid = 'core_tickets'::regclass"))
    if current is None or "'pending'" not in current.replace("'pending reminder'", '').replace("'pending close'", ''):
        allowed = ', '.join(f"'{state}'" for state in TICKET_STATES_11)
        connection.execute(text('ALTER TABLE core_tickets DROP CONSTRAINT IF EXISTS ck_core_ticket_state'))
        connection.execute(text(f'ALTER TABLE core_tickets ADD CONSTRAINT ck_core_ticket_state CHECK (state IN ({allowed}))'))
        changed = True
    current = connection.scalar(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                     "WHERE conname = 'ck_core_ticket_priority' AND conrelid = 'core_tickets'::regclass"))
    if current is None or '4' not in current:
        connection.execute(text('ALTER TABLE core_tickets DROP CONSTRAINT IF EXISTS ck_core_ticket_priority'))
        connection.execute(text('ALTER TABLE core_tickets ADD CONSTRAINT ck_core_ticket_priority CHECK (priority BETWEEN 1 AND 4)'))
        changed = True
    return changed


def migrate(engine):
    with engine.begin() as connection:
        if engine.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(795021445)'))
        # Revisions 2 through 6 only add extension tables; existing event tables remain unchanged.
        # Revision 6 adds ticket_conflict_audits (append-only conflict evidence).
        # Revision 7 adds the lightweight core tables (core_*), empty until the core is used.
        # Revision 8 adds messenger channels (core_channel_*) and columns listed in ADDED_COLUMNS.
        # Revision 9 adds the history import (core_import_sources, core_import_links); new tables only.
        # Revision 10 lets core_channel_accounts hold the API channel ('api'): see widen_channel_kinds.
        # Revision 11 adds token scopes/expiry, the ticket recycle bin, plain 'pending' and urgent.
        SchemaRevision.__table__.create(connection, checkfirst=True)
        versions = list(connection.scalars(select(SchemaRevision.version)))
        if versions and versions not in OLDER + ([REVISION],):
            raise RuntimeError('Unsupported database revision. Use the matching application release.')
        existing = set(inspect(connection).get_table_names())
        Base.metadata.create_all(connection)
        for table, column, ddl in ADDED_COLUMNS:
            if table in existing and column not in {c['name'] for c in inspect(connection).get_columns(table)}:
                if engine.dialect.name != 'postgresql':
                    ddl = ddl.replace('BYTEA', 'BLOB').replace('TIMESTAMP WITH TIME ZONE', 'TIMESTAMP')
                connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))
        widen_channel_kinds(connection, engine.dialect.name)
        widen_ticket_checks(connection, engine.dialect.name)
        from sqlalchemy.orm import Session
        from .core.reference import seed
        with Session(bind=connection) as db:
            seed(db)
            db.flush()
        if engine.dialect.name == 'postgresql':
            # The built-in roles are inserted with fixed ids; move the id sequence past them.
            for table in ('core_roles', 'core_users', 'core_kb_locales', 'core_kb_categories'):
                connection.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))"))
        if versions in OLDER:
            connection.execute(SchemaRevision.__table__.delete())
        if versions != [REVISION]:
            connection.execute(SchemaRevision.__table__.insert().values(version=REVISION))


if __name__ == '__main__':
    engine, _ = connect(settings().database_url.get_secret_value())
    migrate(engine)
    print(f'Bridge schema revision {REVISION} is ready.')
