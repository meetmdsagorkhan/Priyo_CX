"""Department SLA policies, ticket SLA evaluation, and deterministic routing rules."""
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked, result, ticket_articles
from .native import identity, manager, mutation
from .workspace import person, timestamp

router = APIRouter(prefix='/cx/desk')


def _parse_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else None


def _sla_status(elapsed: float, target: int, warn_percent: int, met: bool) -> str:
    if met:
        return 'met' if elapsed <= target else 'breached'
    if elapsed >= target:
        return 'breached'
    if elapsed >= target * (warn_percent / 100.0):
        return 'near_breach'
    return 'on_track'


class SlaPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    first_response_minutes: int = Field(ge=5, le=10080, strict=True)
    resolution_minutes: int = Field(ge=15, le=43200, strict=True)
    warn_percent: int = Field(default=80, ge=50, le=99, strict=True)


class RoutingRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    keyword: str = Field(default='', max_length=120)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    target_owner_id: int | None = Field(default=None, gt=0, strict=True)
    set_priority_id: int | None = Field(default=None, gt=0, strict=True)
    active: bool = True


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
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_policies', WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/sla-policies', status_code=201, dependencies=[Depends(mutation)])
def create_sla_policy(payload: SlaPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.resolution_minutes < payload.first_response_minutes:
        raise HTTPException(422, 'Resolution target must be at least as long as first-response target.')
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
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/sla-policies/{policy_id}/delete', dependencies=[Depends(mutation)])
def delete_sla_policy(policy_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, policy_id)
        if row is None or row.kind != 'sla_policies':
            raise HTTPException(404, 'SLA policy not found.')
        user.group(row.group_id, write=True)
        db.delete(row)
    return {'status': 'deleted'}


@router.get('/tickets/{id}/sla')
def ticket_sla(id: int, request: Request, user=Depends(identity)):
    ticket = checked(user, id)
    group_id = ticket.get('group_id')
    priority_id = ticket.get('priority_id')
    with request.app.state.sessions() as db:
        policies = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'sla_policies', WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    policy = next((p for p in policies if p.data.get('priority_id') == priority_id), None)
    if policy is None:
        policy = next((p for p in policies if p.data.get('priority_id') is None), None)
    if policy is None:
        return {'policy': None}

    created_dt = _parse_utc(ticket.get('created_at')) or utcnow()
    now = utcnow()
    articles = ticket_articles(user, id)
    first_agent = next(
        (_parse_utc(a.get('created_at')) for a in articles if a.get('internal') is False and a.get('sender') == 'Agent' and _parse_utc(a.get('created_at'))),
        None,
    )
    fr_end = first_agent or now
    fr_elapsed = max(0, round((fr_end - created_dt).total_seconds() / 60, 1))
    fr_target = policy.data['first_response_minutes']
    warn_pct = policy.data.get('warn_percent', 80)

    is_closed = ticket.get('state') == 'closed'
    res_end = (_parse_utc(ticket.get('updated_at')) or now) if is_closed else now
    res_elapsed = max(0, round((res_end - created_dt).total_seconds() / 60, 1))
    res_target = policy.data['resolution_minutes']

    return {
        'policy': {
            'id': policy.id,
            'name': policy.data['name'],
            'first_response': {
                'target_minutes': fr_target,
                'elapsed_minutes': fr_elapsed,
                'status': _sla_status(fr_elapsed, fr_target, warn_pct, first_agent is not None),
            },
            'resolution': {
                'target_minutes': res_target,
                'elapsed_minutes': res_elapsed,
                'status': _sla_status(res_elapsed, res_target, warn_pct, is_closed),
            },
        }
    }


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
    if payload.target_owner_id is None and payload.set_priority_id is None:
        raise HTTPException(422, 'Specify a target assignee or priority to apply.')
    if payload.target_owner_id and payload.target_owner_id != 1:
        person(user, payload.target_owner_id)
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
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/routing-rules/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_routing_rule(rule_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, rule_id)
        if row is None or row.kind != 'routing_rules':
            raise HTTPException(404, 'Routing rule not found.')
        user.group(row.group_id, write=True)
        db.delete(row)
    return {'status': 'deleted'}


@router.post('/tickets/{id}/auto-route', dependencies=[Depends(mutation)])
def auto_route_ticket(id: int, request: Request, user=Depends(identity)):
    ticket = checked(user, id, True)
    group_id = ticket.get('group_id')
    title = (ticket.get('title') or '').casefold()
    with request.app.state.sessions() as db:
        rules = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'routing_rules', WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.asc())
        ))
    matched = None
    for rule in rules:
        data = rule.data
        if not data.get('active', True):
            continue
        kw = (data.get('keyword') or '').strip().casefold()
        if kw and kw not in title:
            continue
        if data.get('priority_id') is not None and data['priority_id'] != ticket.get('priority_id'):
            continue
        matched = rule
        break
    if matched is None:
        return {'matched': None, 'applied': False}

    updates = {}
    if matched.data.get('set_priority_id') is not None:
        updates['priority_id'] = matched.data['set_priority_id']
    target_owner = matched.data.get('target_owner_id')
    if target_owner is not None:
        if target_owner != 1:
            meta = result(user.client.get('/api/v1/ticket_overview'))
            try:
                eligible = meta['form_meta']['dependencies']['group_id'][str(group_id)]['owner_id']
                if not isinstance(eligible, list) or target_owner not in eligible:
                    raise HTTPException(422, 'The routed assignee does not have full access to this department.')
            except (KeyError, TypeError):
                raise HTTPException(503, 'Could not verify department assignees.') from None
        updates['owner_id'] = target_owner
    if updates:
        result(user.client.put(f'/api/v1/tickets/{id}', params={'expand': 'true'}, json=updates))
    return {'matched': matched.data['name'], 'applied': True, 'updates': updates}
