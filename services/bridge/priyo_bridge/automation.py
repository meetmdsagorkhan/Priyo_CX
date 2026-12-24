"""Automation: workflow rules, assignment rules, Blueprint, schedules,
supervisor rules and the automation studio log.

Zoho Desk parity (audit §16, AUTOMATION): Assignment Rules (direct +
round robin), Workflows (rules / alerts / tasks / field updates /
custom functions), Blueprint (states and transitions), Schedules
(recurring function runs), Supervisor Rules, Automation Studio
(overview + execution log). Priyo's own wording, labels and layouts
throughout — inspiration from Zoho Desk, not a copy of its canvas or
forms.

How this turns manual routing + SLA enforcement into an automatic
flow
--------------------------------
Today routing lives in ``sla_routing.py`` behind manual endpoints
(``POST /tickets/{id}/route``) and SLA breach is a flag computed on
read (``GET /tickets/{id}/sla``). This module adds the event/worker
seam that Increment 28 wires onto:

* ``POST /cx/desk/automation/events`` — the ticket-event hook. Any
  caller (the Zammad webhook receiver, the bridge worker, a manager
  testing a rule) posts ``{"event": "ticket.created", "ticket_id":
  101}`` and this module matches workflow rules, applies assignment
  rules and supervisor rules, and logs every execution. See
  ``HOOK_EVENTS`` and the README's inc-28 hook interface for the
  exact event names, payloads and registration points.
* ``POST /cx/desk/automation/schedules/run-due`` — the schedule
  worker hook. Runs every due schedule (including the contracts
  expiry loop, function ``contract_expiry_check``) and advances each
  schedule's next run. Increment 28's worker calls this on its
  cadence; there is no background thread in this module.
* Pure helpers (``match_workflow_rule``, ``match_assignment_rule``,
  ``compute_next_run``, ``validate_blueprint_transition``,
  ``evaluate_supervisor_rule``, ``build_expiry``-style function
  handlers) are importable without a request, so the worker can
  reuse the same evaluation code the endpoints use.

Idempotency and the no-auto-retry boundary
-------------------------------------------
Every action execution writes an ``automation_runs`` row with a
deterministic ``idempotency_key`` (rule + ticket + event + action).
A replay with the same key returns the recorded run without
re-executing the action. Every action declares ``retryable``:
field updates and macro applies that reach the native API are
``retryable: false`` once their outcome is ambiguous (the native
write may or may not have landed — the standing engineering
boundary: ambiguous sends must NOT auto-retry). Alerts and tasks
are local writes and are retryable only while they have not been
recorded. A failed run is never silently retried by this module;
a manager re-runs it explicitly from the studio log.

Storage
-------
All state is generic ``WorkspaceRecord`` rows (no schema migration),
following the SLA-policy pattern in ``sla_routing.py``. Kinds:
``workflow_rules``, ``assignment_rules``, ``assignment_counters``,
``blueprints``, ``supervisor_rules``, ``schedules``,
``automation_runs``, ``automation_alerts``, ``automation_tasks``,
``assignment_allocations``, ``policy_deletions`` (tombstones).

Datetimes
---------
All comparisons use aware UTC datetimes (``db.utcnow`` and
``workspace.timestamp``). SQLite drops tzinfo on read-back, so a
stored ISO string is always re-parsed with ``_parse_utc`` before
any comparison — never compare a naive value read from the store
against an aware one.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked, result
from .native import identity, manager, mutation
from .workspace import audit as record_audit, person, timestamp

router = APIRouter(prefix='/cx/desk')

# ---------------------------------------------------------------- constants

TRIGGERS = ('ticket_created', 'ticket_updated', 'ticket_field_changed',
            'sla_breach', 'sla_warning', 'ticket_unassigned')
HOOK_EVENTS = TRIGGERS + ('schedule.due', 'contract.expiry_due')

CONDITION_FIELDS = ('status', 'priority_id', 'owner_id', 'channel',
                    'subject_contains', 'group_id')
CONDITION_OPERATORS = ('equals', 'not_equals', 'contains', 'is_set',
                       'is_not_set')
ACTION_KINDS = ('alert_agent', 'create_task', 'set_field',
                'apply_macro', 'run_function')
# Fields a set_field action may write. Deliberately narrow: only the
# fields the ticket PUT endpoint already accepts for automation.
SET_FIELD_FIELDS = ('state_id', 'priority_id', 'owner_id')
BLUEPRINT_REQUIRED_FIELDS = ('owner_id', 'priority_id', 'note')
SUPERVISOR_CONDITIONS = ('unassigned_for_minutes',
                         'waiting_for_agent_minutes')
SUPERVISOR_ACTIONS = ('notify_supervisor', 'escalate_priority',
                      'reassign_fallback')
SCHEDULE_FREQUENCIES = ('daily', 'weekly', 'interval_minutes')
ASSIGNMENT_MODES = ('direct', 'round_robin')


# ---------------------------------------------------------------- pure helpers

def _parse_utc(value):
    """Parse a stored ISO string to an aware UTC datetime, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def idempotency_key(*parts):
    """Deterministic key: the same rule + ticket + event + action
    replays to the same key, so a second execution is a no-op."""
    raw = json.dumps([str(p) for p in parts], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def condition_matches(condition, ticket):
    """One workflow condition against a native ticket dict.

    ``ticket`` carries the native fields (``state``, ``priority_id``,
    ``owner_id``, ``group_id``, ``title``) plus ``channel`` when the
    caller knows it. Unknown fields never match — a rule cannot fire
    on data it cannot see.
    """
    field = condition.get('field')
    operator = condition.get('operator')
    value = condition.get('value')
    if field not in CONDITION_FIELDS or operator not in CONDITION_OPERATORS:
        return False
    if field == 'subject_contains':
        actual = (ticket.get('title') or '').casefold()
        wanted = str(value or '').casefold()
        if operator == 'contains':
            return bool(wanted) and wanted in actual
        if operator == 'not_equals':
            return wanted not in actual
        return False
    if field == 'status':
        actual = ticket.get('state')
    elif field == 'channel':
        actual = ticket.get('channel')
    else:
        actual = ticket.get(field)
    if operator == 'is_set':
        return actual not in (None, '', 0)
    if operator == 'is_not_set':
        return actual in (None, '', 0)
    if operator == 'equals':
        return str(actual) == str(value)
    if operator == 'not_equals':
        return str(actual) != str(value)
    if operator == 'contains':
        return str(value or '').casefold() in str(actual or '').casefold()
    return False


def match_workflow_rule(rule_data, event, ticket):
    """Does this rule fire for this event on this ticket?"""
    if not rule_data.get('active', True):
        return False
    if rule_data.get('trigger') != event:
        return False
    conditions = rule_data.get('conditions') or []
    return all(condition_matches(c, ticket) for c in conditions)


def match_assignment_rule(rule_data, ticket):
    """First-match assignment rule: keyword in the subject and/or a
    matching priority, like the routing rules in ``sla_routing``."""
    if not rule_data.get('active', True):
        return False
    keyword = (rule_data.get('keyword') or '').strip().casefold()
    if keyword and keyword not in (ticket.get('title') or '').casefold():
        return False
    priority = rule_data.get('priority_id')
    if priority is not None and priority != ticket.get('priority_id'):
        return False
    return True


def compute_next_run(schedule_data, now):
    """Next run for a schedule, from its frequency.

    ``now`` must be an aware datetime (``utcnow()``). Daily/weekly
    runs use ``time_of_day`` (``HH:MM``, UTC) and weekly also uses
    ``weekday`` (0=Monday). Interval runs are ``now + interval``.
    Returns an aware UTC datetime.
    """
    frequency = schedule_data.get('frequency')
    if frequency == 'interval_minutes':
        minutes = schedule_data.get('interval_minutes') or 60
        return now + timedelta(minutes=max(1, int(minutes)))
    time_of_day = str(schedule_data.get('time_of_day') or '09:00')
    try:
        hour, minute = (int(p) for p in time_of_day.split(':', 1))
    except ValueError:
        hour, minute = 9, 0
    candidate = now.replace(hour=hour % 24, minute=minute % 60,
                            second=0, microsecond=0)
    if frequency == 'weekly':
        weekday = int(schedule_data.get('weekday') or 0) % 7
        days_ahead = (weekday - candidate.weekday()) % 7
        candidate = candidate + timedelta(days=days_ahead)
        if candidate <= now:
            candidate = candidate + timedelta(days=7)
        return candidate
    # daily (default)
    if candidate <= now:
        candidate = candidate + timedelta(days=1)
    return candidate


def validate_blueprint_transition(blueprint_data, from_state_id,
                                  to_state_id, supplied):
    """Pure Blueprint gate.

    Returns ``(ok, error)``. ``supplied`` maps field names to the
    values the agent supplied with the transition (owner_id,
    priority_id, note). A transition is allowed only when it is
    listed in the blueprint and every required field is supplied.
    """
    transitions = blueprint_data.get('transitions') or []
    transition = next(
        (t for t in transitions
         if t.get('to_state_id') == to_state_id
         and (t.get('from_state_id') is None
              or t.get('from_state_id') == from_state_id)),
        None)
    if transition is None:
        return False, 'This move is not part of the process for this ticket.'
    missing = []
    for field in transition.get('required_fields') or []:
        if field not in BLUEPRINT_REQUIRED_FIELDS:
            continue
        value = supplied.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
    if missing:
        return False, ('Before this move, fill in: '
                       + ', '.join(missing) + '.')
    return True, None


def evaluate_supervisor_rule(rule_data, ticket_view, now):
    """Pure supervisor check against a ticket view.

    ``ticket_view``: ``{'owner_id', 'priority_id', 'state',
    'created_at', 'updated_at'}`` — datetimes aware, or ISO strings.
    Returns ``(triggered, reason)``. SLA-breach supervision is NOT
    a condition here: breaches arrive as the ``ticket.sla_breach``
    workflow event instead, so one code path owns breach handling.
    """
    if not rule_data.get('active', True):
        return False, None
    condition = rule_data.get('condition') or {}
    kind = condition.get('kind')
    if kind not in SUPERVISOR_CONDITIONS:
        return False, None
    minutes = condition.get('minutes')
    if type(minutes) is not int or minutes < 1:
        return False, None
    created = ticket_view.get('created_at')
    updated = ticket_view.get('updated_at')
    if isinstance(created, str):
        created = _parse_utc(created)
    if isinstance(updated, str):
        updated = _parse_utc(updated)
    if created is None or updated is None:
        return False, None
    if kind == 'unassigned_for_minutes':
        if ticket_view.get('owner_id') not in (None, 1):
            return False, None
        waited = (now - timestamp(created)).total_seconds() / 60
        if waited >= minutes:
            return True, f'unassigned for {int(waited)} minutes'
        return False, None
    # waiting_for_agent_minutes: open ticket with no agent activity
    # since its last update.
    if (ticket_view.get('state') or '').lower() == 'closed':
        return False, None
    waited = (now - timestamp(updated)).total_seconds() / 60
    if waited >= minutes:
        return True, f'no agent activity for {int(waited)} minutes'
    return False, None


# ---------------------------------------------------------------- functions
# Custom functions a schedule or a workflow action can run. A function
# handler receives ``(db, user, context)`` and returns
# ``{'status': 'completed'|'skipped'|'failed', 'detail': {...},
# 'retryable': bool}``. Handlers are registered here, never by string
# in a rule — an unknown function name is refused at validation time.

FUNCTIONS = {}


def register_function(name):
    """Decorator for schedule/workflow function handlers."""
    def wrap(handler):
        FUNCTIONS[name] = handler
        return handler
    return wrap


@register_function('automation_log_digest')
def _function_log_digest(db, user, context):
    """Always-available proof the schedule machinery runs: counts
    recent automation runs. No external side effect."""
    since = utcnow() - timedelta(hours=24)
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'automation_runs')))
    recent = [r for r in rows
              if timestamp(r.created_at) >= since]
    outcomes = {}
    for row in recent:
        outcome = (row.data or {}).get('outcome') or 'unknown'
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
    return {'status': 'completed',
            'detail': {'runs_last_24h': len(recent), 'outcomes': outcomes},
            'retryable': False}


@register_function('contract_expiry_check')
def _function_contract_expiry(db, user, context):
    """The contracts expiry loop hook from increment 22.

    Calls the contracts module's expiry check (pure
    ``build_expiry_notifications`` + the persisted endpoint logic)
    so expiring contracts notify their agents without a manager
    clicking. Contracts live in increment 22, which is not in dev
    yet — until it lands this function reports ``skipped`` with the
    reason, instead of failing the schedule or pretending to run.
    """
    try:
        from .contracts import build_expiry_notifications, expiring_contracts
    except ImportError:
        return {'status': 'skipped',
                'detail': {'reason': 'contracts module not installed yet '
                           '(increment 22); expiry notifications stay '
                           'manual until it lands.'},
                'retryable': False}
    window_days = (context or {}).get('window_days') or 30
    today = utcnow().date()
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'contracts')))
    contracts = []
    for row in rows:
        data = dict(row.data or {})
        data['id'] = row.id
        end = data.get('end_date')
        if isinstance(end, str):
            try:
                from datetime import date as _date
                data['end_date'] = _date.fromisoformat(end)
            except ValueError:
                continue
        contracts.append(data)
    entries = build_expiry_notifications(contracts, today, window_days)
    return {'status': 'completed',
            'detail': {'checked': len(contracts),
                       'expiring': len(expiring_contracts(
                           contracts, today, window_days)),
                       'notifications': len(entries),
                       'note': 'Entries computed; persistence runs '
                               'through POST /desk/contracts/expiry-check.'},
            'retryable': False}


# ---------------------------------------------------------------- payloads

class ConditionPayload(StrictModel):
    field: str
    operator: str
    value: str | None = None

    @model_validator(mode='after')
    def valid_condition(self):
        if self.field not in CONDITION_FIELDS:
            raise ValueError('Unknown condition field: ' + self.field)
        if self.operator not in CONDITION_OPERATORS:
            raise ValueError('Unknown condition operator: ' + self.operator)
        if self.operator in ('equals', 'not_equals', 'contains') and self.value is None:
            raise ValueError('This operator needs a value.')
        return self


class ActionPayload(StrictModel):
    kind: str
    agent_id: int | None = Field(default=None, gt=0, strict=True)
    message: str = Field(default='', max_length=500)
    title: str = Field(default='', max_length=120)
    due_minutes: int | None = Field(default=None, ge=5, le=43200, strict=True)
    field: str | None = None
    value: int | str | None = None
    macro_id: str | None = None
    function_name: str | None = None

    @model_validator(mode='after')
    def valid_action(self):
        if self.kind not in ACTION_KINDS:
            raise ValueError('Unknown action: ' + self.kind)
        if self.kind == 'alert_agent' and self.agent_id is None:
            raise ValueError('An alert needs an agent to notify.')
        if self.kind == 'alert_agent' and not self.message.strip():
            raise ValueError('An alert needs a message.')
        if self.kind == 'create_task' and not self.title.strip():
            raise ValueError('A task needs a title.')
        if self.kind == 'set_field':
            if self.field not in SET_FIELD_FIELDS:
                raise ValueError('set_field can only write state_id, priority_id or owner_id.')
            if self.value is None:
                raise ValueError('set_field needs a value.')
        if self.kind == 'apply_macro' and not self.macro_id:
            raise ValueError('apply_macro needs a macro id.')
        if self.kind == 'run_function' and self.function_name not in FUNCTIONS:
            raise ValueError('Unknown function: ' + str(self.function_name))
        return self


class WorkflowRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    trigger: str
    conditions: list[ConditionPayload] = Field(default_factory=list, max_length=10)
    actions: list[ActionPayload] = Field(min_length=1, max_length=10)
    active: bool = True

    @model_validator(mode='after')
    def valid_rule(self):
        if self.trigger not in TRIGGERS:
            raise ValueError('Unknown trigger: ' + self.trigger)
        return self


class AssignmentRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    mode: str = Field(default='direct')
    keyword: str = Field(default='', max_length=120)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    target_owner_id: int | None = Field(default=None, gt=0, strict=True)
    fallback_owner_id: int | None = Field(default=None, gt=0, strict=True)
    active: bool = True

    @model_validator(mode='after')
    def valid_assignment(self):
        if self.mode not in ASSIGNMENT_MODES:
            raise ValueError('mode must be direct or round_robin.')
        if self.mode == 'direct' and self.target_owner_id is None:
            raise ValueError('Direct assignment needs a target agent.')
        if self.mode == 'round_robin' and self.target_owner_id is not None:
            raise ValueError('Round robin chooses the agent; do not set target_owner_id.')
        if (self.fallback_owner_id is not None
                and self.fallback_owner_id == self.target_owner_id):
            raise ValueError('Fallback agent must differ from the direct target.')
        return self


class BlueprintTransitionPayload(StrictModel):
    from_state_id: int | None = Field(default=None, gt=0, strict=True)
    to_state_id: int = Field(gt=0, strict=True)
    required_fields: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode='after')
    def valid_transition(self):
        unknown = [f for f in self.required_fields
                   if f not in BLUEPRINT_REQUIRED_FIELDS]
        if unknown:
            raise ValueError('Unknown required field: ' + ', '.join(unknown))
        if self.from_state_id == self.to_state_id:
            raise ValueError('A transition must move to a different state.')
        return self


class BlueprintStatePayload(StrictModel):
    state_id: int = Field(gt=0, strict=True)
    label: str = Field(min_length=1, max_length=80)


class BlueprintPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    states: list[BlueprintStatePayload] = Field(min_length=1, max_length=20)
    transitions: list[BlueprintTransitionPayload] = Field(
        default_factory=list, max_length=40)
    active: bool = True

    @model_validator(mode='after')
    def valid_blueprint(self):
        state_ids = {s.state_id for s in self.states}
        if len(state_ids) != len(self.states):
            raise ValueError('Blueprint states must be distinct.')
        for transition in self.transitions:
            if transition.to_state_id not in state_ids:
                raise ValueError('A transition points at a state not in this blueprint.')
            if (transition.from_state_id is not None
                    and transition.from_state_id not in state_ids):
                raise ValueError('A transition starts from a state not in this blueprint.')
        return self


class SchedulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    function_name: str
    frequency: str = Field(default='daily')
    time_of_day: str = Field(default='09:00', max_length=5)
    weekday: int | None = Field(default=None, ge=0, le=6, strict=True)
    interval_minutes: int | None = Field(default=None, ge=5, le=10080, strict=True)
    window_days: int | None = Field(default=None, ge=1, le=180, strict=True)
    active: bool = True

    @model_validator(mode='after')
    def valid_schedule(self):
        if self.function_name not in FUNCTIONS:
            raise ValueError('Unknown function: ' + self.function_name)
        if self.frequency not in SCHEDULE_FREQUENCIES:
            raise ValueError('frequency must be daily, weekly or interval_minutes.')
        if self.frequency == 'weekly' and self.weekday is None:
            raise ValueError('A weekly schedule needs a weekday (0=Monday).')
        if self.frequency == 'interval_minutes' and self.interval_minutes is None:
            raise ValueError('An interval schedule needs interval_minutes.')
        try:
            hour, minute = (int(p) for p in self.time_of_day.split(':', 1))
            if not 0 <= hour <= 23 or not 0 <= minute <= 59:
                raise ValueError
        except ValueError:
            raise ValueError('time_of_day must be HH:MM (24-hour, UTC).') from None
        return self


class SupervisorRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    condition_kind: str
    minutes: int = Field(ge=1, le=43200, strict=True)
    action_kind: str
    notify_agent_id: int | None = Field(default=None, gt=0, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    fallback_owner_id: int | None = Field(default=None, gt=0, strict=True)
    active: bool = True

    @model_validator(mode='after')
    def valid_supervisor(self):
        if self.condition_kind not in SUPERVISOR_CONDITIONS:
            raise ValueError('Unknown supervisor condition: ' + self.condition_kind)
        if self.action_kind not in SUPERVISOR_ACTIONS:
            raise ValueError('Unknown supervisor action: ' + self.action_kind)
        if self.action_kind == 'notify_supervisor' and self.notify_agent_id is None:
            raise ValueError('notify_supervisor needs an agent to notify.')
        if self.action_kind == 'escalate_priority' and self.priority_id is None:
            raise ValueError('escalate_priority needs a priority to set.')
        if self.action_kind == 'reassign_fallback' and self.fallback_owner_id is None:
            raise ValueError('reassign_fallback needs a fallback agent.')
        return self


class AutomationEventPayload(StrictModel):
    event: str
    ticket_id: int = Field(gt=0, strict=True)
    channel: str | None = Field(default=None, max_length=40)


class BlueprintTransitionRequest(StrictModel):
    blueprint_id: str
    to_state_id: int = Field(gt=0, strict=True)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    note: str = Field(default='', max_length=4000)


# ---------------------------------------------------------------- storage

def _tombstone(db, user, kind, snapshot):
    """Audit trail for a deleted rule/blueprint/schedule.

    The audit log's ``record_id`` is a foreign key to
    ``workspace_records``: audit rows written for the deleted record
    would block its deletion, so they are re-pointed at the tombstone
    (the inc-22 pattern — the same tombstone+delete in
    ``sla_routing`` does not re-point, and deleting an audited policy
    there returns 503). The chain hash lives inside each row's
    ``detail`` and is untouched, so the chain still verifies.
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
    record_audit(db, row, user, kind + '.deleted',
                 {'name': snapshot.get('name')})
    return row


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items()
            if {'full', 'change', 'read'}.intersection(rights)}


def _dump(row):
    return {'id': row.id, 'group_id': row.group_id,
            'ticket_id': row.ticket_id, **(row.data or {}),
            'created_at': timestamp(row.created_at),
            'updated_at': timestamp(row.updated_at)}


def _load_kind(db, kind, group_ids):
    return list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == kind,
               WorkspaceRecord.group_id.in_(group_ids))
        .order_by(WorkspaceRecord.created_at.desc())))


def _create_row(db, user, kind, group_id, data, ticket_id=None):
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind=kind, group_id=group_id,
        ticket_id=ticket_id, author_id=user.id if user is not None else 0,
        data=data)
    db.add(row)
    db.flush()
    return row


def _log_run(db, actor_id, *, rule_kind, rule_id, rule_name, group_id,
             ticket_id, action, key, outcome, detail=None, retryable=False):
    """Every automation execution is logged with actor + outcome."""
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='automation_runs',
        group_id=group_id, ticket_id=ticket_id, author_id=actor_id,
        data={'rule_kind': rule_kind, 'rule_id': rule_id,
              'rule_name': rule_name, 'action': action,
              'idempotency_key': key, 'outcome': outcome,
              'retryable': retryable, 'detail': detail or {}})
    db.add(row)
    db.flush()
    return row


def _find_run(db, key):
    # Filtered in SQL: the run log grows with every automation action, so loading it whole per lookup does not scale.
    rows = db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'automation_runs',
        WorkspaceRecord.data['idempotency_key'].as_string() == key))
    for row in rows:
        if (row.data or {}).get('idempotency_key') == key:
            return row
    return None


def _eligible_owners(user, group_id):
    """Agent ids that may be assigned in this department, from the
    native ticket overview metadata. Mirrors ``sla_routing``."""
    meta = result(user.client.get('/api/v1/ticket_overview'))
    try:
        eligible = meta['form_meta']['dependencies']['group_id'][str(group_id)]['owner_id']
        if not isinstance(eligible, list):
            raise ValueError('Invalid native owner metadata')
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, 'Could not verify department assignees.') from None
    return [oid for oid in eligible if isinstance(oid, int) and oid > 1]


def _counter_id(group_id, rule_id):
    return hashlib.sha256(
        f'assignment-counter:{group_id}:{rule_id}'.encode()).hexdigest()[:32]


def _advance_round_robin(db, group_id, rule_id, candidate_count):
    """Version-guarded counter advance, as in ``sla_routing``."""
    counter_id = _counter_id(group_id, rule_id)
    for _ in range(5):
        row = db.get(WorkspaceRecord, counter_id)
        if row is None:
            row = WorkspaceRecord(
                id=counter_id, kind='assignment_counters',
                group_id=group_id, ticket_id=None, author_id=0,
                data={'next_index': 0})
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
    raise HTTPException(409, 'Assignment counter changed while allocating. Retry the request.')


# ---------------------------------------------------------------- execution

def _execute_action(db, user, *, rule_kind, rule_id, rule_name, group_id,
                    ticket, action, event, actor_id, occurrence=None):
    """Execute one workflow action, idempotently.

    Returns ``(outcome, detail, duplicate)``. ``outcome`` is one of
    ``completed`` / ``failed`` / ``uncertain`` / ``skipped``.
    ``uncertain`` means the native write may or may not have landed:
    the run is recorded ``retryable: false`` and is never auto-retried.
    """
    ticket_id = ticket.get('id')
    parts = [rule_kind, rule_id, ticket_id, event, action.get('kind'), json.dumps(action, sort_keys=True)]
    if occurrence is not None:
        parts.append(occurrence)  # one run per triggering change, not one per ticket
    key = idempotency_key(*parts)
    existing = _find_run(db, key)
    if existing is not None:
        data = existing.data or {}
        return data.get('outcome', 'completed'), data.get('detail') or {}, True
    kind = action.get('kind')
    detail: dict = {}
    outcome = 'completed'
    retryable = False
    try:
        if kind == 'alert_agent':
            agent_id = action['agent_id']
            if agent_id != 1:
                person(user, agent_id)
            row = _create_row(db, user, 'automation_alerts', group_id,
                              {'agent_id': agent_id,
                               'message': action.get('message') or '',
                               'rule_id': rule_id, 'rule_name': rule_name,
                               'event': event, 'status': 'queued'},
                              ticket_id=ticket_id)
            detail = {'alert_id': row.id, 'agent_id': agent_id}
        elif kind == 'create_task':
            due_minutes = action.get('due_minutes') or 60
            row = _create_row(db, user, 'automation_tasks', group_id,
                              {'title': action.get('title') or '',
                               'rule_id': rule_id, 'rule_name': rule_name,
                               'event': event, 'status': 'open',
                               'due_at': _iso(utcnow() + timedelta(minutes=due_minutes))},
                              ticket_id=ticket_id)
            detail = {'task_id': row.id, 'due_at': row.data['due_at']}
        elif kind == 'set_field':
            field = action['field']
            value = action['value']
            if isinstance(value, str) and value.strip().isdigit():
                value = int(value)  # the rule form stores choices as text; ticket ids are numbers
            if field == 'owner_id' and value not in (None, 1):
                eligible = _eligible_owners(user, group_id)
                if value not in eligible:
                    raise HTTPException(422, 'The assignee does not have full access to this department.')
            result(user.client.put(f'/api/v1/tickets/{ticket_id}',
                                   params={'expand': 'true'},
                                   json={field: value}))
            detail = {'field': field, 'value': value}
        elif kind == 'apply_macro':
            macro = db.get(WorkspaceRecord, action['macro_id'])
            if macro is None or macro.kind != 'macros':
                raise HTTPException(404, 'Macro not found.')
            if macro.group_id != group_id:
                raise HTTPException(422, 'This macro belongs to a different support department.')
            updates = {}
            if macro.data.get('state_id') is not None:
                updates['state_id'] = macro.data['state_id']
            if macro.data.get('priority_id') is not None:
                updates['priority_id'] = macro.data['priority_id']
            note = (macro.data.get('note_body') or '').strip()
            if note:
                updates['article'] = {'body': note, 'content_type': 'text/plain',
                                      'type': 'note', 'sender': 'Agent', 'internal': True}
            if not updates:
                outcome = 'skipped'
                detail = {'reason': 'macro has no ticket change or note'}
            else:
                result(user.client.put(f'/api/v1/tickets/{ticket_id}',
                                       params={'expand': 'true'}, json=updates))
                detail = {'macro_id': macro.id, 'updates': list(updates)}
        elif kind == 'run_function':
            handler = FUNCTIONS[action['function_name']]
            context = {'ticket_id': ticket_id, 'event': event,
                       'rule_id': rule_id}
            fn_result = handler(db, user, context)
            outcome = fn_result.get('status', 'completed')
            detail = fn_result.get('detail') or {}
            retryable = bool(fn_result.get('retryable', False))
        else:  # pragma: no cover - payload validation blocks this
            raise ValueError('Unknown action: ' + str(kind))
    except HTTPException as exc:
        # A native write that answered 4xx is a definite failure; a
        # 5xx / transport failure is ambiguous — the write may have
        # landed. Both are recorded non-retryable here: a failed
        # action is re-run by a manager from the studio log, never
        # by an automatic retry loop.
        outcome = 'failed' if exc.status_code < 500 else 'uncertain'
        detail = {'error': exc.detail if isinstance(exc.detail, str) else 'native write failed'}
        retryable = False
    except Exception:  # noqa: BLE001 - record, never crash the dispatch
        outcome = 'uncertain'
        detail = {'error': 'action outcome unknown'}
        retryable = False
    row = _log_run(db, actor_id, rule_kind=rule_kind, rule_id=rule_id,
                   rule_name=rule_name, group_id=group_id,
                   ticket_id=ticket_id, action=kind, key=key,
                   outcome=outcome, detail=detail, retryable=retryable)
    return outcome, {**detail, 'run_id': row.id}, False


def dispatch_event(db, user, *, event, ticket, actor_id, occurrence=None):
    """Evaluate every matching workflow rule for one ticket event.

    This is the function Increment 28's worker calls (over HTTP via
    ``POST /desk/automation/events``) when a ticket is created,
    updated, changes field, breaches SLA, or sits unassigned. It
    returns the per-rule outcomes; every action execution is logged
    with actor + outcome in ``automation_runs``.
    """
    if event not in TRIGGERS:
        raise HTTPException(422, 'Unknown automation event: ' + event)
    group_id = ticket.get('group_id')
    rules = _load_kind(db, 'workflow_rules', {group_id})
    results = []
    for rule in rules:
        data = rule.data or {}
        if not match_workflow_rule(data, event, ticket):
            continue
        for action in data.get('actions') or []:
            outcome, detail, duplicate = _execute_action(
                db, user, rule_kind='workflow_rule', rule_id=rule.id,
                rule_name=data.get('name', ''), group_id=group_id,
                ticket=ticket, action=action, event=event, actor_id=actor_id, occurrence=occurrence)
            results.append({'rule_id': rule.id, 'rule_name': data.get('name', ''),
                            'action': action.get('kind'), 'outcome': outcome,
                            'duplicate': duplicate, 'detail': detail})
    return results


def apply_assignment(db, user, *, ticket, actor_id):
    """Apply the first matching assignment rule to a ticket.

    Direct rules assign their fixed agent; round-robin rules take
    the next eligible department agent from the version-guarded
    counter. Idempotent per ticket state: a second call that finds
    an allocation already recorded for the ticket's current
    ``updated_at`` returns it without a second native PUT.
    """
    ticket_id = ticket.get('id')
    group_id = ticket.get('group_id')
    rules = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'assignment_rules',
               WorkspaceRecord.group_id == group_id)
        .order_by(WorkspaceRecord.created_at.asc())))
    matched = next((r for r in rules
                    if match_assignment_rule(r.data or {}, ticket)), None)
    if matched is None:
        return {'matched': None, 'applied': False}
    data = matched.data or {}
    mode = data.get('mode') or 'direct'
    ticket_updated_at = ticket.get('updated_at')
    allocations = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'assignment_allocations',
        WorkspaceRecord.ticket_id == ticket_id)))
    for row in allocations:
        row_data = row.data or {}
        if (row_data.get('rule_id') == matched.id
                and row_data.get('ticket_updated_at') == ticket_updated_at
                and row_data.get('outcome') in ('assigned', 'fallback_owner')):
            return {'matched': data.get('name'), 'applied': True,
                    'duplicate': True, 'owner_id': row_data.get('owner_id'),
                    'allocation_id': row.id}

    owner_id = None
    outcome = 'assigned'
    reason = None
    if mode == 'direct':
        owner_id = data.get('target_owner_id')
        eligible = _eligible_owners(user, group_id)
        if owner_id not in eligible:
            raise HTTPException(422, 'The assigned agent does not have full access to this department.')
    else:
        # Round robin over available agents only (Wave 3): leave / unavailable /
        # not-Available status and capacity-profile open-ticket caps all skip.
        from .inbox_assignment import unavailable_agents
        from .sla_routing import _open_counts
        away = unavailable_agents(db, group_id)
        caps = {}
        for row in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'agent_capacity', WorkspaceRecord.group_id == group_id)):
            data_cap = row.data or {}
            if isinstance(data_cap.get('agent_id'), int) and isinstance(data_cap.get('max_open_tickets'), int):
                caps[data_cap['agent_id']] = data_cap['max_open_tickets']
        counts = _open_counts(user, group_id) if caps else {}
        candidates = [a for a in _eligible_owners(user, group_id)
                      if a not in away and (a not in caps or counts.get(a, 0) < caps[a])]
        if candidates:
            candidates.sort()
            index = _advance_round_robin(db, group_id, matched.id, len(candidates))
            owner_id = candidates[index]
        elif data.get('fallback_owner_id') is not None:
            owner_id = data['fallback_owner_id']
            outcome = 'fallback_owner'
            reason = 'no_eligible_agent'
        else:
            key = idempotency_key('assignment_rule', matched.id, ticket_id,
                                  ticket_updated_at, 'fallback_queued')
            if _find_run(db, key) is None:
                _log_run(db, actor_id, rule_kind='assignment_rule',
                         rule_id=matched.id, rule_name=data.get('name', ''),
                         group_id=group_id, ticket_id=ticket_id,
                         action='fallback_queued', key=key,
                         outcome='fallback_queued',
                         detail={'reason': 'no_eligible_agent'}, retryable=False)
            return {'matched': data.get('name'), 'applied': False,
                    'fallback': True, 'queue': 'unassigned',
                    'reason': 'no_eligible_agent'}

    allocation = _create_row(
        db, user, 'assignment_allocations', group_id,
        {'rule_id': matched.id, 'rule_name': data.get('name'),
         'mode': mode, 'outcome': 'pending', 'owner_id': owner_id,
         'ticket_updated_at': ticket_updated_at, 'reason': reason},
        ticket_id=ticket_id)
    try:
        result(user.client.put(f'/api/v1/tickets/{ticket_id}',
                               params={'expand': 'true'},
                               json={'owner_id': owner_id}))
    except HTTPException:
        allocation.data = {**allocation.data, 'outcome': 'failed'}
        record_audit(db, allocation, user, 'assignment.failed',
                     {'rule_id': matched.id})
        raise
    after = user.fresh_ticket(ticket_id)
    allocation.data = {**allocation.data, 'outcome': outcome,
                       'ticket_updated_at': after.get('updated_at')}
    record_audit(db, allocation, user,
                 'assignment.assigned' if outcome == 'assigned' else 'assignment.fallback',
                 {'rule_id': matched.id, 'owner_id': owner_id})
    key = idempotency_key('assignment_rule', matched.id, ticket_id,
                          after.get('updated_at'), 'assign')
    _log_run(db, actor_id, rule_kind='assignment_rule', rule_id=matched.id,
             rule_name=data.get('name', ''), group_id=group_id,
             ticket_id=ticket_id, action='assign', key=key,
             outcome='completed', detail={'owner_id': owner_id}, retryable=False)
    return {'matched': data.get('name'), 'applied': True,
            'fallback': outcome == 'fallback_owner', 'owner_id': owner_id,
            'allocation_id': allocation.id}


def run_schedule(db, user, schedule, actor_id):
    """Run one schedule's function now, idempotently per next-run.

    Returns the run outcome dict. The schedule row is advanced to
    its next run; a replay for the same scheduled slot returns the
    recorded run without re-executing the function.
    """
    data = schedule.data or {}
    now = utcnow()
    due_at = _parse_utc(data.get('next_run_at'))
    key = idempotency_key('schedule', schedule.id,
                          data.get('next_run_at') or _iso(now), 'run')
    existing = _find_run(db, key)
    if existing is not None:
        existing_data = existing.data or {}
        return {'schedule_id': schedule.id, 'duplicate': True,
                'outcome': existing_data.get('outcome'),
                'detail': existing_data.get('detail') or {}}
    handler = FUNCTIONS[data['function_name']]
    context = {'schedule_id': schedule.id,
               'window_days': data.get('window_days')}
    try:
        fn_result = handler(db, user, context)
        outcome = fn_result.get('status', 'completed')
        detail = fn_result.get('detail') or {}
        retryable = bool(fn_result.get('retryable', False))
    except Exception:  # noqa: BLE001 - a function crash must not kill the run
        outcome = 'failed'
        detail = {'error': 'function raised an unexpected error'}
        retryable = False
    next_run = compute_next_run(data, now)
    schedule.data = {**data, 'last_run_at': _iso(now),
                     'next_run_at': _iso(next_run),
                     'last_status': outcome,
                     'last_outcome': detail}
    _log_run(db, actor_id, rule_kind='schedule', rule_id=schedule.id,
             rule_name=data.get('name', ''), group_id=schedule.group_id,
             ticket_id=None, action='run_function:' + data['function_name'],
             key=key, outcome=outcome, detail=detail, retryable=retryable)
    record_audit(db, schedule, user, 'schedule.ran',
                 {'function': data['function_name'], 'outcome': outcome})
    return {'schedule_id': schedule.id, 'duplicate': False,
            'outcome': outcome, 'detail': detail,
            'next_run_at': _iso(next_run)}


# ---------------------------------------------------------------- endpoints

@router.get('/automation/overview')
def automation_overview(request: Request, group_id: int | None = Query(default=None, gt=0),
                        user=Depends(identity)):
    allowed = {group_id} if group_id is not None and user.group(group_id) else _readable_groups(user)
    if not allowed:
        return {'counts': {}, 'due_schedules': [], 'recent_runs': []}
    with request.app.state.sessions() as db:
        counts = {}
        for kind, label in (('workflow_rules', 'workflow_rules'),
                            ('assignment_rules', 'assignment_rules'),
                            ('blueprints', 'blueprints'),
                            ('supervisor_rules', 'supervisor_rules'),
                            ('schedules', 'schedules')):
            rows = _load_kind(db, kind, allowed)
            counts[label] = {
                'total': len(rows),
                'active': sum(1 for r in rows if (r.data or {}).get('active', True))}
        now = utcnow()
        schedules = _load_kind(db, 'schedules', allowed)
        due = [r for r in schedules
               if (r.data or {}).get('active', True)
               and _parse_utc((r.data or {}).get('next_run_at')) is not None
               and _parse_utc((r.data or {}).get('next_run_at')) <= now]
        runs = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'automation_runs',
                   WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc()).limit(10)))
    return {'counts': counts,
            'due_schedules': [_dump(r) for r in due],
            'recent_runs': [_dump(r) for r in runs]}


@router.get('/automation/functions')
def automation_functions(user=Depends(identity)):
    return {'items': [
        {'name': name,
         'description': (handler.__doc__ or '').strip().splitlines()[0]
         if handler.__doc__ else name}
        for name, handler in sorted(FUNCTIONS.items())]}


@router.get('/automation/log')
def automation_log(request: Request, group_id: int | None = Query(default=None, gt=0),
                   rule_id: str | None = Query(default=None),
                   outcome: str | None = Query(default=None),
                   limit: int = Query(default=50, ge=1, le=200),
                   user=Depends(identity)):
    allowed = {group_id} if group_id is not None and user.group(group_id) else _readable_groups(user)
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'automation_runs',
                   WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc()).limit(limit * 2)))
    items = []
    for row in rows:
        data = row.data or {}
        if rule_id is not None and data.get('rule_id') != rule_id:
            continue
        if outcome is not None and data.get('outcome') != outcome:
            continue
        items.append(_dump(row))
        if len(items) >= limit:
            break
    return {'items': items}


def _list_endpoint(kind):
    def handler(request: Request, group_id: int | None = Query(default=None, gt=0),
                user=Depends(identity)):
        allowed = {group_id} if group_id is not None and user.group(group_id) else _readable_groups(user)
        if not allowed:
            return {'items': []}
        with request.app.state.sessions() as db:
            return {'items': [_dump(r) for r in _load_kind(db, kind, allowed)]}
    handler.__name__ = kind + '_list'
    return handler


def _create_endpoint(kind, payload_cls, audit_action):
    def handler(payload: payload_cls, request: Request, user=Depends(manager)):
        user.group(payload.group_id, write=True)
        data = payload.model_dump(exclude={'group_id'})
        with request.app.state.sessions.begin() as db:
            row = _create_row(db, user, kind, payload.group_id, data)
            record_audit(db, row, user, audit_action, {'name': payload.name})
        return _dump(row)
    handler.__name__ = kind + '_create'
    return handler


def _delete_endpoint(kind, audit_action, not_found):
    def handler(item_id: str, request: Request, user=Depends(manager)):
        with request.app.state.sessions.begin() as db:
            row = db.get(WorkspaceRecord, item_id)
            if row is None or row.kind != kind:
                raise HTTPException(404, not_found)
            user.group(row.group_id, write=True)
            snapshot = {'id': row.id, 'group_id': row.group_id, **(row.data or {})}
            _tombstone(db, user, kind.rstrip('s'), snapshot)
            db.delete(row)
        return {'status': 'deleted'}
    handler.__name__ = kind + '_delete'
    return handler


list_workflow_rules = _list_endpoint('workflow_rules')
router.get('/workflow-rules')(list_workflow_rules)
create_workflow_rule = _create_endpoint('workflow_rules', WorkflowRulePayload, 'workflow_rule.created')
router.post('/workflow-rules', status_code=201, dependencies=[Depends(mutation)])(create_workflow_rule)
delete_workflow_rule = _delete_endpoint('workflow_rules', 'workflow_rule', 'Workflow rule not found.')
router.post('/workflow-rules/{item_id}/delete', dependencies=[Depends(mutation)])(delete_workflow_rule)

list_assignment_rules = _list_endpoint('assignment_rules')
router.get('/assignment-rules')(list_assignment_rules)
create_assignment_rule = _create_endpoint('assignment_rules', AssignmentRulePayload, 'assignment_rule.created')
router.post('/assignment-rules', status_code=201, dependencies=[Depends(mutation)])(create_assignment_rule)
delete_assignment_rule = _delete_endpoint('assignment_rules', 'assignment_rule', 'Assignment rule not found.')
router.post('/assignment-rules/{item_id}/delete', dependencies=[Depends(mutation)])(delete_assignment_rule)

list_blueprints = _list_endpoint('blueprints')
router.get('/blueprints')(list_blueprints)
create_blueprint = _create_endpoint('blueprints', BlueprintPayload, 'blueprint.created')
router.post('/blueprints', status_code=201, dependencies=[Depends(mutation)])(create_blueprint)
delete_blueprint = _delete_endpoint('blueprints', 'blueprint', 'Blueprint not found.')
router.post('/blueprints/{item_id}/delete', dependencies=[Depends(mutation)])(delete_blueprint)

list_supervisor_rules = _list_endpoint('supervisor_rules')
router.get('/supervisor-rules')(list_supervisor_rules)
create_supervisor_rule = _create_endpoint('supervisor_rules', SupervisorRulePayload, 'supervisor_rule.created')
router.post('/supervisor-rules', status_code=201, dependencies=[Depends(mutation)])(create_supervisor_rule)
delete_supervisor_rule = _delete_endpoint('supervisor_rules', 'supervisor_rule', 'Supervisor rule not found.')
router.post('/supervisor-rules/{item_id}/delete', dependencies=[Depends(mutation)])(delete_supervisor_rule)


def _create_schedule(payload: SchedulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    data = payload.model_dump(exclude={'group_id'})
    data['next_run_at'] = _iso(compute_next_run(data, utcnow()))
    data['last_run_at'] = None
    data['last_status'] = None
    data['last_outcome'] = None
    with request.app.state.sessions.begin() as db:
        row = _create_row(db, user, 'schedules', payload.group_id, data)
        record_audit(db, row, user, 'schedule.created', {'name': payload.name})
    return _dump(row)


list_schedules = _list_endpoint('schedules')
router.get('/schedules')(list_schedules)
router.post('/schedules', status_code=201, dependencies=[Depends(mutation)])(_create_schedule)
delete_schedule = _delete_endpoint('schedules', 'schedule', 'Schedule not found.')
router.post('/schedules/{item_id}/delete', dependencies=[Depends(mutation)])(delete_schedule)


@router.post('/automation/events', dependencies=[Depends(mutation)])
def automation_event(payload: AutomationEventPayload, request: Request, user=Depends(identity)):
    """The ticket-event hook (inc-28 registration point).

    ``{"event": "ticket.created", "ticket_id": 101}`` — loads the
    ticket, runs matching workflow rules, and returns per-action
    outcomes. Also runs supervisor rules whose condition the ticket
    now meets. Assignment runs separately via
    ``POST /tickets/{id}/assign`` so the worker can order the two.
    """
    ticket = checked(user, payload.ticket_id, True)
    if payload.channel:
        ticket = {**ticket, 'channel': payload.channel}
    with request.app.state.sessions.begin() as db:
        results = dispatch_event(db, user, event=payload.event,
                                 ticket=ticket, actor_id=user.id)
        supervisor = _run_supervisor_for_ticket(db, user, ticket, actor_id=user.id)
    return {'event': payload.event, 'ticket_id': payload.ticket_id,
            'workflow_results': results, 'supervisor_results': supervisor}


def _run_supervisor_for_ticket(db, user, ticket, actor_id):
    """Evaluate supervisor rules against one ticket and execute the
    actions of the rules that trigger. Returns per-rule outcomes."""
    group_id = ticket.get('group_id')
    now = utcnow()
    view = {'owner_id': ticket.get('owner_id'),
            'priority_id': ticket.get('priority_id'),
            'state': ticket.get('state'),
            'created_at': _parse_utc(ticket.get('created_at')) or now,
            'updated_at': _parse_utc(ticket.get('updated_at')) or now}
    rules = _load_kind(db, 'supervisor_rules', {group_id})
    results = []
    for rule in rules:
        data = rule.data or {}
        condition = {'kind': data.get('condition_kind'),
                     'minutes': data.get('minutes')}
        triggered, reason = evaluate_supervisor_rule(
            {'active': data.get('active', True), 'condition': condition},
            view, now)
        if not triggered:
            continue
        action_kind = data.get('action_kind')
        # Keyed on the ticket's state, not on the human-readable
        # reason (which carries exact waited minutes and would
        # change across a minute boundary): the same ticket state
        # replays to the same run; a new ticket state re-fires.
        key = idempotency_key('supervisor_rule', rule.id, ticket.get('id'),
                              ticket.get('updated_at'), action_kind)
        if _find_run(db, key) is not None:
            results.append({'rule_id': rule.id, 'rule_name': data.get('name', ''),
                            'outcome': 'completed', 'duplicate': True,
                            'reason': reason})
            continue
        outcome = 'completed'
        detail = {'reason': reason}
        try:
            if action_kind == 'notify_supervisor':
                agent_id = data['notify_agent_id']
                if agent_id != 1:
                    person(user, agent_id)
                row = _create_row(db, user, 'automation_alerts', group_id,
                                  {'agent_id': agent_id,
                                   'message': f"Supervisor attention: ticket #{ticket.get('number') or ticket.get('id')} — {reason}.",
                                   'rule_id': rule.id, 'rule_name': data.get('name', ''),
                                   'event': 'supervisor', 'status': 'queued'},
                                  ticket_id=ticket.get('id'))
                detail['alert_id'] = row.id
            elif action_kind == 'escalate_priority':
                result(user.client.put(
                    f"/api/v1/tickets/{ticket.get('id')}",
                    params={'expand': 'true'},
                    json={'priority_id': data['priority_id']}))
                detail['priority_id'] = data['priority_id']
            elif action_kind == 'reassign_fallback':
                result(user.client.put(
                    f"/api/v1/tickets/{ticket.get('id')}",
                    params={'expand': 'true'},
                    json={'owner_id': data['fallback_owner_id']}))
                detail['owner_id'] = data['fallback_owner_id']
        except HTTPException as exc:
            outcome = 'failed' if exc.status_code < 500 else 'uncertain'
            detail = {'error': exc.detail if isinstance(exc.detail, str) else 'native write failed',
                      'reason': reason}
        _log_run(db, actor_id, rule_kind='supervisor_rule', rule_id=rule.id,
                 rule_name=data.get('name', ''), group_id=group_id,
                 ticket_id=ticket.get('id'), action=action_kind, key=key,
                 outcome=outcome, detail=detail, retryable=False)
        record_audit(db, rule, user, 'supervisor_rule.triggered',
                     {'ticket_id': ticket.get('id'), 'outcome': outcome})
        results.append({'rule_id': rule.id, 'rule_name': data.get('name', ''),
                        'outcome': outcome, 'duplicate': False, 'detail': detail})
    return results


@router.post('/tickets/{id}/assign', dependencies=[Depends(mutation)])
def assign_ticket(id: int, request: Request, user=Depends(identity)):
    """Apply the first matching assignment rule (direct / round robin)
    to a ticket. Manual invoke today; Increment 28 calls this from
    the ticket-event worker."""
    ticket = checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        return apply_assignment(db, user, ticket=ticket, actor_id=user.id)


@router.post('/tickets/{id}/blueprint-transition', dependencies=[Depends(mutation)])
def blueprint_transition(id: int, payload: BlueprintTransitionRequest,
                         request: Request, user=Depends(identity)):
    """Move a ticket along a Blueprint, enforcing the transition's
    mandatory fields before any native write."""
    ticket = checked(user, id, True)
    group_id = ticket.get('group_id')
    with request.app.state.sessions.begin() as db:
        blueprint = db.get(WorkspaceRecord, payload.blueprint_id)
        if blueprint is None or blueprint.kind != 'blueprints':
            raise HTTPException(404, 'Blueprint not found.')
        if blueprint.group_id != group_id:
            raise HTTPException(422, 'This blueprint belongs to a different support department.')
        data = blueprint.data or {}
        if not data.get('active', True):
            raise HTTPException(422, 'This blueprint is switched off.')
        from_state_id = ticket.get('state_id')
        supplied = {'owner_id': payload.owner_id,
                    'priority_id': payload.priority_id,
                    'note': payload.note}
        ok, error = validate_blueprint_transition(
            data, from_state_id, payload.to_state_id, supplied)
        if not ok:
            raise HTTPException(422, error)
        updates: dict = {'state_id': payload.to_state_id}
        if payload.owner_id is not None:
            updates['owner_id'] = payload.owner_id
        if payload.priority_id is not None:
            updates['priority_id'] = payload.priority_id
        if payload.note.strip():
            updates['article'] = {'body': payload.note.strip(),
                                  'content_type': 'text/plain', 'type': 'note',
                                  'sender': 'Agent', 'internal': True}
        try:
            result(user.client.put(f'/api/v1/tickets/{id}',
                                   params={'expand': 'true'}, json=updates))
        except HTTPException as exc:
            key = idempotency_key('blueprint', blueprint.id, id,
                                  payload.to_state_id, 'failed')
            _log_run(db, user.id, rule_kind='blueprint', rule_id=blueprint.id,
                     rule_name=data.get('name', ''), group_id=group_id,
                     ticket_id=id, action='transition', key=key,
                     outcome='failed' if exc.status_code < 500 else 'uncertain',
                     detail={'error': 'native write failed'}, retryable=False)
            raise
        key = idempotency_key('blueprint', blueprint.id, id,
                              payload.to_state_id, _iso(utcnow()))
        _log_run(db, user.id, rule_kind='blueprint', rule_id=blueprint.id,
                 rule_name=data.get('name', ''), group_id=group_id,
                 ticket_id=id, action='transition', key=key,
                 outcome='completed',
                 detail={'from_state_id': from_state_id,
                         'to_state_id': payload.to_state_id}, retryable=False)
        record_audit(db, blueprint, user, 'blueprint.transition',
                     {'ticket_id': id, 'to_state_id': payload.to_state_id})
    return {'ticket_id': id, 'to_state_id': payload.to_state_id, 'applied': True}


@router.post('/schedules/{schedule_id}/run-now', dependencies=[Depends(mutation)])
def run_schedule_now(schedule_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        schedule = db.get(WorkspaceRecord, schedule_id)
        if schedule is None or schedule.kind != 'schedules':
            raise HTTPException(404, 'Schedule not found.')
        user.group(schedule.group_id, write=True)
        return run_schedule(db, user, schedule, actor_id=user.id)


def run_due(sessions, user, actor_id=None):
    """Run every due schedule unattended (P0-12 background tick + manual).

    Advances each schedule to its next run and logs the run (run_schedule
    writes the automation log + audit). A ``skipped`` function still
    advances — the skip is recorded, not retried.
    """
    now = utcnow()
    with sessions.begin() as db:
        schedules = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'schedules')))
        results = []
        for schedule in schedules:
            data = schedule.data or {}
            if not data.get('active', True):
                continue
            due_at = _parse_utc(data.get('next_run_at'))
            if due_at is None or due_at > now:
                continue
            results.append(run_schedule(db, user, schedule,
                                        actor_id=actor_id if actor_id is not None else user.id))
    return {'ran': len(results), 'results': results}


@router.post('/automation/schedules/run-due', dependencies=[Depends(mutation)])
def run_due_schedules(request: Request, user=Depends(manager)):
    """Manual extra: due schedules also run in the background tick."""
    return run_due(request.app.state.sessions, user)


@router.get('/automation/alerts')
def automation_alerts(request: Request, agent_id: int | None = Query(default=None, gt=0),
                      group_id: int | None = Query(default=None, gt=0),
                      user=Depends(identity)):
    allowed = {group_id} if group_id is not None and user.group(group_id) else _readable_groups(user)
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'automation_alerts',
                   WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc()).limit(100)))
    items = [_dump(r) for r in rows]
    if agent_id is not None:
        items = [i for i in items if i.get('agent_id') == agent_id]
    return {'items': items}


@router.get('/automation/tasks')
def automation_tasks(request: Request, group_id: int | None = Query(default=None, gt=0),
                     user=Depends(identity)):
    allowed = {group_id} if group_id is not None and user.group(group_id) else _readable_groups(user)
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'automation_tasks',
                   WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc()).limit(100)))
    return {'items': [_dump(r) for r in rows]}
