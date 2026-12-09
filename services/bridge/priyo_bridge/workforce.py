"""Workforce management (module 15, CX-15-001/002/008/009/010/011/013/014/015).

What is built:
* Rosters / rotations — a weekly shift pattern per agent (weekday,
  start/end, timezone) with a rotation length in weeks. A pattern with
  ``rotation_weeks`` > 1 applies only in weeks where
  ``(date - rotation_start).days // 7 % rotation_weeks == 0``.
  Overlapping shifts for the same agent on the same weekday are
  refused (409).
* Coverage — who is on shift on a date, against the group's minimum
  staffing for that weekday, minus agents on a leave window (the
  pre-existing ``agent_leave`` records from ``capacity``).
* Forecasting — a simple, documented method: the 7-day moving average
  of daily ticket volumes (or all supplied days when fewer), adjusted
  by an optional growth percent, divided by the tickets one agent
  handles per day. No seasonality model, no per-channel split — the
  method and its inputs are returned with every forecast so a
  supervisor can see exactly what it assumed. History can be supplied
  explicitly or derived from bridge inbox events (bridge-wide: inbox
  events carry no group).
* Handovers — a named outgoing owner hands named tickets to a named
  incoming follow-up owner, with acknowledgement by the incoming agent
  and completion by a supervisor. Every step is audited.

What is deliberately NOT built: leave / holiday management beyond the
leave windows ``capacity`` already records. No HR system lives inside
the desk: no leave balances, no holiday calendar, no leave approval
workflow. Priyo's ops team has not asked for it, and a support desk is
the wrong place for it. Leave windows remain what they are — a
capacity input that removes an agent from coverage and routing. This
decision is recorded in ``docs/OPERATIONS.md`` and in the Phase 7
report; if ops asks, the leave workflow is a separate, HR-owned
decision.

Records (all ``workspace_records`` kinds, audited):
* ``workforce_rosters`` — weekly shift pattern per agent.
* ``workforce_coverage_requirements`` — one per group (hash id).
* ``workforce_handovers`` — handover with ticket list and owners.
"""
import hashlib
import math
import secrets
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select

from .db import InboxEvent, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import audit, person, timestamp

router = APIRouter(prefix='/cx/desk/workforce')

FORECAST_METHOD = (
    '7-day moving average of daily ticket volumes (all supplied days when '
    'fewer than 7), adjusted by growth_percent, divided by '
    'tickets_per_agent_per_day. No seasonality model; no per-channel split.'
)


def _parse_hhmm(value: str, field: str) -> time:
    try:
        hour, minute = value.split(':')
        parsed = time(int(hour), int(minute))
    except (ValueError, AttributeError):
        raise HTTPException(422, f'{field} must be HH:MM (24-hour).')
    return parsed


def _shift_minutes(start: str, end: str) -> tuple[int, int]:
    s = _parse_hhmm(start, 'start_time')
    e = _parse_hhmm(end, 'end_time')
    start_min = s.hour * 60 + s.minute
    end_min = e.hour * 60 + e.minute
    if end_min <= start_min:
        raise HTTPException(422, 'Shift end time must be after start time on the same day.')
    return start_min, end_min


def _view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'author_id': row.author_id, **(row.data or {}),
            'created_at': timestamp(row.created_at)}


def _roster_active_on(data: dict, on: date) -> bool:
    """Rotation check: pattern applies on its weekday, in rotation weeks."""
    if data.get('weekday') != on.weekday():
        return False
    rotation_weeks = data.get('rotation_weeks', 1)
    if rotation_weeks <= 1:
        return True
    start = date.fromisoformat(data['rotation_start'])
    weeks = (on - start).days // 7
    return weeks >= 0 and weeks % rotation_weeks == 0


def _agents_on_leave(db, group_id: int, on: date) -> set[int]:
    """Agent ids whose leave window covers ``on`` (Asia/Dhaka date).

    Leave windows are stored as UTC datetimes; the date is interpreted
    in the organisation timezone, matching the roster timezone default.
    """
    from zoneinfo import ZoneInfo

    zone = ZoneInfo('Asia/Dhaka')
    day_start = datetime.combine(on, time.min, tzinfo=zone).astimezone(timezone.utc)
    day_end = datetime.combine(on, time.max, tzinfo=zone).astimezone(timezone.utc)
    on_leave = set()
    leaves = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'agent_leave',
               WorkspaceRecord.group_id == group_id)))
    for leave in leaves:
        data = leave.data or {}
        try:
            start = datetime.fromisoformat(data['starts_at'])
            end = datetime.fromisoformat(data['ends_at'])
        except (KeyError, ValueError):
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if start <= day_end and end >= day_start:
            on_leave.add(data.get('agent_id'))
    return on_leave


# ---------------------------------------------------------------- rosters

class RosterPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    weekday: int = Field(ge=0, le=6, strict=True)  # Monday=0 .. Sunday=6
    start_time: str = Field(min_length=5, max_length=5)
    end_time: str = Field(min_length=5, max_length=5)
    timezone: str = Field(default='Asia/Dhaka', min_length=3, max_length=64)
    rotation_weeks: int = Field(default=1, ge=1, le=12, strict=True)
    rotation_start: str | None = Field(default=None, max_length=10)

    @field_validator('timezone')
    @classmethod
    def timezone_exists(cls, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
        return value

    @model_validator(mode='after')
    def rotation_start_required(self):
        # A field validator cannot do this check: Pydantic skips field
        # validators when the field takes its default, so a missing
        # rotation_start with rotation_weeks > 1 would pass silently.
        if self.rotation_weeks > 1:
            if not self.rotation_start:
                raise ValueError('rotation_start (YYYY-MM-DD) is required when rotation_weeks > 1.')
            try:
                date.fromisoformat(self.rotation_start)
            except ValueError:
                raise ValueError('rotation_start must be YYYY-MM-DD.')
        elif self.rotation_start:
            try:
                date.fromisoformat(self.rotation_start)
            except ValueError:
                raise ValueError('rotation_start must be YYYY-MM-DD.')
        return self


@router.post('/rosters', status_code=201, dependencies=[Depends(mutation)])
def create_roster(payload: RosterPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    person(user, payload.agent_id)
    start_min, end_min = _shift_minutes(payload.start_time, payload.end_time)
    with request.app.state.sessions.begin() as db:
        existing = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'workforce_rosters',
                   WorkspaceRecord.group_id == payload.group_id)))
        for row in existing:
            data = row.data or {}
            if data.get('agent_id') != payload.agent_id or data.get('weekday') != payload.weekday:
                continue
            other_start, other_end = _shift_minutes(data['start_time'], data['end_time'])
            if start_min < other_end and end_min > other_start:
                raise HTTPException(409, 'This agent already has an overlapping shift that weekday.')
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='workforce_rosters',
            group_id=payload.group_id, ticket_id=None, author_id=user.id,
            data={'agent_id': payload.agent_id, 'weekday': payload.weekday,
                  'start_time': payload.start_time, 'end_time': payload.end_time,
                  'timezone': payload.timezone,
                  'rotation_weeks': payload.rotation_weeks,
                  'rotation_start': payload.rotation_start},
        )
        db.add(row)
        db.flush()
        audit(db, row, user, 'workforce.roster_created',
              {'agent_id': payload.agent_id, 'weekday': payload.weekday})
    return _view(row)


@router.get('/rosters')
def list_rosters(request: Request, group_id: int = Query(gt=0),
                 agent_id: int | None = Query(default=None, gt=0),
                 user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'workforce_rosters',
                   WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if agent_id is not None:
        items = [i for i in items if i.get('agent_id') == agent_id]
    return {'items': items}


@router.delete('/rosters/{roster_id}', dependencies=[Depends(mutation)])
def delete_roster(roster_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, roster_id)
        if row is None or row.kind != 'workforce_rosters':
            raise HTTPException(404, 'Roster entry not found.')
        user.group(row.group_id, write=True)
        audit(db, row, user, 'workforce.roster_deleted',
              {'agent_id': (row.data or {}).get('agent_id')})
        db.delete(row)
    return {'deleted': roster_id}


# ------------------------------------------------------- coverage requirements

class CoverageRequirementsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    # weekday (0=Mon .. 6=Sun) -> minimum agents on shift that day.
    requirements: dict[str, int] = Field(min_length=1, max_length=7)

    @field_validator('requirements')
    @classmethod
    def valid_requirements(cls, value):
        for key, minimum in value.items():
            if key not in {str(d) for d in range(7)}:
                raise ValueError('Weekday keys must be 0 (Monday) to 6 (Sunday).')
            if not isinstance(minimum, int) or not 0 <= minimum <= 100:
                raise ValueError('Minimum staffing must be an integer 0-100.')
        return value


@router.put('/coverage-requirements', dependencies=[Depends(mutation)])
def set_coverage_requirements(payload: CoverageRequirementsPayload,
                              request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    cid = hashlib.sha256(f'workforce_coverage:{payload.group_id}'.encode()).hexdigest()[:32]
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, cid)
        data = {'requirements': payload.requirements}
        if row is None:
            row = WorkspaceRecord(id=cid, kind='workforce_coverage_requirements',
                                  group_id=payload.group_id, ticket_id=None,
                                  author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'workforce.coverage_requirements_set', data)
    return {'group_id': payload.group_id, **data}


@router.get('/coverage')
def coverage(request: Request, group_id: int = Query(gt=0),
             on: str = Query(max_length=10), user=Depends(identity)):
    user.group(group_id)
    try:
        day = date.fromisoformat(on)
    except ValueError:
        raise HTTPException(422, 'Use a date as YYYY-MM-DD.')
    with request.app.state.sessions() as db:
        rosters = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'workforce_rosters',
                   WorkspaceRecord.group_id == group_id)))
        req_row = db.get(WorkspaceRecord,
                         hashlib.sha256(f'workforce_coverage:{group_id}'.encode()).hexdigest()[:32])
        on_leave = _agents_on_leave(db, group_id, day)
    required = 1
    if req_row is not None:
        required = (req_row.data or {}).get('requirements', {}).get(str(day.weekday()), 1)
    on_shift = []
    for row in rosters:
        data = row.data or {}
        if not _roster_active_on(data, day):
            continue
        agent_id = data.get('agent_id')
        on_shift.append({'agent_id': agent_id,
                         'start_time': data.get('start_time'),
                         'end_time': data.get('end_time'),
                         'timezone': data.get('timezone', 'Asia/Dhaka'),
                         'on_leave': agent_id in on_leave})
    available = [s for s in on_shift if not s['on_leave']]
    return {'group_id': group_id, 'date': on, 'weekday': day.weekday(),
            'required_minimum': required,
            'on_shift': on_shift,
            'available': len(available),
            'shortfall': max(0, required - len(available)),
            'understaffed': len(available) < required,
            'on_leave_agent_ids': sorted(on_leave)}


# ---------------------------------------------------------------- forecasting

class ForecastHistoryDay(StrictModel):
    date: str = Field(min_length=10, max_length=10)
    tickets: int = Field(ge=0, strict=True)


class ForecastPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    history: list[ForecastHistoryDay] = Field(min_length=3, max_length=90)
    tickets_per_agent_per_day: int = Field(default=8, ge=1, le=200, strict=True)
    growth_percent: float = Field(default=0.0, ge=-90, le=500)


def compute_forecast(history: list[dict], tickets_per_agent_per_day: int,
                     growth_percent: float) -> dict:
    """7-day moving average forecast. Pure function, unit-tested."""
    ordered = sorted(history, key=lambda d: d['date'])
    window = ordered[-7:]
    average = sum(d['tickets'] for d in window) / len(window)
    forecast_tickets = average * (1 + growth_percent / 100)
    return {
        'method': FORECAST_METHOD,
        'history_days_used': len(window),
        'window_dates': [d['date'] for d in window],
        'average_daily_tickets': round(average, 2),
        'forecast_daily_tickets': round(forecast_tickets, 2),
        'required_agents': math.ceil(forecast_tickets / tickets_per_agent_per_day),
        'tickets_per_agent_per_day': tickets_per_agent_per_day,
        'growth_percent': growth_percent,
    }


@router.post('/forecast', dependencies=[Depends(mutation)])
def forecast(payload: ForecastPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    history = []
    seen = set()
    for day in payload.history:
        try:
            date.fromisoformat(day.date)
        except ValueError:
            raise HTTPException(422, 'History dates must be YYYY-MM-DD.')
        if day.date in seen:
            raise HTTPException(422, 'History dates must be unique.')
        seen.add(day.date)
        history.append({'date': day.date, 'tickets': day.tickets})
    result = compute_forecast(history, payload.tickets_per_agent_per_day,
                              payload.growth_percent)
    result['group_id'] = payload.group_id
    return result


@router.get('/forecast-from-events')
def forecast_from_events(request: Request, group_id: int = Query(gt=0),
                         days: int = Query(default=14, ge=3, le=90),
                         tickets_per_agent_per_day: int = Query(default=8, ge=1, le=200),
                         growth_percent: float = Query(default=0.0, ge=-90, le=500),
                         user=Depends(manager)):
    """Forecast from bridge inbox events (received ticket events).

    Bridge-wide: inbox events carry no group, so this counts every
    ticket event the bridge received. Do not read it as a per-group
    forecast; use POST /forecast with per-group history for that.
    """
    user.group(group_id, write=True)
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days)
    with request.app.state.sessions() as db:
        events = list(db.scalars(select(InboxEvent).where(
            InboxEvent.received_at >= datetime.combine(start, time.min, tzinfo=timezone.utc))))
    per_day: dict[str, int] = {}
    for event in events:
        key = event.received_at.astimezone(timezone.utc).date().isoformat()
        per_day[key] = per_day.get(key, 0) + 1
    history = [{'date': (start + timedelta(days=i)).isoformat(),
                'tickets': per_day.get((start + timedelta(days=i)).isoformat(), 0)}
               for i in range(days)]
    if len([h for h in history if h['tickets'] > 0]) < 3:
        raise HTTPException(409, 'Not enough received ticket events to forecast from yet.')
    result = compute_forecast(history, tickets_per_agent_per_day, growth_percent)
    result['group_id'] = group_id
    result['source'] = 'bridge inbox events (bridge-wide, no group split)'
    return result


# ---------------------------------------------------------------- handovers

class HandoverPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    outgoing_agent_id: int = Field(gt=0, strict=True)
    incoming_agent_id: int = Field(gt=0, strict=True)
    ticket_ids: list[int] = Field(min_length=1, max_length=50)
    notes: str = Field(min_length=5, max_length=4000)
    shift_date: str = Field(min_length=10, max_length=10)


@router.post('/handovers', status_code=201, dependencies=[Depends(mutation)])
def create_handover(payload: HandoverPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.outgoing_agent_id == payload.incoming_agent_id:
        raise HTTPException(422, 'Handover owner and follow-up owner must be different agents.')
    try:
        date.fromisoformat(payload.shift_date)
    except ValueError:
        raise HTTPException(422, 'shift_date must be YYYY-MM-DD.')
    person(user, payload.outgoing_agent_id)
    person(user, payload.incoming_agent_id)
    seen = set()
    for ticket_id in payload.ticket_ids:
        if ticket_id in seen:
            raise HTTPException(422, 'Ticket ids must be unique.')
        seen.add(ticket_id)
        if user.ticket(ticket_id).get('group_id') != payload.group_id:
            raise HTTPException(422, f'Ticket {ticket_id} belongs to a different support group.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='workforce_handovers',
        group_id=payload.group_id, ticket_id=None, author_id=user.id,
        data={'outgoing_agent_id': payload.outgoing_agent_id,
              'incoming_agent_id': payload.incoming_agent_id,
              'ticket_ids': list(payload.ticket_ids),
              'notes': payload.notes, 'shift_date': payload.shift_date,
              'status': 'open', 'acknowledged_at': None,
              'completed_at': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'workforce.handover_created',
              {'outgoing': payload.outgoing_agent_id,
               'incoming': payload.incoming_agent_id,
               'tickets': len(payload.ticket_ids)})
    return _view(row)


@router.get('/handovers')
def list_handovers(request: Request, group_id: int = Query(gt=0),
                   status: str | None = Query(default=None, pattern='^(open|acknowledged|complete)$'),
                   user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'workforce_handovers',
                   WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if status:
        items = [i for i in items if i.get('status') == status]
    if not user.manager:
        items = [i for i in items
                 if i.get('outgoing_agent_id') == user.id or i.get('incoming_agent_id') == user.id]
    return {'items': items}


@router.post('/handovers/{handover_id}/acknowledge', dependencies=[Depends(mutation)])
def acknowledge_handover(handover_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, handover_id)
        if row is None or row.kind != 'workforce_handovers':
            raise HTTPException(404, 'Handover not found.')
        user.group(row.group_id)
        data = dict(row.data or {})
        if data.get('incoming_agent_id') != user.id:
            raise HTTPException(403, 'Only the incoming follow-up owner can acknowledge this handover.')
        if data.get('status') != 'open':
            raise HTTPException(409, 'This handover has already been acknowledged.')
        now = utcnow()
        data['status'] = 'acknowledged'
        data['acknowledged_at'] = timestamp(now).isoformat()
        row.data = data
        row.updated_at = now
        row.version += 1
        audit(db, row, user, 'workforce.handover_acknowledged', {})
    return _view(row)


@router.post('/handovers/{handover_id}/complete', dependencies=[Depends(mutation)])
def complete_handover(handover_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, handover_id)
        if row is None or row.kind != 'workforce_handovers':
            raise HTTPException(404, 'Handover not found.')
        user.group(row.group_id, write=True)
        data = dict(row.data or {})
        if data.get('status') == 'complete':
            raise HTTPException(409, 'This handover is already complete.')
        now = utcnow()
        data['status'] = 'complete'
        data['completed_at'] = timestamp(now).isoformat()
        row.data = data
        row.updated_at = now
        row.version += 1
        audit(db, row, user, 'workforce.handover_completed', {})
    return _view(row)
