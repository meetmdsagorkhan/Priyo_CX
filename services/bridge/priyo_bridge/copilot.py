"""Grounded agent copilot: suggestions grounded in authorised sources,
human acceptance required (Phase 6).

The suggestion path is now LLM-backed behind the pluggable provider
interface in :mod:`ai_provider` — but no live provider has been
chosen, so the default provider is ``deterministic`` (the previous
deterministic grounded matching, zero cost, no data leaves the
bridge) and the only other provider is ``fake`` (tests only). Any
other provider name is refused with 409: see
:func:`ai_provider.resolve_provider`.

Rules enforced here, per ROADMAP.md Phase 6 acceptance criteria:
* Every suggestion is labelled ``model_output`` — never a verified
  fact — and carries its sources/citations. Grounding is checked
  mechanically (``ai_provider.check_grounded``) before the
  suggestion is returned.
* ``requires_human_review`` is always true and ``auto_send`` is
  always false. A suggestion is never sent by the copilot.
* A suggestion is only *usable* after human acceptance
  (``POST .../accept``). Acceptance is recorded with a reversible
  audit record (``copilot.accepted``); accepting does NOT itself
  write a ticket article — the agent sends the accepted text through
  the normal message endpoint, so the normal send/audit path applies.
* Evaluation feedback (accepted / edited / rejected) is captured
  per suggestion (``POST .../feedback``) and feeds the evaluation
  programme (module 29).
* No AI write happens without policy approval and a reversible
  audit record: the copilot performs no native write at all.
"""
import re
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .ai_provider import (
    MODEL_OUTPUT_LABEL,
    UnconfiguredProviderError,
    check_grounded,
    resolve_provider,
)
from .db import WorkspaceAudit, WorkspaceRecord
from .domain import StrictModel
from .inbox import body_text, checked, knowledge_assets, ticket_articles
from .knowledge_insert import insertion_rows
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

CARD_PATTERN = re.compile(r'\b(?:\d[ -]*?){13,19}\b')


def _redact(text: str) -> str:
    return CARD_PATTERN.sub('[REDACTED-NUMBER]', text)


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r'[\w\u0980-\u09ff]{3,}', text.casefold())}


class CopilotRequest(StrictModel):
    mode: str = Field(default='email', pattern='^(email|web|note)$')
    provider: str | None = Field(default=None, max_length=40)


class CopilotFeedback(StrictModel):
    outcome: str = Field(pattern='^(accepted|edited|rejected)$')
    edited_text: str | None = Field(default=None, max_length=40000)
    reason: str | None = Field(default=None, max_length=1000)


def _grounded_sources(user, ticket, articles, mode: str) -> tuple[list[dict], str]:
    """Authorised sources for this ticket: approved knowledge rows + excerpts."""
    latest_customer = next(
        (body_text(a) for a in reversed(articles) if a.get('sender') == 'Customer' and a.get('internal') is False),
        '',
    )
    query_terms = _tokens(f"{ticket.get('title', '')} {_redact(latest_customer)}")

    rows = insertion_rows(user, mode)
    scored = []
    for row in rows:
        title_terms = _tokens(row.get('title') or '')
        overlap = len(query_terms & title_terms)
        if overlap > 0 or not query_terms:
            scored.append((overlap, row))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get('id', 0)))
    top = [row for _, row in scored[:3]]

    content_ids = [row['content_id'] for row in top if isinstance(row.get('content_id'), int)]
    loaded = knowledge_assets(user, content_ids) if content_ids else {}
    contents = loaded.get('KnowledgeBaseAnswerTranslationContent', loaded.get('KnowledgeBase::Answer::Translation::Content', {}))

    sources = []
    for row in top:
        cid = str(row.get('content_id') or '')
        raw_body = (contents.get(cid) or {}).get('body', '') if isinstance(contents, dict) else ''
        plain = body_text({'body': raw_body, 'content_type': 'text/html'}) if raw_body else ''
        excerpt = _redact(plain[:400].strip())
        sources.append({
            'id': row.get('id'),
            'title': row.get('title'),
            'audience': row.get('visibility'),
            'excerpt': excerpt,
        })
    return sources, _redact(latest_customer)


def _suggestion_view(row: WorkspaceRecord) -> dict:
    data = row.data or {}
    return {
        'id': row.id,
        'ticket_id': row.ticket_id,
        'group_id': row.group_id,
        'draft': data.get('draft', ''),
        'sources': data.get('sources', []),
        'provider': data.get('provider'),
        'model': data.get('model'),
        'label': data.get('label', MODEL_OUTPUT_LABEL),
        'cost': data.get('cost', {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0}),
        'grounded': data.get('grounded'),
        'grounding_problems': data.get('grounding_problems', []),
        'status': data.get('status', 'pending'),
        'feedback': data.get('feedback'),
        'created_at': timestamp(row.created_at),
    }


def _find_suggestion(db, suggestion_id: str, ticket_id: int) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, suggestion_id)
    if row is None or row.kind != 'copilot_suggestions' or row.ticket_id != ticket_id:
        raise HTTPException(404, 'Copilot suggestion not found for this ticket.')
    return row


@router.post('/tickets/{id}/copilot-suggest', dependencies=[Depends(mutation)])
def suggest_reply(id: int, payload: CopilotRequest, request: Request, user=Depends(identity)):
    ticket = checked(user, id)
    articles = ticket_articles(user, id)
    try:
        provider = resolve_provider(payload.provider)
    except UnconfiguredProviderError as exc:
        raise HTTPException(409, str(exc))
    sources, _latest = _grounded_sources(user, ticket, articles, payload.mode)

    if not sources:
        return {
            'draft': '',
            'sources': [],
            'suggestion_id': None,
            'provider': provider.name,
            'model': provider.model,
            'label': MODEL_OUTPUT_LABEL,
            'cost': {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0},
            'grounded': False,
            'grounding_problems': ['no authorised source matched this request'],
            'requires_human_review': True,
            'auto_send': False,
            'note': 'No matching approved knowledge base articles were found.',
        }

    query = f"{ticket.get('title', '')} {_latest}"
    result = provider.generate(query, sources)
    report = check_grounded(result.draft, result.sources)

    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='copilot_suggestions',
        group_id=ticket.get('group_id') or 1,
        ticket_id=id,
        author_id=user.id,
        data={
            'draft': result.draft,
            'sources': result.sources,
            'provider': result.provider,
            'model': result.model,
            'label': MODEL_OUTPUT_LABEL,
            'cost': result.cost,
            'grounded': report['grounded'],
            'grounding_problems': report['problems'],
            'status': 'pending',
            'feedback': None,
        },
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        db.add(WorkspaceAudit(
            id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
            action='copilot.suggested',
            detail={'provider': result.provider, 'model': result.model,
                    'grounded': report['grounded'], 'cost': result.cost},
        ))
    return {
        'draft': result.draft,
        'sources': result.sources,
        'suggestion_id': row.id,
        'provider': result.provider,
        'model': result.model,
        'label': MODEL_OUTPUT_LABEL,
        'cost': result.cost,
        'grounded': report['grounded'],
        'grounding_problems': report['problems'],
        'requires_human_review': True,
        'auto_send': False,
        'note': 'Model output grounded in approved knowledge articles. Review and personalize before sending.',
    }


@router.get('/tickets/{id}/copilot-suggestions')
def list_suggestions(id: int, request: Request, user=Depends(identity)):
    checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'copilot_suggestions', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_suggestion_view(row) for row in rows]}


@router.post('/tickets/{id}/copilot-suggestions/{suggestion_id}/feedback', dependencies=[Depends(mutation)])
def record_feedback(id: int, suggestion_id: str, payload: CopilotFeedback, request: Request, user=Depends(identity)):
    checked(user, id)
    if payload.outcome == 'edited' and not (payload.edited_text or '').strip():
        raise HTTPException(422, 'An edited suggestion must include the edited text.')
    with request.app.state.sessions.begin() as db:
        row = _find_suggestion(db, suggestion_id, id)
        data = dict(row.data or {})
        if data.get('status') == 'accepted':
            raise HTTPException(409, 'This suggestion was already accepted; feedback is closed.')
        feedback = {
            'outcome': payload.outcome,
            'edited_text': payload.edited_text,
            'reason': payload.reason,
            'by_id': user.id,
        }
        data['feedback'] = feedback
        data['status'] = 'rejected' if payload.outcome == 'rejected' else 'pending'
        row.data = data
        db.add(WorkspaceAudit(
            id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
            action='copilot.feedback', detail={'outcome': payload.outcome},
        ))
    return _suggestion_view(row)


@router.post('/tickets/{id}/copilot-suggestions/{suggestion_id}/accept', dependencies=[Depends(mutation)])
def accept_suggestion(id: int, suggestion_id: str, request: Request, user=Depends(identity)):
    """Human acceptance of a suggestion.

    Records the acceptance with a reversible audit record and
    returns the accepted text. It does NOT send anything: the agent
    sends the accepted text through the normal message endpoint, so
    the normal send/audit path applies. A rejected suggestion cannot
    be accepted; an accepted suggestion cannot be accepted twice.
    """
    checked(user, id)
    with request.app.state.sessions.begin() as db:
        row = _find_suggestion(db, suggestion_id, id)
        data = dict(row.data or {})
        if data.get('status') == 'rejected':
            raise HTTPException(409, 'This suggestion was rejected and cannot be accepted.')
        if data.get('status') == 'accepted':
            raise HTTPException(409, 'This suggestion was already accepted.')
        feedback = data.get('feedback') or {}
        accepted_text = (feedback.get('edited_text') or '').strip() or data.get('draft', '')
        data['status'] = 'accepted'
        data['feedback'] = {**feedback, 'outcome': feedback.get('outcome') or 'accepted', 'by_id': user.id}
        data['accepted_text'] = accepted_text
        row.data = data
        db.add(WorkspaceAudit(
            id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
            action='copilot.accepted',
            detail={'provider': data.get('provider'), 'model': data.get('model'),
                    'grounded': data.get('grounded')},
        ))
    return {**_suggestion_view(row), 'accepted_text': accepted_text}
