from datetime import datetime, timezone
from sqlalchemy import DateTime, Integer, String, JSON, Index, ForeignKey, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class SchemaRevision(Base):
    __tablename__ = 'schema_revision'
    version: Mapped[int] = mapped_column(primary_key=True)


class InboxEvent(Base):
    __tablename__ = 'inbox_events'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(index=True)
    source_updated_at: Mapped[str] = mapped_column(String(40))
    metadata_json: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    attempts: Mapped[int] = mapped_column(default=0)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (Index('ix_events_queue', 'status', 'available_at'),)


class TicketProjection(Base):
    __tablename__ = 'ticket_projections'
    ticket_id: Mapped[int] = mapped_column(primary_key=True)
    source_updated_at: Mapped[str] = mapped_column(String(40))
    state_id: Mapped[int | None]
    group_id: Mapped[int | None]
    owner_id: Mapped[int | None]
    last_event_id: Mapped[str] = mapped_column(ForeignKey('inbox_events.id'))


class Operation(Base):
    __tablename__ = 'operations'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    action: Mapped[str] = mapped_column(String(60))
    event_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def connect(url):
    kwargs = {'connect_args': {'check_same_thread': False}} if url.startswith('sqlite') else {}
    if url.startswith('postgresql'):
        # Merge with libpq options already on the URL instead of replacing
        # them. SQLAlchemy lets connect_args win over URL query parameters,
        # so a bare replacement here silently dropped the
        # -csearch_path=<per-test schema> the test fixture sets on the URL
        # (increment 14 regression): every Postgres test then connected to
        # the shared public schema of one database, so later tests saw
        # earlier tests' rows and re-inserted the same fixed IDs. The hang
        # bounds are kept either way.
        existing = make_url(url).query.get('options', '')
        options = ' '.join(part for part in (existing, '-c lock_timeout=30s -c statement_timeout=120s') if part)
        kwargs['connect_args'] = {'options': options}
        # Up to 30 connections, sized to the request threads (api.BRIDGE_THREADS) that can hold one; the default 15
        # made requests wait on each other during a 15-agent burst. priyo-db allows 100.
        kwargs.update(pool_size=10, max_overflow=20)
    engine = create_engine(url, pool_pre_ping=True, **kwargs)
    if url.startswith('sqlite'):
        @event.listens_for(engine, 'connect')
        def sqlite_constraints(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    return engine, sessionmaker(engine, expire_on_commit=False)


class WorkspaceRecord(Base):
    __tablename__ = 'workspace_records'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    group_id: Mapped[int] = mapped_column(index=True)
    ticket_id: Mapped[int | None] = mapped_column(index=True)
    author_id: Mapped[int] = mapped_column(index=True)
    data: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WorkspaceAudit(Base):
    __tablename__ = 'workspace_audit'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    record_id: Mapped[str] = mapped_column(ForeignKey('workspace_records.id'), index=True)
    actor_id: Mapped[int]
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NativeAction(Base):
    """Native write receipt only: ticket content remains authoritative in Zammad."""
    __tablename__ = 'native_actions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[int]
    ticket_id: Mapped[int] = mapped_column(index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='pending')
    article_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TicketConflictAudit(Base):
    """Append-only record of a native ticket conflict, Increment 1.

    Stores ticket/actor IDs, timestamps and the field values that
    were attempted and current. Never stores message bodies, article
    text or customer contact data.
    """
    __tablename__ = 'ticket_conflict_audits'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(index=True)
    actor_id: Mapped[int] = mapped_column(index=True)
    expected_updated_at: Mapped[str] = mapped_column(String(60))
    current_updated_at: Mapped[str] = mapped_column(String(60))
    attempted: Mapped[dict] = mapped_column(JSON)
    current: Mapped[dict] = mapped_column(JSON)
    outcome: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerCreation(Base):
    """Actor-private receipt; contact details remain exclusively native."""
    __tablename__ = 'customer_creations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[int] = mapped_column(index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='pending')
    customer_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerTicketRead(Base):
    """Tracks the latest native ticket updated_at a customer viewed in the portal."""
    __tablename__ = 'customer_ticket_reads'
    customer_id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(primary_key=True)
    seen_updated_at: Mapped[str] = mapped_column(String(40))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerNotificationPref(Base):
    """Customer portal notification preferences and bulk read cursor."""
    __tablename__ = 'customer_notification_prefs'
    customer_id: Mapped[int] = mapped_column(primary_key=True)
    notify_on_reply: Mapped[bool] = mapped_column(default=True)
    notify_on_status: Mapped[bool] = mapped_column(default=True)
    digest_mode: Mapped[str] = mapped_column(String(20), default='immediate')
    all_read_before: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerSatisfaction(Base):
    """Single customer satisfaction rating per resolved native ticket."""
    __tablename__ = 'customer_satisfaction'
    ticket_id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(index=True)
    group_id: Mapped[int] = mapped_column(index=True)
    rating: Mapped[int]
    comment: Mapped[str] = mapped_column(String(1000), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
