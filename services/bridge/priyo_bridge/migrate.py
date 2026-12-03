"""Explicit initial migration. The API never creates production tables implicitly."""
from sqlalchemy import select, text
from .db import Base, SchemaRevision, connect
from .settings import settings

REVISION = 6


def migrate(engine):
    with engine.begin() as connection:
        if engine.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(795021445)'))
        # Revisions 2 through 6 only add extension tables; existing event tables remain unchanged.
        # Revision 6 adds ticket_conflict_audits (append-only conflict evidence).
        SchemaRevision.__table__.create(connection, checkfirst=True)
        versions = list(connection.scalars(select(SchemaRevision.version)))
        if versions and versions not in ([1], [2], [3], [4], [5], [REVISION]):
            raise RuntimeError('Unsupported database revision. Use the matching application release.')
        Base.metadata.create_all(connection)
        if versions in ([1], [2], [3], [4], [5]):
            connection.execute(SchemaRevision.__table__.delete())
        if versions != [REVISION]:
            connection.execute(SchemaRevision.__table__.insert().values(version=REVISION))


if __name__ == '__main__':
    engine, _ = connect(settings().database_url.get_secret_value())
    migrate(engine)
    print(f'Bridge schema revision {REVISION} is ready.')
