"""SLA background enforcement for Priyo CX, Increment 28.

Closes the second half of checklist row 7 (CHECKLIST-VERIFY.md):
SLA clocks existed as on-read evaluations (``sla_routing.ticket_sla``)
and breach was only a flag — "no SLA sweep exists", "no automatic
reassignment in Phase 5". This module turns the clocks into enforced
state: a sweep evaluates every open ticket against its department
policy, records a breach / near-breach escalation, and writes an audit
row. It is safe to run repeatedly and it never sends a customer
message on its own.

What an escalation is — and is not
-----------------------------------
* An escalation is an internal flag: a ``sla_escalations`` workspace
  record (``state: open``) plus a ``workspace_audit`` row
  (``sla.escalated`` / ``sla.near_breach``). A supervisor clears it
  from the escalation list.
* It is NOT a reassignment, NOT a ticket state change, and NOT an
  outbound email. Nothing in this module calls a mail provider or a
  customer channel. When a live notification for supervisors is
  wanted, that is inc-25's rule-engine alert action consuming these
  records — see the inc-25 merge points in increment-28/README.md.

Idempotency
-----------
Each escalation has a deterministic id — a hash of ticket + clock +
deadline + SLA status — so a second sweep over the same breach finds
the existing record and does not duplicate it. A supervisor-resolved
escalation stays resolved: the sweep counts it as skipped, it does
not re-open it. A new breach (different clock, or a new deadline
after a policy change) gets a new record, because the id differs.

How it runs
-----------
Three ways, all the same sweep:

* The manager endpoint (``POST /cx/desk/sla-sweep``) runs it on
  demand under the calling manager's session.
* The pure function :func:`run_sla_sweep`, which any caller with a
  native session can invoke.
* The in-process background loop (M1, ``sla_scheduler``): one
  asyncio task started with the bridge, ticking every
  ``PRIYO_SLA_SWEEP_INTERVAL_SECONDS`` seconds (recommended 300),
  running the sweep under the dedicated service identity
  (``system:sla-sweep``). The loop is off unless the env var is set
  to a positive value AND ``BRIDGE_SERVICE_API_TOKEN`` is
  configured — see ``service_identity`` for the credential.
  There is no service identity in the bridge's request path
  (per-user native sessions only); the loop is the one place a
  server-side service session exists, and only for automation.

Datetimes
---------
All comparisons go through ``workspace.timestamp()``: SQLite drops
tzinfo on read-back, so a naive/aware comparison would crash the
sweep (the same trap increment-23 hit on conversation reopen).
``compute_ticket_sla`` takes an explicit ``now`` for the same reason
— tests pass a fixed instant instead of the wall clock.
"""
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .inbox import queue_parameters, result, ticket_articles
from .native import identity, manager, mutation
from .sla_routing import (
    _load_holidays, _load_pause_windows_for, _policy_for,
    compute_ticket_sla,
)
from .workspace import audit as record_audit, timestamp

router = APIRouter(prefix='/cx/desk')

# One page of native search per department per sweep. A larger queue
# is reported as truncated in the run record instead of silently cut.
SWEEP_PAGE_SIZE = 100
# A supervisor's flag, not a reassignment: the action recorded on a
# breached clock. Near-breach is only flagged for review.
BREACH_ACTION = 'escalate_to_supervisor'
NEAR_BREACH_ACTION = 'flag_for_review'


def _escalation_id(ticket_id, clock, deadline, sla_status):
    return hashlib.sha256(
        f'sla-escalation:{ticket_id}:{clock}:{deadline}:{sla_status}'
        .encode()).hexdigest()[:32]


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items()
            if {'full', 'change', 'read'}.intersection(rights)}


def _open_tickets(user, group_id):
    """Open native tickets for one department, or [] when the native
    search cannot be built or read. Closed tickets are excluded: a
    closed ticket's clocks are history, not something to escalate."""
    params = queue_parameters(user, view='open', group_id=group_id)
    if params is None:
        return []
    params['per_page'] = SWEEP_PAGE_SIZE
    rows = result(user.client.get('/api/v1/tickets/search', params=params))
    if not isinstance(rows, list):
        return []
    return [t for t in rows
            if isinstance(t, dict) and t.get('group_id') == group_id
            and (t.get('state') or '') != 'closed'
            and type(t.get('id')) is int]


def _decide_actions(ticket, sla, now):
    """Escalation actions for one ticket's computed SLA.

    Returns a list of action dicts (possibly empty). Only breached and
    near-breach clocks produce an action; a waiting-customer update
    clock is not ticking and is never escalated.
    """
    policy = sla.get('policy')
    if not isinstance(policy, dict):
        return []
    actions = []
    blocks = {
        'first_response': policy.get('first_response'),
        'update': policy.get('update'),
        'resolution': policy.get('resolution'),
    }
    for clock, block in blocks.items():
        if not isinstance(block, dict):
            continue
        status = block.get('status')
        if status == 'waiting_customer':
            continue
        if status == 'breached':
            action = BREACH_ACTION
        elif status == 'near_breach':
            action = NEAR_BREACH_ACTION
        else:
            continue
        deadline = block.get('deadline')
        if not isinstance(deadline, str) or not deadline:
            continue
        actions.append({
            'ticket_id': ticket['id'],
            'group_id': ticket.get('group_id'),
            'clock': clock,
            'sla_status': status,
            'action': action,
            'target_minutes': block.get('target_minutes'),
            'elapsed_minutes': block.get('elapsed_minutes'),
            'deadline': deadline,
            'policy_id': policy.get('id'),
            'policy_name': policy.get('name'),
        })
    return actions


def run_sla_sweep(sessions, user, *, now=None, group_ids=None):
    """Evaluate every open ticket and record escalations.

    Safe to run repeatedly (see the module docstring). Returns the
    run summary; the same summary is stored as a ``sla_sweep_runs``
    record. A native failure for one department or ticket is recorded
    in ``errors`` and the sweep continues with the rest — one
    unreadable ticket must not hide every other breach.
    """
    now = timestamp(now or utcnow())
    groups = sorted(group_ids) if group_ids is not None else sorted(_readable_groups(user))
    started = timestamp(utcnow())
    checked = escalated = watched = skipped_duplicate = skipped_resolved = 0
    truncated = False
    errors = []

    # Read phase: policies, holidays and pause windows first, then the
    # native ticket list and articles. No write transaction is held
    # across native reads.
    policies_by_group = {}
    holidays_by_group = {}
    pauses_by_ticket = {}
    tickets = []
    with sessions() as db:
        for group_id in groups:
            policies_by_group[group_id] = list(db.scalars(
                select(WorkspaceRecord)
                .where(WorkspaceRecord.kind == 'sla_policies',
                       WorkspaceRecord.group_id == group_id)
                .order_by(WorkspaceRecord.created_at.desc())))
            holidays_by_group[group_id] = _load_holidays(db, group_id)
    for group_id in groups:
        try:
            found = _open_tickets(user, group_id)
        except HTTPException as exc:
            errors.append({'group_id': group_id, 'error': str(exc.detail)[:200]})
            continue
        if len(found) >= SWEEP_PAGE_SIZE:
            truncated = True
        tickets.extend(found)
    if tickets:
        with sessions() as db:
            pauses_by_ticket = _load_pause_windows_for(
                db, [t['id'] for t in tickets])

    actions = []
    for ticket in tickets:
        group_id = ticket.get('group_id')
        policy = _policy_for(
            policies_by_group.get(group_id, []), ticket.get('priority_id'))
        if policy is None:
            continue
        try:
            articles = ticket_articles(user, ticket['id'])
        except HTTPException as exc:
            errors.append({'ticket_id': ticket['id'], 'error': str(exc.detail)[:200]})
            continue
        sla = compute_ticket_sla(
            policy=policy, holidays=holidays_by_group.get(group_id, set()),
            pause_windows=pauses_by_ticket.get(ticket['id'], []),
            ticket=ticket, articles=articles, now=now)
        checked += 1
        actions.extend(_decide_actions(ticket, sla, now))

    # Write phase: one transaction for the escalation rows, the run
    # record and their audit rows.
    run_id = secrets.token_hex(16)
    breached_now = []
    warned_now = []
    by_id = {t['id']: t for t in tickets}
    with sessions.begin() as db:
        for action in actions:
            record_id = _escalation_id(
                action['ticket_id'], action['clock'], action['deadline'],
                action['sla_status'])
            existing = db.get(WorkspaceRecord, record_id)
            if existing is not None:
                if (existing.data or {}).get('state') == 'resolved':
                    skipped_resolved += 1
                else:
                    skipped_duplicate += 1
                continue
            row = WorkspaceRecord(
                id=record_id, kind='sla_escalations',
                group_id=action['group_id'], ticket_id=action['ticket_id'],
                author_id=user.id,
                data={**action, 'state': 'open', 'run_id': run_id})
            db.add(row)
            db.flush()
            record_audit(
                db, row, user,
                'sla.escalated' if action['sla_status'] == 'breached'
                else 'sla.near_breach',
                {'ticket_id': action['ticket_id'], 'clock': action['clock'],
                 'action': action['action'],
                 'deadline': action['deadline']})
            if action['sla_status'] == 'breached':
                escalated += 1
                breached_now.append(action['ticket_id'])
                from .webhooks_out import enqueue_sla_breach  # round 2.9: only while webhooks are switched on
                enqueue_sla_breach(db, record_id, action, timestamp(utcnow()).isoformat())
            else:
                watched += 1
                warned_now.append(action['ticket_id'])
            # Wave 3: the owner hears about it (bell, per their preferences);
            # an unassigned ticket tells the department's agents instead.
            # Only on the sweep that first records the escalation — the
            # deterministic record id makes re-sweeps silent.
            try:
                from .core_events import notify
                ticket = by_id.get(action['ticket_id']) or {}
                kind = 'sla_breach' if action['sla_status'] == 'breached' else 'sla_warning'
                clock_label = {'first_response': 'First response', 'resolution': 'Resolution',
                               'update': 'Update'}.get(action['clock'], action['clock'])
                title = (f"SLA breached ({clock_label}): #{ticket.get('number')} {ticket.get('title') or ''}"
                         if kind == 'sla_breach' else
                         f"SLA at risk ({clock_label}): #{ticket.get('number')} {ticket.get('title') or ''}")
                owner = ticket.get('owner_id')
                recipients = [owner] if isinstance(owner, int) and owner > 1 else []
                if not recipients:
                    try:
                        from .core.inboxes import department_agents
                        recipients = [a for a, _, _ in department_agents(db, action['group_id'])]
                    except Exception:  # noqa: BLE001 - non-local backend has no core directory
                        recipients = []
                for recipient in recipients:
                    notify(db, recipient_id=recipient, ticket_id=action['ticket_id'],
                           group_id=action['group_id'], kind=kind, title=title, key=record_id)
            except Exception:  # noqa: BLE001 - a notice must never lose the escalation
                pass
        run = WorkspaceRecord(
            id=run_id, kind='sla_sweep_runs', group_id=0, ticket_id=None,
            author_id=user.id,
            data={'started_at': started.isoformat(), 'finished_at': timestamp(utcnow()).isoformat(),
                  'groups': groups, 'checked': checked, 'escalated': escalated,
                  'watched': watched, 'skipped_duplicate': skipped_duplicate,
                  'skipped_resolved': skipped_resolved,
                  'errors': errors, 'truncated': truncated})
        db.add(run)
        db.flush()
        # A quiet run (nothing breached or near breach, no errors) is kept in the 7-day run list only; the
        # tamper-evident audit chain records runs that did something, not one row every half minute.
        if escalated or watched or errors:
            record_audit(db, run, user, 'sla.sweep_completed',
                         {'checked': checked, 'escalated': escalated,
                          'watched': watched, 'errors': len(errors)})
        # Quiet run records older than 7 days are cleared. Runs with an audit entry stay: the audit chain is
        # never touched.
        cutoff = utcnow() - timedelta(days=7)
        audited = select(WorkspaceAudit.record_id).where(WorkspaceAudit.record_id == WorkspaceRecord.id)
        db.execute(delete(WorkspaceRecord).where(WorkspaceRecord.kind == 'sla_sweep_runs',
                                                 WorkspaceRecord.created_at < cutoff, ~audited.exists())
                   .execution_options(synchronize_session=False))
    # "When an SLA clock is breached / about to breach" workflow rules: once per
    # new escalation, after it is saved (the escalation-rule path).
    if breached_now or warned_now:
        from .automation import dispatch_event
        for event, ticket_ids in (('sla_breach', breached_now), ('sla_warning', warned_now)):
            for ticket_id in dict.fromkeys(ticket_ids):
                try:
                    with sessions.begin() as db:
                        dispatch_event(db, user, event=event, ticket=by_id[ticket_id], actor_id=user.id)
                except Exception as exc:  # noqa: BLE001 - one ticket's rule must not stop the others
                    errors.append({'ticket_id': ticket_id, 'error': (event + ' rules: ' + str(getattr(exc, 'detail', exc)))[:200]})
        if any(' rules: ' in str(e.get('error', '')) for e in errors):
            with sessions.begin() as db:  # the run record above was saved before the rules ran
                saved = db.get(WorkspaceRecord, run_id)
                if saved is not None:
                    saved.data = {**(saved.data or {}), 'errors': list(errors)}
    return {'run_id': run_id, 'started_at': started.isoformat(),
            'groups': groups, 'checked': checked, 'escalated': escalated,
            'watched': watched, 'skipped_duplicate': skipped_duplicate,
            'skipped_resolved': skipped_resolved, 'errors': errors,
            'truncated': truncated}


@router.post('/sla-sweep', dependencies=[Depends(manager), Depends(mutation)])
def sla_sweep(request: Request, user=Depends(identity)):
    """Run the SLA enforcement sweep for the caller's departments.

    Manager-only. Idempotent: re-running over the same breaches adds
    no duplicate escalations. Never sends a customer message.
    """
    return run_sla_sweep(request.app.state.sessions, user)


@router.get('/sla-escalations')
def list_escalations(request: Request, limit: int = 100, user=Depends(manager)):
    """Open SLA escalations for the caller's departments, newest first.

    Manager-only. A resolved escalation is hidden here; the audit log
    keeps the full history.
    """
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_escalations',
                   WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(max(1, min(limit, 200)))))
    return {'items': [
        {'id': r.id, 'group_id': r.group_id, 'ticket_id': r.ticket_id,
         **(r.data or {}), 'created_at': timestamp(r.created_at)}
        for r in rows if (r.data or {}).get('state') != 'resolved']}


@router.post('/sla-escalations/{escalation_id}/resolve', dependencies=[Depends(manager), Depends(mutation)])
def resolve_escalation(escalation_id: str, request: Request, user=Depends(identity)):
    """A supervisor clears an escalation with a note.

    The sweep will not re-open it: a later run counts the same breach
    as skipped-resolved. A genuinely new breach (another clock, or a
    new deadline after a policy change) still creates a new record.
    """
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, escalation_id)
        if row is None or row.kind != 'sla_escalations':
            raise HTTPException(404, 'SLA escalation not found.')
        user.group(row.group_id, write=True)
        data = dict(row.data or {})
        if data.get('state') == 'resolved':
            return {'id': row.id, 'state': 'resolved'}
        data['state'] = 'resolved'
        data['resolved_by'] = user.id
        data['resolved_at'] = timestamp(utcnow()).isoformat()
        row.data = data
        row.updated_at = utcnow()
        record_audit(db, row, user, 'sla.escalation_resolved',
                     {'ticket_id': row.ticket_id, 'clock': data.get('clock')})
    return {'id': row.id, 'state': 'resolved'}


@router.get('/sla-sweeps')
def list_sweeps(request: Request, limit: int = 20, user=Depends(manager)):
    """Recent sweep runs, newest first — so a missed run is visible."""
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_sweep_runs')
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(max(1, min(limit, 100)))))
    return {'items': [
        {'id': r.id, **(r.data or {}), 'created_at': timestamp(r.created_at)}
        for r in rows]}
