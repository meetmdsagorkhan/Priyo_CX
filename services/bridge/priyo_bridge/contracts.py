"""Contracts and support plans for Priyo CX (Zoho rebuild, increment-22).

Covers Zoho Desk audit §11 (Contracts) and §16 Support Plans, which
were both 3/3 MISSING in the gap map: no contract model, route or UI,
and no support plans.

What this module provides
-------------------------
* Support plans: ticket-based / unlimited, each bound to one existing
  SLA policy (``sla_policies`` rows from ``sla_routing.py`` — the SLA
  model is reused, never duplicated). CRUD + delete guard while a
  contract still references the plan.
* Contracts: owner, name, number, account, product, start/end dates,
  support plan, description, expiry notification (chosen agents),
  linked tickets. List with views / search / sort, detail, create from
  a ticket, link extra tickets.
* Expiry: computed expiry status on every read, a manager-run
  ``POST /contracts/expiry-check`` that writes one notification row
  per contract per chosen agent, and a per-agent notification list
  with acknowledge. There is NO background loop here — the scheduled
  run belongs to the automation increment (see ``build_expiry_notifications``,
  the pure worker hook point).

Two Zoho problems this design solves (audit §11)
------------------------------------------------
1. Account lookup offered to create a NEW account when the agent
   typed an existing account's name. Priyo searches first
   (``GET /desk/accounts``) and only offers create-new when the
   search genuinely returns no match; the create endpoint re-checks
   server-side and returns the existing account (``duplicate: true``)
   on an exact name match instead of creating a duplicate.
2. Typed dates were rejected by Zoho's date picker. Priyo's date
   fields accept typed dates in the documented formats
   (``YYYY-MM-DD``, ``DD MMM YYYY``, ``DD/MM/YYYY`` — day-first,
   Dhaka convention) as well as a native date picker, and the server
   re-validates with ``parse_contract_date`` instead of discarding
   the input. The error names the accepted formats.

Storage
-------
Generic ``WorkspaceRecord`` rows, like the SLA policies this builds
on — no schema migration. Kinds: ``contracts``, ``support_plans``,
``contract_ticket_links``, ``contract_expiry_notifications``,
``policy_deletions`` (tombstones, shared pattern with sla_routing).

Products
--------
Zoho's contract form has a Product lookup, but Priyo has no product
catalogue (gap map §5: no product field, no catalogue). The product
is a free-text name on the contract until a Products catalogue
exists; it is never presented as a lookup of records that do not
exist.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import date, datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select, update

from .customers import _verified_customer
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import result
from .native import identity, manager, mutation
from .workspace import audit as record_audit, checked_ticket, person, timestamp

router = APIRouter(prefix='/cx/desk')

EXPIRY_WINDOW_DAYS = 30
NOTIFY_AGENT_LIMIT = 8
CONTRACT_NUMBER_PREFIX = 'CTR'
DHAKA = ZoneInfo('Asia/Dhaka')

_MONTH_NAMES = {
    'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3,
    'apr': 4, 'april': 4, 'may': 5, 'jun': 6, 'june': 6, 'jul': 7, 'july': 7,
    'aug': 8, 'august': 8, 'sep': 9, 'sept': 9, 'september': 9, 'oct': 10,
    'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12,
}
DATE_FORMATS_HELP = 'Use YYYY-MM-DD, DD MMM YYYY (for example 31 Dec 2026), or DD/MM/YYYY.'


# ---------------------------------------------------------------- dates

def parse_contract_date(value):
    """Parse a typed contract date in any documented format.

    Accepted: ``YYYY-MM-DD``, ``YYYY/MM/DD``, ``DD/MM/YYYY``
    (day-first, Dhaka convention) and ``D MMM YYYY`` / ``D MMMM YYYY``
    with an English month name. Anything else raises ValueError with
    the accepted formats named — the input is never silently dropped.
    """
    if not isinstance(value, str):
        raise ValueError('Enter a date. ' + DATE_FORMATS_HELP)
    text = value.strip()
    match = re.fullmatch(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})', text)
    if match:
        year, month, day = (int(part) for part in match.groups())
    else:
        match = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})', text)
        if match:
            day, month, year = (int(part) for part in match.groups())
        else:
            match = re.fullmatch(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})', text)
            if match:
                day = int(match.group(1))
                month = _MONTH_NAMES.get(match.group(2).lower())
                year = int(match.group(3))
                if month is None:
                    raise ValueError('Unknown month name. ' + DATE_FORMATS_HELP)
            else:
                raise ValueError('Enter a date. ' + DATE_FORMATS_HELP)
    try:
        return date(year, month, day)
    except ValueError:
        raise ValueError('That date does not exist on the calendar. ' + DATE_FORMATS_HELP) from None


def _today():
    """Current calendar date in Priyo's timezone (Asia/Dhaka)."""
    return datetime.now(timezone.utc).astimezone(DHAKA).date()


def _parse_stored_date(value):
    """Stored ISO date string back to a date, or None when absent/bad."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def expiry_status(end_date, today=None, window_days=EXPIRY_WINDOW_DAYS):
    """``(status, days_left)`` for a contract end date.

    Status is ``no_expiry`` with no end date, ``expired`` once the end
    date has passed, ``expiring_soon`` inside the notify window,
    otherwise ``active``. ``days_left`` is negative after expiry and
    None when there is no end date.
    """
    if end_date is None:
        return 'no_expiry', None
    today = today or _today()
    days_left = (end_date - today).days
    if days_left < 0:
        return 'expired', days_left
    if days_left <= window_days:
        return 'expiring_soon', days_left
    return 'active', days_left


def expiring_contracts(contracts, today, window_days=EXPIRY_WINDOW_DAYS):
    """Active contracts (plain dicts) expiring within the window.

    Pure function — no database, no native calls. Each returned dict
    is the input contract plus ``days_left``.
    """
    found = []
    for contract in contracts:
        if (contract.get('status') or 'active') != 'active':
            continue
        end = contract.get('end_date')
        if not isinstance(end, date):
            continue
        status, days_left = expiry_status(end, today, window_days)
        if status == 'expiring_soon':
            found.append({**contract, 'days_left': days_left})
    return found


def build_expiry_notifications(contracts, today, window_days=EXPIRY_WINDOW_DAYS):
    """Worker hook point: notification work for expiring contracts.

    Pure function. Returns one entry per contract per chosen agent::

        {'contract_id', 'agent_id', 'end_date', 'days_left',
         'notification_id'}

    The ``POST /contracts/expiry-check`` endpoint persists these
    (deduplicated by ``notification_id``). A scheduled job — the
    automation increment's Schedules module — calls that endpoint on
    its cadence. No timer, loop or background thread lives here, by
    design: this increment owns the check, not its scheduling.
    """
    entries = []
    for contract in expiring_contracts(contracts, today, window_days):
        end = contract['end_date']
        for agent_id in contract.get('notify_agent_ids') or []:
            if type(agent_id) is not int or agent_id <= 0:
                continue
            entries.append({
                'contract_id': contract['id'],
                'agent_id': agent_id,
                'end_date': end,
                'days_left': contract['days_left'],
                'notification_id': notification_id_for(contract['id'], agent_id, end),
            })
    return entries


def notification_id_for(contract_id, agent_id, end_date):
    """Deterministic id: one notification per agent, contract, end date."""
    raw = f'contract_expiry:{contract_id}:{agent_id}:{end_date.isoformat()}'
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def generate_contract_number(group_id, existing_numbers):
    """First unused ``CTR-<group>-NNNN`` number for the group."""
    taken = set(existing_numbers or ())
    number = 1
    while True:
        candidate = f'{CONTRACT_NUMBER_PREFIX}-{group_id}-{number:04d}'
        if candidate not in taken:
            return candidate
        number += 1


# ---------------------------------------------------------------- helpers

def _readable_groups(user):
    return {gid for gid, rights in user.groups.items()
            if {'full', 'change', 'read'}.intersection(rights)}


def _tombstone(db, user, kind, snapshot):
    """Audit trail for a deleted plan/contract (mirrors sla_routing).

    The audit log's ``record_id`` is a foreign key to
    ``workspace_records``: audit rows written for the deleted record
    would block its deletion, so they are re-pointed at the tombstone,
    which carries the deleted record's snapshot. The chain hash lives
    inside each row's ``detail`` and is untouched, and verification
    only follows the stored ``prev`` linkage, so the chain still
    verifies. (The same tombstone+delete in sla_routing does not
    re-point, and deleting an audited policy there returns 503 —
    a latent upstream issue, not fixed here because that file is
    outside this increment's ownership.)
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


def _load_policy(db, policy_id, group_id):
    """An existing SLA policy in the same group — plans reuse it."""
    row = db.get(WorkspaceRecord, policy_id)
    if row is None or row.kind != 'sla_policies':
        raise HTTPException(422, 'Choose an SLA policy for this support plan.')
    if row.group_id != group_id:
        raise HTTPException(422, 'The SLA policy belongs to a different support group.')
    return row


def _load_plan(db, plan_id):
    row = db.get(WorkspaceRecord, plan_id)
    if row is None or row.kind != 'support_plans':
        raise HTTPException(404, 'Support plan not found.')
    return row


def _load_contract(db, contract_id, user, write=False):
    row = db.get(WorkspaceRecord, contract_id)
    if row is None or row.kind != 'contracts':
        raise HTTPException(404, 'Contract not found.')
    user.group(row.group_id, write=write)
    return row


def _validate_plan_allowance(kind, allowance):
    if kind == 'ticket_based' and allowance is None:
        raise HTTPException(422, 'Ticket-based plans need a ticket allowance (how many tickets the plan covers).')
    if kind == 'unlimited' and allowance is not None:
        raise HTTPException(422, 'Unlimited plans have no ticket allowance.')


def _serialise_plan(row, policy):
    data = dict(row.data or {})
    policy_data = dict(policy.data or {}) if policy is not None else {}
    return {
        'id': row.id, 'group_id': row.group_id,
        'name': data.get('name'), 'kind': data.get('kind'),
        'sla_policy_id': data.get('sla_policy_id'),
        'sla_policy_name': policy_data.get('name'),
        'first_response_minutes': policy_data.get('first_response_minutes'),
        'resolution_minutes': policy_data.get('resolution_minutes'),
        'ticket_allowance': data.get('ticket_allowance'),
        'description': data.get('description') or '',
        'active': bool(data.get('active', True)),
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
    }


def _serialise_contract(row, today, linked_count=0):
    data = dict(row.data or {})
    end = _parse_stored_date(data.get('end_date'))
    status, days_left = expiry_status(end, today)
    return {
        'id': row.id, 'group_id': row.group_id,
        'owner_id': data.get('owner_id'),
        'name': data.get('name'), 'number': data.get('number'),
        'account_id': data.get('account_id'),
        'account_name': data.get('account_name'),
        'product': data.get('product') or '',
        'start_date': data.get('start_date'), 'end_date': data.get('end_date'),
        'support_plan_id': data.get('support_plan_id'),
        'support_plan_name': data.get('support_plan_name'),
        'description': data.get('description') or '',
        'notify_agent_ids': data.get('notify_agent_ids') or [],
        'ticket_id': data.get('ticket_id'),
        'linked_ticket_count': linked_count,
        'status': data.get('status') or 'active',
        'expiry_status': status, 'days_left': days_left,
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
    }


def _linked_ticket_ids(db, contract_id, primary_ticket_id):
    ids = []
    if isinstance(primary_ticket_id, int) and primary_ticket_id > 0:
        ids.append(primary_ticket_id)
    rows = db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'contract_ticket_links',
        WorkspaceRecord.data['contract_id'].as_string() == contract_id))
    for row in rows:
        link = row.data or {}
        if link.get('contract_id') == contract_id and isinstance(link.get('ticket_id'), int):
            ids.append(link['ticket_id'])
    seen = set()
    ordered = []
    for ticket_id in ids:
        if ticket_id not in seen:
            seen.add(ticket_id)
            ordered.append(ticket_id)
    return ordered


def _linked_tickets(db, user, row):
    """Linked tickets with number/title/state; unreadable ones skipped."""
    items = []
    for ticket_id in _linked_ticket_ids(db, row.id, (row.data or {}).get('ticket_id')):
        try:
            ticket = user.ticket(ticket_id, expand=True)
        except HTTPException:
            continue
        items.append({
            'id': ticket_id,
            'number': ticket.get('number'),
            'title': ticket.get('title'),
            'state': ticket.get('state'),
        })
    return items


def _agent_label(user, agent_id):
    """Best-effort display name for an agent id; never blocks the page."""
    if type(agent_id) is not int or agent_id <= 0:
        return 'Unknown agent'
    try:
        response = user.client.get(f'/api/v1/users/{agent_id}')
        if response.status_code != 200 or not isinstance(response.json(), dict):
            return f'Agent #{agent_id}'
        row = response.json()
        name = ' '.join(part for part in (row.get('firstname'), row.get('lastname')) if isinstance(part, str) and part)
        return name or row.get('login') or f'Agent #{agent_id}'
    except Exception:
        return f'Agent #{agent_id}'


def _verified_account(user, account_id):
    """The native organisation, or 404 — a contract never points at a
    missing account, and the stored account_name is the native name,
    not whatever the browser typed."""
    row = result(user.client.get(f'/api/v1/organizations/{account_id}'))
    if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] != account_id:
        raise HTTPException(404, 'Account not found.')
    return row


# ---------------------------------------------------------------- accounts

@router.get('/accounts')
def search_accounts(q: str = Query(min_length=2, max_length=100), user=Depends(identity)):
    """Match existing accounts first.

    Zoho's contract form offered to create a NEW account when the
    agent typed an existing account's name (audit §11). Priyo
    searches first and only offers create-new when the search
    genuinely returns no match — the UI enforces that order, and
    ``create_account`` re-checks server-side.
    """
    response = user.client.get('/api/v1/organizations/search',
                               params={'query': q, 'per_page': 20, 'page': 1})
    if response.status_code != 200 or not isinstance(response.json(), list):
        raise HTTPException(503, 'Could not search accounts. Try again.')
    items = []
    for org in response.json():
        if not isinstance(org, dict) or type(org.get('id')) is not int:
            continue
        items.append({
            'id': org['id'],
            'name': org.get('name') or f"Account #{org['id']}",
            'active': bool(org.get('active', True)),
        })
    return {'items': items}


class NewAccount(StrictModel):
    name: str = Field(min_length=2, max_length=120)


@router.post('/accounts', status_code=201, dependencies=[Depends(mutation)])
def create_account(payload: NewAccount, user=Depends(identity)):
    """Create an account — only after the match-first search.

    An exact (case-insensitive) name match is the existing account:
    it is returned with ``duplicate: true`` and no second account is
    created. The create is refused outright when the search itself
    is unavailable, so a duplicate can never slip in unseen.
    """
    if not any(set(rights).intersection({'change', 'full'}) for rights in user.groups.values()):
        raise HTTPException(403, 'Creating an account requires a writable support department.')
    existing = search_accounts(payload.name.strip(), user)['items']
    match = next((item for item in existing
                  if item['name'].strip().casefold() == payload.name.strip().casefold()), None)
    if match is not None:
        return {'account': match, 'duplicate': True}
    row = result(user.client.post('/api/v1/organizations',
                                  json={'name': payload.name.strip(), 'active': True}),
                 expected=(200, 201))
    if not isinstance(row, dict) or type(row.get('id')) is not int:
        raise HTTPException(503, 'The account could not be created. Search the directory before trying again.')
    return {'account': {'id': row['id'], 'name': row.get('name') or payload.name.strip(),
                        'active': bool(row.get('active', True))}, 'duplicate': False}


# ---------------------------------------------------------------- support plans

class SupportPlanPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    kind: Literal['ticket_based', 'unlimited'] = 'ticket_based'
    sla_policy_id: str = Field(min_length=1, max_length=64)
    ticket_allowance: int | None = Field(default=None, gt=0, strict=True)
    description: str = Field(default='', max_length=4000)
    active: bool = True

    @model_validator(mode='after')
    def valid_allowance(self):
        if self.kind == 'ticket_based' and self.ticket_allowance is None:
            raise ValueError('Ticket-based plans need a ticket allowance (how many tickets the plan covers).')
        if self.kind == 'unlimited' and self.ticket_allowance is not None:
            raise ValueError('Unlimited plans have no ticket allowance.')
        return self


class SupportPlanUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    kind: Literal['ticket_based', 'unlimited'] | None = None
    sla_policy_id: str | None = Field(default=None, min_length=1, max_length=64)
    ticket_allowance: int | None = Field(default=None, gt=0, strict=True)
    description: str | None = Field(default=None, max_length=4000)
    active: bool | None = None


@router.get('/support-plans')
def list_support_plans(request: Request, group_id: int | None = Query(default=None, gt=0),
                       user=Depends(identity)):
    readable = _readable_groups(user)
    if group_id is not None:
        user.group(group_id)
        allowed = {group_id}
    else:
        allowed = readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'support_plans',
            WorkspaceRecord.group_id.in_(sorted(allowed))
        ).order_by(WorkspaceRecord.created_at.desc())))
        policies = {row.id: row for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'sla_policies',
            WorkspaceRecord.group_id.in_(sorted(allowed))))}
    return {'items': [_serialise_plan(row, policies.get((row.data or {}).get('sla_policy_id')))
                      for row in rows]}


@router.post('/support-plans', status_code=201, dependencies=[Depends(mutation)])
def create_support_plan(payload: SupportPlanPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        policy = _load_policy(db, payload.sla_policy_id, payload.group_id)
        data = {**payload.model_dump(exclude={'group_id'}),
                'sla_policy_name': (policy.data or {}).get('name')}
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='support_plans',
            group_id=payload.group_id, ticket_id=None,
            author_id=user.id, data=data)
        db.add(row)
        db.flush()
        record_audit(db, row, user, 'support_plan.created', {'name': payload.name})
        body = _serialise_plan(row, policy)
    return body


@router.get('/support-plans/{plan_id}')
def get_support_plan(plan_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _load_plan(db, plan_id)
        user.group(row.group_id)
        policy = db.get(WorkspaceRecord, (row.data or {}).get('sla_policy_id') or '')
        body = _serialise_plan(row, policy if policy is not None and policy.kind == 'sla_policies' else None)
    return body


@router.put('/support-plans/{plan_id}', dependencies=[Depends(mutation)])
def update_support_plan(plan_id: str, payload: SupportPlanUpdate, request: Request,
                        user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _load_plan(db, plan_id)
        user.group(row.group_id, write=True)
        data = dict(row.data or {})
        changes = payload.model_dump(exclude_unset=True, exclude_none=True)
        merged = {**data, **changes}
        if merged.get('kind') == 'unlimited':
            # Switching to unlimited clears the allowance in the same
            # edit; otherwise the old allowance would block the switch.
            merged['ticket_allowance'] = None
        _validate_plan_allowance(merged.get('kind'), merged.get('ticket_allowance'))
        policy = None
        if 'sla_policy_id' in changes:
            policy = _load_policy(db, changes['sla_policy_id'], row.group_id)
            merged['sla_policy_name'] = (policy.data or {}).get('name')
        row.data = merged
        db.flush()
        record_audit(db, row, user, 'support_plan.updated', {'name': merged.get('name')})
        if policy is None:
            policy = db.get(WorkspaceRecord, merged.get('sla_policy_id') or '')
            if policy is not None and policy.kind != 'sla_policies':
                policy = None
        body = _serialise_plan(row, policy)
    return body


@router.post('/support-plans/{plan_id}/delete', dependencies=[Depends(mutation)])
def delete_support_plan(plan_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _load_plan(db, plan_id)
        user.group(row.group_id, write=True)
        for other in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contracts',
                WorkspaceRecord.group_id == row.group_id)):
            if (other.data or {}).get('support_plan_id') == plan_id:
                raise HTTPException(409, 'This support plan is used by a contract. Move those contracts to another plan first.')
        snapshot = {'id': row.id, 'group_id': row.group_id, **row.data}
        _tombstone(db, user, 'support_plan', snapshot)
        db.delete(row)
    return {'status': 'deleted'}


# ---------------------------------------------------------------- contracts

class ContractPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    number: str = Field(default='', max_length=40)
    account_id: int = Field(gt=0, strict=True)
    product: str = Field(default='', max_length=120)
    start_date: str = Field(min_length=1, max_length=40)
    end_date: str | None = Field(default=None, min_length=1, max_length=40)
    support_plan_id: str = Field(min_length=1, max_length=64)
    description: str = Field(default='', max_length=8000)
    notify_agent_ids: list[int] = Field(default_factory=list, max_length=NOTIFY_AGENT_LIMIT)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('notify_agent_ids')
    @classmethod
    def distinct_agents(cls, value):
        if any(type(agent) is not int or agent <= 0 for agent in value) or len(value) != len(set(value)):
            raise ValueError('Notify agents must be distinct positive user IDs.')
        return value


class ContractUpdate(StrictModel):
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    account_id: int | None = Field(default=None, gt=0, strict=True)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    number: str | None = Field(default=None, min_length=1, max_length=40)
    product: str | None = Field(default=None, max_length=120)
    start_date: str | None = Field(default=None, min_length=1, max_length=40)
    end_date: str | None = Field(default=None, min_length=1, max_length=40)
    support_plan_id: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=8000)
    notify_agent_ids: list[int] | None = Field(default=None, max_length=NOTIFY_AGENT_LIMIT)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    status: Literal['active', 'cancelled'] | None = None

    @field_validator('notify_agent_ids')
    @classmethod
    def distinct_agents(cls, value):
        if value is None:
            return value
        if any(type(agent) is not int or agent <= 0 for agent in value) or len(value) != len(set(value)):
            raise ValueError('Notify agents must be distinct positive user IDs.')
        return value


def _check_contract_number(db, group_id, number, exclude_id=None):
    rows = db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'contracts', WorkspaceRecord.group_id == group_id))
    numbers = []
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        numbers.append((row.data or {}).get('number'))
    if any(isinstance(existing, str) and existing.casefold() == number.casefold() for existing in numbers):
        raise HTTPException(409, f'Contract number {number} is already used in this support group.')
    return numbers


def _validate_contract_refs(user, db, *, group_id, owner_id, plan_id, notify_agent_ids, ticket_id):
    """Owner, plan, notify agents and ticket, verified before any write."""
    person(user, owner_id)
    plan = _load_plan(db, plan_id)
    if plan.group_id != group_id:
        raise HTTPException(422, 'The support plan belongs to a different support group.')
    if not bool((plan.data or {}).get('active', True)):
        raise HTTPException(422, 'Choose an active support plan for this contract.')
    for agent_id in notify_agent_ids or []:
        person(user, agent_id)
    if ticket_id is not None:
        checked_ticket(user, ticket_id, group_id)
    return plan


@router.get('/contracts')
def list_contracts(request: Request,
                   group_id: int | None = Query(default=None, gt=0),
                   view: str = Query(default='all'),
                   q: str = Query(default='', max_length=200),
                   account_id: int | None = Query(default=None, gt=0),
                   support_plan_id: str | None = Query(default=None, max_length=64),
                   ticket_id: int | None = Query(default=None, gt=0),
                   sort: str = Query(default='created'),
                   direction: str = Query(default='desc'),
                   limit: int = Query(default=50, ge=1, le=200),
                   offset: int = Query(default=0, ge=0),
                   user=Depends(identity)):
    if view not in ('all', 'active', 'expiring_soon', 'expired', 'cancelled', 'no_expiry'):
        raise HTTPException(422, 'Unknown contract view.')
    if sort not in ('created', 'end_date', 'name', 'days_left'):
        raise HTTPException(422, 'Unknown contract sort.')
    if direction not in ('asc', 'desc'):
        raise HTTPException(422, 'Sort direction must be asc or desc.')
    readable = _readable_groups(user)
    if group_id is not None:
        user.group(group_id)
        allowed = {group_id}
    else:
        allowed = readable
    if not allowed:
        return {'items': [], 'total': 0, 'next_offset': None}
    today = _today()
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contracts',
            WorkspaceRecord.group_id.in_(sorted(allowed))
        ).order_by(WorkspaceRecord.created_at.desc())))
        link_counts = {}
        ticket_linked = set()
        for link in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_ticket_links')):
            link_data = link.data or {}
            contract_id = link_data.get('contract_id')
            if contract_id:
                link_counts[contract_id] = link_counts.get(contract_id, 0) + 1
            if ticket_id is not None and link_data.get('ticket_id') == ticket_id:
                ticket_linked.add(contract_id)
    items = []
    needle = q.strip().casefold()
    for row in rows:
        data = dict(row.data or {})
        if account_id is not None and data.get('account_id') != account_id:
            continue
        if support_plan_id is not None and data.get('support_plan_id') != support_plan_id:
            continue
        if ticket_id is not None and data.get('ticket_id') != ticket_id and row.id not in ticket_linked:
            continue
        item = _serialise_contract(row, today,
                                   linked_count=link_counts.get(row.id, 0) + (1 if data.get('ticket_id') else 0))
        if view == 'active' and not (item['status'] == 'active' and item['expiry_status'] in ('active', 'expiring_soon', 'no_expiry')):
            continue
        if view in ('expiring_soon', 'expired', 'no_expiry') and item['expiry_status'] != view:
            continue
        if view == 'cancelled' and item['status'] != 'cancelled':
            continue
        if needle and needle not in ' '.join(str(data.get(key) or '') for key in ('name', 'number', 'account_name', 'product')).casefold():
            continue
        items.append(item)

    def has_value(item):
        if sort == 'end_date':
            return item['end_date'] is not None
        if sort == 'days_left':
            return item['days_left'] is not None
        return True

    def sort_key(item):
        if sort == 'end_date':
            return item['end_date'] or ''
        if sort == 'name':
            return (item['name'] or '').casefold()
        if sort == 'days_left':
            return item['days_left'] if item['days_left'] is not None else 0
        return item['created_at'] or ''

    valued = [item for item in items if has_value(item)]
    missing = [item for item in items if not has_value(item)]
    valued.sort(key=sort_key, reverse=(direction == 'desc'))
    ordered = valued + missing
    total = len(ordered)
    page = ordered[offset:offset + limit]
    return {'items': page, 'total': total,
            'next_offset': offset + limit if offset + limit < total else None}


@router.post('/contracts', status_code=201, dependencies=[Depends(mutation)])
def create_contract(payload: ContractPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    try:
        start = parse_contract_date(payload.start_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    end = None
    if payload.end_date:
        try:
            end = parse_contract_date(payload.end_date)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if end < start:
            raise HTTPException(422, 'The contract end date must be on or after the start date.')
    owner_id = payload.owner_id or user.id
    with request.app.state.sessions.begin() as db:
        plan = _validate_contract_refs(
            user, db, group_id=payload.group_id, owner_id=owner_id,
            plan_id=payload.support_plan_id,
            notify_agent_ids=payload.notify_agent_ids, ticket_id=payload.ticket_id)
        account = _verified_account(user, payload.account_id)
        existing_numbers = [
            (row.data or {}).get('number')
            for row in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contracts',
                WorkspaceRecord.group_id == payload.group_id))]
        if payload.number:
            if any(isinstance(existing, str) and existing.casefold() == payload.number.casefold()
                   for existing in existing_numbers):
                raise HTTPException(409, f'Contract number {payload.number} is already used in this support group.')
            number = payload.number
        else:
            number = generate_contract_number(payload.group_id, existing_numbers)
        data = {
            'owner_id': owner_id,
            'name': payload.name,
            'number': number,
            'account_id': payload.account_id,
            'account_name': account.get('name'),
            'product': payload.product,
            'start_date': start.isoformat(),
            'end_date': end.isoformat() if end else None,
            'support_plan_id': payload.support_plan_id,
            'support_plan_name': (plan.data or {}).get('name'),
            'description': payload.description,
            'notify_agent_ids': list(payload.notify_agent_ids),
            'ticket_id': payload.ticket_id,
            'status': 'active',
        }
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='contracts',
            group_id=payload.group_id, ticket_id=payload.ticket_id,
            author_id=user.id, data=data)
        db.add(row)
        db.flush()
        record_audit(db, row, user, 'contract.created',
                     {'name': payload.name, 'number': number})
        body = _serialise_contract(row, _today(),
                                   linked_count=1 if payload.ticket_id else 0)
    return body


@router.get('/contracts/expiry-notifications')
def list_expiry_notifications(request: Request, user=Depends(identity)):
    """Expiry notifications addressed to the current agent.

    Registered BEFORE the ``/contracts/{contract_id}`` route so the
    literal path is not swallowed by the parameterised one. The
    staff notification bell reads these via this endpoint until the
    bell itself is wired to the kind (push-time step, see README).
    """
    today = _today()
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contract_expiry_notifications'
        ).order_by(WorkspaceRecord.created_at.desc())))
        contracts = {row.id: row for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contracts'))}
    items = []
    for row in rows:
        data = dict(row.data or {})
        if data.get('agent_id') != user.id or data.get('status') != 'pending':
            continue
        contract = contracts.get(data.get('contract_id') or '')
        end = _parse_stored_date(data.get('end_date'))
        status, days_left = expiry_status(end, today)
        items.append({
            'id': row.id,
            'contract_id': data.get('contract_id'),
            'contract_name': data.get('contract_name'),
            'contract_number': data.get('contract_number'),
            'ticket_id': data.get('ticket_id'),
            'end_date': data.get('end_date'),
            'days_left': days_left,
            'expiry_status': 'expired' if contract is None else status,
            'contract_missing': contract is None,
            'notified_at': timestamp(row.created_at),
        })
    return {'items': items}


@router.get('/contracts/{contract_id}')
def get_contract(contract_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _load_contract(db, contract_id, user)
        today = _today()
        body = _serialise_contract(
            row, today,
            linked_count=len(_linked_ticket_ids(db, row.id, (row.data or {}).get('ticket_id'))))
        body['linked_tickets'] = _linked_tickets(db, user, row)
        body['owner_name'] = _agent_label(user, body['owner_id'])
        body['notify_agents'] = [{'id': agent_id, 'name': _agent_label(user, agent_id)}
                                 for agent_id in body['notify_agent_ids']]
        plan = db.get(WorkspaceRecord, body['support_plan_id'] or '')
        policy = None
        if plan is not None and plan.kind == 'support_plans':
            policy = db.get(WorkspaceRecord, (plan.data or {}).get('sla_policy_id') or '')
        if policy is not None and policy.kind == 'sla_policies':
            policy_data = dict(policy.data or {})
            body['sla_policy'] = {
                'id': policy.id, 'name': policy_data.get('name'),
                'first_response_minutes': policy_data.get('first_response_minutes'),
                'resolution_minutes': policy_data.get('resolution_minutes'),
            }
        else:
            body['sla_policy'] = None
    return body


@router.put('/contracts/{contract_id}', dependencies=[Depends(mutation)])
def update_contract(contract_id: str, payload: ContractUpdate, request: Request,
                    user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _load_contract(db, contract_id, user, write=True)
        data = dict(row.data or {})
        changes = payload.model_dump(exclude_unset=True, exclude_none=True)
        if 'start_date' in changes:
            try:
                changes['start_date'] = parse_contract_date(changes['start_date']).isoformat()
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        if 'end_date' in changes:
            try:
                changes['end_date'] = parse_contract_date(changes['end_date']).isoformat()
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        merged = {**data, **changes}
        start = _parse_stored_date(merged.get('start_date'))
        end = _parse_stored_date(merged.get('end_date'))
        if start is not None and end is not None and end < start:
            raise HTTPException(422, 'The contract end date must be on or after the start date.')
        if 'number' in changes:
            _check_contract_number(db, row.group_id, changes['number'], exclude_id=row.id)
        if 'account_id' in changes:
            account = _verified_account(user, changes['account_id'])
            merged['account_name'] = account.get('name')
        plan = None
        if 'support_plan_id' in changes or 'owner_id' in changes or 'notify_agent_ids' in changes or 'ticket_id' in changes:
            plan = _validate_contract_refs(
                user, db, group_id=row.group_id,
                owner_id=merged.get('owner_id') or user.id,
                plan_id=merged.get('support_plan_id'),
                notify_agent_ids=merged.get('notify_agent_ids') or [],
                ticket_id=merged.get('ticket_id'))
            merged['support_plan_name'] = (plan.data or {}).get('name')
        if 'ticket_id' in changes:
            row.ticket_id = merged.get('ticket_id')
        row.data = merged
        db.flush()
        record_audit(db, row, user, 'contract.updated', {'name': merged.get('name')})
        body = _serialise_contract(row, _today(), linked_count=len(
            _linked_ticket_ids(db, row.id, merged.get('ticket_id'))))
    return body


@router.post('/contracts/{contract_id}/delete', dependencies=[Depends(mutation)])
def delete_contract(contract_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _load_contract(db, contract_id, user, write=True)
        snapshot = {'id': row.id, 'group_id': row.group_id, **row.data}
        _tombstone(db, user, 'contract', snapshot)
        for link in list(db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_ticket_links',
                WorkspaceRecord.data['contract_id'].as_string() == contract_id))):
            if (link.data or {}).get('contract_id') == contract_id:
                db.delete(link)
        for note in list(db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_expiry_notifications',
                WorkspaceRecord.data['contract_id'].as_string() == contract_id))):
            if (note.data or {}).get('contract_id') == contract_id:
                db.delete(note)
        db.delete(row)
    return {'status': 'deleted'}


# ------------------------------------------------------- contract <-> ticket

@router.get('/tickets/{ticket_id}/contracts')
def ticket_contracts(ticket_id: int, request: Request, user=Depends(identity)):
    """Contracts linked to one ticket — for the ticket-side display.

    A contract links when it was created from the ticket
    (``ticket_id`` on the row) or was linked afterwards
    (``contract_ticket_links`` rows). The TicketDesk strip that
    calls this is a push-time wiring step (TicketDesk.tsx is owned
    by another increment); the endpoint is complete here.
    """
    user.ticket(ticket_id)
    readable = _readable_groups(user)
    if not readable:
        return {'items': []}
    today = _today()
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contracts',
            WorkspaceRecord.group_id.in_(sorted(readable))
        ).order_by(WorkspaceRecord.created_at.desc())))
        linked_ids = set()
        link_counts = {}
        for link in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_ticket_links')):
            link_data = link.data or {}
            contract_id = link_data.get('contract_id')
            if contract_id:
                link_counts[contract_id] = link_counts.get(contract_id, 0) + 1
            if link_data.get('ticket_id') == ticket_id:
                linked_ids.add(contract_id)
    items = []
    for row in rows:
        data = dict(row.data or {})
        if data.get('ticket_id') != ticket_id and row.id not in linked_ids:
            continue
        items.append(_serialise_contract(
            row, today,
            linked_count=link_counts.get(row.id, 0) + (1 if data.get('ticket_id') else 0)))
    return {'items': items}


class LinkTicket(StrictModel):
    ticket_id: int = Field(gt=0, strict=True)


@router.post('/contracts/{contract_id}/tickets', status_code=201,
             dependencies=[Depends(mutation)])
def link_ticket(contract_id: str, payload: LinkTicket, request: Request,
                user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _load_contract(db, contract_id, user, write=True)
        checked_ticket(user, payload.ticket_id, row.group_id)
        data = dict(row.data or {})
        if data.get('ticket_id') == payload.ticket_id:
            return {'contract_id': row.id, 'ticket_id': payload.ticket_id, 'duplicate': True}
        for link in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_ticket_links',
                WorkspaceRecord.ticket_id == payload.ticket_id)):
            if ((link.data or {}).get('contract_id') == contract_id
                    and (link.data or {}).get('ticket_id') == payload.ticket_id):
                return {'contract_id': row.id, 'ticket_id': payload.ticket_id, 'duplicate': True}
        link = WorkspaceRecord(
            id=secrets.token_hex(16), kind='contract_ticket_links',
            group_id=row.group_id, ticket_id=payload.ticket_id,
            author_id=user.id,
            data={'contract_id': contract_id, 'ticket_id': payload.ticket_id})
        db.add(link)
        db.flush()
        record_audit(db, row, user, 'contract.ticket_linked',
                     {'ticket_id': payload.ticket_id})
    return {'contract_id': row.id, 'ticket_id': payload.ticket_id, 'duplicate': False}


@router.post('/contracts/{contract_id}/tickets/{ticket_id}/delete',
             dependencies=[Depends(mutation)])
def unlink_ticket(contract_id: str, ticket_id: int, request: Request,
                  user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _load_contract(db, contract_id, user, write=True)
        data = dict(row.data or {})
        if data.get('ticket_id') == ticket_id:
            data['ticket_id'] = None
            row.data = data
            if row.ticket_id == ticket_id:
                row.ticket_id = None
            db.flush()
            record_audit(db, row, user, 'contract.ticket_unlinked', {'ticket_id': ticket_id})
            return {'status': 'unlinked'}
        for link in list(db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_ticket_links',
                WorkspaceRecord.ticket_id == ticket_id))):
            if ((link.data or {}).get('contract_id') == contract_id
                    and (link.data or {}).get('ticket_id') == ticket_id):
                db.delete(link)
                db.flush()
                record_audit(db, row, user, 'contract.ticket_unlinked', {'ticket_id': ticket_id})
                return {'status': 'unlinked'}
    raise HTTPException(404, 'That ticket is not linked to this contract.')


# ------------------------------------------------------- customer contracts

@router.get('/customers/{customer_id}/contracts')
def customer_contracts(customer_id: int, request: Request, user=Depends(identity)):
    """Contracts for the account a customer belongs to.

    The Customers profile shows the organisation as a name only, so
    this endpoint resolves the customer's native ``organization_id``
    server-side and returns that account's contracts — the profile
    never has to guess an account id. No account, no contracts.
    """
    profile = _verified_customer(user, customer_id)
    account_id = profile.get('organization_id')
    if type(account_id) is not int or account_id <= 0:
        return {'items': [], 'account_id': None}
    readable = _readable_groups(user)
    if not readable:
        return {'items': [], 'account_id': account_id}
    today = _today()
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contracts',
            WorkspaceRecord.group_id.in_(sorted(readable))
        ).order_by(WorkspaceRecord.created_at.desc())))
    items = []
    for row in rows:
        data = dict(row.data or {})
        if data.get('account_id') != account_id:
            continue
        items.append(_serialise_contract(row, today))
    return {'items': items, 'account_id': account_id}


# ---------------------------------------------------------------- expiry

class ExpiryCheckPayload(StrictModel):
    group_id: int | None = Field(default=None, gt=0, strict=True)
    window_days: int = Field(default=EXPIRY_WINDOW_DAYS, ge=1, le=90, strict=True)


@router.post('/contracts/expiry-check', dependencies=[Depends(mutation)])
def run_expiry_check(payload: ExpiryCheckPayload, request: Request, user=Depends(manager)):
    """Flag expiring contracts and notify the chosen agents.

    One notification row per contract per chosen agent, deduplicated
    by deterministic id (same contract + agent + end date never
    notifies twice). This is the check — it does not schedule itself.
    The automation increment's Schedules module calls it on a
    cadence; until then it runs on demand from the Contracts page.
    """
    if payload.group_id is not None:
        user.group(payload.group_id)
        allowed = {payload.group_id}
    else:
        allowed = _readable_groups(user)
    if not allowed:
        return {'checked': 0, 'expiring': 0, 'notified': 0, 'already_notified': 0,
                'window_days': payload.window_days, 'items': []}
    today = _today()
    with request.app.state.sessions.begin() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'contracts',
            WorkspaceRecord.group_id.in_(sorted(allowed)))))
        contracts = []
        for row in rows:
            data = dict(row.data or {})
            contracts.append({
                'id': row.id,
                'group_id': row.group_id,
                'name': data.get('name'),
                'number': data.get('number'),
                'status': data.get('status') or 'active',
                'end_date': _parse_stored_date(data.get('end_date')),
                'notify_agent_ids': data.get('notify_agent_ids') or [],
                'ticket_id': data.get('ticket_id'),
            })
        entries = build_expiry_notifications(contracts, today, payload.window_days)
        # "Expiring" counts contracts, not notifications: a contract
        # with nobody to notify is still expiring — it just notifies
        # nobody. Counting entries instead hid exactly those cases.
        found = expiring_contracts(contracts, today, payload.window_days)
        notified = 0
        already = 0
        first_row = None
        for entry in entries:
            existing = db.get(WorkspaceRecord, entry['notification_id'])
            if existing is not None:
                already += 1
                continue
            contract = next(item for item in contracts if item['id'] == entry['contract_id'])
            note = WorkspaceRecord(
                id=entry['notification_id'],
                kind='contract_expiry_notifications',
                group_id=contract['group_id'], ticket_id=contract.get('ticket_id'),
                author_id=user.id,
                data={
                    'contract_id': entry['contract_id'],
                    'contract_name': contract.get('name'),
                    'contract_number': contract.get('number'),
                    'agent_id': entry['agent_id'],
                    'end_date': entry['end_date'].isoformat(),
                    'days_left': entry['days_left'],
                    'status': 'pending',
                    'notified_at': utcnow().isoformat(),
                })
            db.add(note)
            if first_row is None:
                first_row = note
            notified += 1
        if first_row is not None:
            db.flush()
            record_audit(db, first_row, user, 'contract.expiry_check',
                         {'checked': len(rows), 'expiring': len(found),
                          'notified': notified})
        items = [{
            'contract_id': contract['id'],
            'name': contract.get('name'),
            'number': contract.get('number'),
            'days_left': contract['days_left'],
        } for contract in found]
    return {'checked': len(rows), 'expiring': len(found), 'notified': notified,
            'already_notified': already, 'window_days': payload.window_days, 'items': items}


@router.post('/contracts/expiry-notifications/{notification_id}/acknowledge',
             dependencies=[Depends(mutation)])
def acknowledge_expiry_notification(notification_id: str, request: Request,
                                    user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, notification_id)
        if row is None or row.kind != 'contract_expiry_notifications':
            raise HTTPException(404, 'Expiry notification not found.')
        data = dict(row.data or {})
        if data.get('agent_id') != user.id and not user.manager:
            raise HTTPException(403, 'This expiry notification is addressed to another agent.')
        if data.get('status') == 'acknowledged':
            return {'status': 'acknowledged'}
        data['status'] = 'acknowledged'
        data['acknowledged_at'] = utcnow().isoformat()
        row.data = data
        db.flush()
        record_audit(db, row, user, 'contract.expiry_notification_acknowledged',
                     {'contract_id': data.get('contract_id')})
    return {'status': 'acknowledged'}
