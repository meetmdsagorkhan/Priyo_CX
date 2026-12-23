"""Automatic routing on ticket events, Increment 28.

Closes the second half of checklist row 8 (CHECKLIST-VERIFY.md):
routing logic existed (``sla_routing`` direct / skill / least-busy /
round-robin, with fallback queue and idempotent allocations) but ran
only when an agent invoked it manually — "No caller invokes routing
on ticket creation/event; ``worker.py`` ``project()`` does not route."
This module wires that logic to ticket events.

Where routing now happens automatically
----------------------------------------
* Ticket creation through the agent form (``inbox.create_ticket``):
  after the native ticket is confirmed, the bridge attempts routing
  best-effort and reports the outcome in the create response
  (``routing``). A routing failure never fails the creation.
* Ticket update (``inbox.change``): after a successful write, when
  the ticket is still unassigned and the update itself was not an
  assignment decision (the payload did not set ``owner_id``). An
  agent who explicitly unassigns a ticket is respected — routing
  does not immediately reassign it.
* Routing sweep (``POST /cx/desk/routing-sweep``, manager): routes
  every currently-unassigned open ticket. This is the catch-up for
  tickets created outside the bridge form — portal and widget
  tickets arrive through a customer session that cannot route, and
  webhook events arrive with no user session at all (see below).

What routing never does
-----------------------
* It never touches a ticket that already has an owner. Assignment
  is a human decision once made; only the manual paths below can
  change it. This is also what makes the update hook safe: a
  re-route cannot steal a ticket an agent just took.
* It never assigns the same ticket twice for one ticket state: the
  allocation idempotency in ``sla_routing`` (keyed on ticket +
  rule + ``updated_at``) still applies.

Manual override
---------------
* ``POST /cx/desk/tickets/{id}/route`` (existing, manual invoke)
  and a direct owner change via ``PUT /cx/desk/tickets/{id}``
  both still work. Either changes ``updated_at``, so a later
  automatic pass sees a new ticket state — and still skips the
  ticket while it has an owner.
* ``GET /cx/desk/tickets/{id}/routing`` lists the allocation
  history for a ticket, including which trigger routed it
  (``manual`` / ``created`` / ``updated`` / ``sweep``) and why a
  ticket fell back to the unassigned queue.

Webhook events and the service identity (M2)
------------------------------------------------
Routing on the Zammad webhook (``InboxEvent`` → ``worker.project``)
is NOT wired here, deliberately: the projection worker has no user
session, and routing needs one to read native assignee metadata
and to PUT the assignment. The wiring that closes this gap is the
background loop (``sla_scheduler``): once per tick it runs the
routing sweep below under the dedicated service identity
(``service_identity.build_service_identity``), so tickets that
arrive via webhooks — which carry no user session — are routed as
``system:webhook-router`` (or the channel's per-channel override).
``route_ticket_for`` / ``maybe_auto_route`` are the callables the
loop invokes; the audit rows they write carry the service actor
label (see ``workspace.audit``), never a real agent's name.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from .db import WorkspaceRecord
from .inbox import checked, queue_parameters, result
from .native import identity, manager, mutation
from .sla_routing import route_ticket_for
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

SWEEP_PAGE_SIZE = 100


def _is_unassigned(ticket):
    owner = ticket.get('owner_id') if isinstance(ticket, dict) else None
    return owner is None or owner == 1


def _is_closed(ticket):
    return isinstance(ticket, dict) and (ticket.get('state') or '') == 'closed'


def maybe_auto_route(sessions, user, ticket_id, *, trigger):
    """Attempt automatic routing for one ticket. Never raises.

    Returns ``{'attempted': False, 'reason': ...}`` when the ticket
    must not be routed (already assigned, closed, no matching rule),
    the routing outcome when it ran, or ``{'attempted': True,
    'applied': False, 'error': ...}`` when routing itself failed.
    Callers in the ticket create/update path must never let a routing
    failure fail the ticket operation — that is why this wrapper
    catches everything and reports instead of raising.
    """
    try:
        ticket = user.fresh_ticket(ticket_id)
    except Exception as exc:
        return {'attempted': False, 'trigger': trigger,
                'reason': 'ticket_unavailable',
                'error': getattr(exc, 'detail', None) or str(exc)[:200]}
    if not _is_unassigned(ticket):
        return {'attempted': False, 'trigger': trigger,
                'reason': 'already_assigned'}
    if _is_closed(ticket):
        return {'attempted': False, 'trigger': trigger,
                'reason': 'ticket_closed'}
    try:
        outcome = route_ticket_for(sessions, user, ticket_id, trigger=trigger)
    except Exception as exc:
        return {'attempted': True, 'trigger': trigger, 'applied': False,
                'error': getattr(exc, 'detail', None) or str(exc)[:200]}
    return {'attempted': True, 'trigger': trigger, **outcome}


@router.post('/routing-sweep', dependencies=[Depends(manager), Depends(mutation)])
def routing_sweep(request: Request, user=Depends(identity)):
    """Route every currently-unassigned open ticket (manager-only).

    Idempotent: tickets already routed for their current state are
    recognised by the allocation record and not assigned twice, and
    tickets with an owner are skipped outright.
    """
    return run_routing_sweep(request.app.state.sessions, user)


def run_routing_sweep(sessions, user):
    """Route every currently-unassigned open ticket for ``user``.

    Extracted from the endpoint so the background loop (M1/M2) can
    run the same sweep under the service identity: webhook-arriving
    tickets have no user session, so the loop is their automatic
    routing path. The endpoint above is unchanged — a manager
    invoking it manually gets exactly this behaviour.
    """
    readable = {gid for gid, rights in user.groups.items()
                if {'full', 'change', 'read'}.intersection(rights)}
    checked = routed = skipped = failed = 0
    truncated = False
    results = []
    for group_id in sorted(readable):
        params = queue_parameters(user, view='open', group_id=group_id)
        if params is None:
            continue
        params['per_page'] = SWEEP_PAGE_SIZE
        try:
            rows = result(user.client.get('/api/v1/tickets/search', params=params))
        except HTTPException as exc:
            results.append({'group_id': group_id, 'error': str(exc.detail)[:200]})
            failed += 1
            continue
        if not isinstance(rows, list):
            continue
        if len(rows) >= SWEEP_PAGE_SIZE:
            truncated = True
        for ticket in rows:
            if not isinstance(ticket, dict) or ticket.get('group_id') != group_id:
                continue
            if type(ticket.get('id')) is not int:
                continue
            checked += 1
            outcome = maybe_auto_route(sessions, user, ticket['id'], trigger='sweep')
            if outcome.get('applied'):
                routed += 1
            elif outcome.get('attempted'):
                failed += 1
            else:
                skipped += 1
            if len(results) < SWEEP_PAGE_SIZE:
                results.append({'ticket_id': ticket['id'], **outcome})
    return {'checked': checked, 'routed': routed, 'skipped': skipped,
            'failed': failed, 'truncated': truncated, 'results': results}


@router.get('/tickets/{id}/routing')
def routing_history(id: int, request: Request, user=Depends(identity)):
    """Allocation history for one ticket: which rule, mode and trigger
    routed it, what the outcome was, and why it fell back."""
    checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'routing_allocations',
                   WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(50)))
    return {'ticket_id': id, 'items': [
        {'id': r.id, 'group_id': r.group_id, **(r.data or {}),
         'created_at': timestamp(r.created_at)} for r in rows]}
