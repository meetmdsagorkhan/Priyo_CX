"""Durable metadata projection worker.

With BRIDGE_CORE_BACKEND=zammad it dispatches no external side effects.
With BRIDGE_CORE_BACKEND=local it also runs the core's mail round
(core/mail.py): the outbox is sent and mailboxes are read here, never in
a web request.
"""
import logging
import os
import secrets
import signal
import time
from datetime import timedelta
from pathlib import Path
from sqlalchemy import and_, or_, select, update
from .db import InboxEvent, TicketProjection, connect, utcnow
from .settings import settings

log = logging.getLogger('priyo.worker')


def claim(session_factory, config):
    stamp, owner = utcnow(), secrets.token_hex(16)
    eligible = or_(and_(InboxEvent.status == 'pending', InboxEvent.available_at <= stamp), and_(InboxEvent.status == 'processing', InboxEvent.lease_until <= stamp))
    with session_factory.begin() as db:
        # An exhausted job must become visible as dead even after a worker crash.
        db.execute(update(InboxEvent).execution_options(synchronize_session=False).where(eligible, InboxEvent.attempts >= config.max_attempts).values(status='dead', error_code='retry_limit_exceeded', lease_owner=None, lease_until=None))
        row = db.scalar(select(InboxEvent).where(eligible, InboxEvent.attempts < config.max_attempts).order_by(InboxEvent.received_at).with_for_update(skip_locked=True).limit(1))
        if row is None:
            return None
        # Compare-and-swap protects claims on local SQLite, where row locks are absent.
        result = db.execute(update(InboxEvent).execution_options(synchronize_session=False).where(InboxEvent.id == row.id, eligible).values(status='processing', attempts=InboxEvent.attempts + 1, lease_owner=owner, lease_until=stamp + timedelta(seconds=config.lease_seconds)))
        return (row.id, owner) if result.rowcount == 1 else None


def project(session_factory, event_id, owner):
    with session_factory.begin() as db:
        event = db.scalar(select(InboxEvent).where(InboxEvent.id == event_id).with_for_update())
        if event is None or event.status != 'processing' or event.lease_owner != owner:
            return False
        from sqlalchemy.dialects.postgresql import insert as postgres_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        insert = postgres_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
        metadata = event.metadata_json
        statement = insert(TicketProjection).values(ticket_id=event.ticket_id, source_updated_at=event.source_updated_at, state_id=metadata.get('state_id'), group_id=metadata.get('group_id'), owner_id=metadata.get('owner_id'), last_event_id=event.id)
        statement = statement.on_conflict_do_update(index_elements=['ticket_id'], set_={name: getattr(statement.excluded, name) for name in ('source_updated_at', 'state_id', 'group_id', 'owner_id', 'last_event_id')}, where=TicketProjection.source_updated_at < statement.excluded.source_updated_at)
        db.execute(statement)
        event.status, event.processed_at = 'processed', utcnow()
        event.lease_owner, event.lease_until, event.error_code = None, None, None
    return True


def fail(session_factory, config, event_id, owner):
    with session_factory.begin() as db:
        event = db.scalar(select(InboxEvent).where(InboxEvent.id == event_id).with_for_update())
        if event and event.status == 'processing' and event.lease_owner == owner:
            event.status = 'dead' if event.attempts >= config.max_attempts else 'pending'
            event.error_code = 'projection_failed'
            event.available_at = utcnow() + timedelta(seconds=min(300, 2 ** event.attempts))
            event.lease_owner, event.lease_until = None, None


def run_once(session_factory, config):
    work = claim(session_factory, config)
    if work is None:
        return False
    event_id, owner = work
    try:
        project(session_factory, event_id, owner)
    except Exception:
        # Log only a stable error code. Database exceptions may include secrets/queries.
        log.error('event_projection_failed event_id=%s', event_id)
        fail(session_factory, config, event_id, owner)
    return True


# Seconds between polls of an empty queue, doubling up to the maximum. The maximum stays well under the 60-second
# heartbeat deadline the container health check allows.
IDLE_SLEEP_MIN = 1
IDLE_SLEEP_MAX = 5


MAIL_EVERY = 5  # seconds between outbox rounds (email and messengers); how often mailboxes are read is a setting


def _mail_round(config, sessions):
    if config.core_backend != 'local':
        return None
    from .core.mail import MailRound
    key = config.core_secret_key.get_secret_value() if config.core_secret_key else ''
    return OutboxRound(MailRound(sessions, key, config=config), sessions, key, config)


def _beat():
    Path('/tmp/priyo-worker-heartbeat').touch()


class OutboxRound:
    """One worker round of the local core: email, messengers (sending and filing received messages), webhooks, then the history import."""

    def __init__(self, mail, sessions, key, config=None):
        self.mail, self.sessions, self.key, self.config = mail, sessions, key, config
        self._last_renew = 0.0

    def run(self):
        from .core import channels
        result = self.mail.run()
        channels.recover_stale(self.sessions)
        result['messengers'] = channels.send_due(self.sessions, self.key)
        result['messenger_filed'] = channels.file_pending(self.sessions, self.key)
        from .core import zendesk
        from . import webhooks_out
        result['webhooks'] = webhooks_out.send_due(self.sessions, self.key)  # nothing unless switched on
        result['import'] = zendesk.run_round(self.sessions, self.key, beat=_beat)  # bounded by Setup › Channels › Advanced › Import
        # Wave 2 channel platform: webhook retry queue every round; Gmail
        # watch / Graph subscription renewal throttled (expiry is days out).
        # Failures are logged inside channel_maintenance, never crash the round.
        try:
            from .core import channel_integration
            renew = time.monotonic() - self._last_renew >= 600
            if renew:
                self._last_renew = time.monotonic()
            result['channels'] = channel_integration.channel_maintenance(
                self.sessions, self.config, master_key=self.key, renew=renew)
        except Exception:
            log.exception('channel_maintenance_failed')
            result['channels'] = {'error': 'failed'}
        return result


def main():
    config = settings()
    engine, sessions = connect(config.database_url.get_secret_value())
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    idle = IDLE_SLEEP_MIN
    mail_round, next_mail = _mail_round(config, sessions), 0.0
    try:
        while running:
            if mail_round is not None and time.monotonic() >= next_mail:
                next_mail = time.monotonic() + MAIL_EVERY
                try:
                    mail_round.run()
                except Exception:
                    log.exception('core_mail_round_failed')
            try:
                worked = run_once(sessions, config)
                Path('/tmp/priyo-worker-heartbeat').touch()
                # Each empty poll is a write transaction; on a quiet queue back off instead of polling every second.
                idle = IDLE_SLEEP_MIN if worked else min(idle * 2, IDLE_SLEEP_MAX)
                if not worked:
                    time.sleep(idle)
            except Exception:
                log.error('worker_storage_unavailable')
                time.sleep(3)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
