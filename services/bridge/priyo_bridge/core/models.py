"""Tables of the lightweight core (schema revision 7; revision 8 adds messenger channels and SMTP sign-in).

These replace what Zammad stores today: accounts, groups, customers,
tickets, messages, attachments, history, outgoing mail and background
jobs. See docs/LIGHTWEIGHT_CORE_PLAN.md section 5.

Types stay portable (SQLite for tests and preview, Postgres in
production). Postgres-only search indexes (tsvector, pg_trgm) are added
by the migration when the dialect is Postgres; nothing here depends on
them.

Rules kept from the plan:
* secrets are never stored in clear: passwords are argon2id hashes,
  session and reset tokens are SHA-256 digests, mail secrets are
  encrypted with a key from the environment;
* private notes and customer-visible messages are different `kind`s,
  never a flag that can be flipped by accident;
* an outgoing message that may or may not have been accepted is
  `uncertain` and is never retried automatically.
"""
from datetime import datetime
from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text,
                        UniqueConstraint, JSON)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, utcnow


def _now():
    return mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CoreOrganization(Base):
    __tablename__ = 'core_organizations'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    shared: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # customers see each other's tickets
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreUser(Base):
    """Agents and customers alike, as in Zammad: what someone may do comes from their roles."""
    __tablename__ = 'core_users'
    __table_args__ = (Index('ix_core_users_org', 'organization_id'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True, unique=True)  # stored lower-case
    firstname: Mapped[str] = mapped_column(String(100), default='', nullable=False)
    lastname: Mapped[str] = mapped_column(String(100), default='', nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default='', nullable=False)
    mobile: Mapped[str] = mapped_column(String(40), default='', nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default='', nullable=False)  # '' = organisation default
    organization_id: Mapped[int | None] = mapped_column(ForeignKey('core_organizations.id'), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    vip: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str] = mapped_column(Text, default='', nullable=False)
    extra: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # other profile fields (address, department, ...)
    legacy_zammad_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreCredential(Base):
    __tablename__ = 'core_credentials'
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), primary_key=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # argon2id; None = must set via reset link
    mfa_secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # encrypted TOTP secret
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # True once a code was confirmed
    mfa_last_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)  # a code is accepted only once
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CoreSession(Base):
    __tablename__ = 'core_sessions'
    __table_args__ = (Index('ix_core_sessions_user', 'user_id'),)
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 hex of the cookie value
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), nullable=False)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default='', nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), default='', nullable=False)


class CoreResetToken(Base):
    __tablename__ = 'core_reset_tokens'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), default='reset', nullable=False)  # reset | invite | verify
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()


class CoreApiToken(Base):
    """Personal access tokens for background service users (Authorization: Token token=...)."""
    __tablename__ = 'core_api_tokens'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # Least privilege: 'read' (GET), 'write' (changes), 'admin' (staff administration).
    scopes: Mapped[list] = mapped_column(JSON, default=lambda: ['read', 'write'], nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CoreSetting(Base):
    """Helpdesk-wide settings (sign-up open, password reset allowed, product name, ...)."""
    __tablename__ = 'core_settings'
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)  # {'value': ...}


class CoreRole(Base):
    __tablename__ = 'core_roles'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    permissions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # e.g. ['ticket.agent', 'admin']
    default_at_signup: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CoreUserRole(Base):
    __tablename__ = 'core_user_roles'
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey('core_roles.id', ondelete='CASCADE'), primary_key=True)


class CoreGroup(Base):
    __tablename__ = 'core_groups'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    email_address: Mapped[str] = mapped_column(String(254), default='', nullable=False)  # sender for replies
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CoreGroupMember(Base):
    __tablename__ = 'core_group_members'
    __table_args__ = (CheckConstraint("access IN ('read', 'change', 'full')", name='ck_core_group_access'),)
    group_id: Mapped[int] = mapped_column(ForeignKey('core_groups.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id', ondelete='CASCADE'), primary_key=True)
    access: Mapped[str] = mapped_column(String(8), nullable=False)


class CoreTicket(Base):
    __tablename__ = 'core_tickets'
    __table_args__ = (
        CheckConstraint("state IN ('new', 'open', 'pending', 'pending reminder', 'pending close', 'closed', 'merged')", name='ck_core_ticket_state'),
        CheckConstraint('priority BETWEEN 1 AND 4', name='ck_core_ticket_priority'),
        Index('ix_core_tickets_queue', 'group_id', 'state', 'updated_at'),
        Index('ix_core_tickets_owner', 'owner_id', 'state'),
        Index('ix_core_tickets_customer', 'customer_id', 'updated_at'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    group_id: Mapped[int] = mapped_column(ForeignKey('core_groups.id'), nullable=False)
    owner_id: Mapped[int] = mapped_column(ForeignKey('core_users.id'), default=1, nullable=False)  # 1 = the system user '-' = unassigned (as in Zammad)
    customer_id: Mapped[int] = mapped_column(ForeignKey('core_users.id'), nullable=False)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey('core_organizations.id'), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default='new', nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default='email', nullable=False)  # first message's channel
    pending_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # first close
    last_close_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_contact_customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_contact_agent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey('core_tickets.id'), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # recycle bin; None = live
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey('core_users.id'), nullable=True)
    fields: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # custom ticket fields
    search_text: Mapped[str] = mapped_column(Text, default='', nullable=False)  # title + message text, for search
    legacy_zammad_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreMessage(Base):
    """A ticket article. `kind` keeps customer-visible and private text apart by construction."""
    __tablename__ = 'core_messages'
    __table_args__ = (
        CheckConstraint("kind IN ('customer', 'reply', 'note', 'system')", name='ck_core_message_kind'),
        CheckConstraint("delivery IN ('none', 'queued', 'sent', 'failed', 'uncertain')", name='ck_core_message_delivery'),
        Index('ix_core_messages_ticket', 'ticket_id', 'id'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('core_tickets.id', ondelete='CASCADE'), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default='web', nullable=False)
    author_id: Mapped[int | None] = mapped_column(ForeignKey('core_users.id'), nullable=True)
    subject: Mapped[str] = mapped_column(String(250), default='', nullable=False)
    body: Mapped[str] = mapped_column(Text, default='', nullable=False)  # as given; HTML is sanitised by the bridge before it gets here
    content_type: Mapped[str] = mapped_column(String(40), default='text/plain', nullable=False)
    body_text: Mapped[str] = mapped_column(Text, default='', nullable=False)  # plain text, for search and previews
    sender: Mapped[str] = mapped_column(String(254), default='', nullable=False)  # the "from" line
    to: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    cc: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    bcc: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # delivery evidence (delivery_status, provider ids)
    mail_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    in_reply_to: Mapped[str] = mapped_column(String(255), default='', nullable=False)
    delivery: Mapped[str] = mapped_column(String(12), default='none', nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(80), nullable=True, unique=True)  # idempotency key from the bridge
    legacy_zammad_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    created_at: Mapped[datetime] = _now()


class CoreFile(Base):
    """File contents, stored once per SHA-256 in Postgres (one database to back up; no shared disk needed)."""
    __tablename__ = 'core_files'
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _now()


class CoreTextModule(Base):
    """Saved replies (Zammad "text modules")."""
    __tablename__ = 'core_text_modules'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    keywords: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    group_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # [] = every department
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreAttachment(Base):
    __tablename__ = 'core_attachments'
    __table_args__ = (Index('ix_core_attachments_message', 'message_id'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey('core_messages.id', ondelete='CASCADE'), nullable=False)
    sha256: Mapped[str] = mapped_column(ForeignKey('core_files.sha256'), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(127), default='application/octet-stream', nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    scan_state: Mapped[str] = mapped_column(String(16), default='pending', nullable=False)  # pending | clean | blocked
    created_at: Mapped[datetime] = _now()


class CoreTicketEvent(Base):
    """Append-only history: who changed what, when."""
    __tablename__ = 'core_ticket_events'
    __table_args__ = (Index('ix_core_ticket_events_ticket', 'ticket_id', 'id'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('core_tickets.id', ondelete='CASCADE'), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('core_users.id'), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    field: Mapped[str] = mapped_column(String(64), default='', nullable=False)
    old_value: Mapped[str] = mapped_column(Text, default='', nullable=False)
    new_value: Mapped[str] = mapped_column(Text, default='', nullable=False)
    created_at: Mapped[datetime] = _now()


class CoreTag(Base):
    __tablename__ = 'core_tags'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)


class CoreTicketTag(Base):
    __tablename__ = 'core_ticket_tags'
    ticket_id: Mapped[int] = mapped_column(ForeignKey('core_tickets.id', ondelete='CASCADE'), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey('core_tags.id', ondelete='CASCADE'), primary_key=True)


class CoreOutbox(Base):
    """Every outgoing email. Sent by the worker, never inside a web request."""
    __tablename__ = 'core_outbox'
    __table_args__ = (
        CheckConstraint("state IN ('queued', 'sending', 'sent', 'failed', 'uncertain')", name='ck_core_outbox_state'),
        Index('ix_core_outbox_due', 'state', 'next_attempt_at'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey('core_messages.id'), nullable=True)  # None for system mail
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)  # reply | notification | password_reset | ...
    # Revision 8: 'email' (sent by mail.py) or a messenger (whatsapp, messenger, instagram, telegram: sent by channels.py).
    channel: Mapped[str] = mapped_column(String(32), default='email', server_default='email', nullable=False)
    recipient: Mapped[str] = mapped_column(String(254), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    state: Mapped[str] = mapped_column(String(12), default='queued', nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = _now()
    last_error: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CoreMailAccount(Base):
    """A mailbox the core reads (IMAP) and sends from (SMTP). The password is stored encrypted, never returned."""
    __tablename__ = 'core_mail_accounts'
    __table_args__ = (
        CheckConstraint("smtp_security IN ('starttls', 'ssl')", name='ck_core_mail_smtp_security'),
        CheckConstraint("mode IN ('live', 'import_only')", name='ck_core_mail_mode'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)  # the sender address
    display_name: Mapped[str] = mapped_column(String(120), default='', nullable=False)
    group_id: Mapped[int] = mapped_column(ForeignKey('core_groups.id'), nullable=False)  # new tickets go here
    username: Mapped[str] = mapped_column(String(254), nullable=False)
    secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # AES-GCM, BRIDGE_CORE_SECRET_KEY
    imap_host: Mapped[str] = mapped_column(String(253), default='', nullable=False)  # '' = do not read mail
    imap_port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    imap_folder: Mapped[str] = mapped_column(String(200), default='INBOX', nullable=False)
    smtp_host: Mapped[str] = mapped_column(String(253), default='', nullable=False)  # '' = do not send
    smtp_port: Mapped[int] = mapped_column(Integer, default=587, nullable=False)
    smtp_security: Mapped[str] = mapped_column(String(10), default='starttls', nullable=False)
    # Revision 8: SMTP sign-in when it differs from the mailbox sign-in (relay services, API keys). '' = use username/secret.
    smtp_username: Mapped[str] = mapped_column(String(254), default='', server_default='', nullable=False)
    smtp_secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # import_only: read and file mail, never send from this mailbox (parallel run beside Zendesk).
    mode: Mapped[str] = mapped_column(String(12), default='live', nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    uid_validity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_uid: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default='', nullable=False)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreInboundMail(Base):
    """Every fetched email, kept raw (in core_files) before it is parsed, so parsing can be re-run."""
    __tablename__ = 'core_inbound_mail'
    __table_args__ = (
        CheckConstraint("state IN ('new', 'filed', 'ignored', 'failed')", name='ck_core_inbound_state'),
        UniqueConstraint('account_id', 'message_key', name='uq_core_inbound_message'),
        Index('ix_core_inbound_state', 'state', 'id'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('core_mail_accounts.id'), nullable=False)
    message_key: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 of the Message-ID (or of the raw mail)
    raw_sha256: Mapped[str] = mapped_column(ForeignKey('core_files.sha256'), nullable=False)
    state: Mapped[str] = mapped_column(String(10), default='new', nullable=False)
    reason: Mapped[str] = mapped_column(String(200), default='', nullable=False)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey('core_tickets.id', ondelete='SET NULL'), nullable=True)
    created_at: Mapped[datetime] = _now()


class CoreChannelAccount(Base):
    """A messenger connection (revision 8): a WhatsApp number, a Facebook Page, an Instagram account, a Telegram bot.

    Everything comes from Setup › Channels; nothing about a provider account is in code or the environment.
    `settings` holds the non-secret fields; `secret` holds the secret fields as encrypted JSON (never returned).
    `webhook_key` is the random part of this connection's webhook address.
    """
    __tablename__ = 'core_channel_accounts'
    __table_args__ = (CheckConstraint("channel IN ('whatsapp', 'messenger', 'instagram', 'telegram', 'api')", name='ck_core_channel_kind'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    group_id: Mapped[int] = mapped_column(ForeignKey('core_groups.id'), nullable=False)  # new tickets go here
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # AES-GCM JSON, BRIDGE_CORE_SECRET_KEY
    webhook_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_error: Mapped[str] = mapped_column(String(300), default='', nullable=False)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_check: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreChannelContact(Base):
    """A person on a messenger (phone number, page-scoped id, chat id), linked to a customer."""
    __tablename__ = 'core_channel_contacts'
    __table_args__ = (UniqueConstraint('account_id', 'external_id', name='uq_core_channel_contact'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('core_channel_accounts.id'), nullable=False)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey('core_users.id'), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), default='', nullable=False)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # starts the reply window
    created_at: Mapped[datetime] = _now()


class CoreChannelEvent(Base):
    """Every received messenger message or status, kept as received before it is filed (filing can be re-run)."""
    __tablename__ = 'core_channel_events'
    __table_args__ = (
        CheckConstraint("state IN ('new', 'filed', 'ignored', 'failed')", name='ck_core_channel_event_state'),
        UniqueConstraint('account_id', 'event_key', name='uq_core_channel_event'),
        Index('ix_core_channel_event_state', 'state', 'id'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('core_channel_accounts.id'), nullable=False)
    event_key: Mapped[str] = mapped_column(String(200), nullable=False)  # provider message id (or status id + state)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # message | status
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    state: Mapped[str] = mapped_column(String(10), default='new', nullable=False)
    reason: Mapped[str] = mapped_column(String(200), default='', nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey('core_tickets.id', ondelete='SET NULL'), nullable=True)
    created_at: Mapped[datetime] = _now()


class CoreKbLocale(Base):
    """A language of the help centre (one knowledge base per system, as in Zammad)."""
    __tablename__ = 'core_kb_locales'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)  # en-us, bn
    title: Mapped[str] = mapped_column(String(200), nullable=False)  # the help centre's name in this language
    primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CoreKbCategory(Base):
    __tablename__ = 'core_kb_categories'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('core_kb_categories.id'), nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    titles: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # {locale_id: title}


class CoreKbAnswer(Base):
    """An article. Visibility by timestamp, as in Zammad: published (public), internal (staff), archived; none = draft."""
    __tablename__ = 'core_kb_answers'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey('core_kb_categories.id'), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    internal_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreKbTranslation(Base):
    """One article in one language. Its id is also the "content id" the bridge asks for."""
    __tablename__ = 'core_kb_translations'
    __table_args__ = (UniqueConstraint('answer_id', 'locale_id', name='uq_core_kb_translation'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey('core_kb_answers.id', ondelete='CASCADE'), nullable=False)
    locale_id: Mapped[int] = mapped_column(ForeignKey('core_kb_locales.id'), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    body: Mapped[str] = mapped_column(Text, default='', nullable=False)  # sanitised HTML
    body_text: Mapped[str] = mapped_column(Text, default='', nullable=False)
    updated_at: Mapped[datetime] = _now()


class CoreJob(Base):
    """Background work, claimed with SELECT ... FOR UPDATE SKIP LOCKED on Postgres."""
    __tablename__ = 'core_jobs'
    __table_args__ = (Index('ix_core_jobs_due', 'run_at'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    run_at: Mapped[datetime] = _now()
    locked_by: Mapped[str] = mapped_column(String(80), default='', nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str] = mapped_column(String(500), default='', nullable=False)


class CoreImportSource(Base):
    """A help desk whose history is copied in (Zendesk). Read-only on the other side: nothing is ever written there."""
    __tablename__ = 'core_import_sources'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # zendesk
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # address, sign-in email, filters, mapping
    secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # AES-GCM API token, BRIDGE_CORE_SECRET_KEY
    state: Mapped[str] = mapped_column(String(12), default='draft', nullable=False)  # draft | running | paused | done | failed
    phase: Mapped[str] = mapped_column(String(16), default='', nullable=False)  # organizations | users | tickets | comments
    cursors: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # where each Zendesk export continues
    counts: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # rate limit or catch-up
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    last_check: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class CoreImportLink(Base):
    """Which record here a record over there became, so a re-run or catch-up never makes a second copy."""
    __tablename__ = 'core_import_links'
    __table_args__ = (UniqueConstraint('source_id', 'kind', 'external_id', name='uq_core_import_link'),
                      Index('ix_core_import_link_state', 'source_id', 'kind', 'state'))
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey('core_import_sources.id', ondelete='CASCADE'), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # organization | user | ticket | comment | attachment
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    local_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: seen but not copied (e.g. an agent with no account here)
    state: Mapped[str] = mapped_column(String(10), default='done', nullable=False)  # done | pending (comments to read) | failed | skipped
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # name, reason, Zendesk updated_at
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = _now()

