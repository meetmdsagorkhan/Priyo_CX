"""Authenticated Customer & Staff Q&A Community Forum."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import NewTicket, checked, create_ticket
from uuid import NAMESPACE_URL, uuid5
from .native import customer_identity, identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx')


class TopicPayload(StrictModel):
    title: str = Field(min_length=4, max_length=200)
    body: str = Field(min_length=10, max_length=8000)
    category: str = Field(default='General', min_length=2, max_length=60)


class ReplyPayload(StrictModel):
    body: str = Field(min_length=2, max_length=8000)


def _list_topics(db, q: str):
    topics = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_topics')
        .order_by(WorkspaceRecord.created_at.desc())
        .limit(50)
    ))
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
        .order_by(WorkspaceRecord.created_at.asc())
    ))
    by_topic: dict[str, list] = {}
    for reply in replies:
        tid = (reply.data or {}).get('topic_id')
        if isinstance(tid, str):
            by_topic.setdefault(tid, []).append({
                'id': reply.id,
                'body': reply.data.get('body', ''),
                'author_name': reply.data.get('author_name', 'Member'),
                'staff': bool(reply.data.get('staff')),
                'created_at': timestamp(reply.created_at),
            })
    needle = q.strip().casefold()
    items = []
    for topic in topics:
        data = topic.data or {}
        if needle and needle not in (data.get('title', '') + ' ' + data.get('body', '')).casefold():
            continue
        topic_replies = by_topic.get(topic.id, [])
        items.append({
            'id': topic.id,
            'title': data.get('title', ''),
            'body': data.get('body', ''),
            'category': data.get('category', 'General'),
            'author_id': topic.author_id,
            'author_name': data.get('author_name', 'Customer'),
            'votes': len(data.get('voter_ids', [])),
            'accepted_reply_id': data.get('accepted_reply_id'),
            'replies': topic_replies,
            'created_at': timestamp(topic.created_at),
        })
    return {'items': items}


@router.get('/portal/community')
def portal_topics(request: Request, q: str = Query(default='', max_length=120), user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q)


@router.get('/desk/community')
def desk_topics(request: Request, q: str = Query(default='', max_length=120), user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q)


@router.post('/portal/community', status_code=201, dependencies=[Depends(mutation)])
def create_portal_topic(payload: TopicPayload, request: Request, user=Depends(customer_identity)):
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='community_topics',
        group_id=1,
        ticket_id=None,
        author_id=user.id,
        data={
            'title': payload.title,
            'body': payload.body,
            'category': payload.category,
            'author_name': user.name,
            'voter_ids': [],
            'accepted_reply_id': None,
        },
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'title': payload.title, 'category': payload.category, 'created_at': timestamp(row.created_at)}


def _add_reply(db, topic_id: str, actor_id: int, actor_name: str, staff: bool, body: str):
    topic = db.get(WorkspaceRecord, topic_id)
    if topic is None or topic.kind != 'community_topics':
        raise HTTPException(404, 'Community topic not found.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='community_replies',
        group_id=1,
        ticket_id=None,
        author_id=actor_id,
        data={'topic_id': topic_id, 'body': body, 'author_name': actor_name, 'staff': staff},
    )
    db.add(row)
    return {'id': row.id, 'body': body, 'author_name': actor_name, 'staff': staff, 'created_at': timestamp(utcnow())}


@router.post('/portal/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def portal_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, False, payload.body)


@router.post('/desk/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def desk_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, True, payload.body)


@router.post('/portal/community/{topic_id}/vote', dependencies=[Depends(mutation)])
def vote_topic(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        voters = list(data.get('voter_ids', []))
        if user.id in voters:
            voters.remove(user.id)
        else:
            voters.append(user.id)
        data['voter_ids'] = voters
        topic.data = data
        topic.updated_at = utcnow()
    return {'votes': len(voters), 'voted': user.id in voters}


@router.post('/portal/community/{topic_id}/accept/{reply_id}', dependencies=[Depends(mutation)])
def portal_accept(topic_id: str, reply_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        if topic.author_id != user.id:
            raise HTTPException(403, 'Only the topic author can accept a solution.')
        reply = db.get(WorkspaceRecord, reply_id)
        if reply is None or reply.kind != 'community_replies' or (reply.data or {}).get('topic_id') != topic_id:
            raise HTTPException(404, 'Reply not found for this topic.')
        data = dict(topic.data or {})
        data['accepted_reply_id'] = reply_id
        topic.data = data
        topic.updated_at = utcnow()
    return {'accepted_reply_id': reply_id}


class EscalateTopicPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)


@router.post('/desk/community/{topic_id}/escalate', status_code=201, dependencies=[Depends(mutation)])
def escalate_to_ticket(topic_id: str, payload: EscalateTopicPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        if data.get('escalated_ticket_id'):
            # Recheck the actual ticket, including after a department transfer.
            checked(user, data['escalated_ticket_id'])
            return {'ticket_id': data['escalated_ticket_id'], 'duplicate': True}
        title = data.get('title', 'Community question')
        body = data.get('body', '')
        customer_id = topic.author_id

    # One stable receipt across staff and retries. An uncertain native result
    # stays reserved; it must never create another ticket automatically.
    saved = create_ticket(NewTicket(
        request_id=uuid5(NAMESPACE_URL, 'priyo-cx:community-escalation:' + topic_id),
        title=f"[Community] {title}"[:200],
        body=f"Escalated from community topic {topic_id}.\n\n{body}",
        group_id=payload.group_id, customer_id=customer_id, kind='note',
    ), request, user)
    ticket_id = saved['ticket']['id']
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        data = dict(topic.data or {})
        data['escalated_ticket_id'] = ticket_id
        topic.data = data
        topic.updated_at = utcnow()
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=topic_id, actor_id=user.id, action='community.escalated', detail={'ticket_id': ticket_id}))
    return {'ticket_id': ticket_id, 'duplicate': saved['duplicate']}
