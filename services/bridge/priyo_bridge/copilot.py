"""Grounded agent copilot: drafts suggestions strictly from approved native articles."""
import re
from fastapi import APIRouter, Depends
from pydantic import Field

from .domain import StrictModel
from .inbox import body_text, checked, knowledge_assets, ticket_articles
from .knowledge_insert import insertion_rows
from .native import identity, mutation

router = APIRouter(prefix='/cx/desk')

CARD_PATTERN = re.compile(r'\b(?:\d[ -]*?){13,19}\b')


def _redact(text: str) -> str:
    return CARD_PATTERN.sub('[REDACTED-NUMBER]', text)


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r'[\w\u0980-\u09ff]{3,}', text.casefold())}


class CopilotRequest(StrictModel):
    mode: str = Field(default='email', pattern='^(email|web|note)$')


@router.post('/tickets/{id}/copilot-suggest', dependencies=[Depends(mutation)])
def suggest_reply(id: int, payload: CopilotRequest, user=Depends(identity)):
    ticket = checked(user, id)
    articles = ticket_articles(user, id)
    latest_customer = next(
        (body_text(a) for a in reversed(articles) if a.get('sender') == 'Customer' and a.get('internal') is False),
        '',
    )
    query_terms = _tokens(f"{ticket.get('title', '')} {_redact(latest_customer)}")

    rows = insertion_rows(user, payload.mode)
    scored = []
    for row in rows:
        title = row.get('title') or ''
        title_terms = _tokens(title)
        overlap = len(query_terms & title_terms)
        if overlap > 0 or not query_terms:
            scored.append((overlap, row))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get('id', 0)))
    top = [row for _, row in scored[:3]]

    if not top:
        return {
            'draft': '',
            'sources': [],
            'requires_human_review': True,
            'auto_send': False,
            'note': 'No matching approved knowledge base articles were found.',
        }

    content_ids = [row['content_id'] for row in top if isinstance(row.get('content_id'), int)]
    loaded = knowledge_assets(user, content_ids) if content_ids else {}
    contents = loaded.get('KnowledgeBaseAnswerTranslationContent', loaded.get('KnowledgeBase::Answer::Translation::Content', {}))

    sources = []
    snippets = []
    for row in top:
        cid = str(row.get('content_id') or '')
        raw_body = (contents.get(cid) or {}).get('body', '') if isinstance(contents, dict) else ''
        plain = body_text({'body': raw_body, 'content_type': 'text/html'}) if raw_body else ''
        excerpt = _redact(plain[:400].strip())
        sources.append({'id': row.get('id'), 'title': row.get('title'), 'audience': row.get('visibility')})
        if excerpt:
            snippets.append(f"{row.get('title')}:\n{excerpt}")

    draft = '\n\n'.join(snippets)
    return {
        'draft': draft,
        'sources': sources,
        'requires_human_review': True,
        'auto_send': False,
        'note': 'Grounded in approved knowledge articles. Review and personalize before sending.',
    }
