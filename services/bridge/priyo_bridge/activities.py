"""Activities — calls, tasks, events and reminders (Zoho rebuild, inc 20).

Zoho Desk §8: an Activities module with three record kinds (Calls,
Tasks, Events), a task detail with complete / timer / comments /
history / attachments, and reminders. Priyo had none of this — only
ticket follow-up reminders (``reminders.py``) and call logging as a
ticket first entry.

Storage is generic ``WorkspaceRecord`` rows (no schema migration),
following the contracts / time-tracking pattern. Kinds:
``activities_tasks``, ``activities_calls``, ``activities_events``,
``activities_task_comments``, ``activities_reminders``.

Datetime rule (the SQLite gotcha): SQLite drops tzinfo on read-back,
so a naive datetime compared against an aware one raises
``TypeError``. Every stored instant is an ISO string in UTC; every
comparison in this module goes through ``workspace.timestamp()``,
which re-attaches UTC to naive values. Payload datetimes must be
timezone-aware (same rule as ``reminders.py``) and are normalised to
UTC on write. No background loop and no push delivery live here —
the due-reminders endpoint is a read hook the automation increment
or the notification centre can poll; see README.
"""
import base64
import secrets
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select

from .attachments import Upload, download_headers, prepare_uploads, scan
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked, person_name, result
from .native import identity, mutation
from .workspace import audit, checked_ticket, find, person, save_update, timestamp

router = APIRouter(prefix='/cx/desk')

TASK_STATUSES = ('not_started', 'in_progress', 'waiting', 'completed', 'cancelled')
TASK_PRIORITIES = ('low', 'medium', 'high')
CALL_DIRECTIONS = ('inbound', 'outbound')
CALL_OUTCOMES = ('connected', 'no_answer', 'voicemail', 'callback_requested', 'wrong_number')
MAX_TASK_ATTACHMENTS = 3


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested directly; keep them free of request state)
# ---------------------------------------------------------------------------

def parse_instant(value):
    """Parse an ISO instant; naive values are rejected, aware ones go to UTC."""
    if isinstance(value, datetime):
        moment = value
    else:
        moment = datetime.fromisoformat(str(value))
    if moment.tzinfo is None:
        raise ValueError('Provide a time with its timezone (for example 2026-12-10T14:30:00+06:00).')
    return moment.astimezone(timezone.utc)


def stored_instant(value):
    """Parse a *stored* ISO instant; naive values are read as UTC.

    Payloads go through ``parse_instant`` (strict). Stored values go
    through here, because SQLite drops tzinfo on read-back: a stored
    instant that comes back naive must be treated as the UTC instant
    it was written as, never compared against an aware datetime.
    """
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return timestamp(moment)


def timer_elapsed_seconds(data, now=None):
    """Accumulated seconds plus the running portion, if the timer runs.

    ``now`` and ``timer_started_at`` may both be naive after an SQLite
    read-back — ``timestamp()`` re-attaches UTC before subtracting.
    """
    now = timestamp(now or utcnow())
    total = int(data.get('accumulated_seconds') or 0)
    started = data.get('timer_started_at')
    if started:
        total += max(0, int((now - stored_instant(started)).total_seconds()))
    return total


def due_status(data, now=None):
    """'overdue' / 'due_today' / 'upcoming' / 'none' for a task.

    'Today' is judged in the Asia/Dhaka calendar day, matching the
    workspace's display timezone.
    """
    if data.get('status') in ('completed', 'cancelled') or not data.get('due_at'):
        return 'none'
    now = timestamp(now or utcnow())
    due = timestamp(stored_instant(data['due_at']))
    if due <= now:
        return 'overdue'
    dhaka = ZoneInfo('Asia/Dhaka')
    if due.astimezone(dhaka).date() == now.astimezone(dhaka).date():
        return 'due_today'
    return 'upcoming'


def intervals_overlap(a_start, a_end, b_start, b_end):
    """True when two [start, end) instants overlap (naive-safe)."""
    return timestamp(a_start) < timestamp(b_end) and timestamp(b_start) < timestamp(a_end)


def event_day_key(starts_at_iso, tz_name):
    """Calendar-day key for an event in its own timezone (YYYY-MM-DD)."""
    try:
        zone = ZoneInfo(tz_name or 'Asia/Dhaka')
    except ZoneInfoNotFoundError:
        zone = ZoneInfo('Asia/Dhaka')
    return stored_instant(starts_at_iso).astimezone(zone).date().isoformat()


def group_events_by_day(events):
    """Group serialised events by their calendar-day key, days ascending."""
    days = {}
    for event in events:
        days.setdefault(event['day'], []).append(event)
    return [{'day': day, 'events': days[day]} for day in sorted(days)]


def due_activity_reminders(rows, now=None):
    """Pure due filter: rows are (id, kind, data).

    A row is due when its reminder time has passed and it has not been
    acknowledged/completed. Task rows carry ``reminder_at``; standalone
    reminders carry ``remind_at`` — both are normalised to ``remind_at``
    in the output. Returns the due rows in reminder order.
    """
    now = timestamp(now or utcnow())
    due = []
    for row_id, kind, data in rows:
        remind_at = data.get('remind_at') or data.get('reminder_at')
        if not remind_at:
            continue
        acknowledged = data.get('reminder_acknowledged_at') or data.get('completed_at')
        if acknowledged:
            continue
        if timestamp(stored_instant(remind_at)) <= now:
            item = {'id': row_id, 'kind': kind, **data}
            item['remind_at'] = stored_instant(remind_at).isoformat()
            due.append(item)
    due.sort(key=lambda item: item['remind_at'])
    return due


# ---------------------------------------------------------------------------
# Payload models
# ---------------------------------------------------------------------------

def _aware_datetime(value):
    if value is None:
        return None
    try:
        return parse_instant(value)
    except (ValueError, TypeError) as error:
        raise ValueError(str(error)) from None


class TaskCreate(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    subject: str = Field(min_length=3, max_length=240)
    description: str = Field(default='', max_length=8000)
    status: str = Field(default='not_started')
    priority: str = Field(default='high')
    due_at: datetime | None = None
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)
    set_reminder: bool = False
    reminder_at: datetime | None = None

    @field_validator('status')
    @classmethod
    def _status(cls, value):
        if value not in TASK_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(TASK_STATUSES)}.")
        return value

    @field_validator('priority')
    @classmethod
    def _priority(cls, value):
        if value not in TASK_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(TASK_PRIORITIES)}.")
        return value

    @field_validator('due_at', 'reminder_at', mode='before')
    @classmethod
    def _instants(cls, value):
        return _aware_datetime(value)

    @model_validator(mode='after')
    def _reminder_needs_time(self):
        if self.set_reminder and self.reminder_at is None:
            raise ValueError('Choose a reminder time when the reminder is switched on.')
        if not self.set_reminder:
            self.reminder_at = None
        return self


class TaskUpdate(StrictModel):
    version: int = Field(gt=0, strict=True)
    subject: str | None = Field(default=None, min_length=3, max_length=240)
    description: str | None = Field(default=None, max_length=8000)
    status: str | None = None
    priority: str | None = None
    due_at: datetime | None = None
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)
    set_reminder: bool | None = None
    reminder_at: datetime | None = None

    @field_validator('status')
    @classmethod
    def _status(cls, value):
        if value is not None and value not in TASK_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(TASK_STATUSES)}.")
        return value

    @field_validator('priority')
    @classmethod
    def _priority(cls, value):
        if value is not None and value not in TASK_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(TASK_PRIORITIES)}.")
        return value

    @field_validator('due_at', 'reminder_at', mode='before')
    @classmethod
    def _instants(cls, value):
        return _aware_datetime(value)


class CallCreate(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    subject: str = Field(min_length=3, max_length=240)
    direction: str = 'inbound'
    phone_number: str = Field(default='', max_length=40)
    called_at: datetime | None = None
    duration_seconds: int = Field(default=0, ge=0, le=86400, strict=True)
    outcome: str = 'connected'
    notes: str = Field(default='', max_length=8000)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('direction')
    @classmethod
    def _direction(cls, value):
        if value not in CALL_DIRECTIONS:
            raise ValueError(f"Direction must be one of: {', '.join(CALL_DIRECTIONS)}.")
        return value

    @field_validator('outcome')
    @classmethod
    def _outcome(cls, value):
        if value not in CALL_OUTCOMES:
            raise ValueError(f"Outcome must be one of: {', '.join(CALL_OUTCOMES)}.")
        return value

    @field_validator('called_at', mode='before')
    @classmethod
    def _instant(cls, value):
        return _aware_datetime(value)


class CallUpdate(StrictModel):
    version: int = Field(gt=0, strict=True)
    subject: str | None = Field(default=None, min_length=3, max_length=240)
    direction: str | None = None
    phone_number: str | None = Field(default=None, max_length=40)
    called_at: datetime | None = None
    duration_seconds: int | None = Field(default=None, ge=0, le=86400, strict=True)
    outcome: str | None = None
    notes: str | None = Field(default=None, max_length=8000)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('direction')
    @classmethod
    def _direction(cls, value):
        if value is not None and value not in CALL_DIRECTIONS:
            raise ValueError(f"Direction must be one of: {', '.join(CALL_DIRECTIONS)}.")
        return value

    @field_validator('outcome')
    @classmethod
    def _outcome(cls, value):
        if value is not None and value not in CALL_OUTCOMES:
            raise ValueError(f"Outcome must be one of: {', '.join(CALL_OUTCOMES)}.")
        return value

    @field_validator('called_at', mode='before')
    @classmethod
    def _instant(cls, value):
        return _aware_datetime(value)


class EventCreate(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=240)
    starts_at: datetime
    ends_at: datetime
    timezone: str = Field(default='Asia/Dhaka', max_length=60)
    location: str = Field(default='', max_length=240)
    all_day: bool = False
    description: str = Field(default='', max_length=8000)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('starts_at', 'ends_at', mode='before')
    @classmethod
    def _instants(cls, value):
        return _aware_datetime(value)

    @model_validator(mode='after')
    def _valid(self):
        if self.ends_at <= self.starts_at:
            raise ValueError('An event must end after it starts.')
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
        return self


class EventUpdate(StrictModel):
    version: int = Field(gt=0, strict=True)
    title: str | None = Field(default=None, min_length=3, max_length=240)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str | None = Field(default=None, max_length=60)
    location: str | None = Field(default=None, max_length=240)
    all_day: bool | None = None
    description: str | None = Field(default=None, max_length=8000)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('starts_at', 'ends_at', mode='before')
    @classmethod
    def _instants(cls, value):
        return _aware_datetime(value)

    @field_validator('timezone')
    @classmethod
    def _timezone(cls, value):
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
        return value


class ReminderCreate(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    note: str = Field(min_length=2, max_length=500)
    remind_at: datetime
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0, strict=True)
    task_id: str | None = Field(default=None, max_length=32)

    @field_validator('remind_at', mode='before')
    @classmethod
    def _instant(cls, value):
        return _aware_datetime(value)


class CommentCreate(StrictModel):
    body: str = Field(min_length=1, max_length=2000)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _verify_links(user, group_id, ticket_id=None, customer_id=None):
    """Ticket must belong to the same group; customer must exist natively.

    A link that cannot be verified is refused rather than stored
    pointing at nothing — a stored id the UI cannot resolve is worse
    than an honest error at creation time. The refusal status follows
    the existing native rules: an inaccessible ticket is 403 (the
    bridge never confirms whether it exists), a missing customer is
    404, an inactive customer is 422.
    """
    if ticket_id:
        checked_ticket(user, ticket_id, group_id)
    if customer_id:
        row = result(user.client.get(f'/api/v1/users/{customer_id}'))
        if not isinstance(row, dict) or not row.get('active'):
            raise HTTPException(422, f'Choose an existing active customer for customer {customer_id}.')


def _owner_name(user, owner_id):
    """Best-effort agent name; None when the native read fails."""
    if not owner_id:
        return None
    try:
        rows = result(user.client.get('/api/v1/users/search', params={'ids[]': owner_id, 'per_page': 1}))
        if isinstance(rows, list) and rows:
            return person_name(rows[0])
    except Exception:  # noqa: BLE001 - display-only, never blocks the read
        return None
    return None


def _ticket_summary(user, ticket_id):
    """Best-effort native ticket title/number; id-only when unreadable."""
    if not ticket_id:
        return None
    try:
        ticket = checked(user, ticket_id)
        return {'id': ticket_id, 'number': ticket.get('number'), 'title': ticket.get('title')}
    except Exception:  # noqa: BLE001 - display-only, never blocks the read
        return {'id': ticket_id, 'number': None, 'title': None}


def _customer_summary(user, customer_id):
    if not customer_id:
        return None
    try:
        row = result(user.client.get(f'/api/v1/users/{customer_id}'))
        if isinstance(row, dict):
            return {'id': customer_id, 'name': person_name(row), 'email': row.get('email')}
    except Exception:  # noqa: BLE001 - display-only, never blocks the read
        pass
    return {'id': customer_id, 'name': None, 'email': None}


def _task_out(row, user, now=None):
    data = dict(row.data or {})
    now = timestamp(now or utcnow())
    return {
        'id': row.id, 'kind': 'task', 'group_id': row.group_id,
        'author_id': row.author_id, 'version': row.version,
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
        **data,
        'timer_elapsed_seconds': timer_elapsed_seconds(data, now),
        'timer_running': bool(data.get('timer_started_at')),
        'due_status': due_status(data, now),
        'ticket': _ticket_summary(user, data.get('ticket_id')),
        'customer': _customer_summary(user, data.get('customer_id')),
        'owner_name': _owner_name(user, data.get('owner_id')),
    }


def _call_out(row, user):
    data = dict(row.data or {})
    return {
        'id': row.id, 'kind': 'call', 'group_id': row.group_id,
        'author_id': row.author_id, 'version': row.version,
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
        **data,
        'ticket': _ticket_summary(user, data.get('ticket_id')),
        'customer': _customer_summary(user, data.get('customer_id')),
        'owner_name': _owner_name(user, data.get('owner_id')),
    }


def _event_out(row, user):
    data = dict(row.data or {})
    return {
        'id': row.id, 'kind': 'event', 'group_id': row.group_id,
        'author_id': row.author_id, 'version': row.version,
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
        **data,
        'day': event_day_key(data['starts_at'], data.get('timezone')),
        'ticket': _ticket_summary(user, data.get('ticket_id')),
        'customer': _customer_summary(user, data.get('customer_id')),
        'owner_name': _owner_name(user, data.get('owner_id')),
    }


def _new_record(kind, group_id, ticket_id, author_id, data):
    return WorkspaceRecord(
        id=secrets.token_hex(16), kind=kind, group_id=group_id,
        ticket_id=ticket_id, author_id=author_id, data=data,
    )


def _save(db, row, user, action, detail=None):
    db.add(row)
    db.flush()
    audit(db, row, user, action, detail)


def _overlapping_events(db, group_id, owner_id, starts_at, ends_at, exclude_id=None):
    """Same-owner events overlapping [starts_at, ends_at); warning only."""
    overlapping = []
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'activities_events', WorkspaceRecord.group_id == group_id)
    ))
    for other in rows:
        if other.id == exclude_id:
            continue
        other_data = other.data or {}
        if other_data.get('owner_id') != owner_id:
            continue
        if intervals_overlap(starts_at, ends_at,
                             stored_instant(other_data['starts_at']), stored_instant(other_data['ends_at'])):
            overlapping.append({'id': other.id, 'title': other_data.get('title')})
    return overlapping


def _apply_update(row, changes, datetime_fields):
    """Merge an exclude_unset change set into the row data (ISO strings)."""
    data = dict(row.data or {})
    for field in datetime_fields:
        if field in changes:
            changes[field] = changes[field].astimezone(timezone.utc).isoformat() if changes[field] else None
    data.update(changes)
    return data


# ---------------------------------------------------------------------------
# Unified activity list
# ---------------------------------------------------------------------------

@router.get('/activities')
def list_activities(
    request: Request, kind: str = Query(default='all'),
    view: str = Query(default='all'), q: str = Query(default='', max_length=200),
    ticket_id: int | None = None, customer_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    user=Depends(identity),
):
    if kind not in ('all', 'tasks', 'calls', 'events'):
        raise HTTPException(422, 'Kind must be all, tasks, calls or events.')
    if view not in ('all', 'mine', 'overdue', 'due_today', 'upcoming', 'completed'):
        raise HTTPException(422, 'Use a valid view.')
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'total': 0}
    kinds = {'tasks': ['activities_tasks'], 'calls': ['activities_calls'],
             'events': ['activities_events']}.get(kind) or [
                 'activities_tasks', 'activities_calls', 'activities_events']
    now = timestamp(utcnow())
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind.in_(kinds), WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if ticket_id and data.get('ticket_id') != ticket_id:
            continue
        if customer_id and data.get('customer_id') != customer_id:
            continue
        if q:
            haystack = ' '.join(str(data.get(field, '')) for field in
                                ('subject', 'title', 'description', 'notes')).casefold()
            if q.casefold() not in haystack:
                continue
        if row.kind == 'activities_tasks':
            if view == 'mine' and data.get('owner_id') != user.id:
                continue
            if view == 'completed' and data.get('status') != 'completed':
                continue
            if view in ('overdue', 'due_today', 'upcoming') and due_status(data, now) != view:
                continue
            items.append(_task_out(row, user, now))
        elif row.kind == 'activities_calls':
            # Calls have no due/completed state; those views show tasks only.
            if view == 'mine' and data.get('owner_id') != user.id:
                continue
            if view in ('overdue', 'due_today', 'upcoming', 'completed'):
                continue
            items.append(_call_out(row, user))
        else:
            if view == 'mine' and data.get('owner_id') != user.id:
                continue
            if view in ('overdue', 'due_today', 'upcoming', 'completed'):
                continue
            items.append(_event_out(row, user))
    total = len(items)
    return {'items': items[offset:offset + limit], 'total': total}


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@router.get('/activities/tasks')
def list_tasks(
    request: Request, view: str = Query(default='all'),
    status: str | None = None, priority: str | None = None,
    q: str = Query(default='', max_length=200), ticket_id: int | None = None,
    customer_id: int | None = None, owner_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    user=Depends(identity),
):
    if view not in ('all', 'mine', 'overdue', 'due_today', 'upcoming', 'completed'):
        raise HTTPException(422, 'Use a valid view.')
    if status and status not in TASK_STATUSES:
        raise HTTPException(422, 'Use a valid status.')
    if priority and priority not in TASK_PRIORITIES:
        raise HTTPException(422, 'Use a valid priority.')
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'total': 0}
    now = timestamp(utcnow())
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_tasks', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if status and data.get('status') != status:
            continue
        if priority and data.get('priority') != priority:
            continue
        if ticket_id and data.get('ticket_id') != ticket_id:
            continue
        if customer_id and data.get('customer_id') != customer_id:
            continue
        if owner_id and data.get('owner_id') != owner_id:
            continue
        if q and q.casefold() not in ' '.join(str(data.get(f, '')) for f in ('subject', 'description')).casefold():
            continue
        if view == 'mine' and data.get('owner_id') != user.id:
            continue
        if view == 'completed' and data.get('status') != 'completed':
            continue
        if view in ('overdue', 'due_today', 'upcoming') and due_status(data, now) != view:
            continue
        items.append(_task_out(row, user, now))
    total = len(items)
    return {'items': items[offset:offset + limit], 'total': total}


@router.post('/activities/tasks', status_code=201, dependencies=[Depends(mutation)])
def create_task(payload: TaskCreate, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    _verify_links(user, payload.group_id, payload.ticket_id, payload.customer_id)
    owner_id = payload.owner_id or user.id
    person(user, owner_id)
    data = {
        'subject': payload.subject, 'description': payload.description,
        'status': payload.status, 'priority': payload.priority,
        'due_at': payload.due_at.astimezone(timezone.utc).isoformat() if payload.due_at else None,
        'owner_id': owner_id, 'ticket_id': payload.ticket_id, 'customer_id': payload.customer_id,
        'set_reminder': payload.set_reminder,
        'reminder_at': payload.reminder_at.astimezone(timezone.utc).isoformat() if payload.reminder_at else None,
        'reminder_acknowledged_at': None,
        'accumulated_seconds': 0, 'timer_started_at': None,
        'completed_at': None, 'attachments': [],
    }
    row = _new_record('activities_tasks', payload.group_id, payload.ticket_id, user.id, data)
    with request.app.state.sessions.begin() as db:
        _save(db, row, user, 'activities.task_created', {'subject': data['subject']})
    return _task_out(row, user)


@router.get('/activities/tasks/{task_id}')
def get_task(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, task_id, user, kind='activities_tasks')
    return _task_out(row, user)


@router.put('/activities/tasks/{task_id}', dependencies=[Depends(mutation)])
def update_task(task_id: str, payload: TaskUpdate, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        changes = payload.model_dump(exclude_unset=True)
        changes.pop('version', None)
        if 'ticket_id' in changes or 'customer_id' in changes:
            _verify_links(user, row.group_id,
                          changes.get('ticket_id', data.get('ticket_id')),
                          changes.get('customer_id', data.get('customer_id')))
        if changes.get('owner_id'):
            person(user, changes['owner_id'])
        if changes.get('set_reminder') is False:
            changes['reminder_at'] = None
            changes['reminder_acknowledged_at'] = None
        if changes.get('set_reminder') is True and not changes.get('reminder_at') and not data.get('reminder_at'):
            raise HTTPException(422, 'Choose a reminder time when the reminder is switched on.')
        if changes.get('status') == 'completed' and data.get('status') != 'completed':
            changes['completed_at'] = timestamp(utcnow()).isoformat()
        if changes.get('status') and changes['status'] != 'completed' and data.get('status') == 'completed':
            changes['completed_at'] = None
        data = _apply_update(row, changes, ('due_at', 'reminder_at'))
        save_update(db, row, user, payload.version, data, 'activities.task_updated')
    return _task_out(row, user)


@router.post('/activities/tasks/{task_id}/complete', dependencies=[Depends(mutation)])
def complete_task(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        if data.get('status') == 'completed':
            raise HTTPException(409, 'This task is already complete.')
        if data.get('status') == 'cancelled':
            raise HTTPException(409, 'A cancelled task cannot be completed. Reopen it first.')
        if data.get('timer_started_at'):
            data['accumulated_seconds'] = timer_elapsed_seconds(data)
            data['timer_started_at'] = None
        data['status'] = 'completed'
        data['completed_at'] = timestamp(utcnow()).isoformat()
        save_update(db, row, user, row.version, data, 'activities.task_completed')
    return _task_out(row, user)


@router.post('/activities/tasks/{task_id}/reopen', dependencies=[Depends(mutation)])
def reopen_task(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        if data.get('status') not in ('completed', 'cancelled'):
            raise HTTPException(409, 'Only a completed or cancelled task can be reopened.')
        data['status'] = 'in_progress'
        data['completed_at'] = None
        save_update(db, row, user, row.version, data, 'activities.task_reopened')
    return _task_out(row, user)


@router.post('/activities/tasks/{task_id}/timer/start', dependencies=[Depends(mutation)])
def start_timer(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        if data.get('status') in ('completed', 'cancelled'):
            raise HTTPException(409, 'The timer cannot run on a finished task.')
        if data.get('timer_started_at'):
            raise HTTPException(409, 'The timer is already running.')
        data['timer_started_at'] = timestamp(utcnow()).isoformat()
        if data.get('status') == 'not_started':
            data['status'] = 'in_progress'
        save_update(db, row, user, row.version, data, 'activities.timer_started')
    return _task_out(row, user)


@router.post('/activities/tasks/{task_id}/timer/stop', dependencies=[Depends(mutation)])
def stop_timer(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        if not data.get('timer_started_at'):
            raise HTTPException(409, 'The timer is not running.')
        data['accumulated_seconds'] = timer_elapsed_seconds(data)
        data['timer_started_at'] = None
        save_update(db, row, user, row.version, data, 'activities.timer_stopped')
    return _task_out(row, user)


@router.post('/activities/tasks/{task_id}/reminder/acknowledge', dependencies=[Depends(mutation)])
def acknowledge_task_reminder(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        if not data.get('reminder_at'):
            raise HTTPException(409, 'This task has no reminder to acknowledge.')
        if data.get('reminder_acknowledged_at'):
            raise HTTPException(409, 'This reminder was already acknowledged.')
        data['reminder_acknowledged_at'] = timestamp(utcnow()).isoformat()
        save_update(db, row, user, row.version, data, 'activities.reminder_acknowledged')
    return _task_out(row, user)


@router.get('/activities/tasks/{task_id}/comments')
def list_task_comments(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, task_id, user, kind='activities_tasks')
        comments = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_task_comments')
            .order_by(WorkspaceRecord.created_at.asc())
        ))
    items = []
    for comment in comments:
        data = comment.data or {}
        if data.get('task_id') != row.id:
            continue
        items.append({'id': comment.id, 'author_id': comment.author_id,
                      'author_name': _owner_name(user, comment.author_id),
                      'body': data.get('body'),
                      'created_at': timestamp(comment.created_at)})
    return {'items': items}


@router.post('/activities/tasks/{task_id}/comments', status_code=201, dependencies=[Depends(mutation)])
def add_task_comment(task_id: str, payload: CommentCreate, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        if (row.data or {}).get('status') in ('completed', 'cancelled'):
            raise HTTPException(409, 'Comments are closed on a finished task.')
        comment = _new_record('activities_task_comments', row.group_id, row.ticket_id, user.id,
                              {'task_id': row.id, 'body': payload.body})
        db.add(comment)
        db.flush()
        # The audit lands on the *task*, so the task history shows the
        # comment; auditing the comment row would hide it from history.
        audit(db, row, user, 'activities.task_comment_added', {'comment_id': comment.id})
    return {'id': comment.id, 'author_id': user.id, 'task_id': row.id,
            'body': payload.body, 'created_at': timestamp(comment.created_at)}


@router.get('/activities/tasks/{task_id}/history')
def task_history(task_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, task_id, user, kind='activities_tasks')
        entries = list(db.scalars(
            select(WorkspaceAudit).where(WorkspaceAudit.record_id == row.id)
            .order_by(WorkspaceAudit.created_at.asc())
        ))
    return {'items': [{'id': e.id, 'action': e.action, 'actor_id': e.actor_id,
                       'detail': e.detail, 'created_at': timestamp(e.created_at)} for e in entries]}


@router.post('/activities/tasks/{task_id}/attachments', status_code=201, dependencies=[Depends(mutation)])
def add_task_attachment(task_id: str, payload: Upload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        existing = list(data.get('attachments') or [])
        if len(existing) >= MAX_TASK_ATTACHMENTS:
            raise HTTPException(409, f'A task holds at most {MAX_TASK_ATTACHMENTS} attachments.')
        prepared = prepare_uploads([payload])
        stored, raw = prepared[0]
        scan(request, raw)
        stored = dict(stored)
        stored['size'] = len(raw)
        existing.append(stored)
        data['attachments'] = existing
        save_update(db, row, user, row.version, data, 'activities.task_attachment_added')
    return {'filename': stored['filename'], 'size': stored['size'], 'mime-type': stored['mime-type']}


@router.get('/activities/tasks/{task_id}/attachments/{filename}')
def download_task_attachment(task_id: str, filename: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, task_id, user, kind='activities_tasks')
        stored = next((a for a in ((row.data or {}).get('attachments') or []) if a.get('filename') == filename), None)
        if stored is None:
            raise HTTPException(404, 'Attachment not found on this task.')
        content = base64.b64decode(stored['data'])
    return Response(content=content, media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))


@router.post('/activities/tasks/{task_id}/attachments/{filename}/delete', dependencies=[Depends(mutation)])
def delete_task_attachment(task_id: str, filename: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, task_id, user, write=True, kind='activities_tasks')
        data = dict(row.data or {})
        existing = list(data.get('attachments') or [])
        kept = [a for a in existing if a.get('filename') != filename]
        if len(kept) == len(existing):
            raise HTTPException(404, 'Attachment not found on this task.')
        data['attachments'] = kept
        save_update(db, row, user, row.version, data, 'activities.task_attachment_removed')
    return {'removed': filename}


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------

@router.get('/activities/calls')
def list_calls(
    request: Request, view: str = Query(default='all'),
    direction: str | None = None, outcome: str | None = None,
    q: str = Query(default='', max_length=200), ticket_id: int | None = None,
    customer_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    user=Depends(identity),
):
    if view not in ('all', 'mine'):
        raise HTTPException(422, 'Use a valid view.')
    if direction and direction not in CALL_DIRECTIONS:
        raise HTTPException(422, 'Use a valid direction.')
    if outcome and outcome not in CALL_OUTCOMES:
        raise HTTPException(422, 'Use a valid outcome.')
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'total': 0}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_calls', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if view == 'mine' and data.get('owner_id') != user.id:
            continue
        if direction and data.get('direction') != direction:
            continue
        if outcome and data.get('outcome') != outcome:
            continue
        if ticket_id and data.get('ticket_id') != ticket_id:
            continue
        if customer_id and data.get('customer_id') != customer_id:
            continue
        if q and q.casefold() not in ' '.join(str(data.get(f, '')) for f in ('subject', 'notes', 'phone_number')).casefold():
            continue
        items.append(_call_out(row, user))
    total = len(items)
    return {'items': items[offset:offset + limit], 'total': total}


@router.post('/activities/calls', status_code=201, dependencies=[Depends(mutation)])
def create_call(payload: CallCreate, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    _verify_links(user, payload.group_id, payload.ticket_id, payload.customer_id)
    owner_id = payload.owner_id or user.id
    person(user, owner_id)
    called_at = payload.called_at or utcnow()
    data = {
        'subject': payload.subject, 'direction': payload.direction,
        'phone_number': payload.phone_number,
        'called_at': called_at.astimezone(timezone.utc).isoformat(),
        'duration_seconds': payload.duration_seconds, 'outcome': payload.outcome,
        'notes': payload.notes, 'owner_id': owner_id,
        'ticket_id': payload.ticket_id, 'customer_id': payload.customer_id,
    }
    row = _new_record('activities_calls', payload.group_id, payload.ticket_id, user.id, data)
    with request.app.state.sessions.begin() as db:
        _save(db, row, user, 'activities.call_logged', {'subject': data['subject']})
    return _call_out(row, user)


@router.get('/activities/calls/{call_id}')
def get_call(call_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, call_id, user, kind='activities_calls')
    return _call_out(row, user)


@router.put('/activities/calls/{call_id}', dependencies=[Depends(mutation)])
def update_call(call_id: str, payload: CallUpdate, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, call_id, user, write=True, kind='activities_calls')
        data = dict(row.data or {})
        changes = payload.model_dump(exclude_unset=True)
        changes.pop('version', None)
        if 'ticket_id' in changes or 'customer_id' in changes:
            _verify_links(user, row.group_id,
                          changes.get('ticket_id', data.get('ticket_id')),
                          changes.get('customer_id', data.get('customer_id')))
        if changes.get('owner_id'):
            person(user, changes['owner_id'])
        data = _apply_update(row, changes, ('called_at',))
        save_update(db, row, user, payload.version, data, 'activities.call_updated')
    return _call_out(row, user)


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

@router.get('/activities/events')
def list_events(
    request: Request, month: str | None = Query(default=None, max_length=7),
    view: str = Query(default='all'),
    q: str = Query(default='', max_length=200), ticket_id: int | None = None,
    customer_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    user=Depends(identity),
):
    if view not in ('all', 'mine'):
        raise HTTPException(422, 'Use a valid view.')
    if month is not None:
        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            raise HTTPException(422, 'Month must be YYYY-MM.') from None
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'total': 0, 'days': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_events', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if view == 'mine' and data.get('owner_id') != user.id:
            continue
        if ticket_id and data.get('ticket_id') != ticket_id:
            continue
        if customer_id and data.get('customer_id') != customer_id:
            continue
        if q and q.casefold() not in ' '.join(str(data.get(f, '')) for f in ('title', 'description', 'location')).casefold():
            continue
        out = _event_out(row, user)
        if month and not out['day'].startswith(month):
            continue
        items.append(out)
    total = len(items)
    page = items[offset:offset + limit]
    return {'items': page, 'total': total, 'days': group_events_by_day(page)}


@router.post('/activities/events', status_code=201, dependencies=[Depends(mutation)])
def create_event(payload: EventCreate, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    _verify_links(user, payload.group_id, payload.ticket_id, payload.customer_id)
    owner_id = payload.owner_id or user.id
    person(user, owner_id)
    data = {
        'title': payload.title,
        'starts_at': payload.starts_at.astimezone(timezone.utc).isoformat(),
        'ends_at': payload.ends_at.astimezone(timezone.utc).isoformat(),
        'timezone': payload.timezone, 'location': payload.location,
        'all_day': payload.all_day, 'description': payload.description,
        'owner_id': owner_id, 'ticket_id': payload.ticket_id, 'customer_id': payload.customer_id,
    }
    # Overlap is a warning, not a block — double-booking happens, and
    # refusing the save would lose the event. The response names it.
    with request.app.state.sessions() as db:
        overlapping = _overlapping_events(db, payload.group_id, owner_id, payload.starts_at, payload.ends_at)
    row = _new_record('activities_events', payload.group_id, payload.ticket_id, user.id, data)
    with request.app.state.sessions.begin() as db:
        _save(db, row, user, 'activities.event_created', {'title': data['title']})
    out = _event_out(row, user)
    out['overlap_warning'] = bool(overlapping)
    out['overlapping_events'] = overlapping
    return out


@router.get('/activities/events/{event_id}')
def get_event(event_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, event_id, user, kind='activities_events')
    return _event_out(row, user)


@router.put('/activities/events/{event_id}', dependencies=[Depends(mutation)])
def update_event(event_id: str, payload: EventUpdate, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, event_id, user, write=True, kind='activities_events')
        data = dict(row.data or {})
        changes = payload.model_dump(exclude_unset=True)
        changes.pop('version', None)
        if 'ticket_id' in changes or 'customer_id' in changes:
            _verify_links(user, row.group_id,
                          changes.get('ticket_id', data.get('ticket_id')),
                          changes.get('customer_id', data.get('customer_id')))
        if changes.get('owner_id'):
            person(user, changes['owner_id'])
        merged = dict(data)
        for field in ('starts_at', 'ends_at'):
            if field in changes:
                merged[field] = changes[field].astimezone(timezone.utc).isoformat() if changes[field] else None
        if stored_instant(merged['ends_at']) <= stored_instant(merged['starts_at']):
            raise HTTPException(422, 'An event must end after it starts.')
        data = _apply_update(row, changes, ('starts_at', 'ends_at'))
        owner_id = data.get('owner_id')
        overlapping = _overlapping_events(db, row.group_id, owner_id,
                                          stored_instant(data['starts_at']), stored_instant(data['ends_at']),
                                          exclude_id=row.id)
        save_update(db, row, user, payload.version, data, 'activities.event_updated')
    out = _event_out(row, user)
    out['overlap_warning'] = bool(overlapping)
    out['overlapping_events'] = overlapping
    return out


# ---------------------------------------------------------------------------
# Reminders (standalone + task reminders, due hook — in-app only)
# ---------------------------------------------------------------------------

@router.post('/activities/reminders', status_code=201, dependencies=[Depends(mutation)])
def create_reminder(payload: ReminderCreate, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    _verify_links(user, payload.group_id, payload.ticket_id, payload.customer_id)
    if payload.task_id:
        with request.app.state.sessions() as db:
            task = db.get(WorkspaceRecord, payload.task_id)
            if task is None or task.kind != 'activities_tasks' or task.group_id != payload.group_id:
                raise HTTPException(422, 'Choose a task in the same department for this reminder.')
    data = {
        'note': payload.note,
        'remind_at': payload.remind_at.astimezone(timezone.utc).isoformat(),
        'ticket_id': payload.ticket_id, 'customer_id': payload.customer_id,
        'task_id': payload.task_id, 'completed_at': None,
    }
    row = _new_record('activities_reminders', payload.group_id, payload.ticket_id, user.id, data)
    with request.app.state.sessions.begin() as db:
        _save(db, row, user, 'activities.reminder_created', {'note': data['note'][:80]})
    return {'id': row.id, 'author_id': user.id, **data, 'created_at': timestamp(row.created_at)}


@router.get('/activities/reminders')
def list_reminders(
    request: Request, status: str = Query(default='all'),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    user=Depends(identity),
):
    if status not in ('all', 'due', 'upcoming', 'done'):
        raise HTTPException(422, 'Use a valid status.')
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'total': 0}
    now = timestamp(utcnow())
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_reminders',
                   WorkspaceRecord.author_id == user.id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        task_rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_tasks',
                   WorkspaceRecord.group_id.in_(readable))
        ))
    items = []
    for row in rows:
        data = dict(row.data or {})
        state = 'done' if data.get('completed_at') else (
            'due' if stored_instant(data['remind_at']) <= now else 'upcoming')
        if status != 'all' and state != status:
            continue
        items.append({'id': row.id, 'kind': 'reminder', 'author_id': row.author_id,
                      'group_id': row.group_id, 'state': state, **data,
                      'created_at': timestamp(row.created_at)})
    for row in task_rows:
        data = dict(row.data or {})
        if not data.get('reminder_at') or data.get('owner_id') != user.id:
            continue
        state = 'done' if data.get('reminder_acknowledged_at') else (
            'due' if stored_instant(data['reminder_at']) <= now else 'upcoming')
        if status != 'all' and state != status:
            continue
        items.append({'id': row.id, 'kind': 'task_reminder', 'author_id': row.author_id,
                      'group_id': row.group_id, 'state': state,
                      'note': f"Task reminder: {data.get('subject', 'Task')}",
                      'remind_at': data['reminder_at'], 'ticket_id': data.get('ticket_id'),
                      'customer_id': data.get('customer_id'), 'task_id': row.id,
                      'completed_at': data.get('reminder_acknowledged_at'),
                      'created_at': timestamp(row.created_at)})
    items.sort(key=lambda item: item['remind_at'])
    total = len(items)
    return {'items': items[offset:offset + limit], 'total': total}


@router.get('/activities/reminders/due')
def due_reminders(request: Request, user=Depends(identity)):
    """Due reminders for the current agent — the notification hook.

    In-app only: there is no push, email or SMS delivery behind this
    endpoint. The response says so explicitly (``delivery`` /
    ``push``) so no caller can mistake a poll for a live push. The
    automation increment (schedules) or the staff notification
    centre can poll this endpoint and surface the items.
    """
    readable = _readable_groups(user)
    now = timestamp(utcnow())
    with request.app.state.sessions() as db:
        reminder_rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_reminders',
                   WorkspaceRecord.author_id == user.id)
        ))
        task_rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'activities_tasks',
                   WorkspaceRecord.group_id.in_(readable))
        ))
    candidates = [(row.id, 'reminder', row.data or {}) for row in reminder_rows]
    for row in task_rows:
        data = row.data or {}
        if data.get('owner_id') != user.id or data.get('status') in ('completed', 'cancelled'):
            continue
        candidates.append((row.id, 'task_reminder', data))
    due = due_activity_reminders(candidates, now)
    return {'items': due, 'count': len(due), 'checked_at': now.isoformat(),
            'delivery': 'in_app_only', 'push': 'not_configured',
            'note': 'No push, email or SMS is sent. Poll this endpoint from the notification centre or a schedule.'}


@router.post('/activities/reminders/{reminder_id}/complete', dependencies=[Depends(mutation)])
def complete_reminder(reminder_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = find(db, reminder_id, user, write=True, kind='activities_reminders')
        data = dict(row.data or {})
        if data.get('completed_at'):
            raise HTTPException(409, 'This reminder is already done.')
        data['completed_at'] = timestamp(utcnow()).isoformat()
        save_update(db, row, user, row.version, data, 'activities.reminder_completed')
    return {'id': row.id, 'completed_at': data['completed_at']}
