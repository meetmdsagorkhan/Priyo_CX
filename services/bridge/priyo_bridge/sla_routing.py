"""Department SLA policies, business-hours SLA clocks, holidays,
skill/capacity routing with fallback queues, and routing audit.

Phase 5. See ``sla_clocks.py`` for the pure calendar/clock logic and
``approval_gates.py`` for approval enforcement on transitions.

SLA clocks
----------
Elapsed time is *business* minutes (Asia/Dhaka, Sunday–Thursday
09:00–18:00 by default, department holidays excluded), not wall-clock
minutes. Three clocks run on ONE policy — first response, update
(next response) and resolution — mirroring ONE native Zammad SLA,
which the current admin docs allow to carry all three timers
("It is up to you if you set one, two or all three times",
https://admin-docs.zammad.org/en/latest/manage/slas.html). The
recorded gap claiming otherwise is resolved by that evidence; see
``sla_clocks.py`` and REQUIREMENTS.json CX-02-011. Live confirmation
against native 7.3.0 is deferred to the CI native probe.

Pause rules: a clock does not tick while the ticket sits in a pausing
state (native default: pending reminder, pending close, closed) — the
freeze starts at the ticket's last update — plus any explicit stored
pause windows for the ticket.

Routing
-------
Rules match by keyword/priority as before. ``mode`` selects how the
assignee is chosen:

* ``direct`` — the rule's fixed ``target_owner_id`` (as before).
* ``skill`` / ``least_busy`` — among capacity profiles for the
  department that have every required skill, are available, are not
  on leave and are under their open-ticket cap; least-busy wins
  (skill mode also prefers least-busy among the skilled).
* ``round_robin`` — the same candidate pool, in deterministic
  agent-id order, advancing a version-guarded counter.

Fallback: when no candidate is available, the rule's
``fallback_owner_id`` is used if set; otherwise the ticket is left
where it is and the response reports ``fallback: true`` with queue
``unassigned`` — the ticket stays visible in the unassigned queue
instead of being forced onto an overloaded or absent agent.

Concurrent-allocation safety: routing for one ticket is serialised
by the Increment 1 per-ticket lock (process-local lock plus the
PostgreSQL advisory lock for replicas sharing a database), and an
allocation is idempotent per ticket state — a second call that finds
an allocation already recorded for the ticket's current
``updated_at`` returns it without a second native PUT. Two
concurrent allocations therefore cannot assign the same ticket
twice. This does not protect against a direct Zammad write or a
bridge replica that does not share this database (same honest scope
as Increment 1).

Auditability: no routing action executes without an audit record.
Every assignment/fallback writes a ``routing_allocations`` record
plus a ``workspace_audit`` row (``routing.assigned`` /
``routing.fallback`` / ``routing.failed``). SLA-policy and routing-
rule creation are audited the same way; deletions leave a tombstone
record with the deleted snapshot plus an audit row, because the
deleted record itself cannot carry the audit.
"""
import hashlib
import secrets
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked, queue_parameters, result, ticket_articles
from .native import identity, manager, mutation
from .sla_clocks import (
    DEFAULT_PAUSE_STATES, BusinessCalendar, add_business_minutes,
    business_minutes_between, clock_status, current_pause_window,
    evaluate_update_clock,
)
from .ticket_conflicts import acquire_bridge_lock, ticket_write_lock
from .workspace import audit as record_audit, person, timestamp

router = APIRouter(prefix='/cx/desk')

UPDATE_MODES = ('between_agent_updates', 'for_agent_to_respond')
ROUTING_MODES = ('direct', 'skill', 'least_busy', 'round_robin')


def _parse_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else None


def _load_holidays(db, group_id):
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'sla_holidays',
        WorkspaceRecord.group_id == group_id)))
    days = set()
    for row in rows:
        try:
            days.add(date.fromisoformat(str((row.data or {}).get('date'))))
        except ValueError:
            continue
    return days


def _policy_calendar(policy_data, holidays):
    # Consolidation fix (was inc-24's known follow-up): explicit None
    # checks, not `or` fallbacks — a start hour of 0 is a real all-day
    # start, and `0 or 9` silently evaluated it as 09:00. End hour 24
    # is passed through as-is; BusinessCalendar already ends it at
    # next-day midnight (inc-24 fix in sla_clocks.py) instead of
    # calling time(24).
    start_hour = policy_data.get('business_start_hour')
    end_hour = policy_data.get('business_end_hour')
    return BusinessCalendar(
        timezone_name=policy_data.get('timezone') or 'Asia/Dhaka',
        business_days=policy_data.get('business_days') or [6, 0, 1, 2, 3],
        start_hour=9 if start_hour is None else start_hour,
        end_hour=18 if end_hour is None else end_hour,
        holidays=holidays)


def _load_pause_windows(db, ticket_id):
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'sla_pause_windows',
        WorkspaceRecord.ticket_id == ticket_id)))
    windows = []
    for row in rows:
        data = row.data or {}
        start = _parse_utc(data.get('starts_at'))
        end = _parse_utc(data.get('ends_at'))
        if start is not None and end is not None and end > start:
            windows.append((start, end))
    return windows


def _load_pause_windows_for(db, ticket_ids):
    """Stored pause windows for several tickets, grouped by ticket id.

    Increment 28: the SLA sweep loads every ticket's windows in one
    query instead of one query per ticket.
    """
    if not ticket_ids:
        return {}
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'sla_pause_windows',
        WorkspaceRecord.ticket_id.in_(list(ticket_ids)))))
    grouped = {}
    for row in rows:
        data = row.data or {}
        start = _parse_utc(data.get('starts_at'))
        end = _parse_utc(data.get('ends_at'))
        if start is not None and end is not None and end > start:
            grouped.setdefault(row.ticket_id, []).append((start, end))
    return grouped


def _policy_for(policies, priority_id):
    """The policy for a ticket: priority-specific first, then the
    department default (no priority). Increment 28: shared by the
    on-read endpoint and the enforcement sweep."""
    policy = next((p for p in policies if p.data.get('priority_id') == priority_id), None)
    if policy is None:
        policy = next((p for p in policies if p.data.get('priority_id') is None), None)
    return policy


def compute_ticket_sla(*, policy, holidays, pause_windows, ticket, articles, now):
    """Evaluate one ticket's SLA clocks. Pure computation: no database
    and no native calls — the caller loads the policy, holidays,
    pause windows and articles first.

    Increment 28: extracted unchanged from the ``GET /tickets/{id}/sla``
    endpoint so the enforcement sweep evaluates exactly the same
    clocks the agent sees on read. ``now`` is an explicit parameter
    (tests pass a fixed instant); callers must pass an aware instant
    — see ``workspace.timestamp()`` for the SQLite naive/aware trap.
    Returns the same shape as the endpoint: ``{'policy': None}`` when
    no policy applies, otherwise the three clocks plus the escalation
    flag (a flag only — enforcement lives in ``sla_enforcement``).
    """
    if policy is None:
        return {'policy': None}
    data = policy.data
    calendar = _policy_calendar(data, holidays)
    created_dt = _parse_utc(ticket.get('created_at')) or now
    parsed_articles = []
    for article in articles:
        created = _parse_utc(article.get('created_at'))
        if created is None:
            continue
        parsed_articles.append((created, article))
    first_agent = next(
        (created for created, a in parsed_articles
         if a.get('internal') is False and a.get('sender') == 'Agent'),
        None)
    last_agent = next(
        (created for created, a in reversed(parsed_articles)
         if a.get('internal') is False and a.get('sender') == 'Agent'),
        None)
    last_customer = next(
        (created for created, a in reversed(parsed_articles)
         if a.get('internal') is False and a.get('sender') == 'Customer'),
        None)
    updated_dt = _parse_utc(ticket.get('updated_at')) or now
    pause_states = data.get('pause_states') or list(DEFAULT_PAUSE_STATES)
    is_closed = ticket.get('state') == 'closed'

    warn_pct = data.get('warn_percent', 80)
    fr_target = data['first_response_minutes']
    fr_end = first_agent or now
    fr_pauses = list(pause_windows) + current_pause_window(
        ticket.get('state'), updated_dt, fr_end, pause_states)
    fr_elapsed = business_minutes_between(created_dt, fr_end, calendar, fr_pauses)
    fr_deadline = add_business_minutes(created_dt, fr_target, calendar, fr_pauses)

    res_target = data['resolution_minutes']
    res_end = updated_dt if is_closed else now
    res_pauses = list(pause_windows) + current_pause_window(
        ticket.get('state'), updated_dt, res_end, pause_states)
    res_elapsed = business_minutes_between(created_dt, res_end, calendar, res_pauses)
    res_deadline = add_business_minutes(created_dt, res_target, calendar, res_pauses)

    update_block = None
    if data.get('update_minutes') is not None:
        update_end = updated_dt if is_closed else now
        update_pauses = list(pause_windows) + current_pause_window(
            ticket.get('state'), updated_dt, update_end, pause_states)
        update_block = evaluate_update_clock(
            created=created_dt, now=update_end, last_agent=last_agent,
            last_customer=last_customer, target_minutes=data['update_minutes'],
            mode=data.get('update_mode') or 'between_agent_updates',
            warn_percent=warn_pct, calendar=calendar, pauses=update_pauses)
        update_block['mode'] = data.get('update_mode') or 'between_agent_updates'

    statuses = [clock_status(fr_elapsed, fr_target, warn_pct, first_agent is not None),
                clock_status(res_elapsed, res_target, warn_pct, is_closed)]
    if update_block is not None and update_block['status'] != 'waiting_customer':
        statuses.append(update_block['status'])
    breached = 'breached' in statuses
    # One indicator for lists/badges (Wave 3): breached > at-risk > on-track (met when done in time).
    if breached:
        indicator = 'breached'
    elif 'near_breach' in statuses:
        indicator = 'at-risk'
    elif statuses and all(status == 'met' for status in statuses):
        indicator = 'met'
    else:
        indicator = 'on-track'

    timers = ['first_response', 'solution']
    if data.get('update_minutes') is not None:
        timers.insert(1, 'update')
    return {
        'policy': {
            'id': policy.id,
            'name': data['name'],
            'first_response': {
                'target_minutes': fr_target,
                'elapsed_minutes': fr_elapsed,
                'status': statuses[0], 'indicator': {'near_breach': 'at-risk', 'on_track': 'on-track'}.get(statuses[0], statuses[0]),
                'deadline': fr_deadline.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
            },
            'update': update_block,
            'resolution': {
                'target_minutes': res_target,
                'elapsed_minutes': res_elapsed,
                'status': statuses[1], 'indicator': {'near_breach': 'at-risk', 'on_track': 'on-track'}.get(statuses[1], statuses[1]),
                'deadline': res_deadline.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
            },
            'calendar': {
                'timezone': calendar.timezone_name,
                'business_days': sorted(calendar.business_days),
                'business_hours': f'{calendar.start_hour:02d}:00-{calendar.end_hour:02d}:00',
                'holidays': sorted(d.isoformat() for d in calendar.holidays),
                'pause_states': pause_states,
            },
            # One native SLA carries all three timers; see module docstring.
            'native_mirror': {
                'native_sla': 'single',
                'timers': timers,
                'note': 'Mirror this policy to one Priyo Helpdesk SLA with the same timers and calendar.',
            },
            # Escalation is a flag, not an executed action: Phase 5 does
            # not automatically reassign or move a breached ticket.
            # Increment 28 records that flag as an sla_escalations row
            # (see sla_enforcement); this on-read shape is unchanged.
            'indicator': indicator,
            'escalation': {
                'breached': breached,
                'due': breached,
                'action': 'escalate_to_supervisor' if breached else None,
                'note': 'Flagged for supervisor review; no automatic reassignment in Phase 5.',
            },
        }
    }
    """Audit trail for a deleted policy/rule: the deleted row cannot
    carry its own audit row, so a tombstone record does."""
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='policy_deletions',
        group_id=snapshot.get('group_id') or 0, ticket_id=None,
        author_id=user.id,
        data={'deleted_kind': kind, 'snapshot': snapshot})
    db.add(row)
    db.flush()
    record_audit(db, row, user, kind + '.deleted', {'name': snapshot.get('name')})
    return row


class SlaPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    first_response_minutes: int = Field(ge=5, le=10080, strict=True)
    resolution_minutes: int = Field(ge=15, le=43200, strict=True)
    warn_percent: int = Field(default=80, ge=50, le=99, strict=True)
    # Phase 5: the update (next-response) clock. One policy carries
    # all three timers; see the module docstring for the native evidence.
    update_minutes: int | None = Field(default=None, ge=5, le=43200, strict=True)
    update_mode: str = Field(default='between_agent_updates')
    timezone: str = Field(default='Asia/Dhaka', min_length=1, max_length=60)
    business_days: list[int] = Field(default_factory=lambda: [6, 0, 1, 2, 3])
    business_start_hour: int = Field(default=9, ge=0, le=23, strict=True)
    business_end_hour: int = Field(default=18, ge=1, le=24, strict=True)
    pause_states: list[str] = Field(default_factory=lambda: list(DEFAULT_PAUSE_STATES))

    @model_validator(mode='after')
    def valid_clocks(self):
        if self.update_mode not in UPDATE_MODES:
            raise ValueError('update_mode must be between_agent_updates or for_agent_to_respond.')
        if self.resolution_minutes < self.first_response_minutes:
            raise ValueError('Resolution target must be at least as long as first-response target.')
        if self.update_minutes is not None and self.update_minutes > self.resolution_minutes:
            raise ValueError('Update target must not exceed the resolution target.')
        if not self.business_days or any(d < 0 or d > 6 for d in self.business_days):
            raise ValueError('business_days must be weekday numbers 0-6.')
        if self.business_end_hour <= self.business_start_hour:
            raise ValueError('Business end hour must be after start hour.')
        try:
            BusinessCalendar(timezone_name=self.timezone)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return self


class SlaHolidayPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    date: str = Field(min_length=10, max_length=10)
    name: str = Field(min_length=2, max_length=120)

    @model_validator(mode='after')
    def valid_date(self):
        try:
            parsed = date.fromisoformat(self.date)
        except ValueError as exc:
            raise ValueError('date must be YYYY-MM-DD.') from exc
        if parsed.isoformat() != self.date:
            raise ValueError('date must be YYYY-MM-DD.')
        return self


class RoutingRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    keyword: str = Field(default='', max_length=120)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    target_owner_id: int | None = Field(default=None, gt=0, strict=True)
    set_priority_id: int | None = Field(default=None, gt=0, strict=True)
    active: bool = True
    # Phase 5: skill/capacity/availability routing (ZD-021).
    mode: str = Field(default='direct')
    required_skills: list[str] = Field(default_factory=list, max_length=20)
    fallback_owner_id: int | None = Field(default=None, gt=0, strict=True)
    fallback_queue: bool = True

    @model_validator(mode='after')
    def valid_routing(self):
        if self.mode not in ROUTING_MODES:
            raise ValueError('mode must be direct, skill, least_busy or round_robin.')
        if self.mode == 'direct':
            if self.required_skills:
                raise ValueError('required_skills only applies to skill/capacity routing modes.')
            if self.target_owner_id is None and self.set_priority_id is None:
                raise ValueError('Specify a target assignee or priority to apply.')
        else:
            if self.target_owner_id is not None:
                raise ValueError('Skill/capacity routing chooses the assignee; do not set target_owner_id.')
        if self.fallback_owner_id is not None and self.fallback_owner_id == self.target_owner_id:
            raise ValueError('Fallback assignee must differ from the direct target.')
        return self


# Priyo SLA model (first response / resolution): Urgent 15m/6h,
# High 30m/12h, Normal 1h/24h, Low 2h/48h. Priority 4 (Urgent) is
# seeded ahead of the priority landing so its clock works the day it does.
DEFAULT_SLA_POLICIES = [
    {'name': 'Urgent — Priyo default', 'priority_id': 4,
     'first_response_minutes': 15, 'resolution_minutes': 360},
    {'name': 'High — Priyo default', 'priority_id': 3,
     'first_response_minutes': 30, 'resolution_minutes': 720},
    {'name': 'Normal — Priyo default', 'priority_id': 2,
     'first_response_minutes': 60, 'resolution_minutes': 1440},
    {'name': 'Low — Priyo default', 'priority_id': 1,
     'first_response_minutes': 120, 'resolution_minutes': 2880},
]


def ensure_default_sla_policies(db, group_ids):
    """Seed the Priyo defaults once per department with no policy yet.

    A marker record makes this once-only: deleting every policy later
    does not resurrect them. Departments that already have policies are
    marked seeded and left alone. Returns how many policies were added.
    """
    added = 0
    for group_id in group_ids:
        if not isinstance(group_id, int) or group_id <= 0:
            continue
        marker_id = f'sla-defaults-seeded-{group_id}'
        if db.get(WorkspaceRecord, marker_id) is not None:
            continue
        existing = db.scalars(select(WorkspaceRecord.id).where(
            WorkspaceRecord.kind == 'sla_policies',
            WorkspaceRecord.group_id == group_id).limit(1)).first()
        db.add(WorkspaceRecord(id=marker_id, kind='sla_defaults_seeded',
                               group_id=group_id, ticket_id=None, author_id=1,
                               data={'seeded': existing is None}))
        if existing is not None:
            continue
        for policy in DEFAULT_SLA_POLICIES:
            db.add(WorkspaceRecord(
                id=f"default-sla-{group_id}-{policy['priority_id']}",
                kind='sla_policies', group_id=group_id, ticket_id=None, author_id=1,
                data={**policy, 'warn_percent': 80, 'update_minutes': None,
                      'update_mode': 'between_agent_updates', 'timezone': 'Asia/Dhaka',
                      'business_days': [6, 0, 1, 2, 3], 'business_start_hour': 9,
                      'business_end_hour': 18, 'pause_states': list(DEFAULT_PAUSE_STATES),
                      'default': True}))
            added += 1
    db.flush()
    return added


@router.get('/sla-policies')
def list_sla_policies(request: Request, group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if group_id is not None:
        user.group(group_id)
        allowed = {group_id}
    else:
        allowed = readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions.begin() as db:
        ensure_default_sla_policies(db, sorted(allowed))
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_policies', WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        items = [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]
    return {'items': items}


@router.post('/sla-policies', status_code=201, dependencies=[Depends(mutation)])
def create_sla_policy(payload: SlaPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='sla_policies',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        record_audit(db, row, user, 'sla_policy.created', {'name': payload.name})
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


def _tombstone(db, user, kind, snapshot):
    """Audit trail for a deleted SLA policy, holiday or routing rule.

    Mirrors the ``_tombstone`` helpers in ``automation.py`` and
    ``contracts.py`` (inc-22 pattern). The audit log's ``record_id``
    is a foreign key to ``workspace_records``: audit rows written for
    the deleted record would block its deletion, so they are
    re-pointed at the tombstone, which carries the deleted record's
    snapshot. The chain hash lives inside each row's ``detail`` and
    is untouched, and verification only follows the stored ``prev``
    linkage, so the chain still verifies.

    This function was missing entirely, so every delete in this
    module raised ``NameError`` (500). Defining it with the re-point
    also fixes the latent FK failure the sibling modules note
    (deleting an audited policy returning 503).
    """
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='policy_deletions',
        group_id=snapshot.get('group_id') or 0, ticket_id=None,
        author_id=user.id,
        data={'deleted_kind': kind, 'snapshot': snapshot})
    db.add(row)
    db.flush()
    db.execute(update(WorkspaceAudit).where(
        WorkspaceAudit.record_id == snapshot.get('id')).values(record_id=row.id))
    record_audit(db, row, user, kind + '.deleted', {'name': snapshot.get('name')})
    return row


@router.post('/sla-policies/{policy_id}/delete', dependencies=[Depends(mutation)])
def delete_sla_policy(policy_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, policy_id)
        if row is None or row.kind != 'sla_policies':
            raise HTTPException(404, 'SLA policy not found.')
        user.group(row.group_id, write=True)
        snapshot = {'id': row.id, 'group_id': row.group_id, **row.data}
        _tombstone(db, user, 'sla_policy', snapshot)
        db.delete(row)
    return {'status': 'deleted'}


@router.get('/sla-holidays')
def list_sla_holidays(request: Request, group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    allowed = {group_id} if group_id is not None and user.group(group_id) else readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_holidays', WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc())))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/sla-holidays', status_code=201, dependencies=[Depends(mutation)])
def create_sla_holiday(payload: SlaHolidayPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        existing = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'sla_holidays',
            WorkspaceRecord.group_id == payload.group_id)))
        if any((r.data or {}).get('date') == payload.date for r in existing):
            raise HTTPException(409, 'That date is already a holiday for this department.')
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='sla_holidays',
            group_id=payload.group_id, ticket_id=None, author_id=user.id,
            data={'date': payload.date, 'name': payload.name})
        db.add(row)
        db.flush()
        record_audit(db, row, user, 'sla_holiday.created', {'date': payload.date, 'name': payload.name})
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/sla-holidays/{holiday_id}/delete', dependencies=[Depends(mutation)])
def delete_sla_holiday(holiday_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, holiday_id)
        if row is None or row.kind != 'sla_holidays':
            raise HTTPException(404, 'SLA holiday not found.')
        user.group(row.group_id, write=True)
        _tombstone(db, user, 'sla_holiday', {'id': row.id, 'group_id': row.group_id, **row.data})
        db.delete(row)
    return {'status': 'deleted'}


@router.get('/tickets/{id}/sla')
def ticket_sla(id: int, request: Request, user=Depends(identity)):
    ticket = checked(user, id)
    group_id = ticket.get('group_id')
    with request.app.state.sessions.begin() as db:
        ensure_default_sla_policies(db, [group_id])
        policies = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_policies', WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        holidays = _load_holidays(db, group_id)
        stored_pauses = _load_pause_windows(db, id)
    policy = _policy_for(policies, ticket.get('priority_id'))
    if policy is None:
        return {'policy': None}
    articles = ticket_articles(user, id)
    return compute_ticket_sla(
        policy=policy, holidays=holidays, pause_windows=stored_pauses,
        ticket=ticket, articles=articles, now=utcnow())


@router.get('/routing-rules')
def list_routing_rules(request: Request, group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    allowed = {group_id} if group_id is not None and (user.group(group_id) or True) else readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'routing_rules', WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/routing-rules', status_code=201, dependencies=[Depends(mutation)])
def create_routing_rule(payload: RoutingRulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.target_owner_id and payload.target_owner_id != 1:
        person(user, payload.target_owner_id)
    if payload.fallback_owner_id and payload.fallback_owner_id != 1:
        person(user, payload.fallback_owner_id)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='routing_rules',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        record_audit(db, row, user, 'routing_rule.created', {'name': payload.name, 'mode': payload.mode})
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/routing-rules/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_routing_rule(rule_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, rule_id)
        if row is None or row.kind != 'routing_rules':
            raise HTTPException(404, 'Routing rule not found.')
        user.group(row.group_id, write=True)
        _tombstone(db, user, 'routing_rule', {'id': row.id, 'group_id': row.group_id, **row.data})
        db.delete(row)
    return {'status': 'deleted'}


def _matching_rule(rules, ticket):
    title = (ticket.get('title') or '').casefold()
    for rule in rules:
        data = rule.data
        if not data.get('active', True):
            continue
        kw = (data.get('keyword') or '').strip().casefold()
        if kw and kw not in title:
            continue
        if data.get('priority_id') is not None and data['priority_id'] != ticket.get('priority_id'):
            continue
        return rule
    return None


def _load_rules(db, group_id):
    return list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'routing_rules', WorkspaceRecord.group_id == group_id)
        .order_by(WorkspaceRecord.created_at.asc())))


def _eligible_owners(user, group_id):
    meta = result(user.client.get('/api/v1/ticket_overview'))
    try:
        eligible = meta['form_meta']['dependencies']['group_id'][str(group_id)]['owner_id']
        if not isinstance(eligible, list):
            raise ValueError('Invalid native owner metadata')
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, 'Could not verify department assignees.') from None
    return eligible


def _open_counts(user, group_id):
    params = queue_parameters(user, view='open', group_id=group_id) or {}
    params['per_page'] = 100
    open_tickets = result(user.client.get('/api/v1/tickets/search', params=params))
    counts: dict[int, int] = {}
    if isinstance(open_tickets, list):
        for t in open_tickets:
            oid = t.get('owner_id')
            if isinstance(oid, int) and oid > 1:
                counts[oid] = counts.get(oid, 0) + 1
    return counts


def _routing_candidates(db, user, group_id, required_skills, mode=None):
    """Capacity profiles that can take a ticket now.

    Skill match (every required skill), availability flag, not on
    leave right now, and under the open-ticket cap. Sorted by agent
    id so round-robin order is deterministic.
    """
    now = utcnow()
    capacities = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'agent_capacity', WorkspaceRecord.group_id == group_id)))
    leaves = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'agent_leave', WorkspaceRecord.group_id == group_id)))
    on_leave = set()
    for leave in leaves:
        data = leave.data or {}
        try:
            start = datetime.fromisoformat(data['starts_at'])
            end = datetime.fromisoformat(data['ends_at'])
        except (KeyError, ValueError):
            continue
        if start <= now <= end:
            on_leave.add(data['agent_id'])
    from .agent_status import not_available  # round 2.7: status, when the switch is on
    on_leave |= not_available(db)
    counts = _open_counts(user, group_id)
    required = {s.strip().casefold() for s in (required_skills or []) if s.strip()}
    candidates = []
    if mode == 'round_robin' and not required:
        # Round robin over everyone who can own tickets in the department;
        # a capacity profile, when one exists, still caps / excludes its agent.
        profiles = {(c.data or {}).get('agent_id'): (c.data or {}) for c in capacities}
        for aid in _eligible_owners(user, group_id):
            if not isinstance(aid, int) or aid <= 1 or aid in on_leave:
                continue
            profile = profiles.get(aid) or {}
            if not profile.get('available_for_routing', True):
                continue
            cap = profile.get('max_open_tickets')
            if isinstance(cap, int) and counts.get(aid, 0) >= cap:
                continue
            candidates.append({'agent_id': aid, 'open_tickets': counts.get(aid, 0)})
        candidates.sort(key=lambda c: c['agent_id'])
        return candidates
    for cap in capacities:
        data = cap.data or {}
        aid = data.get('agent_id')
        if not isinstance(aid, int) or aid <= 1:
            continue
        if not data.get('available_for_routing', True) or aid in on_leave:
            continue
        skills = {s.strip().casefold() for s in (data.get('skills') or []) if isinstance(s, str)}
        if required and not required.issubset(skills):
            continue
        open_tickets = counts.get(aid, 0)
        if open_tickets >= data.get('max_open_tickets', 0):
            continue
        candidates.append({'agent_id': aid, 'open_tickets': open_tickets})
    candidates.sort(key=lambda c: c['agent_id'])
    return candidates


def _counter_id(group_id, rule_id):
    return hashlib.sha256(f'routing-counter:{group_id}:{rule_id}'.encode()).hexdigest()[:32]


def _advance_round_robin(db, group_id, rule_id, candidate_count):
    """Return the round-robin index to use, advancing the counter.

    Version-guarded update with a retry loop, so two concurrent
    allocations for different tickets in the same group/rule cannot
    take the same slot. The caller holds the per-ticket lock; this
    guards the shared counter itself.
    """
    counter_id = _counter_id(group_id, rule_id)
    for _ in range(5):
        row = db.get(WorkspaceRecord, counter_id)
        if row is None:
            row = WorkspaceRecord(
                id=counter_id, kind='routing_counters', group_id=group_id,
                ticket_id=None, author_id=0, data={'next_index': 0})
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            except IntegrityError:
                row = db.get(WorkspaceRecord, counter_id)
                if row is None:
                    raise
        index = (row.data or {}).get('next_index', 0) % candidate_count
        claimed = db.execute(update(WorkspaceRecord).where(
            WorkspaceRecord.id == counter_id,
            WorkspaceRecord.version == row.version,
        ).values(data={'next_index': (row.data or {}).get('next_index', 0) + 1},
                 version=WorkspaceRecord.version + 1,
                 updated_at=utcnow()).execution_options(synchronize_session=False))
        if claimed.rowcount == 1:
            return index
    raise HTTPException(409, 'Routing counter changed while allocating. Retry the routing request.')


def _create_allocation(db, user, *, ticket_id, group_id, rule, mode,
                       outcome, owner_id, ticket_updated_at, reason=None,
                       trigger='manual'):
    """One allocation record. ``trigger`` names what caused the routing
    (Increment 28): ``manual`` (the endpoint), ``created`` / ``updated``
    (the ticket-event hooks in ``auto_routing``), ``sweep`` (the
    routing sweep), or ``webhook`` (reserved for inc-25's event hook).
    """
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='routing_allocations',
        group_id=group_id, ticket_id=ticket_id, author_id=user.id,
        data={'rule_id': rule.id if rule is not None else None,
              'rule_name': rule.data.get('name') if rule is not None else None,
              'mode': mode, 'outcome': outcome, 'owner_id': owner_id,
              'ticket_updated_at': ticket_updated_at, 'reason': reason,
              'trigger': trigger})
    db.add(row)
    db.flush()
    return row


def _audit_allocation(db, row, user, action, detail):
    record_audit(db, row, user, action, detail)


def _find_allocation(db, ticket_id, rule_id, ticket_updated_at, outcomes=('assigned', 'fallback_owner')):
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'routing_allocations',
               WorkspaceRecord.ticket_id == ticket_id)
        .order_by(WorkspaceRecord.created_at.desc())))
    for row in rows:
        data = row.data or {}
        if (data.get('rule_id') == rule_id
                and data.get('ticket_updated_at') == ticket_updated_at
                and data.get('outcome') in outcomes):
            return row
    return None


@router.post('/tickets/{id}/auto-route', dependencies=[Depends(mutation)])
def auto_route_ticket(id: int, request: Request, user=Depends(identity)):
    ticket = checked(user, id, True)
    group_id = ticket.get('group_id')
    with request.app.state.sessions() as db:
        rules = _load_rules(db, group_id)
    matched = _matching_rule(rules, ticket)
    if matched is None:
        return {'matched': None, 'applied': False}

    updates = {}
    if matched.data.get('set_priority_id') is not None:
        updates['priority_id'] = matched.data['set_priority_id']
    target_owner = matched.data.get('target_owner_id')
    if target_owner is not None:
        if target_owner != 1:
            eligible = _eligible_owners(user, group_id)
            if target_owner not in eligible:
                raise HTTPException(422, 'The routed assignee does not have full access to this department.')
        updates['owner_id'] = target_owner
    if updates:
        result(user.client.put(f'/api/v1/tickets/{id}', params={'expand': 'true'}, json=updates))
        after = user.fresh_ticket(id)
        with request.app.state.sessions.begin() as db:
            allocation = _create_allocation(
                db, user, ticket_id=id, group_id=group_id, rule=matched,
                mode=matched.data.get('mode') or 'direct', outcome='assigned',
                owner_id=updates.get('owner_id'),
                ticket_updated_at=after.get('updated_at'))
            _audit_allocation(db, allocation, user, 'routing.assigned',
                              {'rule_id': matched.id, 'updates': updates})
        return {'matched': matched.data['name'], 'applied': True, 'updates': updates,
                'allocation_id': allocation.id}
    return {'matched': matched.data['name'], 'applied': False, 'updates': updates}


def route_ticket_for(sessions, user, ticket_id, *, trigger='manual'):
    """Skill/capacity/availability routing for one ticket (ZD-021).

    Increment 28: extracted unchanged from the ``POST
    /tickets/{id}/route`` endpoint so the automatic paths
    (``auto_routing.maybe_auto_route`` on ticket events, the routing
    sweep, and inc-25's event hook) run exactly the same routing as
    the manual invoke — same candidate pool, same idempotency, same
    audit rows. ``trigger`` is recorded on the allocation (see
    ``_create_allocation``). Raises the same HTTPExceptions the
    endpoint raised; callers that must not fail a ticket operation
    use ``auto_routing.maybe_auto_route`` instead of calling this
    directly.
    """
    ticket = checked(user, ticket_id, True)
    group_id = ticket.get('group_id')
    with sessions() as db:
        rules = _load_rules(db, group_id)
    matched = _matching_rule(rules, ticket)
    if matched is None:
        return {'matched': None, 'applied': False, 'fallback': False}
    rule_data = matched.data
    mode = rule_data.get('mode') or 'direct'

    with ticket_write_lock(ticket_id):
        # Explicit commits (not sessions.begin): SQLite commits the pending
        # allocation before the native PUT below; PostgreSQL's advisory lock
        # is transaction-scoped and spans until the final commit.
        with sessions() as db:
            acquire_bridge_lock(db, ticket_id)
            fresh = user.fresh_ticket(ticket_id)
            user.group(fresh['group_id'], True)
            existing = _find_allocation(
                db, ticket_id, matched.id, fresh.get('updated_at'))
            if existing is not None:
                # Idempotent replay: this ticket state was already
                # routed by this rule. No second native PUT.
                return {'matched': rule_data['name'], 'applied': True,
                        'duplicate': True, 'fallback': False,
                        'owner_id': (existing.data or {}).get('owner_id'),
                        'allocation_id': existing.id}

            updates: dict = {}
            if rule_data.get('set_priority_id') is not None:
                updates['priority_id'] = rule_data['set_priority_id']
            outcome = 'assigned'
            owner_id = None
            reason = None

            if mode == 'direct':
                target_owner = rule_data.get('target_owner_id')
                if target_owner is not None:
                    if target_owner != 1:
                        eligible = _eligible_owners(user, group_id)
                        if target_owner not in eligible:
                            raise HTTPException(422, 'The routed assignee does not have full access to this department.')
                    owner_id = target_owner
                    updates['owner_id'] = target_owner
            else:
                candidates = _routing_candidates(
                    db, user, group_id, rule_data.get('required_skills') or [], mode=mode)
                if candidates:
                    if mode == 'round_robin':
                        index = _advance_round_robin(db, group_id, matched.id, len(candidates))
                        chosen = candidates[index]
                    else:  # skill / least_busy: least open tickets, then lowest agent id
                        chosen = min(candidates, key=lambda c: (c['open_tickets'], c['agent_id']))
                    owner_id = chosen['agent_id']
                    eligible = _eligible_owners(user, group_id)
                    if owner_id not in eligible:
                        raise HTTPException(422, 'The routed assignee does not have full access to this department.')
                    updates['owner_id'] = owner_id
                elif rule_data.get('fallback_owner_id') is not None:
                    fallback = rule_data['fallback_owner_id']
                    if fallback != 1:
                        eligible = _eligible_owners(user, group_id)
                        if fallback not in eligible:
                            raise HTTPException(422, 'The fallback assignee does not have full access to this department.')
                    owner_id = fallback
                    updates['owner_id'] = fallback
                    outcome = 'fallback_owner'
                    reason = 'no_available_agent'
                else:
                    # Fallback queue: no native change. The ticket
                    # stays visible in the unassigned queue. The sweep
                    # retries it every tick in case an agent frees up;
                    # the same rule on the same ticket state is already
                    # recorded, so reuse that row instead of adding a
                    # row and an audit entry per tick.
                    allocation = _find_allocation(
                        db, ticket_id, matched.id, fresh.get('updated_at'),
                        outcomes=('fallback_queued',))
                    if allocation is None:
                        allocation = _create_allocation(
                            db, user, ticket_id=ticket_id, group_id=group_id, rule=matched,
                            mode=mode, outcome='fallback_queued', owner_id=None,
                            ticket_updated_at=fresh.get('updated_at'),
                            reason='no_available_agent', trigger=trigger)
                        _audit_allocation(db, allocation, user, 'routing.fallback',
                                          {'rule_id': matched.id, 'reason': 'no_available_agent'})
                    allocation_id = allocation.id
                    db.commit()
                    return {'matched': rule_data['name'], 'applied': False,
                            'fallback': True, 'queue': 'unassigned',
                            'reason': 'no_available_agent',
                            'allocation_id': allocation_id}

            if not updates:
                return {'matched': rule_data['name'], 'applied': False, 'fallback': False}

            allocation = _create_allocation(
                db, user, ticket_id=ticket_id, group_id=group_id, rule=matched,
                mode=mode, outcome='pending', owner_id=owner_id,
                ticket_updated_at=fresh.get('updated_at'), reason=reason,
                trigger=trigger)
            allocation_id = allocation.id
            if db.bind.dialect.name != 'postgresql':
                # SQLite: the process-local ticket lock is the serialisation;
                # holding the write transaction across the native PUT would
                # lock the whole database against the ticket write itself.
                # (PostgreSQL keeps the transaction: the advisory lock is
                # transaction-scoped and must span the PUT.)
                db.commit()
                allocation = db.get(WorkspaceRecord, allocation_id)
            try:
                result(user.client.put(f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'}, json=updates))
            except HTTPException:
                allocation.data = {**allocation.data, 'outcome': 'failed'}
                _audit_allocation(db, allocation, user, 'routing.failed',
                                  {'rule_id': matched.id, 'updates': updates})
                db.commit()
                raise
            after = user.fresh_ticket(ticket_id)
            allocation.data = {**allocation.data, 'outcome': outcome,
                               'ticket_updated_at': after.get('updated_at')}
            _audit_allocation(db, allocation, user,
                              'routing.assigned' if outcome == 'assigned' else 'routing.fallback',
                              {'rule_id': matched.id, 'updates': updates,
                               'owner_id': owner_id})
            db.commit()
            return {'matched': rule_data['name'], 'applied': True,
                    'fallback': outcome == 'fallback_owner',
                    'owner_id': owner_id, 'updates': updates,
                    'allocation_id': allocation_id}


@router.post('/tickets/{id}/route', dependencies=[Depends(mutation)])
def route_ticket(id: int, request: Request, user=Depends(identity)):
    """Skill/capacity/availability routing with fallback and
    concurrent-allocation safety (ZD-021).

    ``POST /tickets/{id}/auto-route`` keeps the original keyword-rule
    behaviour; this endpoint is the Phase 5 router: it picks the
    assignee from capacity/skill/availability, falls back when nobody
    can take the ticket, and never assigns the same ticket twice for
    one ticket state. Increment 28: the logic lives in
    :func:`route_ticket_for` so the automatic paths share it.
    """
    return route_ticket_for(request.app.state.sessions, user, id, trigger='manual')
