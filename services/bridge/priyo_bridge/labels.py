"""Labels everywhere (round 2.3).

Ticket labels ("tags")
----------------------
The desk's tags lived only in the bridge overlay (``ticket_fields``). On Priyo's own core the
tickets also have tags in ``core_tags`` / ``core_ticket_tags`` (the Zendesk import writes them
there), which the desk never showed. Both stores are now one: a ticket's tags are the overlay's
plus the core's; saving a ticket's tags writes the same list to both (the core only when the
ticket exists there, so this is harmless with Zammad); rename and delete change both. Core tags
are searchable on the core as ``tag:name``.

Customer labels
---------------
``GET|PUT /cx/desk/customers/{id}/labels`` — up to 20 labels on a customer (same spelling rules
as ticket tags), one bridge record per customer, readable and writable by any agent who can see
the customer. The directory filters by them (``label=``), and a customer merge keeps both
customers' labels.

Label colours and descriptions (round 2.11)
-------------------------------------------
``PUT /cx/desk/tags/{tag}/style`` {"color", "description"}: one bridge record per label. Colours are a short fixed
list drawn from the design system's status colours, so they read in light and dark themes. A rename carries the
style to the new name (unless that label already has one); deleting the label deletes its style. ``GET /tags``
returns both.

Label report
------------
``GET /cx/desk/reports/labels?days=30`` — for each ticket label: tickets created in the window
that carry it, how many are still open, how many were closed, average first-response and
resolution hours; plus how many customers carry each label. Only tickets the agent can read.
"""
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import delete, select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .workspace import audit

router = APIRouter(prefix='/cx/desk')

MAX_LABELS = 20


# ------------------------------------------------------------------ core ticket tags


def _models():
    from .core.models import CoreTag, CoreTicket, CoreTicketTag
    return CoreTag, CoreTicket, CoreTicketTag


def core_tags(db, ticket_ids):
    """{ticket_id: [tag, ...]} from the core tables (alphabetical)."""
    CoreTag, _, CoreTicketTag = _models()
    ids = [i for i in ticket_ids if isinstance(i, int) and i > 0]
    out = {i: [] for i in ids}
    if not ids:
        return out
    rows = db.execute(select(CoreTicketTag.ticket_id, CoreTag.name).join(CoreTag, CoreTag.id == CoreTicketTag.tag_id)
                      .where(CoreTicketTag.ticket_id.in_(ids)).order_by(CoreTag.name)).all()
    for ticket_id, name in rows:
        out[ticket_id].append(name)
    return out


def _tag_row(db, name):
    CoreTag, _, _ = _models()
    tag = db.scalars(select(CoreTag).where(CoreTag.name == name)).first()
    if tag is None:
        tag = CoreTag(name=name)
        db.add(tag)
        db.flush()
    return tag


def set_core_tags(db, ticket_id, tags):
    """Make the core's tags for a ticket exactly ``tags`` (only when the core has the ticket)."""
    _, CoreTicket, CoreTicketTag = _models()
    if db.get(CoreTicket, ticket_id) is None:
        return False
    db.execute(delete(CoreTicketTag).where(CoreTicketTag.ticket_id == ticket_id))
    for name in dict.fromkeys(tags):
        db.add(CoreTicketTag(ticket_id=ticket_id, tag_id=_tag_row(db, name).id))
    db.flush()
    return True


def core_tag_ticket_ids(db, name):
    CoreTag, _, CoreTicketTag = _models()
    return list(db.scalars(select(CoreTicketTag.ticket_id).join(CoreTag, CoreTag.id == CoreTicketTag.tag_id)
                           .where(CoreTag.name == name).order_by(CoreTicketTag.ticket_id.desc())))


def core_tag_pairs(db):
    """Every (ticket_id, tag) in the core."""
    CoreTag, _, CoreTicketTag = _models()
    return db.execute(select(CoreTicketTag.ticket_id, CoreTag.name).join(CoreTag, CoreTag.id == CoreTicketTag.tag_id)).all()


def rename_core_tag(db, old, new):
    """Rename (or merge onto an existing tag); returns the ticket ids that carried ``old``."""
    CoreTag, _, CoreTicketTag = _models()
    source = db.scalars(select(CoreTag).where(CoreTag.name == old)).first()
    if source is None:
        return []
    ids = list(db.scalars(select(CoreTicketTag.ticket_id).where(CoreTicketTag.tag_id == source.id)))
    target = db.scalars(select(CoreTag).where(CoreTag.name == new)).first()
    if target is None:
        source.name = new
        db.flush()
        return ids
    have = set(db.scalars(select(CoreTicketTag.ticket_id).where(CoreTicketTag.tag_id == target.id)))
    for ticket_id in ids:
        if ticket_id not in have:
            db.add(CoreTicketTag(ticket_id=ticket_id, tag_id=target.id))
    db.execute(delete(CoreTicketTag).where(CoreTicketTag.tag_id == source.id))
    db.delete(source)
    db.flush()
    return ids


def delete_core_tag(db, name):
    CoreTag, _, CoreTicketTag = _models()
    tag = db.scalars(select(CoreTag).where(CoreTag.name == name)).first()
    if tag is None:
        return []
    ids = list(db.scalars(select(CoreTicketTag.ticket_id).where(CoreTicketTag.tag_id == tag.id)))
    db.execute(delete(CoreTicketTag).where(CoreTicketTag.tag_id == tag.id))
    db.delete(tag)
    db.flush()
    return ids


# ------------------------------------------------------------------ customer labels


def _customer_row_id(customer_id):
    return hashlib.sha256(f'customer-labels:{customer_id}'.encode()).hexdigest()[:32]


def customer_labels(db, customer_id):
    row = db.get(WorkspaceRecord, _customer_row_id(customer_id))
    labels = (row.data or {}).get('labels') if row is not None and row.kind == 'customer_labels' else None
    return [str(x) for x in labels] if isinstance(labels, list) else []


def customer_labels_many(db, customer_ids):
    ids = [i for i in customer_ids if isinstance(i, int)]
    if not ids:
        return {}
    rows = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'customer_labels', WorkspaceRecord.ticket_id.in_(ids)))
    return {r.ticket_id: [str(x) for x in (r.data or {}).get('labels') or []] for r in rows}


def all_customer_labels(db):
    """{customer_id: [labels]} for every labelled customer."""
    return {r.ticket_id: [str(x) for x in (r.data or {}).get('labels') or []]
            for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'customer_labels'))}


def store_customer_labels(db, customer_id, labels, author_id):
    row_id = _customer_row_id(customer_id)
    row = db.get(WorkspaceRecord, row_id)
    if row is None:
        row = WorkspaceRecord(id=row_id, kind='customer_labels', group_id=1, ticket_id=customer_id, author_id=author_id,
                              data={'labels': labels})
        db.add(row)
        db.flush()
    else:
        row.data = {'labels': labels}
        row.updated_at = utcnow()
        row.version += 1
    return row


def _relabel(db, change):
    count = 0
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'customer_labels')):
        labels = [str(x) for x in (row.data or {}).get('labels') or []]
        changed = change(labels)
        if changed != labels:
            row.data = {**(row.data or {}), 'labels': changed}
            row.updated_at = utcnow()
            row.version += 1
            count += 1
    return count


def rename_customer_label(db, old, new):
    return _relabel(db, lambda labels: list(dict.fromkeys(new if x == old else x for x in labels)) if old in labels else labels)


def delete_customer_label(db, name):
    return _relabel(db, lambda labels: [x for x in labels if x != name])


class CustomerLabelsIn(StrictModel):
    labels: list[str] = Field(max_length=MAX_LABELS)


@router.get('/customers/{customer_id}/labels')
def read_customer_labels(customer_id: int, request: Request, user=Depends(identity)):
    from .customers import _verified_customer
    _verified_customer(user, customer_id)
    with request.app.state.sessions() as db:
        return {'customer_id': customer_id, 'labels': customer_labels(db, customer_id)}


@router.put('/customers/{customer_id}/labels', dependencies=[Depends(mutation)])
def write_customer_labels(customer_id: int, body: CustomerLabelsIn, request: Request, user=Depends(identity)):
    from .customers import _verified_customer
    from .ticket_fields import normalize_tags
    _verified_customer(user, customer_id)
    try:
        labels = normalize_tags(body.labels)
    except ValueError as error:
        raise HTTPException(422, str(error).replace('tags per ticket', 'labels per customer')) from None
    with request.app.state.sessions.begin() as db:
        before = customer_labels(db, customer_id)
        row = store_customer_labels(db, customer_id, labels, user.id)
        audit(db, row, user, 'customer.labels_changed', {'customer_id': customer_id, 'added': [x for x in labels if x not in before],
                                                         'removed': [x for x in before if x not in labels]})
    return {'customer_id': customer_id, 'labels': labels}


def merge_customer_labels(db, user, source_id, target_id):
    """Customer merge: the kept customer keeps both customers' labels."""
    source = customer_labels(db, source_id)
    if not source:
        return []
    target = customer_labels(db, target_id)
    merged = list(dict.fromkeys(target + source))[:MAX_LABELS]
    row = store_customer_labels(db, target_id, merged, user.id)
    old = db.get(WorkspaceRecord, _customer_row_id(source_id))
    if old is not None:
        old.data = {'labels': [], 'merged_into': target_id}
        old.updated_at = utcnow()
        old.version += 1
    audit(db, row, user, 'customer.labels_merged', {'from': source_id, 'into': target_id})
    return merged


# ------------------------------------------------------------------ label report


def _hours(start, end):
    return (end - start).total_seconds() / 3600 if start and end and end >= start else None


@router.get('/reports/labels')
def label_report(request: Request, days: int = Query(default=30, ge=1, le=90), user=Depends(identity)):
    from .reports_analytics import _fetch_window_tickets, _parse_native, _window
    from .ticket_fields import ticket_field_overlays
    start_day, end_day = _window(days)
    rows, capped = _fetch_window_tickets(user, start_day, end_day)
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    rows = [r for r in rows if isinstance(r, dict) and r.get('group_id') in readable]
    with request.app.state.sessions() as db:
        overlays = ticket_field_overlays(db, [r.get('id') for r in rows])
        customers = {}
        for labels in all_customer_labels(db).values():
            for label in labels:
                customers[label] = customers.get(label, 0) + 1
    stats = {}
    unlabelled = 0
    for row in rows:
        tags = (overlays.get(row.get('id')) or {}).get('tags') or []
        if not tags:
            unlabelled += 1
            continue
        created = _parse_native(row.get('created_at'))
        first = _parse_native(row.get('first_response_at'))
        closed = _parse_native(row.get('close_at'))
        state = (row.get('state') or '').lower()
        for tag in tags:
            item = stats.setdefault(tag, {'label': tag, 'tickets': 0, 'open': 0, 'closed': 0, '_first': [], '_resolve': []})
            item['tickets'] += 1
            if state in ('closed', 'merged'):
                item['closed'] += 1
            else:
                item['open'] += 1
            if (value := _hours(created, first)) is not None:
                item['_first'].append(value)
            if state in ('closed', 'merged') and (value := _hours(created, closed)) is not None:
                item['_resolve'].append(value)
    items = []
    for item in stats.values():
        first, resolve = item.pop('_first'), item.pop('_resolve')
        item['avg_first_response_hours'] = round(sum(first) / len(first), 1) if first else None
        item['avg_resolution_hours'] = round(sum(resolve) / len(resolve), 1) if resolve else None
        item['customers'] = customers.get(item['label'], 0)
        items.append(item)
    for label, count in customers.items():
        if label not in stats:
            items.append({'label': label, 'tickets': 0, 'open': 0, 'closed': 0, 'avg_first_response_hours': None,
                          'avg_resolution_hours': None, 'customers': count})
    items.sort(key=lambda i: (-i['tickets'], -i['customers'], i['label']))
    return {'days': days, 'from': start_day.isoformat(), 'to': end_day.isoformat(), 'tickets_in_window': len(rows),
            'unlabelled_tickets': unlabelled, 'items': items, 'capped': capped, 'generated_at': utcnow().isoformat()}


# ------------------------------------------------------------------ label colours and descriptions (round 2.11)

LABEL_COLORS = ('grey', 'blue', 'green', 'amber', 'red')


def _style_id(tag):
    return hashlib.sha256(f'label-style:{tag}'.encode()).hexdigest()[:32]


def _styled(row):
    data = (row.data or {}) if row is not None and row.kind == 'label_styles' else {}
    return bool(data.get('tag') and (data.get('color') or data.get('description')))


def label_styles(db):
    """{tag: {'color', 'description'}} for every label that has a style. A cleared style keeps its (empty) record,
    because audit rows point at it."""
    return {row.data['tag']: {'color': row.data.get('color'), 'description': row.data.get('description') or ''}
            for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'label_styles')) if _styled(row)}


def _put_style(db, tag, color, description, author_id):
    row = db.get(WorkspaceRecord, _style_id(tag))
    data = {'tag': tag, 'color': color, 'description': description}
    if row is None:
        row = WorkspaceRecord(id=_style_id(tag), kind='label_styles', group_id=1, author_id=author_id, data=data)
        db.add(row)
        db.flush()
    else:
        row.data, row.updated_at = data, utcnow()
        row.version += 1
    return row


def move_label_style(db, old, new):
    row = db.get(WorkspaceRecord, _style_id(old))
    if not _styled(row):
        return
    if not _styled(db.get(WorkspaceRecord, _style_id(new))):
        _put_style(db, new, row.data.get('color'), row.data.get('description') or '', row.author_id)
    _put_style(db, old, None, '', row.author_id)


def delete_label_style(db, tag):
    row = db.get(WorkspaceRecord, _style_id(tag))
    if _styled(row):
        _put_style(db, tag, None, '', row.author_id)


class LabelStyleIn(StrictModel):
    color: str | None = Field(default=None, max_length=10)
    description: str = Field(default='', max_length=200)


@router.put('/tags/{tag}/style', dependencies=[Depends(mutation)])
def write_label_style(tag: str, body: LabelStyleIn, request: Request, user=Depends(identity)):
    from .ticket_fields import normalize_tag
    try:
        name = normalize_tag(tag)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if body.color is not None and body.color not in LABEL_COLORS:
        raise HTTPException(422, 'Choose one of the listed colours.')
    description = ' '.join(body.description.split())
    with request.app.state.sessions.begin() as db:
        row = _put_style(db, name, body.color, description, user.id)
        audit(db, row, user, 'label.style_changed' if body.color or description else 'label.style_cleared',
              {'tag': name, 'color': body.color})
    return {'tag': name, 'color': body.color, 'description': description}
