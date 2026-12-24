"""Attachment validation and fail-closed clamd scanning for the agent desk."""
import base64
from datetime import datetime, timedelta, timezone
import re
import socket
import struct
import unicodedata
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import Field

from .domain import StrictModel

MAX_FILES = 3
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
ATTACHMENT_BODY_LIMIT = 12 * 1024 * 1024
ATTACHMENT_WRITE_PATH = re.compile(r'/cx/(?:desk|portal)/tickets(?:/[^/]+/messages)?/?')


class Upload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=4 * ((MAX_FILE_BYTES + 2) // 3))


def safe_filename(name):
    return bool(
        name and name == name.strip() and name not in ('.', '..')
        and not any(c in '/\\:' or unicodedata.category(c).startswith('C') for c in name)
    )


def upload_mime(filename, content):
    extension = filename.rpartition('.')[2].lower()
    if extension == 'pdf' and content.startswith(b'%PDF-'):
        return 'application/pdf'
    if extension == 'png' and content.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if extension in ('jpg', 'jpeg') and content.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if extension == 'txt':
        try:
            text = content.decode('utf-8-sig')
            if all(c in '\r\n\t' or unicodedata.category(c) != 'Cc' for c in text):
                return 'text/plain'
        except UnicodeDecodeError:
            pass
    raise HTTPException(422, 'Use an accepted file type with matching content: PDF, PNG, JPEG or UTF-8 text.')


def prepare_uploads(uploads, max_file_bytes=MAX_FILE_BYTES, max_total_bytes=MAX_TOTAL_BYTES):
    if len(uploads) > MAX_FILES:
        raise HTTPException(413, 'Choose up to %d files.' % MAX_FILES)
    files, total = [], 0
    for upload in uploads:
        if not safe_filename(upload.filename):
            raise HTTPException(422, 'Choose a file with a valid name.')
        try:
            content = base64.b64decode(upload.data, validate=True)
        except (ValueError, UnicodeError):
            raise HTTPException(422, 'An attachment could not be read.') from None
        total += len(content)
        if not content or len(content) > max_file_bytes or total > max_total_bytes:
            raise HTTPException(413, 'Attachments must be nonempty, at most %d MiB each and at most %d MiB combined.' % (max_file_bytes // (1024 * 1024), max_total_bytes // (1024 * 1024)))
        files.append(({
            'filename': upload.filename,
            'mime-type': upload_mime(upload.filename, content),
            'data': base64.b64encode(content).decode('ascii'),
        }, content))
    return files


# Per-channel media policy (Phase 2). These are bridge-enforced limits,
# not provider claims: live qualification must confirm each channel's
# current provider limits before live dispatch. The desk default stays
# 5 MiB per file / 8 MiB combined; WhatsApp allows larger single files
# but the same 3-file cap. The scanner itself is Phase 3 — the gate
# below hooks scanning, it does not claim scanning works.
CHANNEL_MEDIA_LIMITS = {
    'email': {'max_file_bytes': MAX_FILE_BYTES, 'max_total_bytes': MAX_TOTAL_BYTES, 'max_files': MAX_FILES},
    'whatsapp': {'max_file_bytes': 16 * 1024 * 1024, 'max_total_bytes': 16 * 1024 * 1024, 'max_files': MAX_FILES},
    'web': {'max_file_bytes': MAX_FILE_BYTES, 'max_total_bytes': MAX_TOTAL_BYTES, 'max_files': MAX_FILES},
    'note': {'max_file_bytes': MAX_FILE_BYTES, 'max_total_bytes': MAX_TOTAL_BYTES, 'max_files': MAX_FILES},
}


def channel_media_limits(channel):
    """Bridge media limits for a channel key; unknown channels get the desk default."""
    return dict(CHANNEL_MEDIA_LIMITS.get(channel, CHANNEL_MEDIA_LIMITS['note']))


def media_gate(channel, filename, content, scanned):
    """Scan-gated per-channel media check. Returns a decision dict.

    ``scanned`` must be True — the caller proves the bytes passed the
    scan gate (``scan()`` for desk uploads). A blocked file is refused
    here; quarantine recording is a separate hook (``quarantine_record``)
    so a refused file is never delivered to an agent or customer.
    """
    limits = channel_media_limits(channel)
    if scanned is not True:
        return {'allowed': False, 'quarantined': False, 'reason': 'Media must pass the scan gate before upload or dispatch.'}
    if not safe_filename(filename):
        return {'allowed': False, 'quarantined': False, 'reason': 'Choose a file with a valid name.'}
    if not content or len(content) > limits['max_file_bytes']:
        return {'allowed': False, 'quarantined': False, 'reason': 'This file exceeds the %s limit of %d MiB.' % (channel, limits['max_file_bytes'] // (1024 * 1024))}
    return {'allowed': True, 'quarantined': False, 'reason': ''}


def prepare_channel_uploads(channel, uploads):
    """Validate uploads against a channel's limits, then decode them."""
    limits = channel_media_limits(channel)
    if len(uploads) > limits['max_files']:
        raise HTTPException(413, 'At most %d files per %s message.' % (limits['max_files'], channel))
    return prepare_uploads(uploads, max_file_bytes=limits['max_file_bytes'], max_total_bytes=limits['max_total_bytes'])


def quarantine_record(db, *, channel, filename, size, reason, ticket_id=None, author_id=0, scan_verdict=None, storage_ref=None):
    """Record a quarantined file's metadata (never its bytes).

    The record is the operator's retrieval handle: ``storage_ref`` is
    the path in the operator-held quarantine store where the blocked
    bytes were kept (``quarantine/<record_id>/<filename>`` when the
    caller stored them there, else ``None`` when no bytes were kept —
    the bridge itself never stores quarantined bytes). A quarantined
    file is never delivered to an agent or customer. Metadata is kept
    for 90 days (see ``retention_policy``); after that the record is
    purged by ``purge_expired_quarantine``. Returns the record id.
    """
    import secrets
    from datetime import datetime, timezone
    from .db import WorkspaceRecord
    record_id = secrets.token_hex(16)
    policy = retention_policy(channel)
    now = datetime.now(timezone.utc)
    record = WorkspaceRecord(id=record_id, kind='media_quarantine', group_id=0, ticket_id=ticket_id, author_id=author_id, data={
        'channel': channel, 'filename': filename, 'size': size, 'reason': reason,
        'scan_verdict': scan_verdict, 'storage_ref': storage_ref or 'quarantine/%s/%s' % (record_id, filename),
        'status': 'quarantined', 'retained_until': (now + timedelta(days=policy['quarantine_retention_days'])).isoformat(),
        'retention_days': policy['quarantine_retention_days']})
    db.add(record)
    return record.id


def list_quarantine(db, *, channel=None, status='quarantined', limit=50):
    """Operator-visible quarantine metadata, newest first. Never returns bytes."""
    from sqlalchemy import select
    from .db import WorkspaceRecord
    query = select(WorkspaceRecord).where(WorkspaceRecord.kind == 'media_quarantine').order_by(WorkspaceRecord.created_at.desc()).limit(max(1, min(limit, 200)))
    rows = list(db.scalars(query))
    items = [{'id': r.id, 'ticket_id': r.ticket_id, 'created_at': r.created_at.isoformat(), **(r.data or {})} for r in rows]
    if channel:
        items = [item for item in items if item.get('channel') == channel]
    if status:
        items = [item for item in items if item.get('status') == status]
    return items


def get_quarantine(db, record_id):
    """One quarantine record's metadata (never bytes), or None."""
    from .db import WorkspaceRecord
    row = db.get(WorkspaceRecord, record_id)
    if row is None or row.kind != 'media_quarantine':
        return None
    return {'id': row.id, 'ticket_id': row.ticket_id, 'created_at': row.created_at.isoformat(), **(row.data or {})}


def quarantine_expired(record, now=None):
    """True when a quarantine record is past its 90-day retention."""
    from datetime import datetime, timezone
    retained_until = (record or {}).get('retained_until')
    if not retained_until:
        return False
    try:
        deadline = datetime.fromisoformat(retained_until)
    except ValueError:
        return False
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) >= deadline


def purge_expired_quarantine(db, now=None):
    """Delete quarantine metadata past its 90-day retention.

    Returns how many records were purged. Quarantined bytes are never
    stored in the bridge database, so there are no bytes to delete
    here; the operator-held quarantine store must be purged alongside
    (see docs/OPERATIONS.md — the runbook step is manual and audited).
    """
    from sqlalchemy import select
    from .db import WorkspaceRecord
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'media_quarantine')))
    purged = 0
    for row in rows:
        if quarantine_expired(row.data or {}, now):
            db.delete(row)
            purged += 1
    return purged


def retention_policy(channel):
    """Bridge-side quarantine-record retention (policy, not a provider fact)."""
    return {'channel': channel, 'quarantine_retention_days': 90, 'note': 'Quarantine metadata is operator-retrievable for 90 days; quarantined bytes are never delivered to an agent or customer.'}


def scanner_configured(request):
    return bool(request.app.state.config.clamd_host or getattr(request.app.state, 'attachment_scanner', None))


def scanner_status(request):
    """Truthful malware-scan state for the UI (Wave 3, G3).

    ``configured`` only means a scanner is wired up; every upload and
    download is still scanned at that moment and fails closed (424)
    when the scanner or its signatures are unavailable/stale, and a
    blocked file is refused (422). When no scanner is configured the
    UI must say uploads are unavailable — never imply files are
    scanned or safe.
    """
    if scanner_configured(request):
        return {'configured': True, 'state': 'ready',
                'detail': 'Files are checked by the malware scanner when uploaded and again before download. '
                          'A file that cannot be checked is not accepted or released.'}
    return {'configured': False, 'state': 'unavailable',
            'detail': 'File uploads are unavailable because malware scanning is not configured. '
                      'Files are never accepted unscanned.'}


def parse_database_timestamp(version):
    """Parse a clamd VERSION reply into the loaded-database datetime (UTC).

    Returns None for missing, malformed or unparseable stamps — the
    freshness gate treats that as stale, and so does the updater.
    Expected shape: ``ClamAV <version>/<sigs>/<date>`` where the date
    is e.g. ``Fri Nov 27 12:00:00 2026``.
    """
    try:
        text = version.decode('ascii')
        if not re.fullmatch(r'ClamAV [0-9][^/]{0,63}/[0-9]+/[^/]+', text):
            return None
        stamp = text.rsplit('/', 1)[1]
        match = re.fullmatch(r'[A-Z][a-z]{2} ([A-Z][a-z]{2}) +([0-9]{1,2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) ([0-9]{4})', stamp)
        if not match:
            return None
        month, day, hour, minute, second, year = match.groups()
        month = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec').index(month) + 1
        return datetime(int(year), month, int(day), int(hour), int(minute), int(second), tzinfo=timezone.utc)
    except (ValueError, IndexError, UnicodeError, AttributeError):
        return None


def scanner_database_fresh(version, now=None):
    """VERSION reports the loaded database date; scanner processes must use UTC.

    Fail closed for missing, malformed, future or over-seven-day signatures.
    Never cache this result across file requests or trust updater process liveness.
    """
    loaded = parse_database_timestamp(version)
    if loaded is None:
        return False
    age = (now or datetime.now(timezone.utc)) - loaded
    return -timedelta(minutes=5) <= age <= timedelta(days=7)


def scanner_reply(connection):
    with connection.makefile('rb') as reply:
        data = bytearray()
        while len(data) < 1024:
            char = reply.read(1)
            if char == b'\0':
                return bytes(data)
            if not char:
                break
            data.extend(char)
    return None


def scan(request, content):
    local_scanner = getattr(request.app.state, 'attachment_scanner', None)
    if local_scanner is not None:
        local_scanner(content)
        return
    config = request.app.state.config
    if config.clamd_host:
        try:
            with socket.create_connection((config.clamd_host, config.clamd_port), timeout=5) as connection:
                connection.sendall(b'zVERSION\0')
                version = scanner_reply(connection)
                if version is None or not scanner_database_fresh(version):
                    raise HTTPException(424, 'Attachment scanner signatures are stale or unconfirmed. Contact your administrator.')
            with socket.create_connection((config.clamd_host, config.clamd_port), timeout=5) as connection:
                connection.sendall(b'zINSTREAM\0')
                for offset in range(0, len(content), 65536):
                    chunk = content[offset:offset + 65536]
                    connection.sendall(struct.pack('!I', len(chunk)) + chunk)
                connection.sendall(b'\0' * 4)
                verdict = scanner_reply(connection)
            if verdict == b'stream: OK':
                return
            if verdict and verdict.startswith(b'stream: ') and verdict.endswith(b' FOUND'):
                raise HTTPException(422, 'The file was blocked by malware scanning.')
        except OSError:
            pass
    raise HTTPException(424, 'Attachment scanning is unavailable. Try again once scanning is restored.')


def download_headers(filename):
    if not isinstance(filename, str) or len(filename) > 180 or not safe_filename(filename):
        filename = 'attachment'
    return {'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename, safe='')}
