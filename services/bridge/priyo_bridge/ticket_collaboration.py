"""Ticket side chats, followers and skills.

Side chats are conversations with an external collaborator about a
ticket — someone who is neither the customer nor an agent. Messages
written here are recorded in Priyo and shown on the ticket; they are
NOT sent to the collaborator, because no outbound side-chat delivery
exists yet. The UI says so on every side chat. Do not present a
recorded side-chat message as delivered.

Followers are agents who follow a ticket. Following records interest;
there is no follower notification dispatch yet, so following does not
promise an email or alert.

Skills on a ticket come from the skills Priyo already knows: agent
capacity profiles (``agent_capacity`` rows) and routing rules'
``required_skills``. A ticket skill must be one of those known skills
or a new free-form skill (1-40 characters); the known-skill list is
the catalogue endpoint, not a gate.
"""
import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .workspace import person, timestamp

router = APIRouter(prefix='/cx/desk')


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


def _side_chat_view(row: WorkspaceRecord, message_count: int = 0) -> dict:
    data = row.data or {}
    return {
        'id': row.id,
        'ticket_id': row.ticket_id,
        'contact_name': data.get('contact_name', ''),
        'contact_email': data.get('contact_email', ''),
        'subject': data.get('subject', ''),
        'status': data.get('status', 'open'),
        'message_count': message_count,
        'created_by': row.author_id,
        'created_at': timestamp(row.created_at),
    }


def _get_side_chat(db, ticket_id: int, side_chat_id: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, side_chat_id)
    if row is None or row.kind != 'ticket_side_chats' or row.ticket_id != ticket_id:
        raise HTTPException(404, 'Side chat not found.')
    return row


class SideChatPayload(StrictModel):
    contact_name: str = Field(min_length=1, max_length=120)
    contact_email: str = Field(min_length=3, max_length=200)
    subject: str = Field(min_length=1, max_length=200)

    @staticmethod
    def _valid_email(value: str) -> bool:
        import re
        return bool(re.fullmatch(
            r'[^\s@<>\x00-\x1f\x7f,;]+@[^\s@<>\x00-\x1f\x7f,;]+\.[^\s@<>\x00-\x1f\x7f,;]+', value))


@router.get('/tickets/{id}/side-chats')
def list_side_chats(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        chats = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_side_chats', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        counts = {}
        for row in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'ticket_side_chat_messages')):
            key = (row.data or {}).get('side_chat_id')
            if key:
                counts[key] = counts.get(key, 0) + 1
    return {'items': [_side_chat_view(c, counts.get(c.id, 0)) for c in chats],
            'delivery': 'recorded_only'}


@router.post('/tickets/{id}/side-chats', status_code=201, dependencies=[Depends(mutation)])
def create_side_chat(id: int, payload: SideChatPayload, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    if not SideChatPayload._valid_email(payload.contact_email):
        raise HTTPException(422, 'Enter a single valid email address for the collaborator.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='ticket_side_chats',
        group_id=ticket.get('group_id') or 1, ticket_id=id, author_id=user.id,
        data={'contact_name': payload.contact_name.strip(),
              'contact_email': payload.contact_email.strip(),
              'subject': payload.subject.strip(), 'status': 'open'},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {**_side_chat_view(row), 'delivery': 'recorded_only'}


@router.get('/tickets/{id}/side-chats/{side_chat_id}')
def get_side_chat(id: int, side_chat_id: str, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        row = _get_side_chat(db, id, side_chat_id)
        messages = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_side_chat_messages')
            .order_by(WorkspaceRecord.created_at.asc())
        ))
    items = [{'id': m.id, 'author_id': m.author_id,
              'body': (m.data or {}).get('body', ''),
              'created_at': timestamp(m.created_at)}
             for m in messages if (m.data or {}).get('side_chat_id') == side_chat_id]
    return {**_side_chat_view(row, len(items)), 'messages': items,
            'delivery': 'recorded_only'}


class SideChatMessagePayload(StrictModel):
    body: str = Field(min_length=1, max_length=40000)


@router.post('/tickets/{id}/side-chats/{side_chat_id}/messages', status_code=201,
             dependencies=[Depends(mutation)])
def add_side_chat_message(id: int, side_chat_id: str, payload: SideChatMessagePayload,
                          request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = _get_side_chat(db, id, side_chat_id)
        if (row.data or {}).get('status') != 'open':
            raise HTTPException(409, 'This side chat is closed. Reopen it before adding a message.')
        message = WorkspaceRecord(
            id=secrets.token_hex(16), kind='ticket_side_chat_messages',
            group_id=ticket.get('group_id') or 1, ticket_id=id, author_id=user.id,
            data={'side_chat_id': side_chat_id, 'body': payload.body.strip()},
        )
        db.add(message)
    return {'id': message.id, 'author_id': user.id, 'body': payload.body.strip(),
            'created_at': timestamp(message.created_at), 'delivery': 'recorded_only'}


@router.post('/tickets/{id}/side-chats/{side_chat_id}/close', dependencies=[Depends(mutation)])
def close_side_chat(id: int, side_chat_id: str, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = _get_side_chat(db, id, side_chat_id)
        data = dict(row.data or {})
        data['status'] = 'closed'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return {'id': row.id, 'status': 'closed'}


# ---------------------------------------------------------------- followers

def _follower_row_id(ticket_id: int, agent_id: int) -> str:
    return hashlib.sha256(f'follow:{ticket_id}:{agent_id}'.encode()).hexdigest()[:32]


def _follower_view(row: WorkspaceRecord) -> dict:
    return {'ticket_id': row.ticket_id, 'agent_id': (row.data or {}).get('agent_id'),
            'added_by': row.author_id, 'added_at': timestamp(row.created_at)}


@router.get('/tickets/{id}/followers')
def list_followers(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_followers', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.asc())
        ))
    return {'items': [_follower_view(r) for r in rows],
            'following': any((r.data or {}).get('agent_id') == user.id for r in rows)}


@router.post('/tickets/{id}/follow', dependencies=[Depends(mutation)])
def follow_ticket(id: int, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    row_id = _follower_row_id(id, user.id)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, row_id)
        if row is None:
            row = WorkspaceRecord(
                id=row_id, kind='ticket_followers',
                group_id=ticket.get('group_id') or 1, ticket_id=id,
                author_id=user.id, data={'agent_id': user.id})
            db.add(row)
    return {'ticket_id': id, 'agent_id': user.id, 'following': True}


@router.post('/tickets/{id}/unfollow', dependencies=[Depends(mutation)])
def unfollow_ticket(id: int, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _follower_row_id(id, user.id))
        if row is not None and row.kind == 'ticket_followers':
            db.delete(row)
    return {'ticket_id': id, 'agent_id': user.id, 'following': False}


class FollowerPayload(StrictModel):
    agent_id: int = Field(gt=0, strict=True)


@router.post('/tickets/{id}/followers', status_code=201, dependencies=[Depends(mutation)])
def add_follower(id: int, payload: FollowerPayload, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    person(user, payload.agent_id)
    row_id = _follower_row_id(id, payload.agent_id)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, row_id)
        if row is None:
            row = WorkspaceRecord(
                id=row_id, kind='ticket_followers',
                group_id=ticket.get('group_id') or 1, ticket_id=id,
                author_id=user.id, data={'agent_id': payload.agent_id})
            db.add(row)
    return {'ticket_id': id, 'agent_id': payload.agent_id, 'following': True}


@router.post('/tickets/{id}/followers/{agent_id}/remove', dependencies=[Depends(mutation)])
def remove_follower(id: int, agent_id: int, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _follower_row_id(id, agent_id))
        if row is None or row.kind != 'ticket_followers':
            raise HTTPException(404, 'Follower not found.')
        db.delete(row)
    return {'ticket_id': id, 'agent_id': agent_id, 'following': False}


# ---------------------------------------------------------------- skills

def known_skills(db) -> list[str]:
    """Skills Priyo already knows: capacity profiles plus routing
    rules' required skills. Sorted, de-duplicated, lower-cased."""
    found: set[str] = set()
    for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'agent_capacity')):
        for skill in (row.data or {}).get('skills') or []:
            if isinstance(skill, str) and skill.strip():
                found.add(skill.strip().casefold())
    for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'routing_rules')):
        data = row.data or {}
        for skill in data.get('required_skills') or []:
            if isinstance(skill, str) and skill.strip():
                found.add(skill.strip().casefold())
    return sorted(found)


@router.get('/skills')
def list_known_skills(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return {'items': known_skills(db)}


def _skill_row_id(ticket_id: int, skill: str) -> str:
    return hashlib.sha256(f'ticket_skill:{ticket_id}:{skill}'.encode()).hexdigest()[:32]


def _clean_skill(value) -> str:
    if not isinstance(value, str):
        raise HTTPException(422, 'Skills must be text.')
    skill = ' '.join(value.strip().casefold().split())
    if not skill or len(skill) > 40:
        raise HTTPException(422, 'Skills must be 1-40 characters.')
    return skill


@router.get('/tickets/{id}/skills')
def list_ticket_skills(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_skills', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.asc())
        ))
        known = known_skills(db)
    return {'items': [{'skill': (r.data or {}).get('skill'), 'added_by': r.author_id,
                       'added_at': timestamp(r.created_at)} for r in rows],
            'known_skills': known}


class SkillPayload(StrictModel):
    skill: str = Field(min_length=1, max_length=40)


@router.post('/tickets/{id}/skills', status_code=201, dependencies=[Depends(mutation)])
def add_ticket_skill(id: int, payload: SkillPayload, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    skill = _clean_skill(payload.skill)
    row_id = _skill_row_id(id, skill)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, row_id)
        if row is None:
            row = WorkspaceRecord(
                id=row_id, kind='ticket_skills',
                group_id=ticket.get('group_id') or 1, ticket_id=id,
                author_id=user.id, data={'skill': skill})
            db.add(row)
    return {'ticket_id': id, 'skill': skill}


@router.post('/tickets/{id}/skills/{skill}/remove', dependencies=[Depends(mutation)])
def remove_ticket_skill(id: int, skill: str, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    cleaned = _clean_skill(skill)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _skill_row_id(id, cleaned))
        if row is None or row.kind != 'ticket_skills':
            raise HTTPException(404, 'Skill not found on this ticket.')
        db.delete(row)
    return {'ticket_id': id, 'skill': cleaned}
