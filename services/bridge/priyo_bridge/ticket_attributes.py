"""Round 2.6 — custom attribute values on tickets.

The definitions are the department's custom ticket fields (Setup › Customization › Layouts & fields,
``setup_fields`` with module 'ticket'). Until now only the definitions existed; this module stores each
ticket's values beside it (one WorkspaceRecord per ticket, kind 'ticket_attributes'), checks every value
against its field's type and options, and honours the field permissions (Read & Write / Read Only /
Don't show) for the agent's profile.

Not stored here: lookup fields (they point at another record, which needs a picker of its own), formula
fields (computed, never typed) and encrypted fields (they need their own key handling). Those are listed
as read-only with the reason, never silently dropped.
"""
import hashlib
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .setup_common import chain_audit, list_kind
from .ticket_conflicts import ticket_write_lock

router = APIRouter(prefix='/cx/desk')

NOT_EDITABLE = {
    'lookup': 'Links to another record; not filled in on tickets yet.',
    'formula': 'Worked out from other fields; not typed in.',
    'encrypted': 'Encrypted fields are not stored on tickets yet.',
}
TEXT_LIMIT = {'text': 255, 'textarea': 5000, 'email': 200, 'phone': 40, 'url': 500}
_EMAIL = re.compile(r'^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$')
_PHONE = re.compile(r'^\+?[0-9 ()\-.]{3,40}$')
ADMIN_PROFILE, AGENT_PROFILE = 'Support Administrator', 'Agent'


def _row_id(ticket_id: int) -> str:
    return hashlib.sha256(f'ticket_attributes:{ticket_id}'.encode()).hexdigest()[:32]


def definitions(db, group_id: int) -> list[dict]:
    """The department's active custom ticket fields, oldest first (the order they were added)."""
    items = [i for i in list_kind(db, 'setup_fields', group_id, limit=500)
             if (i['data'] or {}).get('module') == 'ticket' and (i['data'] or {}).get('active', True)]
    items.reverse()
    out = []
    for item in items:
        d = item['data'] or {}
        out.append({'id': item['id'], 'label': d.get('label') or d.get('name'), 'name': d.get('name'),
                    'field_type': d.get('field_type', 'text'), 'required': bool(d.get('required')),
                    'options': [o for o in d.get('options') or [] if isinstance(o, str)],
                    'default_value': d.get('default_value') or ''})
    return out


def permission(db, group_id: int, user, field_id: str) -> str:
    from .setup_common import get_singleton
    saved = get_singleton(db, 'setup_field_permissions', group_id)
    by_profile = ((saved or {}).get('data') or {}).get('permissions', {}).get(field_id) or {}
    level = by_profile.get(ADMIN_PROFILE if getattr(user, 'manager', False) else AGENT_PROFILE, 'read_write')
    return {'visible': 'read_only', 'editable': 'read_write'}.get(level, level)


def clean_value(defn: dict, value):
    """The stored form of one value, or None to clear it. Raises ValueError with a reason to show."""
    kind, label = defn['field_type'], defn['label']
    if kind in NOT_EDITABLE:
        raise ValueError(f'{label}: {NOT_EDITABLE[kind]}')
    if value is None or value == '' or value == []:
        return None
    if kind in TEXT_LIMIT:
        if not isinstance(value, str):
            raise ValueError(f'{label} must be text.')
        text = value.strip() if kind != 'textarea' else value.strip('\n').rstrip()
        if not text:
            return None
        if len(text) > TEXT_LIMIT[kind]:
            raise ValueError(f'{label} can be at most {TEXT_LIMIT[kind]} characters.')
        if kind == 'email' and not _EMAIL.match(text):
            raise ValueError(f'{label} must be one email address.')
        if kind == 'phone' and not _PHONE.match(text):
            raise ValueError(f'{label} must be a phone number.')
        if kind == 'url' and not re.match(r'^https?://[^\s]+$', text):
            raise ValueError(f'{label} must be a web address starting with http:// or https://.')
        return text
    if kind in ('integer', 'number'):
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise ValueError(f'{label} must be a whole number.')
        try:
            number = int(str(value).strip())
        except ValueError:
            raise ValueError(f'{label} must be a whole number.') from None
        if abs(number) > 10**15:
            raise ValueError(f'{label} is too large.')
        return number
    if kind in ('decimal', 'percent', 'currency'):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f'{label} must be a number.')
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation:
            raise ValueError(f'{label} must be a number.') from None
        if not number.is_finite() or abs(number) > 10**15:
            raise ValueError(f'{label} must be a number.')
        if kind == 'percent' and not 0 <= number <= 100:
            raise ValueError(f'{label} must be between 0 and 100.')
        return str(number.quantize(Decimal('0.01')) if kind == 'currency' else number.normalize())
    if kind == 'date':
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError:
            raise ValueError(f'{label} must be a date (YYYY-MM-DD).') from None
    if kind == 'datetime':
        try:
            when = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except ValueError:
            raise ValueError(f'{label} must be a date and time.') from None
        if when.tzinfo is None:
            raise ValueError(f'{label} needs a time zone.')
        return when.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    if kind == 'checkbox':
        if not isinstance(value, bool):
            raise ValueError(f'{label} is a yes/no value.')
        return value
    if kind in ('dropdown', 'coloured_picklist'):
        if value not in defn['options']:
            raise ValueError(f'{label}: choose one of its options.')
        return value
    if kind in ('multiselect', 'coloured_multiselect'):
        if not isinstance(value, list) or any(v not in defn['options'] for v in value):
            raise ValueError(f'{label}: choose from its options.')
        chosen = [o for o in defn['options'] if o in value]
        return chosen or None
    raise ValueError(f'{label} has a type that cannot be filled in.')


def stored_values(db, ticket_id: int) -> dict:
    row = db.get(WorkspaceRecord, _row_id(ticket_id))
    return dict((row.data or {}).get('values') or {}) if row is not None and row.kind == 'ticket_attributes' else {}


def view(db, ticket_id: int, group_id: int, user) -> list[dict]:
    """Each field the agent may see, with its value and whether they may change it."""
    values = stored_values(db, ticket_id)
    out = []
    for defn in definitions(db, group_id):
        level = permission(db, group_id, user, defn['id'])
        if level == 'hidden':
            continue
        out.append({**defn, 'value': values.get(defn['id']),
                    'editable': level == 'read_write' and defn['field_type'] not in NOT_EDITABLE,
                    'why_not': NOT_EDITABLE.get(defn['field_type']) or ('Read only for your profile.' if level != 'read_write' else '')})
    return out


def set_values(db, ticket_id: int, group_id: int, user, given: dict, *, check_permission=True) -> dict:
    """Validate and store a partial update ({field_id: value or None}). The caller commits.

    Returns {field_id: (before, after)} for what changed. Raises HTTPException 422 for anything unknown,
    not editable or not valid, before anything is stored.
    """
    by_id = {d['id']: d for d in definitions(db, group_id)}
    cleaned = {}
    for field_id, value in given.items():
        defn = by_id.get(field_id)
        if defn is None:
            raise HTTPException(422, 'One of the attributes does not exist in this ticket\'s department.')
        if check_permission and permission(db, group_id, user, field_id) != 'read_write':
            raise HTTPException(403, f'{defn["label"]} is read only for your profile.')
        try:
            cleaned[field_id] = clean_value(defn, value)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    row = db.get(WorkspaceRecord, _row_id(ticket_id))
    if row is None:
        row = WorkspaceRecord(id=_row_id(ticket_id), kind='ticket_attributes', group_id=group_id, ticket_id=ticket_id,
                              author_id=user.id, data={'values': {}})
        db.add(row)
        db.flush()
    values = dict((row.data or {}).get('values') or {})
    changed = {}
    for field_id, value in cleaned.items():
        before = values.get(field_id)
        if before == value:
            continue
        changed[field_id] = (before, value)
        if value is None:
            values.pop(field_id, None)
        else:
            values[field_id] = value
    if changed:
        row.data = {'values': values}
        row.group_id = group_id
        row.updated_at = utcnow()
        row.version += 1
        chain_audit(db, row, user, 'ticket.attributes_changed',
                    {'ticket_id': ticket_id, 'fields': {by_id[f]['label']: {'from': b, 'to': a} for f, (b, a) in changed.items()}})
    return changed


def missing_required(db, ticket_id: int, group_id: int) -> list[str]:
    """Labels of required attributes still empty (shown to agents; closing is not blocked by this)."""
    values = stored_values(db, ticket_id)
    return [d['label'] for d in definitions(db, group_id)
            if d['required'] and d['field_type'] not in NOT_EDITABLE and values.get(d['id']) in (None, '', [])]


def _ticket(user, ticket_id, write=False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


@router.get('/tickets/{id}/attributes')
def read_attributes(id: int, request: Request, user=Depends(identity)):
    ticket = _ticket(user, id)
    group_id = ticket.get('group_id')
    with request.app.state.sessions() as db:
        return {'ticket_id': id, 'group_id': group_id, 'items': view(db, id, group_id, user),
                'missing_required': missing_required(db, id, group_id)}


class AttributesIn(StrictModel):
    values: dict = Field(min_length=1, max_length=100)


@router.put('/tickets/{id}/attributes', dependencies=[Depends(mutation)])
def write_attributes(id: int, payload: AttributesIn, request: Request, user=Depends(identity)):
    ticket = _ticket(user, id, True)
    group_id = ticket.get('group_id')
    if any(not isinstance(k, str) or len(k) > 32 for k in payload.values):
        raise HTTPException(422, 'Unknown attribute.')
    with ticket_write_lock(id):
        with request.app.state.sessions.begin() as db:
            changed = set_values(db, id, group_id, user, payload.values)
    with request.app.state.sessions() as db:
        return {'ticket_id': id, 'changed': sorted(changed), 'items': view(db, id, group_id, user),
                'missing_required': missing_required(db, id, group_id)}


@router.get('/attributes')
def list_definitions(request: Request, group_id: int, user=Depends(identity)):
    """The department's custom ticket attributes, for pickers (macros); fields that cannot be filled in are marked."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': [{**d, 'editable': d['field_type'] not in NOT_EDITABLE, 'why_not': NOT_EDITABLE.get(d['field_type'], '')}
                          for d in definitions(db, group_id)]}
