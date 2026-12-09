"""Ticket resolution notes: editor, notify-contact, save-and-add-article.

A resolution is the agent's written answer to the ticket: what was
done and what the customer should do next. It is stored bridge-side
(kind='ticket_resolutions') and shown as a sub-tab of the ticket, not
as a conversation message, so it never leaks into the customer thread
by accident.

* Notify contact: when checked, the resolution text is also sent as an
  email reply to the customer — but only when the ticket actually has
  an email conversation (a department sender address and a customer
  email address). When it cannot be sent, the resolution is still
  saved and the response says ``notify: 'skipped_no_email'`` instead
  of pretending the customer was told.
* Save and add article: the resolution is saved and a knowledge draft
  is created from it through the existing knowledge-author flow
  (internal audience, four-eyes approval still applies before anything
  publishes). The draft id is returned so the workspace can link to it.
"""
import hashlib
import secrets
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


class ResolutionPayload(StrictModel):
    request_id: UUID
    body: str = Field(min_length=1, max_length=20000)
    notify_contact: bool = False
    save_and_add_article: bool = False
    article_title: str | None = Field(default=None, max_length=240)


@router.get('/tickets/{id}/resolutions')
def list_resolutions(id: int, request: Request, user=Depends(identity)):
    from sqlalchemy import select
    _checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_resolutions', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{
        'id': r.id, 'body': (r.data or {}).get('body', ''),
        'notify_contact': bool((r.data or {}).get('notify_contact')),
        'notify': (r.data or {}).get('notify'),
        'article_draft_id': (r.data or {}).get('article_draft_id'),
        'author_id': r.author_id, 'created_at': timestamp(r.created_at),
    } for r in rows]}


@router.post('/tickets/{id}/resolutions', status_code=201, dependencies=[Depends(mutation)])
def save_resolution(id: int, payload: ResolutionPayload, request: Request, user=Depends(identity)):
    from .inbox import group_email, single_email
    ticket = _checked(user, id, True)
    body = payload.body.strip()
    article_title = (payload.article_title or '').strip()
    if payload.save_and_add_article and not article_title:
        article_title = (ticket.get('title') or 'Untitled ticket')[:240]
    if payload.save_and_add_article and len(article_title) < 3:
        raise HTTPException(422, 'Give the knowledge article a title of at least 3 characters.')
    # Idempotent on request_id: a retry returns the saved resolution
    # instead of notifying the contact or drafting the article twice.
    record_id = hashlib.sha256(
        f'resolution:{id}:{payload.request_id}'.encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        existing = db.get(WorkspaceRecord, record_id)
        if existing is not None and existing.kind == 'ticket_resolutions':
            data = existing.data or {}
            return {'id': existing.id, 'body': data.get('body', ''),
                    'notify_contact': bool(data.get('notify_contact')),
                    'notify': data.get('notify'), 'article_draft_id': data.get('article_draft_id'),
                    'author_id': existing.author_id,
                    'created_at': timestamp(existing.created_at), 'duplicate': True}
    notify = 'not_requested'
    article_draft_id = None
    if payload.notify_contact:
        # Same preconditions as an email reply: a department sender
        # address and a customer email address. Anything else is a
        # skipped notification, never a silent one.
        customer = user.client.get('/api/v1/users/' + str(ticket['customer_id']))
        customer = customer.json() if customer.status_code == 200 else {}
        sender = group_email(user, ticket['group_id'])
        if sender and single_email(customer.get('email')):
            try:
                response = user.client.post('/api/v1/ticket_articles', params={'expand': 'true'}, json={
                    'ticket_id': id, 'body': body, 'content_type': 'text/plain',
                    'type': 'email', 'sender': 'Agent', 'internal': False,
                    'to': customer['email'], 'from': sender,
                    'subject': 'Re: ' + (ticket.get('title') or 'Your ticket'),
                })
                if response.status_code in (200, 201):
                    notify = 'sent'
                else:
                    notify = 'failed'
            except httpx.HTTPError:
                notify = 'failed'
        else:
            notify = 'skipped_no_email'
    if payload.save_and_add_article:
        from .knowledge_author import KnowledgeDraftPayload, create_draft
        draft = create_draft(KnowledgeDraftPayload(
            group_id=ticket.get('group_id'), title=article_title, body=body,
            audience='internal', locale='en-us'), request, user)
        article_draft_id = draft.get('id')
    row = WorkspaceRecord(
        id=record_id, kind='ticket_resolutions',
        group_id=ticket.get('group_id') or 1, ticket_id=id, author_id=user.id,
        data={'body': body, 'notify_contact': payload.notify_contact,
              'notify': notify, 'article_draft_id': article_draft_id},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'body': body, 'notify_contact': payload.notify_contact,
            'notify': notify, 'article_draft_id': article_draft_id,
            'author_id': user.id, 'created_at': timestamp(row.created_at), 'duplicate': False}
