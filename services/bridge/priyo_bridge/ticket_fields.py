"""Bridge-side ticket field overlay: due date, classification, product,
language, tags and creation channel.

Why an overlay: native Zammad 7.3.0 is authoritative for tickets, and
its ticket record has no due-date, classification, product, language,
tag or creation-channel field. These Zoho Desk fields therefore live
beside the native ticket, one WorkspaceRecord per ticket
(kind='ticket_fields'), and are merged into the detail/list responses
by inbox.py. They are never written into Zammad, and a native ticket
change never silently overwrites them.

Tags are the same store: a ticket's tags live in its overlay row, so
the tag list, rename and delete operations below all work on overlay
rows. There is no product catalogue and no language admin yet — product
is free text and language is the two locales Priyo publishes content
in (English, Bengali) — so those two fields are recorded, not
validated against a catalogue that does not exist.
"""
import hashlib
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .ticket_conflicts import (
    raise_conflict, same_instant, ticket_write_lock,
)
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

CLASSIFICATIONS = ('question', 'problem', 'feature', 'others')
LANGUAGES = ('en', 'bn')
# Creation-channel keys, same vocabulary as ticketSources.ts.
CHANNELS = (
    'email', 'whatsapp', 'facebook', 'messenger', 'telegram', 'sms',
    'phone', 'web', 'widget', 'chat', 'x',
)
MAX_TAGS = 20
MAX_TAG_LENGTH = 40
_TAG_BAD = re.compile(r'[,\x00-\x1f\x7f]')

# Classification labels are Priyo wording, not Zoho's.
CLASSIFICATION_LABELS = {
    'question': 'Question',
    'problem': 'Problem',
    'feature': 'Feature request',
    'others': 'Other',
}
LANGUAGE_LABELS = {'en': 'English', 'bn': 'Bengali'}


def fields_row_id(ticket_id: int) -> str:
    return hashlib.sha256(f'ticket_fields:{ticket_id}'.encode()).hexdigest()[:32]


def empty_fields() -> dict:
    return {
        'due_date': None, 'classification': None, 'product': None,
        'language': None, 'tags': [], 'channel': None,
    }


def normalize_tag(value) -> str:
    """One tag, normalised: trimmed, lower-cased, single spaces.

    Raises ValueError for anything that is not a storable tag.
    """
    if not isinstance(value, str):
        raise ValueError('Tags must be text.')
    tag = ' '.join(value.strip().casefold().split())
    if not tag or len(tag) > MAX_TAG_LENGTH or _TAG_BAD.search(tag):
        raise ValueError('Tags must be 1-40 characters and cannot contain commas or control characters.')
    return tag


def normalize_tags(values) -> list[str]:
    if not isinstance(values, list) or len(values) > MAX_TAGS:
        raise ValueError(f'Use at most {MAX_TAGS} tags per ticket.')
    seen: list[str] = []
    for value in values:
        tag = normalize_tag(value)
        if tag not in seen:
            seen.append(tag)
    return seen


def validate_overlay_fields(data: dict) -> dict:
    """Validate a partial overlay update. Returns the cleaned fields."""
    cleaned: dict = {}
    if 'due_date' in data and data['due_date'] is not None:
        value = data['due_date']
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError:
                raise HTTPException(422, 'Due date must be a valid date and time.') from None
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise HTTPException(422, 'Due date must include a timezone.')
        cleaned['due_date'] = value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    if 'classification' in data and data['classification'] is not None:
        if data['classification'] not in CLASSIFICATIONS:
            raise HTTPException(422, 'Classification must be question, problem, feature or others.')
        cleaned['classification'] = data['classification']
    if 'product' in data and data['product'] is not None:
        product = data['product']
        if not isinstance(product, str) or not product.strip() or len(product) > 120:
            raise HTTPException(422, 'Product must be 1-120 characters.')
        cleaned['product'] = product.strip()
    if 'language' in data and data['language'] is not None:
        if data['language'] not in LANGUAGES:
            raise HTTPException(422, 'Language must be English (en) or Bengali (bn).')
        cleaned['language'] = data['language']
    if 'tags' in data and data['tags'] is not None:
        try:
            cleaned['tags'] = normalize_tags(data['tags'])
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    if 'channel' in data and data['channel'] is not None:
        if data['channel'] not in CHANNELS:
            raise HTTPException(422, 'Channel is not a known ticket source.')
        cleaned['channel'] = data['channel']
    return cleaned


def _with_core_tags(fields: dict, core: list) -> dict:
    """Round 2.3: the ticket's tags are the overlay's plus the core's (labels.py)."""
    if core:
        fields = {**fields, 'tags': list(dict.fromkeys(list(fields.get('tags') or []) + core))}
    return fields


def _with_widget_source(db, fields_by_id: dict) -> dict:
    """Widget tickets show source 'widget' in the desk (channel column and
    Ticket fields), including ones created before the overlay carried it.
    The core channel stays 'web' — the desk public-reply path keys off it —
    so this only fills the display/creation-channel field when unset."""
    ids = [i for i, f in fields_by_id.items() if not f.get('channel')]
    if not ids:
        return fields_by_id
    try:
        from .core.models import CoreTicket
        rows = db.execute(
            select(CoreTicket.id, CoreTicket.fields).where(CoreTicket.id.in_(ids))).all()
    except Exception:  # noqa: BLE001 - no core table (native backend): overlay only
        return fields_by_id
    for ticket_id, stored in rows:
        if isinstance(stored, dict) and stored.get('source') == 'widget':
            fields_by_id[ticket_id] = {**fields_by_id[ticket_id], 'channel': 'widget'}
    return fields_by_id


def get_ticket_fields(db, ticket_id: int) -> dict:
    from .labels import core_tags
    fields = _with_core_tags(_overlay_fields(db, ticket_id), core_tags(db, [ticket_id]).get(ticket_id, []))
    return _with_widget_source(db, {ticket_id: fields})[ticket_id]


def _overlay_fields(db, ticket_id: int) -> dict:
    row = db.get(WorkspaceRecord, fields_row_id(ticket_id))
    if row is None or row.kind != 'ticket_fields':
        return empty_fields()
    data = dict(empty_fields())
    stored = row.data or {}
    for key in data:
        if key in stored:
            data[key] = stored[key]
    if not isinstance(data['tags'], list):
        data['tags'] = []
    return data


def ticket_field_overlays(db, ticket_ids) -> dict[int, dict]:
    """Overlay fields for a page of tickets, one query. Missing rows
    return the empty field set, never an error."""
    ids = [int(t) for t in ticket_ids if isinstance(t, int) and t > 0]
    result = {ticket_id: empty_fields() for ticket_id in ids}
    if not ids:
        return result
    rows = list(db.scalars(
        select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'ticket_fields',
            WorkspaceRecord.ticket_id.in_(ids),
        )
    ))
    for row in rows:
        result[row.ticket_id] = _overlay_fields(db, row.ticket_id)
    from .labels import core_tags
    for ticket_id, tags in core_tags(db, ids).items():
        result[ticket_id] = _with_core_tags(result[ticket_id], tags)
    return _with_widget_source(db, result)


def upsert_ticket_fields(db, *, ticket_id: int, group_id: int,
                         author_id: int, fields: dict) -> dict:
    """Store a partial overlay update. ``db`` must be an open session
    the caller commits; the row carries its own version so a later
    write can tell it changed."""
    row_id = fields_row_id(ticket_id)
    row = db.get(WorkspaceRecord, row_id)
    now = utcnow()
    if row is None:
        row = WorkspaceRecord(
            id=row_id, kind='ticket_fields', group_id=group_id,
            ticket_id=ticket_id, author_id=author_id,
            data={**empty_fields(), **fields},
            created_at=now, updated_at=now,
        )
        db.add(row)
    else:
        if row.kind != 'ticket_fields':
            raise HTTPException(503, 'Ticket field storage is unavailable.')
        data = dict(row.data or {})
        data.update(fields)
        row.data = data
        row.updated_at = now
        row.version += 1
    db.flush()
    if 'tags' in fields:
        from .labels import set_core_tags
        set_core_tags(db, ticket_id, fields['tags'])  # one list in both stores (only when the core has the ticket)
    return get_ticket_fields(db, ticket_id)


def tag_ticket_ids(db, tag: str, *, limit: int = 30, offset: int = 0) -> list[int]:
    """Ticket ids carrying one tag, newest overlay first. The overlay
    table is small (one row per tagged ticket); a scan is bounded by
    the tag list, not by the ticket table."""
    wanted = normalize_tag(tag)
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'ticket_fields')
        .order_by(WorkspaceRecord.updated_at.desc())
    ))
    ids = []
    for row in rows:
        tags = (row.data or {}).get('tags') or []
        if isinstance(tags, list) and wanted in tags and row.ticket_id:
            ids.append(row.ticket_id)
    from .labels import core_tag_ticket_ids
    ids = list(dict.fromkeys(ids + core_tag_ticket_ids(db, wanted)))
    return ids[offset:offset + limit]


def list_tags(db) -> list[dict]:
    """Every tag in use with its ticket count, most-used first."""
    from .labels import all_customer_labels, core_tag_pairs
    tickets: dict[str, set] = {}
    rows = list(db.scalars(
        select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ticket_fields')
    ))
    for row in rows:
        tags = (row.data or {}).get('tags') or []
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str) and tag:
                    tickets.setdefault(tag, set()).add(row.ticket_id)
    for ticket_id, tag in core_tag_pairs(db):
        tickets.setdefault(tag, set()).add(ticket_id)  # a ticket with the tag in both stores counts once
    customers: dict[str, int] = {}
    for labels in all_customer_labels(db).values():
        for label in labels:
            customers[label] = customers.get(label, 0) + 1
    names = set(tickets) | set(customers)
    from .labels import label_styles
    styles = label_styles(db)
    return [{'tag': tag, 'count': len(tickets.get(tag, ())), 'customers': customers.get(tag, 0),
             'color': (styles.get(tag) or {}).get('color'), 'description': (styles.get(tag) or {}).get('description', '')}
            for tag in sorted(names, key=lambda t: (-len(tickets.get(t, ())), -customers.get(t, 0), t))]


class TicketFieldsPayload(StrictModel):
    updated_at: str = Field(min_length=1, max_length=60)
    due_date: datetime | None = Field(default=None)
    classification: str | None = Field(default=None, max_length=40)
    product: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default=None, max_length=10)
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS)
    channel: str | None = Field(default=None, max_length=40)

    @field_validator('due_date')
    @classmethod
    def due_date_tz_aware(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError('Due date must include a timezone.')
        return value.astimezone(timezone.utc) if value is not None else None


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


@router.get('/tickets/{id}/fields')
def read_fields(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        return {'ticket_id': id, 'fields': get_ticket_fields(db, id)}


@router.put('/tickets/{id}/fields', dependencies=[Depends(mutation)])
def write_fields(id: int, payload: TicketFieldsPayload, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    # Same precheck as the native PUT: a stale view must not silently
    # overwrite fields another agent just set. The attempted values
    # in the 409 payload must be JSON-safe: the due date is a
    # datetime in the payload model, so serialise it first.
    attempted = payload.model_dump(exclude={'updated_at'}, exclude_none=True)
    if attempted.get('due_date') is not None:
        attempted['due_date'] = attempted['due_date'].isoformat().replace('+00:00', 'Z')
    if not same_instant(payload.updated_at, ticket.get('updated_at')):
        raise_conflict(
            request.app.state.sessions, ticket_id=id, actor_id=user.id,
            expected_updated_at=payload.updated_at, current=ticket,
            attempted=attempted,
            outcome='precheck_conflict')
    fields = validate_overlay_fields(
        payload.model_dump(exclude={'updated_at'}, exclude_none=True))
    if not fields:
        raise HTTPException(422, 'Choose a field to update.')
    with ticket_write_lock(id):
        with request.app.state.sessions.begin() as db:
            stored = upsert_ticket_fields(
                db, ticket_id=id, group_id=ticket.get('group_id') or 1,
                author_id=user.id, fields=fields)
    return {'ticket_id': id, 'fields': stored}


@router.get('/tags')
def tags(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return {'items': list_tags(db)}


class RenameTagPayload(StrictModel):
    new_tag: str = Field(min_length=1, max_length=MAX_TAG_LENGTH)


@router.post('/tags/{tag}/rename', dependencies=[Depends(mutation)])
def rename_tag(tag: str, payload: RenameTagPayload, request: Request, user=Depends(identity)):
    """Rename a label on every ticket (both stores) and customer; renaming onto an existing label merges them."""
    from .labels import move_label_style, rename_core_tag, rename_customer_label
    try:
        old = normalize_tag(tag)
        new = normalize_tag(payload.new_tag)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if old == new:
        raise HTTPException(422, 'Choose a different tag name.')
    touched = set()
    with request.app.state.sessions.begin() as db:
        for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ticket_fields')):
            tags = (row.data or {}).get('tags') or []
            if not isinstance(tags, list) or old not in tags:
                continue
            data = dict(row.data or {})
            data['tags'] = list(dict.fromkeys(new if t == old else t for t in tags))
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
            touched.add(row.ticket_id)
        touched.update(rename_core_tag(db, old, new))
        customers = rename_customer_label(db, old, new)
        move_label_style(db, old, new)
    return {'tag': old, 'new_tag': new, 'renamed_in': len(touched), 'customers': customers}


@router.post('/tags/{tag}/delete', dependencies=[Depends(mutation)])
def delete_tag(tag: str, request: Request, user=Depends(identity)):
    """Remove a label from every ticket (both stores) and customer."""
    from .labels import delete_core_tag, delete_customer_label, delete_label_style
    try:
        wanted = normalize_tag(tag)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    touched = set()
    with request.app.state.sessions.begin() as db:
        for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ticket_fields')):
            tags = (row.data or {}).get('tags') or []
            if not isinstance(tags, list) or wanted not in tags:
                continue
            data = dict(row.data or {})
            data['tags'] = [t for t in tags if t != wanted]
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
            touched.add(row.ticket_id)
        touched.update(delete_core_tag(db, wanted))
        customers = delete_customer_label(db, wanted)
        delete_label_style(db, wanted)
    return {'tag': wanted, 'removed_from': len(touched), 'customers': customers}
