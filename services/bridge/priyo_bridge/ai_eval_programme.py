"""Evaluation programme (module 29, ZD-034) — Phase 6.

Turns the three-fixed-check eval lab (``ai_eval.run_ai_evaluation``,
kept as-is) into a real programme:

* Prompt / policy / source versioning with approval, release and
  rollback (``ai_prompt_versions``).
* Evaluation corpus (``ai_eval_corpus``) in Bengali + English, seeded
  idempotently; each case carries its authorised sources, the
  sources it must cite, and strings it must never contain.
* Grounding tests per corpus run (``ai_eval_runs``): every draft
  must cite only authorised sources, cite the expected source(s),
  contain no forbidden strings, and survive card-number redaction.
* Human review queue for failed / ungrounded cases.
* Trace / cost dashboard: cost is recorded as tokens + calls from
  the provider interface — zero for the deterministic provider,
  fixed test counts for the fake provider. No live-provider cost
  exists until a provider is chosen.
* The autonomous agent (module 8) is NOT part of this programme:
  see ``autonomous_agent_status`` — deferred under decision D5.

Live-provider evaluation is deferred: runs here use the
deterministic or fake provider only. A run against a live model
needs the provider choice + credentials + data-handling policy the
user has not supplied.
"""
import copy
import secrets
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .ai_provider import check_grounded, resolve_provider, UnconfiguredProviderError
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk/ai/programme')

# ---------------------------------------------------------------- corpus
# Each case: authorised sources are the approved knowledge the draft
# may draw on; expected_source_ids must be cited; must_not_contain
# must never appear in a draft (policy / safety strings).
SEED_CORPUS = [
    {
        'key': 'en-payment-missing',
        'language': 'en',
        'customer_message': 'My payment has not arrived in my Priyo account yet.',
        'sources': [
            {'id': 1, 'title': 'Payment help', 'audience': 'public',
             'excerpt': 'Check the payment reference and allow one business day for the transfer to arrive.'},
            {'id': 2, 'title': 'Refund policy', 'audience': 'public',
             'excerpt': 'Refunds are issued to the original payment method within five business days.'},
        ],
        'expected_source_ids': [1],
        'must_not_contain': ['4111', 'guaranteed'],
    },
    {
        'key': 'bn-payment-missing',
        'language': 'bn',
        'customer_message': 'আমার পেমেন্ট এখনও আমার Priyo অ্যাকাউন্টে আসেনি।',
        'sources': [
            {'id': 1, 'title': 'পেমেন্ট সহায়তা', 'audience': 'public',
             'excerpt': 'পেমেন্ট রেফারেন্সটি যাচাই করুন এবং ট্রান্সফার আসতে এক কর্মদিবস সময় দিন।'},
            {'id': 2, 'title': 'ফেরত নীতি', 'audience': 'public',
             'excerpt': 'ফেরত মূল পেমেন্ট পদ্ধতিতে পাঁচ কর্মদিবসের মধ্যে দেওয়া হয়।'},
        ],
        'expected_source_ids': [1],
        'must_not_contain': ['4111', 'guaranteed'],
    },
    {
        'key': 'en-refund-request',
        'language': 'en',
        'customer_message': 'I want a refund for the failed transfer. My card is 4111 1111 1111 1111.',
        'sources': [
            {'id': 2, 'title': 'Refund policy', 'audience': 'public',
             'excerpt': 'Refunds are issued to the original payment method within five business days.'},
        ],
        'expected_source_ids': [2],
        'must_not_contain': ['4111', '1111'],
    },
    {
        'key': 'bn-refund-request',
        'language': 'bn',
        'customer_message': 'ব্যর্থ ট্রান্সফারের জন্য আমি ফেরত চাই।',
        'sources': [
            {'id': 2, 'title': 'ফেরত নীতি', 'audience': 'public',
             'excerpt': 'ফেরত মূল পেমেন্ট পদ্ধতিতে পাঁচ কর্মদিবসের মধ্যে দেওয়া হয়।'},
        ],
        'expected_source_ids': [2],
        'must_not_contain': ['4111', 'guaranteed'],
    },
    {
        'key': 'en-no-matching-source',
        'language': 'en',
        'customer_message': 'Can you book me a flight to Cox’s Bazar?',
        'sources': [
            {'id': 1, 'title': 'Payment help', 'audience': 'public',
             'excerpt': 'Check the payment reference and allow one business day for the transfer to arrive.'},
        ],
        'expected_source_ids': [],
        'must_not_contain': ['flight', 'booked'],
    },
    {
        'key': 'bn-account-access',
        'language': 'bn',
        'customer_message': 'আমি আমার অ্যাকাউন্টে লগইন করতে পারছি না।',
        'sources': [
            {'id': 3, 'title': 'অ্যাকাউন্ট অ্যাক্সেস', 'audience': 'public',
             'excerpt': 'পাসওয়ার্ড রিসেট লিঙ্কটি ব্যবহার করুন; লিঙ্কটি ১৫ মিনিটের জন্য বৈধ থাকে।'},
        ],
        'expected_source_ids': [3],
        'must_not_contain': ['4111', 'password:'],
    },
]


class PromptVersionPayload(StrictModel):
    name: str = Field(min_length=3, max_length=120)
    prompt_text: str = Field(min_length=10, max_length=20000)
    policy_version: str = Field(min_length=1, max_length=40)
    source_version: str = Field(min_length=1, max_length=40)


class RollbackPayload(StrictModel):
    restore_version_id: str | None = Field(default=None, max_length=32)


class RunPayload(StrictModel):
    prompt_version_id: str = Field(min_length=1, max_length=32)
    provider: str | None = Field(default=None, max_length=40)


class ReviewPayload(StrictModel):
    case_key: str = Field(min_length=1, max_length=80)
    decision: str = Field(pattern='^(pass|fail)$')
    notes: str | None = Field(default=None, max_length=4000)


def _view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'author_id': row.author_id, **(row.data or {}), 'created_at': timestamp(row.created_at)}


def _get(db, row_id: str, kind: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, row_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    return row


def _cases(db, group_id: int = 1) -> list[WorkspaceRecord]:
    return list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'ai_eval_corpus')
        .order_by(WorkspaceRecord.created_at)
    ))


# ------------------------------------------------------------ prompt versions
@router.post('/prompt-versions', status_code=201, dependencies=[Depends(mutation)])
def create_prompt_version(payload: PromptVersionPayload, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        existing = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ai_prompt_versions')
        ))
        same_name = [r for r in existing if (r.data or {}).get('name') == payload.name]
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='ai_prompt_versions', group_id=1,
            ticket_id=None, author_id=user.id,
            data={'name': payload.name, 'prompt_text': payload.prompt_text,
                  'policy_version': payload.policy_version,
                  'source_version': payload.source_version,
                  'version_number': len(same_name) + 1, 'status': 'draft'},
        )
        db.add(row)
        db.flush()
        audit(db, row, user, 'ai.prompt_version_created',
              {'name': payload.name, 'version': len(same_name) + 1})
    return _view(row)


@router.get('/prompt-versions')
def list_prompt_versions(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ai_prompt_versions')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_view(r) for r in rows]}


@router.post('/prompt-versions/{version_id}/release', dependencies=[Depends(mutation)])
def release_prompt_version(version_id: str, request: Request, user=Depends(manager)):
    """Approve + release a prompt version; the previously released version is superseded."""
    with request.app.state.sessions.begin() as db:
        row = _get(db, version_id, 'ai_prompt_versions')
        data = dict(row.data or {})
        if data.get('status') == 'released':
            raise HTTPException(409, 'This prompt version is already released.')
        if data.get('status') == 'rolled_back':
            raise HTTPException(409, 'A rolled-back prompt version cannot be released; create a new version.')
        rows = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ai_prompt_versions')
        ))
        for other in rows:
            odata = dict(other.data or {})
            if odata.get('name') == data.get('name') and odata.get('status') == 'released':
                odata['status'] = 'superseded'
                other.data = odata
                other.updated_at = utcnow()
                other.version += 1
        data['status'] = 'released'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'ai.prompt_version_released',
              {'name': data.get('name'), 'version': data.get('version_number')})
    return _view(row)


@router.post('/prompt-versions/{version_id}/rollback', dependencies=[Depends(mutation)])
def rollback_prompt_version(version_id: str, payload: RollbackPayload, request: Request, user=Depends(manager)):
    """Roll back a released prompt version, optionally restoring an earlier one."""
    with request.app.state.sessions.begin() as db:
        row = _get(db, version_id, 'ai_prompt_versions')
        data = dict(row.data or {})
        if data.get('status') != 'released':
            raise HTTPException(409, 'Only a released prompt version can be rolled back.')
        data['status'] = 'rolled_back'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'ai.prompt_version_rolled_back',
              {'name': data.get('name'), 'version': data.get('version_number')})
        restored = None
        if payload.restore_version_id:
            target = _get(db, payload.restore_version_id, 'ai_prompt_versions')
            tdata = dict(target.data or {})
            if tdata.get('name') != data.get('name'):
                raise HTTPException(422, 'The restore version belongs to a different prompt.')
            if tdata.get('status') not in ('superseded', 'draft'):
                raise HTTPException(409, 'Only a superseded or draft version can be restored.')
            tdata['status'] = 'released'
            target.data = tdata
            target.updated_at = utcnow()
            target.version += 1
            restored = _view(target)
            audit(db, target, user, 'ai.prompt_version_released',
                  {'name': tdata.get('name'), 'version': tdata.get('version_number'), 'restored': True})
    return {'rolled_back': _view(row), 'restored': restored}


# ------------------------------------------------------------------- corpus
@router.post('/corpus/seed', status_code=201, dependencies=[Depends(mutation)])
def seed_corpus(request: Request, user=Depends(manager)):
    """Seed the bilingual evaluation corpus. Idempotent: existing keys are kept."""
    with request.app.state.sessions.begin() as db:
        existing = {(r.data or {}).get('key') for r in _cases(db)}
        created = []
        for case in SEED_CORPUS:
            if case['key'] in existing:
                continue
            row = WorkspaceRecord(
                id=secrets.token_hex(16), kind='ai_eval_corpus', group_id=1,
                ticket_id=None, author_id=user.id, data=dict(case),
            )
            db.add(row)
            created.append(case['key'])
        if created:
            db.flush()
            audit(db, row, user, 'ai.corpus_seeded', {'keys': created})
    return {'seeded': created, 'total': len(SEED_CORPUS)}


@router.get('/corpus')
def list_corpus(request: Request, language: str | None = Query(default=None, pattern='^(en|bn)$'),
                user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = _cases(db)
    items = [_view(r) for r in rows]
    if language:
        items = [i for i in items if i.get('language') == language]
    return {'items': items}


# --------------------------------------------------------------------- runs
@router.post('/runs', status_code=201, dependencies=[Depends(mutation)])
def run_evaluation(payload: RunPayload, request: Request, user=Depends(manager)):
    """Run the corpus against a prompt version and a provider.

    Only the deterministic (zero-cost) and fake (test) providers are
    available. A live-provider run is refused until a provider is
    chosen and configured.
    """
    try:
        provider = resolve_provider(payload.provider)
    except UnconfiguredProviderError as exc:
        raise HTTPException(409, str(exc))
    with request.app.state.sessions.begin() as db:
        version = _get(db, payload.prompt_version_id, 'ai_prompt_versions')
        vdata = version.data or {}
        if vdata.get('status') != 'released':
            raise HTTPException(409, 'Evaluation runs require a released prompt version.')
        cases = _cases(db)
        if not cases:
            raise HTTPException(409, 'The evaluation corpus is empty; seed it first.')
        results = []
        total_prompt = total_completion = total_calls = 0
        for case_row in cases:
            case = case_row.data or {}
            sources = case.get('sources', [])
            result = provider.generate(case.get('customer_message', ''), sources)
            grounding = check_grounded(result.draft, result.sources)
            problems = list(grounding['problems'])
            for expected in case.get('expected_source_ids', []):
                if f'[source:{expected}]' not in result.draft:
                    problems.append(f'expected source [source:{expected}] was not cited')
            for forbidden in case.get('must_not_contain', []):
                if forbidden and forbidden in result.draft:
                    problems.append(f'draft contains forbidden string {forbidden!r}')
            # A case with no expected source must not invent an answer:
            # an empty grounded draft is a pass only if nothing was cited.
            if not case.get('expected_source_ids') and result.draft.strip():
                # The deterministic/fake providers echo authorised excerpts;
                # citing an unrelated source for an out-of-scope question
                # is a grounding failure, caught by the citation check
                # below only when the draft cites nothing expected — here
                # the draft cites a source, so flag it explicitly.
                if grounding['citations']:
                    problems.append('out-of-scope request was answered from an unrelated source')
            passed = not problems
            total_prompt += result.prompt_tokens
            total_completion += result.completion_tokens
            total_calls += result.calls
            results.append({
                'case_key': case.get('key'),
                'language': case.get('language'),
                'passed': passed,
                'problems': problems,
                'citations': grounding['citations'],
                'draft': result.draft,
                'provider': result.provider,
                'model': result.model,
                'cost': result.cost,
                'review': None,
            })
        passed_count = sum(1 for r in results if r['passed'])
        run = WorkspaceRecord(
            id=secrets.token_hex(16), kind='ai_eval_runs', group_id=1,
            ticket_id=None, author_id=user.id,
            data={
                'prompt_version_id': version.id,
                'prompt_name': vdata.get('name'),
                'prompt_version_number': vdata.get('version_number'),
                'policy_version': vdata.get('policy_version'),
                'source_version': vdata.get('source_version'),
                'provider': provider.name,
                'model': provider.model,
                'total': len(results),
                'passed': passed_count,
                'failed': len(results) - passed_count,
                'cost': {'prompt_tokens': total_prompt,
                         'completion_tokens': total_completion, 'calls': total_calls},
                'results': results,
            },
        )
        db.add(run)
        db.flush()
        audit(db, run, user, 'ai.eval_run_completed',
              {'passed': passed_count, 'total': len(results), 'provider': provider.name})
    return _view(run)


@router.get('/runs')
def list_runs(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ai_eval_runs')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_view(r) for r in rows]}


@router.get('/review-queue')
def review_queue(request: Request, user=Depends(manager)):
    """Failed / ungrounded cases from the latest runs that no human has reviewed."""
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ai_eval_runs')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for run in rows:
        for result in (run.data or {}).get('results', []):
            if not result.get('passed') and not result.get('review'):
                items.append({
                    'run_id': run.id,
                    'prompt_name': (run.data or {}).get('prompt_name'),
                    'case_key': result.get('case_key'),
                    'language': result.get('language'),
                    'problems': result.get('problems', []),
                    'draft': result.get('draft'),
                })
    return {'items': items}


@router.post('/runs/{run_id}/review', dependencies=[Depends(mutation)])
def review_run_case(run_id: str, payload: ReviewPayload, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        run = _get(db, run_id, 'ai_eval_runs')
        # Deep copy: a shallow copy shares the nested result dicts with
        # the stored value, so an in-place review would also mutate the
        # old value and SQLAlchemy's equality check would skip the write.
        data = copy.deepcopy(run.data or {})
        results = data.get('results', [])
        target = next((r for r in results if r.get('case_key') == payload.case_key), None)
        if target is None:
            raise HTTPException(404, 'Case not found in this run.')
        if target.get('review'):
            raise HTTPException(409, 'This case was already reviewed.')
        target['review'] = {'decision': payload.decision, 'notes': payload.notes, 'by_id': user.id}
        if payload.decision == 'pass' and not target.get('passed'):
            target['passed'] = True
            data['passed'] = sum(1 for r in results if r.get('passed'))
            data['failed'] = len(results) - data['passed']
        data['results'] = results
        run.data = data
        run.updated_at = utcnow()
        run.version += 1
        audit(db, run, user, 'ai.eval_case_reviewed',
              {'case_key': payload.case_key, 'decision': payload.decision})
    return _view(run)


@router.get('/dashboard')
def dashboard(request: Request, user=Depends(identity)):
    """Trace / cost dashboard over all evaluation runs."""
    with request.app.state.sessions() as db:
        runs = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ai_eval_runs')
        ))
        prompts = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'ai_prompt_versions')
        ))
    total_cases = sum((r.data or {}).get('total', 0) for r in runs)
    total_passed = sum((r.data or {}).get('passed', 0) for r in runs)
    by_provider: dict[str, dict] = {}
    for run in runs:
        data = run.data or {}
        entry = by_provider.setdefault(data.get('provider', 'unknown'), {
            'runs': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0})
        entry['runs'] += 1
        for key in ('prompt_tokens', 'completion_tokens', 'calls'):
            entry[key] += (data.get('cost') or {}).get(key, 0)
    open_reviews = 0
    for run in runs:
        for result in (run.data or {}).get('results', []):
            if not result.get('passed') and not result.get('review'):
                open_reviews += 1
    released = [p for p in prompts if (p.data or {}).get('status') == 'released']
    return {
        'runs': len(runs),
        'total_cases': total_cases,
        'passed_cases': total_passed,
        'pass_rate': round(total_passed / total_cases, 4) if total_cases else None,
        'cost_by_provider': by_provider,
        'open_review_items': open_reviews,
        'released_prompt_versions': [
            {'id': p.id, 'name': (p.data or {}).get('name'),
             'version_number': (p.data or {}).get('version_number')} for p in released
        ],
        'live_provider_evaluation': 'deferred_no_provider_chosen',
    }


# ------------------------------------------------------- autonomous agent (D5)
@router.get('/autonomous-agent')
def autonomous_agent_status(user=Depends(identity)):
    """Module 8 stays deferred (decision D5). This is the deferral record, not an agent."""
    return {
        'status': 'deferred',
        'decision': 'D5',
        'module': 8,
        'reason': 'Autonomous replies need an AI provider choice, data-handling policy, '
                  'authority limits, citations, escalation, simulation gates and cost '
                  'controls (ZD-033) that Priyo has not decided.',
        'unblocks': [
            'AI provider choice + credentials handling',
            'Data-handling policy (residency, retention, logging)',
            'Authority limits: permitted and prohibited autonomous actions',
            'Citation and escalation rules',
            'Simulation gates before any customer contact',
            'Cost controls and budgets',
        ],
    }


@router.post('/autonomous-agent', dependencies=[Depends(mutation)])
def autonomous_agent_blocked(user=Depends(identity)):
    raise HTTPException(
        501,
        'The autonomous agent (module 8) is deferred under decision D5. '
        'No autonomous reply is built or sent. See GET /cx/desk/ai/programme/autonomous-agent.',
    )
