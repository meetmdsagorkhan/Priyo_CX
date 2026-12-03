"""FreshClam signature updater engine (Phase 3).

Reproduces and fixes the 27 November failure: the in-container
FreshClam download of ``daily-28192.cdiff`` / ``daily.cvd`` timed out
at 240 seconds and no successful update + daemon reload was observed.

The fix is NOT to disable the freshness gate — ``attachments.scan()``
still refuses every file while the loaded database is stale or
unconfirmed. The fix is a bounded, observable update loop:

* configurable per-attempt timeout (default receive timeout 600 s,
  connect timeout 60 s — the old 240 s ceiling is gone),
* bounded retries with exponential backoff,
* partial-download resume when the source supports it, otherwise a
  clean retry from byte 0 (a truncated ``.cdiff``/``.cvd`` is never
  treated as a database),
* a clamd ``RELOAD`` after a successful download, with the reload
  outcome recorded — a downloaded database the daemon has not loaded
  does not make the gate pass, because the gate reads the daemon's
  loaded VERSION timestamp,
* every attempt, success, failure, database age and reload status is
  recorded as an operator-visible ``scanner_update`` record and
  returned as a plain status dict.

This module is transport-agnostic and unit-testable: callers inject a
``fetch`` callable (the real one, in ``scripts/freshclam_update.py``,
shells out to the ``freshclam`` binary, which itself resumes partial
downloads on re-invocation) and a ``reload`` callable (the real one
sends ``RELOAD`` to the clamd TCP socket). Live end-to-end
update + reload observation needs the Docker scanner profile and is
deferred to CI at the final push — it cannot be observed on a VM
without Docker.
"""
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .attachments import parse_database_timestamp

# The 27 November incident: downloads of daily-28192.cdiff / daily.cvd
# timed out at 240 s. The new defaults raise the ceiling instead of
# removing the gate, and bound the total work with retries + backoff.
DEFAULT_CONNECT_TIMEOUT_SECONDS = 60
DEFAULT_RECEIVE_TIMEOUT_SECONDS = 600
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_BASE_SECONDS = 30
DEFAULT_BACKOFF_MAX_SECONDS = 300
FRESHCLAM_DATABASE_FILES = ('daily.cvd', 'daily.cld', 'bytecode.cvd', 'bytecode.cld', 'main.cvd', 'main.cld')


class UpdaterDownloadError(Exception):
    """A download attempt failed without a timeout (HTTP error, bad data)."""


class UpdaterTimeout(Exception):
    """A download attempt exceeded its timeout.

    ``partial_bytes`` is how many bytes of the file had arrived before
    the timeout, and ``resumable`` says whether the source can continue
    from that offset (HTTP range / a kept partial file). A non-resumable
    partial download is discarded and retried cleanly from byte 0.
    """

    def __init__(self, message, partial_bytes=0, resumable=False):
        super().__init__(message)
        self.partial_bytes = partial_bytes
        self.resumable = resumable


@dataclass
class FreshClamConfig:
    """Updater configuration. Every value is operator-configurable."""

    connect_timeout_seconds: int = DEFAULT_CONNECT_TIMEOUT_SECONDS
    receive_timeout_seconds: int = DEFAULT_RECEIVE_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    backoff_base_seconds: int = DEFAULT_BACKOFF_BASE_SECONDS
    backoff_max_seconds: int = DEFAULT_BACKOFF_MAX_SECONDS
    database_dir: str = '/var/lib/clamav'
    files: tuple = FRESHCLAM_DATABASE_FILES

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ

        def _int(name, default):
            try:
                return int(env.get(name, default))
            except (TypeError, ValueError):
                return default

        return cls(
            connect_timeout_seconds=_int('FRESHCLAM_CONNECT_TIMEOUT_SECONDS', DEFAULT_CONNECT_TIMEOUT_SECONDS),
            receive_timeout_seconds=_int('FRESHCLAM_RECEIVE_TIMEOUT_SECONDS', DEFAULT_RECEIVE_TIMEOUT_SECONDS),
            max_attempts=_int('FRESHCLAM_MAX_ATTEMPTS', DEFAULT_MAX_ATTEMPTS),
            backoff_base_seconds=_int('FRESHCLAM_BACKOFF_BASE_SECONDS', DEFAULT_BACKOFF_BASE_SECONDS),
            backoff_max_seconds=_int('FRESHCLAM_BACKOFF_MAX_SECONDS', DEFAULT_BACKOFF_MAX_SECONDS),
            database_dir=env.get('FRESHCLAM_DATABASE_DIR', '/var/lib/clamav'),
        )

    def backoff_seconds(self, attempt):
        """Exponential backoff after ``attempt`` (1-based), capped."""
        delay = self.backoff_base_seconds * (2 ** (attempt - 1))
        return min(delay, self.backoff_max_seconds)


@dataclass
class DownloadAttempt:
    attempt: int
    outcome: str  # 'success' | 'timeout' | 'error'
    error: str = ''
    bytes_received: int = 0
    resumed_from: int = 0
    duration_seconds: float = 0.0


@dataclass
class UpdaterRun:
    """One bounded update run: attempts, reload, and what an operator sees."""

    status: str  # 'updated' | 'up_to_date' | 'download_failed' | 'downloaded_reload_failed'
    attempts: list = field(default_factory=list)
    reload_status: str = 'not_attempted'  # 'ok' | 'failed' | 'not_attempted'
    reload_error: str = ''
    database_age_seconds: float | None = None
    started_at: str = ''
    finished_at: str = ''

    def as_dict(self):
        return {
            'status': self.status,
            'freshness_gate': 'enforced',
            'attempts': [a.__dict__ for a in self.attempts],
            'reload_status': self.reload_status,
            'reload_error': self.reload_error,
            'database_age_seconds': self.database_age_seconds,
            'started_at': self.started_at,
            'finished_at': self.finished_at,
        }


def database_age_seconds(version, now=None):
    """Age in seconds of the database the daemon reports via VERSION.

    Returns None when the VERSION stamp is missing or unparseable —
    the freshness gate treats that as stale, and so does this.
    """
    stamp = parse_database_timestamp(version)
    if stamp is None:
        return None
    return ((now or datetime.now(timezone.utc)) - stamp).total_seconds()


def run_update(fetch, reload, config=None, sleep=None, now=None, version=None):
    """Run one bounded FreshClam update.

    ``fetch(resume_offset, timeout_seconds) -> (bytes, up_to_date)``
    downloads the pending database file(s). It raises
    :class:`UpdaterTimeout` (with ``partial_bytes``/``resumable``) or
    :class:`UpdaterDownloadError`. ``reload()`` sends RELOAD to clamd
    and raises on failure. ``sleep`` is injectable so tests can observe
    the backoff schedule without waiting. ``version`` is the daemon's
    current VERSION reply, used only to report database age; it is
    never trusted as proof of an update.
    """
    config = config or FreshClamConfig()
    sleep = sleep or time.sleep
    started = now or datetime.now(timezone.utc)
    attempts = []
    resume_offset = 0
    last_error = ''
    for attempt in range(1, config.max_attempts + 1):
        attempt_started = time.monotonic()
        try:
            _data, up_to_date = fetch(resume_offset, config.receive_timeout_seconds)
        except UpdaterTimeout as error:
            attempts.append(DownloadAttempt(
                attempt=attempt, outcome='timeout', error=str(error),
                bytes_received=error.partial_bytes, resumed_from=resume_offset,
                duration_seconds=time.monotonic() - attempt_started))
            last_error = str(error)
            # Resume only when the source can continue from the partial
            # offset; otherwise discard the partial bytes and retry clean.
            resume_offset = error.partial_bytes if error.resumable and error.partial_bytes > 0 else 0
        except UpdaterDownloadError as error:
            attempts.append(DownloadAttempt(
                attempt=attempt, outcome='error', error=str(error),
                bytes_received=0, resumed_from=resume_offset,
                duration_seconds=time.monotonic() - attempt_started))
            last_error = str(error)
            resume_offset = 0
        else:
            attempts.append(DownloadAttempt(
                attempt=attempt, outcome='success', bytes_received=len(_data),
                resumed_from=resume_offset, duration_seconds=time.monotonic() - attempt_started))
            finished = now or datetime.now(timezone.utc)
            if up_to_date:
                return UpdaterRun(
                    status='up_to_date', attempts=attempts, reload_status='not_attempted',
                    database_age_seconds=database_age_seconds(version, finished),
                    started_at=started.isoformat(), finished_at=finished.isoformat())
            try:
                reload()
            except Exception as error:  # noqa: BLE001 - reload outcome is data
                return UpdaterRun(
                    status='downloaded_reload_failed', attempts=attempts,
                    reload_status='failed', reload_error=str(error),
                    database_age_seconds=database_age_seconds(version, finished),
                    started_at=started.isoformat(), finished_at=finished.isoformat())
            return UpdaterRun(
                status='updated', attempts=attempts, reload_status='ok',
                database_age_seconds=database_age_seconds(version, finished),
                started_at=started.isoformat(), finished_at=finished.isoformat())
        if attempt < config.max_attempts:
            sleep(config.backoff_seconds(attempt))
    finished = now or datetime.now(timezone.utc)
    run = UpdaterRun(
        status='download_failed', attempts=attempts, reload_status='not_attempted',
        database_age_seconds=database_age_seconds(version, finished),
        started_at=started.isoformat(), finished_at=finished.isoformat())
    run.reload_error = last_error
    return run


def record_updater_run(db, run):
    """Persist one updater run as an operator-visible audit record.

    Only metadata is stored — never database bytes. Returns the record id.
    """
    import secrets

    from .db import WorkspaceRecord
    record = WorkspaceRecord(
        id=secrets.token_hex(16), kind='scanner_update', group_id=0,
        ticket_id=None, author_id=0,
        data={**run.as_dict(), 'record': 'freshclam_update'},
    )
    db.add(record)
    return record.id


def latest_updater_run(db):
    """Newest recorded updater run, or None when no update has run yet."""
    from sqlalchemy import select

    from .db import WorkspaceRecord
    row = db.scalar(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'scanner_update')
        .order_by(WorkspaceRecord.created_at.desc())
        .limit(1)
    )
    return dict(row.data) if row is not None else None


def scanner_status(db, version, now=None):
    """Operator-visible scanner status: freshness, age, last update, gate.

    ``version`` is the daemon's live VERSION reply (bytes) or None when
    the daemon could not be reached. The freshness gate is always
    reported as enforced — an updater failure never relaxes it.
    """
    from .attachments import scanner_database_fresh
    moment = now or datetime.now(timezone.utc)
    fresh = bool(version) and scanner_database_fresh(version, moment)
    return {
        'database_fresh': fresh,
        'database_age_seconds': database_age_seconds(version, moment),
        'freshness_gate': 'enforced',
        'last_update': latest_updater_run(db),
        'checked_at': moment.isoformat(),
    }
