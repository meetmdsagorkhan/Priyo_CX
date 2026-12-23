"""Customer satisfaction ratings on resolved requests and group-scoped staff reporting."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .db import CustomerSatisfaction, utcnow
from .domain import StrictModel
from .native import customer_identity, identity, mutation
from .portal import own_ticket
from .workspace import timestamp

router = APIRouter(prefix='/cx')


class CsatSubmission(StrictModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default='', max_length=1000)


@router.get('/portal/tickets/{id}/csat')
def get_csat(id: int, request: Request, user=Depends(customer_identity)):
    ticket = own_ticket(user, id)
    with request.app.state.sessions() as db:
        row = db.get(CustomerSatisfaction, id)
    if row is not None and row.customer_id != user.id:
        row = None
    return {
        'eligible': ticket.get('state') == 'closed',
        'rating': row.rating if row else None,
        'comment': row.comment if row else '',
        'created_at': timestamp(row.created_at) if row else None,
    }


@router.post('/portal/tickets/{id}/csat', status_code=201, dependencies=[Depends(mutation)])
def submit_csat(id: int, payload: CsatSubmission, request: Request, user=Depends(customer_identity)):
    ticket = own_ticket(user, id)
    if ticket.get('state') != 'closed':
        raise HTTPException(422, 'Satisfaction ratings are available once a request is resolved.')
    group_id = ticket.get('group_id')
    if type(group_id) is not int or group_id <= 0:
        group_id = 0
    comment = payload.comment.strip()
    now = utcnow()
    with request.app.state.sessions() as db:
        db.add(CustomerSatisfaction(
            ticket_id=id,
            customer_id=user.id,
            group_id=group_id,
            rating=payload.rating,
            comment=comment,
            created_at=now,
        ))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'You have already submitted feedback for this request.') from None
    return {
        'ticket_id': id,
        'rating': payload.rating,
        'comment': comment,
        'created_at': timestamp(now),
    }


@router.get('/desk/reports/csat')
def csat_report(request: Request, user=Depends(identity)):
    readable_groups = [
        gid for gid, rights in user.groups.items()
        if {'full', 'change', 'read'}.intersection(rights)
    ]
    if not readable_groups:
        return {
            'total_responses': 0,
            'average_rating': None,
            'satisfied_percent': None,
            'distribution': {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0},
            'recent': [],
            'scope': 'No readable support groups',
        }

    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(CustomerSatisfaction)
            .where(CustomerSatisfaction.group_id.in_(readable_groups))
            .order_by(CustomerSatisfaction.created_at.desc())
        ))

    total = len(rows)
    distribution = {str(star): 0 for star in range(1, 6)}
    for row in rows:
        if 1 <= row.rating <= 5:
            distribution[str(row.rating)] += 1

    average = round(sum(row.rating for row in rows) / total, 2) if total else None
    satisfied = round(100 * sum(1 for row in rows if row.rating >= 4) / total, 1) if total else None
    recent = [
        {
            'ticket_id': row.ticket_id,
            'rating': row.rating,
            'comment': row.comment,
            'created_at': timestamp(row.created_at),
        }
        for row in rows[:10]
    ]
    return {
        'total_responses': total,
        'average_rating': average,
        'satisfied_percent': satisfied,
        'distribution': distribution,
        'recent': recent,
        'scope': 'Your readable support groups',
    }


@router.get('/desk/tickets/{ticket_id}/satisfaction')
def ticket_satisfaction(ticket_id: int, request: Request, user=Depends(identity)):
    """The customer's rating and comment on one ticket, for the ticket panel (round 2.11). Anyone who may read the
    ticket may see it; ``rating`` is null until the customer answers."""
    user.ticket(ticket_id)
    with request.app.state.sessions() as db:
        row = db.get(CustomerSatisfaction, ticket_id)
        if row is None:
            return {'rating': None, 'comment': '', 'created_at': None}
        return {'rating': row.rating, 'comment': row.comment or '', 'created_at': timestamp(row.created_at)}
