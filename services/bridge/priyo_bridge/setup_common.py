"""Shared storage helpers for the Settings / admin surface (Increment 26).

Every Setup record lives in the generic ``WorkspaceRecord`` table — no
schema migration, no new tables. Records are soft-deleted (``data.deleted``)
instead of hard-deleted, because audit rows carry a foreign key to the
record id and a hard delete of an audited record returns 503 (the same
trap the contracts increment hit). The recycle bin restores or purges
them; purge refuses while audit rows still reference the record.

All timestamps go through ``workspace.timestamp()``: SQLite drops tzinfo
on read-back, so naive/aware comparisons crash unless normalised first.
"""
import hashlib
import re
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .workspace import audit as chain_audit
from .workspace import dump, timestamp

SECRET_REF_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{2,119}$')
HEX_COLOUR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
DOMAIN_RE = re.compile(r'^(?=.{1,253}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$')
TIME_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')


def record_id(kind, group_id, name):
    """Deterministic 32-hex id for a named record in a group.

    Names are casefolded, so 'Acme' and 'acme' are the same record —
    the duplicate-name guard depends on this.
    """
    return hashlib.sha256(f'{kind}:{group_id}:{str(name).strip().casefold()}'.encode()).hexdigest()[:32]


def singleton_id(kind, group_id, suffix=''):
    return hashlib.sha256(f'{kind}:{group_id}:{suffix}'.encode()).hexdigest()[:32]


def require_group(user, group_id, write=False):
    user.group(group_id, write=write)


def public(row):
    """Serialise a WorkspaceRecord with normalised timestamps."""
    data = dump(row)
    data['data'] = {k: v for k, v in (row.data or {}).items() if k != '_deleted'}
    data['deleted'] = bool((row.data or {}).get('_deleted'))
    return data


def list_kind(db, kind, group_id, include_deleted=False, limit=100):
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == kind, WorkspaceRecord.group_id == group_id)
        .order_by(WorkspaceRecord.created_at.desc()).limit(limit)))
    items = [public(r) for r in rows]
    if not include_deleted:
        items = [i for i in items if not i['deleted']]
    return items


def get_singleton(db, kind, group_id, suffix=''):
    row = db.get(WorkspaceRecord, singleton_id(kind, group_id, suffix))
    if row is None or (row.data or {}).get('_deleted'):
        return None
    return public(row)


def put_singleton(db, kind, group_id, user, data, action, suffix=''):
    """Create-or-replace a per-group singleton settings record.

    ``suffix`` scopes the singleton further — per-agent records (my
    information, workstation) pass the agent id, so one agent's
    defaults never overwrite another's.
    """
    now = utcnow()
    rid = singleton_id(kind, group_id, suffix)
    row = db.get(WorkspaceRecord, rid)
    if row is None:
        row = WorkspaceRecord(id=rid, kind=kind, group_id=group_id, ticket_id=None,
                              author_id=user.id, data=data, created_at=now, updated_at=now)
        db.add(row)
        db.flush()
    else:
        row.data = data
        row.updated_at = now
        row.version += 1
    chain_audit(db, row, user, action, {'kind': kind, 'group_id': group_id})
    return public(row)


def create_named(db, kind, group_id, user, name, data, action, unique_name=True):
    """Create a named record. ``name`` must be unique per kind+group."""
    if unique_name:
        existing = db.get(WorkspaceRecord, record_id(kind, group_id, name.strip().casefold()))
        if existing is not None and not (existing.data or {}).get('_deleted'):
            raise HTTPException(409, f'A {kind.replace("setup_", "").replace("_", " ")} named "{name}" already exists.')
    now = utcnow()
    rid = record_id(kind, group_id, name.strip().casefold()) if unique_name else secrets.token_hex(16)
    data = dict(data)
    row = WorkspaceRecord(id=rid, kind=kind, group_id=group_id, ticket_id=None,
                          author_id=user.id, data=data, created_at=now, updated_at=now)
    db.add(row)
    db.flush()
    chain_audit(db, row, user, action, {'kind': kind, 'name': name})
    return public(row)


def get_named(db, kind, record_id_value, group_id, user, write=False):
    row = db.get(WorkspaceRecord, record_id_value)
    if row is None or row.kind != kind or row.group_id != group_id or (row.data or {}).get('_deleted'):
        raise HTTPException(404, 'Record not found.')
    user.group(group_id, write=write)
    return row


def update_named(db, kind, record_id_value, group_id, user, data, action):
    row = get_named(db, kind, record_id_value, group_id, user, write=True)
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    chain_audit(db, row, user, action, {'kind': kind, 'id': record_id_value})
    return public(row)


def soft_delete(db, kind, record_id_value, group_id, user, action):
    row = get_named(db, kind, record_id_value, group_id, user, write=True)
    data = dict(row.data or {})
    data['_deleted'] = True
    data['deleted_at'] = timestamp(utcnow()).isoformat()
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    chain_audit(db, row, user, action, {'kind': kind, 'id': record_id_value})
    return public(row)


def restore_record(db, row, user, action):
    data = dict(row.data or {})
    data.pop('_deleted', None)
    data.pop('deleted_at', None)
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    chain_audit(db, row, user, action, {'kind': row.kind, 'id': row.id})
    return public(row)


def purge_record(db, row, user, action):
    """Hard-delete only when no audit row references the record."""
    refs = db.scalar(select(WorkspaceAudit.id).where(WorkspaceAudit.record_id == row.id).limit(1))
    if refs is not None:
        raise HTTPException(409, 'This record has audit history and cannot be permanently removed. It stays in the recycle bin.')
    db.delete(row)
    return {'id': row.id, 'purged': True}


def valid_iana_timezone(value):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise HTTPException(422, 'Use a valid IANA timezone.')
    return value


def parse_iso_date(value, field='date'):
    """Strict YYYY-MM-DD date; rejects impossible dates (31 Feb etc.)."""
    if not isinstance(value, str):
        raise HTTPException(422, f'{field} must be a YYYY-MM-DD date.')
    try:
        parsed = datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except ValueError:
        raise HTTPException(422, f'{field} must be a real YYYY-MM-DD date.')
    return parsed


def is_business_time(calendar, moment):
    """Pure check: is an aware datetime inside a calendar's window?

    ``calendar``: {'timezone': IANA, 'windows': {'mon': ['09:00','17:00'] | None, ...},
    'holiday_dates': ['2026-12-25', ...]}. ``moment`` is normalised with
    workspace.timestamp() first — SQLite read-back drops tzinfo, so a
    naive/aware comparison here would crash.
    """
    from zoneinfo import ZoneInfo
    aware = timestamp(moment)
    local = aware.astimezone(ZoneInfo(calendar.get('timezone', 'Asia/Dhaka')))
    if local.strftime('%Y-%m-%d') in set(calendar.get('holiday_dates') or []):
        return False
    weekday = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][local.weekday()]
    window = (calendar.get('windows') or {}).get(weekday)
    if not window:
        return False
    start, end = window
    if not (TIME_RE.fullmatch(start or '') and TIME_RE.fullmatch(end or '')):
        return False
    now_minutes = local.hour * 60 + local.minute
    start_minutes = int(start[:2]) * 60 + int(start[3:])
    end_minutes = int(end[:2]) * 60 + int(end[3:])
    return start_minutes <= now_minutes < end_minutes


def business_preview(calendar, day):
    """One-line preview of a calendar on a date: open window or closed."""
    from zoneinfo import ZoneInfo
    local = datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(calendar.get('timezone', 'Asia/Dhaka')))
    if local.strftime('%Y-%m-%d') in set(calendar.get('holiday_dates') or []):
        return 'closed (holiday)'
    weekday = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][local.weekday()]
    window = (calendar.get('windows') or {}).get(weekday)
    if not window:
        return 'closed'
    return f"open {window[0]}–{window[1]}"


def days_until(due_iso, today=None):
    """Days from ``today`` (a date) to a YYYY-MM-DD due date; negative = overdue."""
    from datetime import date as _date
    today = today or _date.today()
    return (parse_iso_date(due_iso) - today).days


def utcnow_iso():
    return timestamp(utcnow()).isoformat()
