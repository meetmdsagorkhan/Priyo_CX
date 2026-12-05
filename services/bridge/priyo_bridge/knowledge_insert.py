"""Case-scoped article insertion with a public/internal audience boundary."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from .inbox import asset_rows, checked, knowledge_article, knowledge_assets, knowledge_rows
from .native import identity
from .knowledge_visibility import effective_visibility

router = APIRouter(prefix='/cx/desk/tickets')


def insertion_rows(user, mode):
    assets = knowledge_assets(user)
    answers = {row['id']: row for row in asset_rows(assets, 'KnowledgeBaseAnswer')}
    rows = []
    for row in knowledge_rows(assets):
        visibility = effective_visibility(answers[row['answer_id']])
        if visibility == 'archived' or (mode == 'email' and visibility != 'public'):
            continue
        rows.append({**row, 'visibility': visibility})
    return rows


@router.get('/{id}/knowledge-inserts')
def articles(id: int, mode: Literal['note', 'email'], q: str = Query(default='', max_length=200), page: int = Query(default=1, ge=1, le=10000), user=Depends(identity)):
    checked(user, id, True)
    rows = [row for row in insertion_rows(user, mode) if q.casefold() in (row['title'] + ' ' + row['category']).casefold()]
    offset = (page - 1) * 50
    return {'items': [{'id': row['id'], 'name': row['title'], 'category': row['category'],
                       'visibility': row['visibility']} for row in rows[offset:offset + 50]],
            'next_page': page + 1 if len(rows) > offset + 50 else None}


@router.get('/{id}/knowledge-inserts/{article_id}')
def article(id: int, article_id: int, mode: Literal['note', 'email'], user=Depends(identity)):
    checked(user, id, True)
    if not any(row['id'] == article_id for row in insertion_rows(user, mode)):
        raise HTTPException(404, 'This article is unavailable for the current message visibility.')
    content = knowledge_article(article_id, user)
    # Recheck publication after reading the native body, including revocation.
    row = next((row for row in insertion_rows(user, mode) if row['id'] == article_id), None)
    if row is None:
        raise HTTPException(404, 'This article is no longer available for this message visibility.')
    body = content['body']
    return {'id': row['id'], 'name': row['title'], 'body': body, 'format': 'plain_text', 'unresolved': [],
            'visibility': row['visibility'], 'restricted': row['visibility'] != 'public',
            'insertable': bool(body.strip()) and len(body) <= 40000}
