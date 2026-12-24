"""Per-ticket actions: follow is in ticket_collaboration; this module
holds read/unread, spam, delete, clone and send-feedback.

* Read/unread: a bridge-side read marker per agent (``ticket_reads``).
  Opening a ticket marks it read at its current ``updated_at``; marking
  unread deletes the marker, so the queue shows the ticket as unread
  again. Unread is derived, never stored as a flag on the ticket.
* Spam: a bridge flag (``ticket_flags``) plus a native state change to
  closed, through the same approval gate as any other close. The
  previous state is stored so unspam can restore it. Spam is not a
  native Zammad state; the flag is what keeps a spam ticket out of the
  open queue (see inbox.tickets).
* Delete: on the local core, delete moves the ticket to the recycle
  bin (soft delete, restorable); hard delete (purge) is only possible
  from the bin and needs an explicit confirm. The response carries
  ``clear_selection: true`` — the frontend contract is to clear the
  selected ticket/conversation at once, never reload the deleted id.
  On a non-local backend the native delete is attempted as before.
* Clone: a new native ticket copying title, department, customer,
  priority and the field overlay, with a private note recording the
  source and a ``related`` link between the two.
* Send feedback: records a feedback request for the ticket. When the
  caller is a supervisor and a manual-trigger survey definition exists
  for the department, a survey invitation is created too (same gates
  as the surveys module: suppression and frequency). Delivery itself
  is still ``pending_provider`` — no delivery provider is configured —
  so the response never claims the customer was contacted.
"""
import hashlib
import json
import secrets
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .ticket_conflicts import ticket_write_lock
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


# ---------------------------------------------------------------- read state

def _read_row_id(ticket_id: int, agent_id: int) -> str:
    return hashlib.sha256(f'read:{ticket_id}:{agent_id}'.encode()).hexdigest()[:32]


def read_markers(db, ticket_ids, agent_id: int) -> dict[int, str]:
    """Latest seen ``updated_at`` per ticket for one agent."""
    ids = [int(t) for t in ticket_ids if isinstance(t, int) and t > 0]
    result = {}
    if not ids:
        return result
    rows = list(db.scalars(
        select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'ticket_reads',
            WorkspaceRecord.ticket_id.in_(ids),
        )
    ))
    for row in rows:
        if (row.data or {}).get('agent_id') == agent_id:
            result[row.ticket_id] = (row.data or {}).get('seen_updated_at') or ''
    return result


@router.post('/tickets/{id}/read', dependencies=[Depends(mutation)])
def mark_read(id: int, request: Request, user=Depends(identity)):
    ticket = _checked(user, id)
    row_id = _read_row_id(id, user.id)
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, row_id)
        data = {'agent_id': user.id, 'seen_updated_at': ticket.get('updated_at') or '',
                'seen_at': now.isoformat()}
        if row is None:
            db.add(WorkspaceRecord(
                id=row_id, kind='ticket_reads', group_id=ticket.get('group_id') or 1,
                ticket_id=id, author_id=user.id, data=data,
                created_at=now, updated_at=now))
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
    return {'ticket_id': id, 'read': True, 'seen_updated_at': ticket.get('updated_at')}


@router.post('/tickets/{id}/unread', dependencies=[Depends(mutation)])
def mark_unread(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _read_row_id(id, user.id))
        if row is not None and row.kind == 'ticket_reads':
            db.delete(row)
    return {'ticket_id': id, 'read': False}


# ---------------------------------------------------------------- spam

def _spam_row_id(ticket_id: int) -> str:
    return hashlib.sha256(f'flag:spam:{ticket_id}'.encode()).hexdigest()[:32]


def is_spam(db, ticket_id: int) -> bool:
    row = db.get(WorkspaceRecord, _spam_row_id(ticket_id))
    return row is not None and row.kind == 'ticket_flags'


def spam_flags(db, ticket_ids) -> set[int]:
    """Ticket ids carrying a spam flag, one query for a page."""
    ids = [int(t) for t in ticket_ids if isinstance(t, int) and t > 0]
    if not ids:
        return set()
    rows = list(db.scalars(
        select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'ticket_flags',
            WorkspaceRecord.ticket_id.in_(ids),
        )
    ))
    return {row.ticket_id for row in rows if row.ticket_id in ids}


def _closed_state_id(user):
    from .inbox import result
    payload = result(user.client.get('/api/v1/signshow'))
    assets = payload.get('assets') if isinstance(payload, dict) else None
    if not isinstance(assets, dict):
        return None
    states = assets.get('TicketState')
    types = assets.get('TicketStateType')
    if not isinstance(states, dict) or not isinstance(types, dict):
        return None
    type_names = {int(r['id']): r.get('name') for r in types.values()
                  if isinstance(r, dict) and type(r.get('id')) is int}
    for row in states.values():
        if isinstance(row, dict) and type_names.get(row.get('state_type_id')) == 'closed':
            return row.get('id')
    return None


def mark_ticket_spam(user, ticket_id: int, actor_id: int, sessions) -> dict:
    """Flag + close. Shared by the single-ticket endpoint and bulk
    actions so both report the same outcome. Raises HTTPException on
    refusal; the caller reports it per ticket."""
    from .inbox import result
    ticket = _checked(user, ticket_id, True)
    state_id = _closed_state_id(user)
    if state_id is None:
        raise HTTPException(503, 'No closed ticket state is available.')
    approved_gate = None
    with sessions() as gate_db:
        from .approval_gates import enforce_transition
        approved_gate = enforce_transition(
            gate_db, ticket_id=ticket_id, state_id=state_id, actor_id=actor_id)
    with ticket_write_lock(ticket_id):
        response = user.client.put(
            f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'},
            json={'state_id': state_id})
        result(response)
        with sessions.begin() as db:
            row_id = _spam_row_id(ticket_id)
            row = db.get(WorkspaceRecord, row_id)
            data = {'flag': 'spam', 'by': actor_id,
                    'previous_state_id': ticket.get('state_id'),
                    'previous_state': ticket.get('state')}
            now = utcnow()
            if row is None:
                db.add(WorkspaceRecord(
                    id=row_id, kind='ticket_flags', group_id=ticket.get('group_id') or 1,
                    ticket_id=ticket_id, author_id=actor_id, data=data,
                    created_at=now, updated_at=now))
            else:
                row.data = data
                row.updated_at = now
                row.version += 1
            if approved_gate is not None:
                from .approval_gates import consume_approval
                gate_row = db.get(WorkspaceRecord, approved_gate.id)
                if gate_row is not None:
                    consume_approval(db, gate_row, user)
    return {'ticket_id': ticket_id, 'spam': True, 'previous_state_id': ticket.get('state_id')}


@router.post('/tickets/{id}/spam', dependencies=[Depends(mutation)])
def mark_spam(id: int, request: Request, user=Depends(identity)):
    return mark_ticket_spam(user, id, user.id, request.app.state.sessions)


@router.post('/tickets/{id}/unspam', dependencies=[Depends(mutation)])
def unmark_spam(id: int, request: Request, user=Depends(identity)):
    from .inbox import result
    ticket = _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _spam_row_id(id))
        if row is None or row.kind != 'ticket_flags':
            raise HTTPException(404, 'This ticket is not marked as spam.')
        previous_state_id = (row.data or {}).get('previous_state_id')
        db.delete(row)
    if type(previous_state_id) is int and previous_state_id > 0:
        with ticket_write_lock(id):
            response = user.client.put(
                f'/api/v1/tickets/{id}', params={'expand': 'true'},
                json={'state_id': previous_state_id})
            result(response)
    return {'ticket_id': id, 'spam': False, 'restored_state_id': previous_state_id}


# ---------------------------------------------------------------- delete / recycle bin

def _local(request):
    return request.app.state.config.core_backend == 'local'


def _recycle_json(ticket, deleted_by_name=None):
    return {'id': ticket.id, 'number': ticket.number, 'title': ticket.title,
            'group_id': ticket.group_id, 'customer_id': ticket.customer_id,
            'state': ticket.state, 'priority_id': ticket.priority,
            'deleted_at': ticket.deleted_at.isoformat() if ticket.deleted_at else None,
            'deleted_by_id': ticket.deleted_by_id, 'deleted_by': deleted_by_name,
            'created_at': ticket.created_at.isoformat() if ticket.created_at else None}


def _require_full(user, group_id):
    # Same rule as the core DELETE: deleting needs full department
    # access (or Admin), not merely change access.
    if 'full' not in user.groups.get(group_id, []) and 'admin' not in user.permissions:
        raise HTTPException(403, 'Deleting a ticket needs full access to its department.')


@router.post('/tickets/{id}/delete', dependencies=[Depends(mutation)])
def delete_ticket(id: int, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    _require_full(user, ticket.get('group_id'))
    if _local(request):
        from .core.directory import DirectoryError
        from .core.tickets import soft_delete_ticket
        try:
            with request.app.state.sessions.begin() as db:
                soft_delete_ticket(db, id, user.id)
        except DirectoryError as exc:
            raise HTTPException(exc.status, exc.message) from None
        with request.app.state.sessions.begin() as db:
            db.add(WorkspaceRecord(
                id=secrets.token_hex(16), kind='ticket_deletions',
                group_id=ticket.get('group_id') or 1, ticket_id=id,
                author_id=user.id,
                data={'number': ticket.get('number'), 'title': ticket.get('title'),
                      'status': 'recycled'}))
        return {'ticket_id': id, 'status': 'recycled', 'clear_selection': True,
                'message': 'Moved to the recycle bin. It can be restored from there.'}
    try:
        response = user.client.delete(f'/api/v1/tickets/{id}')
    except httpx.HTTPError:
        raise HTTPException(409, 'Ticket deletion was not confirmed. Check the ticket before trying again.') from None
    if response.status_code in (401, 403):
        raise HTTPException(409, 'Ticket deletion is not permitted for this account. Ask a supervisor to delete it in native administration.')
    if response.status_code == 404:
        raise HTTPException(409, 'Native ticket deletion is unavailable. The ticket was not deleted.')
    if response.status_code not in (200, 204):
        raise HTTPException(503, 'The support service could not delete this ticket.')
    with request.app.state.sessions.begin() as db:
        db.add(WorkspaceRecord(
            id=secrets.token_hex(16), kind='ticket_deletions',
            group_id=ticket.get('group_id') or 1, ticket_id=id,
            author_id=user.id,
            data={'number': ticket.get('number'), 'title': ticket.get('title')}))
    return {'ticket_id': id, 'status': 'deleted', 'clear_selection': True}


@router.get('/ticket-recycle-bin')
def ticket_recycle_bin(request: Request, user=Depends(identity)):
    """Tickets in the recycle bin for departments this person can read."""
    if not _local(request):
        return {'items': []}
    from .core.models import CoreTicket, CoreUser
    readable = [gid for gid, rights in user.groups.items()
                if {'read', 'change', 'full'}.intersection(rights)]
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(CoreTicket)
                               .where(CoreTicket.deleted_at.is_not(None),
                                      CoreTicket.group_id.in_(readable))
                               .order_by(CoreTicket.deleted_at.desc())))
        names = {row.id: (' '.join(part for part in (row.firstname, row.lastname) if part)
                          or row.email or '')
                 for row in db.scalars(select(CoreUser).where(
                     CoreUser.id.in_({r.deleted_by_id for r in rows if r.deleted_by_id} or {0})))}
        items = [_recycle_json(row, names.get(row.deleted_by_id)) for row in rows]
    return {'items': items}


def _binned_ticket(request, user, ticket_id, *, write=True):
    from .core.models import CoreTicket
    if not _local(request):
        raise HTTPException(404, 'The recycle bin is only available on the local core.')
    with request.app.state.sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        if ticket is None or ticket.deleted_at is None:
            raise HTTPException(404, 'This ticket is not in the recycle bin.')
        user.group(ticket.group_id, write)
        return ticket.group_id


@router.post('/tickets/{id}/restore', dependencies=[Depends(mutation)])
def restore_ticket_endpoint(id: int, request: Request, user=Depends(identity)):
    _binned_ticket(request, user, id)
    from .core.directory import DirectoryError
    from .core.tickets import restore_ticket
    try:
        with request.app.state.sessions.begin() as db:
            ticket = restore_ticket(db, id, user.id)
            result = _recycle_json(ticket)
    except DirectoryError as exc:
        raise HTTPException(exc.status, exc.message) from None
    return {'ticket_id': id, 'status': 'restored', 'ticket': result}


class PurgePayload(StrictModel):
    confirm: bool = False


@router.post('/tickets/{id}/purge', dependencies=[Depends(mutation)])
def purge_ticket_endpoint(id: int, payload: PurgePayload, request: Request,
                          user=Depends(identity)):
    """Hard delete, only from the recycle bin, only with confirm=true."""
    if not payload.confirm:
        raise HTTPException(422, 'Deleting for good needs an explicit confirmation.')
    _require_full(user, _binned_ticket(request, user, id))
    from .core.directory import DirectoryError
    from .core.tickets import purge_ticket
    try:
        with request.app.state.sessions.begin() as db:
            purge_ticket(db, id)
    except DirectoryError as exc:
        raise HTTPException(exc.status, exc.message) from None
    return {'ticket_id': id, 'status': 'purged', 'clear_selection': True}


# ---------------------------------------------------------------- clone

class ClonePayload(StrictModel):
    request_id: UUID
    title: str | None = Field(default=None, max_length=200)


@router.post('/tickets/{id}/clone', dependencies=[Depends(mutation)])
def clone_ticket(id: int, payload: ClonePayload, request: Request, user=Depends(identity)):
    from .inbox import result, ticket_summary
    source = _checked(user, id, True)
    record_id = hashlib.sha256(
        f'clone:{id}:{payload.request_id}'.encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        existing = db.get(WorkspaceRecord, record_id)
        if existing is not None and existing.kind == 'ticket_clones':
            new_ticket = user.ticket(existing.data['new_ticket_id'])
            return {'ticket': ticket_summary(new_ticket), 'duplicate': True,
                    **existing.data}
    title = (payload.title or '').strip() or source.get('title') or 'Untitled ticket'
    body = (f"Cloned from ticket #{source.get('number')} by {user.name}. "
            f"Title, department, customer, priority and ticket fields were copied; "
            f"the conversation was not copied.")
    data = {'title': title, 'group_id': source.get('group_id'),
            'customer_id': source.get('customer_id'),
            'priority_id': source.get('priority_id'), 'state': 'new',
            'article': {'subject': title, 'body': body, 'content_type': 'text/plain',
                        'type': 'note', 'sender': 'Agent', 'internal': True}}
    try:
        response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=data)
        native = result(response, expected=(200, 201))
        if not isinstance(native, dict) or type(native.get('id')) is not int or native['id'] <= 0:
            raise ValueError('Invalid ticket response.')
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(409, 'The cloned ticket was not confirmed. Check the queue before trying again.') from None
    new_id = native['id']
    try:
        with request.app.state.sessions.begin() as db:
            from .ticket_fields import get_ticket_fields, upsert_ticket_fields
            fields = get_ticket_fields(db, id)
            if any(fields.get(k) for k in ('due_date', 'classification', 'product', 'language', 'tags', 'channel')):
                upsert_ticket_fields(
                    db, ticket_id=new_id, group_id=source.get('group_id') or 1,
                    author_id=user.id, fields={k: v for k, v in fields.items() if v})
            from .case_links import create_case_link_record
            create_case_link_record(
                db, ticket_id=id, target_ticket_id=new_id, relation='related',
                author_id=user.id, group_id=source.get('group_id') or 1)
            clone_data = {'source_ticket_id': id, 'source_number': source.get('number'),
                          'new_ticket_id': new_id, 'new_number': native.get('number'),
                          'actor_id': user.id}
            db.add(WorkspaceRecord(
                id=record_id, kind='ticket_clones',
                group_id=source.get('group_id') or 1, ticket_id=id,
                author_id=user.id, data=clone_data))
            db.commit()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(409, 'The cloned ticket was created but its field copy and link were not saved. Open the new ticket and link it to the source ticket manually before cloning again.') from None
    return {'ticket': ticket_summary(native), 'duplicate': False, **clone_data}


# ---------------------------------------------------------------- feedback

class FeedbackPayload(StrictModel):
    survey_id: str | None = Field(default=None, max_length=64)


@router.get('/tickets/{id}/feedback')
def list_feedback(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_feedback_requests', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{
        'id': r.id, 'status': (r.data or {}).get('status', 'requested'),
        'survey_id': (r.data or {}).get('survey_id'),
        'invitation_id': (r.data or {}).get('invitation_id'),
        'requested_by': r.author_id, 'created_at': timestamp(r.created_at),
    } for r in rows]}


@router.post('/tickets/{id}/feedback', status_code=201, dependencies=[Depends(mutation)])
def request_feedback(id: int, payload: FeedbackPayload, request: Request, user=Depends(identity)):
    from .surveys import check_sendable
    from .workspace import audit
    # Real Zammad 7.3.0 returns the state NAME only with expand=true
    # (see surveys.create_invitation); the plain read carries state_id
    # only, so the closure check below would refuse every closed
    # ticket. Read the expanded ticket, with the same group check
    # _checked performs.
    ticket = user.fresh_ticket(id)
    user.group(ticket.get('group_id'), True)
    survey = None
    invitation_id = None
    status = 'requested'
    with request.app.state.sessions() as db:
        if user.manager:
            query = select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'survey_definitions',
                WorkspaceRecord.group_id == ticket.get('group_id'))
            if payload.survey_id:
                survey = db.get(WorkspaceRecord, payload.survey_id)
                if survey is None or survey.kind != 'survey_definitions':
                    raise HTTPException(404, 'Survey not found.')
            else:
                rows = list(db.scalars(query.order_by(WorkspaceRecord.created_at.desc())))
                survey = next((r for r in rows if (r.data or {}).get('trigger') == 'manual'
                               and (r.data or {}).get('active')), None)
            if survey is not None:
                data = survey.data or {}
                if data.get('trigger') == 'ticket_closed' and ticket.get('state') != 'closed':
                    raise HTTPException(409, 'This survey triggers on ticket closure: the ticket is not closed yet.')
                ok, reason = check_sendable(
                    db, ticket.get('customer_id'), data.get('channel', 'portal'),
                    survey.group_id)
                if not ok:
                    raise HTTPException(409, f'Survey not sent: {reason}.')
                invitation = WorkspaceRecord(
                    id=secrets.token_hex(16), kind='survey_invitations',
                    group_id=survey.group_id, ticket_id=id, author_id=user.id,
                    data={'survey_id': survey.id, 'survey_kind': data.get('kind'),
                          'channel': data.get('channel', 'portal'),
                          'customer_id': ticket.get('customer_id'),
                          'status': 'invited', 'delivery': 'pending_provider',
                          'delivery_note': 'Invitation recorded. No delivery provider is configured; nothing was sent.'},
                )
                db.add(invitation)
                db.flush()
                audit(db, invitation, user, 'survey.invitation_created',
                      {'survey_id': survey.id, 'customer_id': ticket.get('customer_id'),
                       'channel': data.get('channel', 'portal')})
                invitation_id = invitation.id
                status = 'invited'
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='ticket_feedback_requests',
            group_id=ticket.get('group_id') or 1, ticket_id=id, author_id=user.id,
            data={'survey_id': survey.id if survey is not None else payload.survey_id,
                  'invitation_id': invitation_id, 'status': status,
                  'delivery': 'pending_provider'},
        )
        db.add(row)
        db.commit()
    note = ('Feedback requested. No delivery provider is configured, so nothing was sent yet.'
            if status == 'requested' else
            'Survey invitation recorded. No delivery provider is configured, so nothing was sent yet.')
    return {'id': row.id, 'ticket_id': id, 'status': status,
            'survey_id': survey.id if survey is not None else payload.survey_id,
            'invitation_id': invitation_id, 'delivery': 'pending_provider', 'note': note}
