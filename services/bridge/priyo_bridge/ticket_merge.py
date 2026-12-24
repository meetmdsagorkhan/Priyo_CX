"""Merge and split tickets.

Honest scope — read this before assuming Zoho parity
-----------------------------------------------------
Native Zammad 7.3.0 exposes no documented merge/split endpoint that
this bridge could verify without a live system, so neither operation
moves article rows between tickets. Copying articles would fabricate
authorship and timestamps, so both operations preserve provenance
instead:

* Merge: on the local core the merged ticket's conversation is copied
  onto the survivor with authorship, privacy, channel and original
  times preserved (each copy marked ``merged_from``), the merged
  ticket is linked as ``duplicate``, moved to the ``merged`` state and
  points at its survivor (``merged_into`` in the detail response, which
  is read-only). The originals stay readable on the merged ticket.
  On a non-local backend articles cannot be copied faithfully, so the
  merge is link-and-close there and the response says
  ``messages_carried: 0``.
* Split: a new native ticket is created from the selected articles'
  subjects and ids (not their bodies), with a private note recording
  the source ticket, the article ids and the agent. The new ticket is
  linked to the source as its child, and the source gets a private
  note recording the split. Ticket field overlays (tags,
  classification, channel, language, product) are copied to the new
  ticket; the due date is not — the split is new work.

Both operations are idempotent on ``request_id``: the same id returns
the stored result instead of merging or splitting twice.
"""
import hashlib
import json
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from .db import WorkspaceRecord
from .domain import StrictModel
from .inbox import result, ticket_summary
from .native import identity, mutation
from .ticket_conflicts import ticket_write_lock
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


def _merged_state_id(user):
    """Native state id for a merged ticket, else the closed state.

    Resolved from the current session assets, never a hard-coded id.
    Returns (state_id, state_name) or (None, None).
    """
    payload = result(user.client.get('/api/v1/signshow'))
    assets = payload.get('assets') if isinstance(payload, dict) else None
    if not isinstance(assets, dict):
        return None, None
    states = assets.get('TicketState')
    types = assets.get('TicketStateType')
    if not isinstance(states, dict) or not isinstance(types, dict):
        return None, None
    type_names = {
        int(row['id']): row.get('name')
        for row in types.values()
        if isinstance(row, dict) and type(row.get('id')) is int
    }
    merged = closed = None
    for row in states.values():
        if not isinstance(row, dict) or type(row.get('id')) is not int:
            continue
        name = type_names.get(row.get('state_type_id'))
        if name == 'merged' and merged is None:
            merged = (row['id'], row.get('name') or 'merged')
        if name == 'closed' and closed is None:
            closed = (row['id'], row.get('name') or 'closed')
    return merged or closed or (None, None)


def _post_note(user, ticket_id: int, body: str) -> int:
    response = user.client.post('/api/v1/ticket_articles', params={'expand': 'true'}, json={
        'ticket_id': ticket_id, 'body': body, 'content_type': 'text/plain',
        'type': 'note', 'sender': 'Agent', 'internal': True,
    })
    native = result(response, expected=(200, 201))
    if not isinstance(native, dict) or type(native.get('id')) is not int:
        raise HTTPException(503, 'The support service did not confirm the case note.')
    return native['id']


def _link(user, db, *, ticket_id: int, target_ticket_id: int,
          relation: str, author_id: int, group_id: int) -> str:
    from .case_links import create_case_link_record
    return create_case_link_record(
        db, ticket_id=ticket_id, target_ticket_id=target_ticket_id,
        relation=relation, author_id=author_id, group_id=group_id)


class MergePayload(StrictModel):
    request_id: UUID
    target_ticket_id: int = Field(gt=0, strict=True)


@router.post('/tickets/{id}/merge', dependencies=[Depends(mutation)])
def merge_ticket(id: int, payload: MergePayload, request: Request, user=Depends(identity)):
    if id == payload.target_ticket_id:
        raise HTTPException(422, 'A ticket cannot be merged into itself.')
    survivor = _checked(user, id, True)
    target = _checked(user, payload.target_ticket_id, True)
    record_id = hashlib.sha256(
        f'merge:{id}:{payload.target_ticket_id}:{payload.request_id}'.encode()
    ).hexdigest()[:32]
    with request.app.state.sessions() as db:
        existing = db.get(WorkspaceRecord, record_id)
        if existing is not None and existing.kind == 'ticket_merges':
            return {**existing.data, 'duplicate': True}
    state_id, state_name = _merged_state_id(user)
    if state_id is None:
        raise HTTPException(503, 'No merged or closed ticket state is available. Refresh and try again.')
    # Approval-gated transitions are refused server-side, like any
    # other state change; the refusal is recorded by approval_gates.
    approved_gate = None
    with request.app.state.sessions() as gate_db:
        from .approval_gates import enforce_transition
        approved_gate = enforce_transition(
            gate_db, ticket_id=payload.target_ticket_id,
            state_id=state_id, actor_id=user.id)
    first, second = (id, payload.target_ticket_id) if id < payload.target_ticket_id else (payload.target_ticket_id, id)
    try:
        with ticket_write_lock(first):
            with ticket_write_lock(second):
                local = request.app.state.config.core_backend == 'local'
                messages_carried = 0
                if local:
                    # Priyo's own core refuses "merged" in a plain update; it is set here, after the checks above
                    # (both tickets read with write rights), in one transaction with the conversation carry-over.
                    from .core.directory import DirectoryError
                    from .core.tickets import carry_merged_messages, mark_merged
                    try:
                        with request.app.state.sessions.begin() as core_db:
                            messages_carried = carry_merged_messages(
                                core_db, payload.target_ticket_id, id, user.id)
                            mark_merged(core_db, payload.target_ticket_id, id, user.id)
                    except DirectoryError as exc:
                        raise HTTPException(exc.status, exc.message) from None
                    note = (
                        f"Ticket #{target.get('number')} "
                        f"({target.get('title') or 'Untitled'}) was merged into this ticket "
                        f"by {user.name}. Its {messages_carried} conversation "
                        f"{'entry was' if messages_carried == 1 else 'entries were'} carried over above "
                        f"with the original authors and times; ticket #{target.get('number')} is "
                        f"linked as a duplicate and now redirects here."
                    )
                    _post_note(user, id, note)
                else:
                    note = (
                        f"Ticket #{target.get('number')} "
                        f"({target.get('title') or 'Untitled'}) was merged into this ticket "
                        f"by {user.name}. The merged ticket is linked as a duplicate; "
                        f"its own conversation stays on ticket #{target.get('number')}."
                    )
                    _post_note(user, id, note)
                    response = user.client.put(
                        f'/api/v1/tickets/{payload.target_ticket_id}',
                        params={'expand': 'true'}, json={'state_id': state_id})
                    result(response)
    except httpx.HTTPError:
        raise HTTPException(409, 'The merge was not confirmed. Check both tickets before trying again.') from None
    with request.app.state.sessions.begin() as db:
        _link(user, db, ticket_id=id, target_ticket_id=payload.target_ticket_id,
              relation='duplicate', author_id=user.id,
              group_id=survivor.get('group_id') or 1)
        data = {
            'survivor_ticket_id': id,
            'survivor_number': survivor.get('number'),
            'merged_ticket_id': payload.target_ticket_id,
            'merged_number': target.get('number'),
            'merged_state_id': state_id,
            'merged_state': state_name,
            'actor_id': user.id,
            'messages_carried': messages_carried,
        }
        row = WorkspaceRecord(
            id=record_id, kind='ticket_merges',
            group_id=survivor.get('group_id') or 1, ticket_id=id,
            author_id=user.id, data=data)
        try:
            db.add(row)
            db.commit()
        except IntegrityError:
            db.rollback()
            stored = db.get(WorkspaceRecord, record_id)
            if stored is not None and stored.kind == 'ticket_merges':
                return {**stored.data, 'duplicate': True}
            raise
        if approved_gate is not None:
            from .approval_gates import consume_approval
            gate_row = db.get(WorkspaceRecord, approved_gate.id)
            if gate_row is not None:
                consume_approval(db, gate_row, user)
    return {**data, 'duplicate': False}


class SplitPayload(StrictModel):
    request_id: UUID
    article_ids: list[int] = Field(min_length=1, max_length=25)
    title: str | None = Field(default=None, max_length=200)

    @staticmethod
    def _distinct(values):
        if any(type(v) is not int or v <= 0 for v in values) or len(values) != len(set(values)):
            raise ValueError('Choose distinct positive article IDs.')
        return values


@router.post('/tickets/{id}/split', dependencies=[Depends(mutation)])
def split_ticket(id: int, payload: SplitPayload, request: Request, user=Depends(identity)):
    source = _checked(user, id, True)
    payload.article_ids = SplitPayload._distinct(payload.article_ids)
    record_id = hashlib.sha256(json.dumps({
        'split': id, 'articles': sorted(payload.article_ids),
        'request_id': str(payload.request_id),
    }, sort_keys=True).encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        existing = db.get(WorkspaceRecord, record_id)
        if existing is not None and existing.kind == 'ticket_splits':
            data = dict(existing.data)
            new_ticket = user.ticket(data['new_ticket_id'])
            return {**data, 'ticket': ticket_summary(new_ticket), 'duplicate': True}
    from .inbox import ticket_articles
    articles = ticket_articles(user, id)
    by_id = {a.get('id'): a for a in articles if isinstance(a, dict)}
    missing = [a for a in payload.article_ids if a not in by_id]
    if missing:
        raise HTTPException(422, 'The selected conversation entries do not belong to this ticket.')
    lines = []
    for article_id in payload.article_ids:
        article = by_id[article_id]
        subject = (article.get('subject') or '').strip()
        lines.append(f"- article #{article_id}" + (f" — {subject}" if subject else ""))
    title = (payload.title or '').strip() or (
        f"Split from #{source.get('number')}: {(source.get('title') or 'Untitled')[:120]}")
    body = (
        f"Split from ticket #{source.get('number')} by {user.name}.\n"
        f"Conversation entries moved by reference (the original entries stay on ticket "
        f"#{source.get('number')}):\n" + '\n'.join(lines)
    )
    data = {
        'title': title, 'group_id': source.get('group_id'),
        'customer_id': source.get('customer_id'),
        'priority_id': source.get('priority_id'), 'state': 'new',
        'article': {'subject': title, 'body': body, 'content_type': 'text/plain',
                    'type': 'note', 'sender': 'Agent', 'internal': True},
    }
    try:
        response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=data)
        native = result(response, expected=(200, 201))
        if not isinstance(native, dict) or type(native.get('id')) is not int or native['id'] <= 0:
            raise ValueError('Invalid ticket response.')
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(409, 'The split ticket was not confirmed. Check the queue before trying again.') from None
    new_id = native['id']
    try:
        with request.app.state.sessions.begin() as db:
            from .ticket_fields import get_ticket_fields, upsert_ticket_fields
            fields = get_ticket_fields(db, id)
            copied = {k: fields[k] for k in ('classification', 'product', 'language', 'tags', 'channel') if fields.get(k)}
            if copied:
                upsert_ticket_fields(
                    db, ticket_id=new_id, group_id=source.get('group_id') or 1,
                    author_id=user.id, fields=copied)
            _link(user, db, ticket_id=id, target_ticket_id=new_id,
                  relation='parent', author_id=user.id,
                  group_id=source.get('group_id') or 1)
            split_data = {
                'source_ticket_id': id,
                'source_number': source.get('number'),
                'new_ticket_id': new_id,
                'new_number': native.get('number'),
                'article_ids': payload.article_ids,
                'actor_id': user.id,
            }
            db.add(WorkspaceRecord(
                id=record_id, kind='ticket_splits',
                group_id=source.get('group_id') or 1, ticket_id=id,
                author_id=user.id, data=split_data))
            db.commit()
    except HTTPException:
        raise
    except Exception:
        # The native ticket exists; the link/fields are bridge-side and
        # must not turn a created ticket into a reported failure. The
        # split record is missing, so a retry with the same request id
        # would create a second ticket — say so plainly instead.
        raise HTTPException(409, 'The split ticket was created but its link and field copy were not saved. Open the new ticket and link it to the source ticket manually before splitting again.') from None
    source_note = 'saved'
    try:
        _post_note(user, id, (
            f"Split by {user.name}: ticket #{native.get('number')} was created from "
            f"{len(payload.article_ids)} conversation {'entry' if len(payload.article_ids) == 1 else 'entries'} "
            f"({', '.join('#' + str(a) for a in payload.article_ids)})."))
    except HTTPException:
        # The split ticket and its link already exist; a failed source
        # note must not report the split as failed.
        source_note = 'failed'
    return {**split_data, 'ticket': ticket_summary(native), 'duplicate': False,
            'source_note': source_note}
