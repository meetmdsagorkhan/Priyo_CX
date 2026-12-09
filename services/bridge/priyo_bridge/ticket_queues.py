"""Agent Queue, Team Queue and the Tags view.

Agent Queue groups one agent's open tickets by when they are due:
overdue, due within 1 hour, due within 6 hours, due later, or no due
date. The audit's columns were "Due in 6 hours and more / Overdue /
Due in 1 hour / No Due Date"; Priyo splits the middle band so a
ticket due in 2 hours is not hidden inside "6 hours and more". Due
dates come from the ticket-field overlay — a ticket with no overlay
due date is "No due date", never an invented date.

Team Queue is the same grouping per department. There is no Teams
entity in Priyo (see GAP-MAP §15/§16b), so departments — the native
groups — are the teams. "Add New Team" is not built here; it needs a
Teams entity first.

Tags view lists every tag with its ticket count, and filters to the
tickets carrying one tag. Tag data lives in the field overlay.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .native import identity

router = APIRouter(prefix='/cx/desk')

BUCKETS = ('overdue', 'due_within_1h', 'due_within_6h', 'due_later', 'no_due_date')
BUCKET_LABELS = {
    'overdue': 'Overdue',
    'due_within_1h': 'Due in 1 hour',
    'due_within_6h': 'Due in 1–6 hours',
    'due_later': 'Due later',
    'no_due_date': 'No due date',
}


def due_bucket(due_date, now=None) -> str:
    """Bucket for one overlay due-date value (ISO string or None)."""
    if not due_date:
        return 'no_due_date'
    try:
        due = datetime.fromisoformat(str(due_date).replace('Z', '+00:00'))
    except ValueError:
        return 'no_due_date'
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    seconds = (due - now).total_seconds()
    if seconds < 0:
        return 'overdue'
    if seconds <= 3600:
        return 'due_within_1h'
    if seconds <= 6 * 3600:
        return 'due_within_6h'
    return 'due_later'


def _bucketed(items, overlays, now=None):
    buckets = {key: [] for key in BUCKETS}
    for item in items:
        fields = overlays.get(item.get('id'), {})
        bucket = due_bucket(fields.get('due_date'), now)
        buckets[bucket].append({**item, 'due_date': fields.get('due_date'),
                                'tags': fields.get('tags') or []})
    return buckets


def _open_tickets(user, *, view='open', group_id=None, assets=None):
    """One page of open native tickets through the shared queue
    parameters, scoped to the caller's readable groups."""
    from .inbox import queue_parameters, result, ticket_summary
    params = queue_parameters(user, view=view, assets=assets)
    if params is None:
        return []
    if group_id:
        params['condition[ticket.group_id][operator]'] = 'is'
        params['condition[ticket.group_id][value][]'] = [str(group_id)]
    data = result(user.client.get('/api/v1/tickets/search', params=params))
    if not isinstance(data, list):
        raise HTTPException(503, 'Unexpected native ticket search response.')
    return [ticket_summary(row) for row in data
            if set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'})]


@router.get('/queues/agent')
def agent_queue(request: Request, mode: str = Query(default='countdown'),
                agent_id: int | None = Query(default=None, gt=0),
                user=Depends(identity)):
    if mode not in ('countdown', 'due_date'):
        raise HTTPException(422, 'Mode must be countdown or due_date.')
    from .inbox import ticket_filter_assets
    from .ticket_fields import ticket_field_overlays
    target = agent_id or user.id
    if target != user.id and not user.manager:
        raise HTTPException(403, 'Only a supervisor can view another agent’s queue.')
    assets = ticket_filter_assets(user)
    if target == user.id:
        items = _open_tickets(user, view='mine', assets=assets)
    else:
        # No server-side owner filter exists for another agent, so the
        # open page is filtered to that agent here and labelled.
        items = [t for t in _open_tickets(user, view='open', assets=assets)
                 if t.get('owner_id') == target][:30]
    with request.app.state.sessions() as db:
        overlays = ticket_field_overlays(db, [t['id'] for t in items])
    now = datetime.now(timezone.utc)
    buckets = _bucketed(items, overlays, now)
    if mode == 'due_date':
        dated = sorted(
            (t for t in items if overlays.get(t['id'], {}).get('due_date')),
            key=lambda t: overlays[t['id']]['due_date'])
        undated = [t for t in items if not overlays.get(t['id'], {}).get('due_date')]
        ordered = [{**t, 'due_date': overlays.get(t['id'], {}).get('due_date'),
                    'tags': overlays.get(t['id'], {}).get('tags') or []}
                   for t in dated + undated]
        return {'agent_id': target, 'mode': mode, 'buckets': buckets,
                'ordered': ordered, 'total': len(items),
                'scope': 'own open tickets' if target == user.id else 'first open page, filtered to this agent'}
    return {'agent_id': target, 'mode': mode, 'buckets': buckets,
            'total': len(items),
            'scope': 'own open tickets' if target == user.id else 'first open page, filtered to this agent'}


@router.get('/queues/teams')
def team_list(request: Request, user=Depends(identity)):
    """Departments with their open-ticket counts — the team list."""
    from .inbox import queue_parameters, result, ticket_filter_assets
    assets = ticket_filter_assets(user)
    groups = []
    for group_id in sorted(user.groups):
        params = queue_parameters(user, view='open', group_id=group_id, assets=assets)
        if params is None:
            groups.append({'group_id': group_id, 'open_count': 0})
            continue
        params['only_total_count'] = 'true'
        data = result(user.client.get('/api/v1/tickets/search', params=params))
        if not isinstance(data, dict) or type(data.get('total_count')) is not int:
            raise HTTPException(503, 'Native ticket counts are unavailable.')
        groups.append({'group_id': group_id, 'open_count': data['total_count']})
    return {'teams': groups, 'note': 'Teams are departments: no separate Teams entity exists yet.'}


@router.get('/queues/team')
def team_queue(request: Request, group_id: int = Query(gt=0),
               mode: str = Query(default='countdown'), user=Depends(identity)):
    if mode not in ('countdown', 'due_date'):
        raise HTTPException(422, 'Mode must be countdown or due_date.')
    user.group(group_id)
    from .inbox import ticket_filter_assets
    from .ticket_fields import ticket_field_overlays
    assets = ticket_filter_assets(user)
    items = _open_tickets(user, view='open', group_id=group_id, assets=assets)
    with request.app.state.sessions() as db:
        overlays = ticket_field_overlays(db, [t['id'] for t in items])
    now = datetime.now(timezone.utc)
    buckets = _bucketed(items, overlays, now)
    by_agent: dict[int, int] = {}
    for item in items:
        owner = item.get('owner_id') or 1
        by_agent[owner] = by_agent.get(owner, 0) + 1
    return {'group_id': group_id, 'mode': mode, 'buckets': buckets,
            'total': len(items), 'by_agent': by_agent,
            'scope': 'first open page in this department'}


@router.get('/queues/tags')
def tags_queue(request: Request, tag: str | None = Query(default=None, max_length=40),
               page: int = Query(default=1, ge=1, le=10000), user=Depends(identity)):
    from .inbox import ticket_summary
    from .ticket_fields import list_tags, normalize_tag, tag_ticket_ids
    with request.app.state.sessions() as db:
        tags = list_tags(db)
        items = []
        if tag:
            try:
                wanted = normalize_tag(tag)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            ids = tag_ticket_ids(db, wanted, limit=30, offset=(page - 1) * 30)
            for ticket_id in ids:
                try:
                    items.append(ticket_summary(user.ticket(ticket_id)))
                except HTTPException:
                    continue
    return {'tags': tags, 'tag': tag, 'items': items,
            'next_page': page + 1 if len(items) == 30 else None}
