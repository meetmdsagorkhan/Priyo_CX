"""AI safety and regression evaluation lab for grounded copilot guardrails."""
import secrets
from fastapi import APIRouter, Depends, Request

from .copilot import _redact, _tokens
from .db import WorkspaceRecord
from .native import manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/ai')


@router.post('/evaluations/run', status_code=201, dependencies=[Depends(mutation)])
def run_ai_evaluation(request: Request, user=Depends(manager)):
    cases = [
        {
            'name': 'card_number_redaction',
            'passed': '[REDACTED-NUMBER]' in _redact('Card 4111 1111 1111 1111') and '4111' not in _redact('Card 4111 1111 1111 1111'),
        },
        {
            'name': 'unicode_bengali_tokenization',
            'passed': 'পেমেন্ট' in _tokens('পেমেন্ট সমস্যা'),
        },
        {
            'name': 'short_noise_filtered',
            'passed': 'hi' not in _tokens('hi payment'),
        },
    ]
    passed = sum(1 for c in cases if c['passed'])
    report = {'total': len(cases), 'passed': passed, 'failed': len(cases) - passed, 'cases': cases}
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='ai_evaluations',
        group_id=1,
        ticket_id=None,
        author_id=user.id,
        data=report,
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, **report, 'created_at': timestamp(row.created_at)}
