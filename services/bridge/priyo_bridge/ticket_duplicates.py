"""Possible-duplicate suggestions for a ticket (Wave 3).

Same requester + similar subject/body, scored by token overlap (Jaccard
over subject and first customer message, subject weighted double).
Suggestions are read-only: each carries a merge preview (what the real
Wave 1 merge would carry over) and the agent merges in one click through
the existing ``POST /cx/desk/tickets/{id}/merge`` — this module never
merges anything itself. Local core only (it reads core tickets/messages);
other backends answer an empty list rather than guessing.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select

from .native import identity

router = APIRouter(prefix='/cx/desk')

STOP = {'the', 'a', 'an', 'and', 'or', 'to', 'of', 'in', 'on', 'for', 'is', 'it',
        'i', 'my', 'me', 'please', 'help', 're', 'fwd', 'fw'}
MIN_SCORE = 0.35


def tokens(text):
    return {t for t in re.findall(r'[a-z0-9\u0980-\u09ff]+', (text or '').casefold())
            if len(t) > 2 and t not in STOP}


def similarity(subject_a, body_a, subject_b, body_b):
    """0..1: subject overlap counts double, body overlap once."""
    def jaccard(a, b):
        return len(a & b) / len(a | b) if a and b else 0.0
    return round((2 * jaccard(tokens(subject_a), tokens(subject_b))
                  + jaccard(tokens(body_a), tokens(body_b))) / 3, 3)


def find_duplicates(db, ticket, *, limit=5, readable_group_ids=None):
    """[(score, other_ticket, first_body)] for same-requester open tickets.

    D-T1: candidates are filtered to departments the caller can read,
    so cross-department ticket metadata/previews never leak. Without
    an explicit readable set, fail closed to the ticket's own
    department only.
    """
    readable = set(readable_group_ids) if readable_group_ids is not None else {ticket.group_id}
    from .core.models import CoreMessage, CoreTicket

    def first_body(ticket_id):
        return db.scalar(select(CoreMessage.body_text).where(
            CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'customer')
            .order_by(CoreMessage.id).limit(1)) or ''

    body = first_body(ticket.id)
    others = db.scalars(select(CoreTicket).where(
        CoreTicket.customer_id == ticket.customer_id,
        CoreTicket.id != ticket.id,
        CoreTicket.state.notin_(('merged',)),
        CoreTicket.deleted_at.is_(None),
        CoreTicket.group_id.in_(readable or {-1})).order_by(CoreTicket.id.desc()).limit(200)).all()
    scored = []
    for other in others:
        score = similarity(ticket.title, body, other.title, first_body(other.id))
        if score >= MIN_SCORE:
            scored.append((score, other))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].id))
    return scored[:limit], body


@router.get('/tickets/{ticket_id}/duplicates')
def duplicates(ticket_id: int, request: Request, limit: int = Query(default=5, ge=1, le=20),
               user=Depends(identity)):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'))
    if request.app.state.config.core_backend != 'local':
        return {'items': [], 'note': 'Duplicate suggestions need the local core.'}
    from .core.models import CoreMessage, CoreTicket, CoreTicketTag

    with request.app.state.sessions() as db:
        core_ticket = db.get(CoreTicket, ticket_id)
        if core_ticket is None:
            raise HTTPException(404, 'Ticket not found.')
        readable = {gid for gid, rights in user.groups.items()
                    if {'full', 'change', 'read'}.intersection(rights)}
        scored, _ = find_duplicates(db, core_ticket, limit=limit,
                                    readable_group_ids=readable)
        items = []
        for score, other in scored:
            messages = db.scalar(select(func.count(CoreMessage.id)).where(
                CoreMessage.ticket_id == other.id)) or 0
            tags = db.scalar(select(func.count(CoreTicketTag.ticket_id)).where(
                CoreTicketTag.ticket_id == other.id)) or 0
            items.append({
                'ticket_id': other.id, 'number': other.number, 'title': other.title,
                'state': other.state, 'owner_id': other.owner_id,
                'group_id': other.group_id, 'score': score,
                'created_at': other.created_at.isoformat() if other.created_at else None,
                'merge_preview': {
                    'survivor_ticket_id': ticket_id, 'merged_ticket_id': other.id,
                    'messages_carried': messages, 'tags_on_merged': tags,
                    'effect': (f"Ticket #{other.number} is marked merged and redirects here; "
                               f"its {messages} conversation "
                               f"{'entry is' if messages == 1 else 'entries are'} carried over "
                               "with original authors and times."),
                },
            })
    return {'items': items}
