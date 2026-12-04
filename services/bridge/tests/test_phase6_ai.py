"""Phase 6 — AI assistance (grounded, human-accepted).

Local-only tests against the native-API test double in test_inbox.py.
No live LLM provider is called anywhere here: the deterministic
provider (default) and the fake provider (tests only) are the only
providers exercised. Live-provider evaluation is deferred until the
user chooses a provider and supplies credentials + a data-handling
policy.

Named evidence per test:
* test_copilot_* — deterministic suggestion (sources, label,
  grounding, zero cost), fake-provider cost accounting, unknown
  provider refused (409), no native write from suggest/accept.
* test_copilot_feedback_* — accepted / edited / rejected feedback,
  edited-without-text refused, accept-once, rejected cannot accept.
* test_provider_* — unit: grounding check, fake-provider redaction,
  settings refuse an unconfigured provider name.
* test_qa_* — sampling policy, human-only review scores, ai_score
  refused (422), dispute + corrected resolution, calibration
  session, trends (averages, gaps, strongest).
* test_eval_* — corpus seed (Bengali + English), prompt version
  release/supersede/rollback, corpus run (5/6: the deterministic
  provider fails the out-of-scope case by citing an unrelated
  source), human review queue + review, dashboard cost totals.
* test_autonomous_agent_* — module 8 stays deferred (D5): status
  endpoint reports deferred, POST is 501.
"""
import pytest
from sqlalchemy import select

from priyo_bridge.ai_provider import FakeProvider, check_grounded, resolve_provider
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from priyo_bridge.settings import Settings
from test_inbox import desk  # noqa: F401

FULL_SCORES = {'accuracy': 4, 'empathy': 5, 'communication': 4,
               'process': 3, 'compliance': 5, 'resolution': 4}


def _seed_knowledge(state):
    state['knowledge_assets'] = {
        'KnowledgeBase': {'1': {'id': 1, 'active': True}},
        'KnowledgeBaseCategory': {'1': {'id': 1, 'knowledge_base_id': 1}},
        'KnowledgeBaseAnswer': {'1': {'id': 1, 'category_id': 1, 'published_at': '2026-11-20T00:00:00Z'}},
        'KnowledgeBaseAnswerTranslation': {'1': {'id': 1, 'answer_id': 1, 'title': 'Synthetic case troubleshooting', 'content_id': 1}},
    }
    state['knowledge_contents'] = {
        'KnowledgeBaseAnswerTranslationContent': {'1': {'id': 1, 'body': '<p>Check payment reference 4111111111111111 safely.</p>'}},
    }


def _suggest(c, h):
    response = c.post('/cx/desk/tickets/101/copilot-suggest', headers=h, json={'mode': 'email'})
    assert response.status_code == 200, response.text
    return response.json()


def _released_prompt(c, h, name='Copilot v1'):
    created = c.post('/cx/desk/ai/programme/prompt-versions', headers=h, json={
        'name': name, 'prompt_text': 'Answer only from the cited sources.',
        'policy_version': 'policy-1', 'source_version': 'kb-2026-12-04'})
    assert created.status_code == 201, created.text
    version_id = created.json()['id']
    released = c.post(f'/cx/desk/ai/programme/prompt-versions/{version_id}/release', headers=h, json={})
    assert released.status_code == 200, released.text
    assert released.json()['status'] == 'released'
    return version_id


# ------------------------------------------------------------------ copilot
def test_copilot_deterministic_suggestion_is_labelled_grounded_and_costless(desk):
    c, h, state, as_user, *_ = desk
    _seed_knowledge(state)
    body = _suggest(c, h)
    assert body['requires_human_review'] is True and body['auto_send'] is False
    assert body['label'] == 'model_output'
    assert body['provider'] == 'deterministic'
    assert body['cost'] == {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0}
    assert body['grounded'] is True and body['grounding_problems'] == []
    assert '[REDACTED-NUMBER]' in body['draft'] and '4111' not in body['draft']
    assert '[source:1]' in body['draft']
    assert len(body['sources']) == 1 and body['suggestion_id']
    # The suggestion is persisted with its feedback slot empty.
    listed = c.get('/cx/desk/tickets/101/copilot-suggestions', headers=h).json()['items']
    assert len(listed) == 1 and listed[0]['status'] == 'pending' and listed[0]['feedback'] is None
    # Suggesting (and later accepting) performs no native write at all.
    assert state['posts'] == [] and state['writes'] == []


def test_copilot_fake_provider_reports_test_cost(desk):
    c, h, state, as_user, *_ = desk
    _seed_knowledge(state)
    response = c.post('/cx/desk/tickets/101/copilot-suggest', headers=h,
                      json={'mode': 'email', 'provider': 'fake'})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['provider'] == 'fake'
    assert body['label'] == 'model_output'
    assert 'FakeProvider' in body['draft']
    assert body['cost']['calls'] == 1 and body['cost']['prompt_tokens'] > 0
    assert body['cost']['completion_tokens'] > 0
    assert body['grounded'] is True


def test_copilot_unknown_provider_is_refused(desk):
    c, h, state, as_user, *_ = desk
    _seed_knowledge(state)
    response = c.post('/cx/desk/tickets/101/copilot-suggest', headers=h,
                      json={'mode': 'email', 'provider': 'openai'})
    assert response.status_code == 409
    assert 'No AI provider' in response.json()['detail']


def test_copilot_feedback_and_accept_flow(desk):
    c, h, state, as_user, sessions, engine = desk
    _seed_knowledge(state)
    suggestion_id = _suggest(c, h)['suggestion_id']

    edited = c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/feedback',
                    headers=h, json={'outcome': 'edited'})
    assert edited.status_code == 422  # edited feedback needs the edited text
    edited = c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/feedback',
                    headers=h, json={'outcome': 'edited', 'edited_text': 'Agent-edited reply text.'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['feedback']['outcome'] == 'edited'

    accepted = c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/accept',
                      headers=h, json={})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()['status'] == 'accepted'
    assert accepted.json()['accepted_text'] == 'Agent-edited reply text.'
    # Acceptance is one-shot and performs no native write itself.
    assert c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/accept',
                  headers=h, json={}).status_code == 409
    assert state['posts'] == [] and state['writes'] == []
    # The acceptance is a reversible audit record.
    with sessions() as db:
        actions = [a.action for a in db.scalars(select(WorkspaceAudit))]
    assert 'copilot.accepted' in actions and 'copilot.feedback' in actions


def test_copilot_rejected_suggestion_cannot_be_accepted(desk):
    c, h, state, as_user, *_ = desk
    _seed_knowledge(state)
    suggestion_id = _suggest(c, h)['suggestion_id']
    rejected = c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/feedback',
                      headers=h, json={'outcome': 'rejected', 'reason': 'Wrong article.'})
    assert rejected.status_code == 200 and rejected.json()['status'] == 'rejected'
    assert c.post(f'/cx/desk/tickets/101/copilot-suggestions/{suggestion_id}/accept',
                  headers=h, json={}).status_code == 409


# ----------------------------------------------------------------- provider
def test_provider_grounding_check_rejects_unknown_citations():
    report = check_grounded('[source:99] invented answer', [{'id': 1, 'title': 'Payment help'}])
    assert report['grounded'] is False
    assert any('99' in p for p in report['problems'])
    assert check_grounded('[source:1] grounded answer', [{'id': 1, 'title': 'Payment help'}])['grounded'] is True
    assert check_grounded('answer with no citation', [{'id': 1}])['grounded'] is False


def test_provider_fake_redacts_card_numbers_and_resolves_only_known_names():
    result = FakeProvider().generate('payment question', [
        {'id': 1, 'title': 'Payment help', 'excerpt': 'Card 4111 1111 1111 1111 was charged.'}])
    assert '[REDACTED-NUMBER]' in result.draft and '4111' not in result.draft
    assert result.calls == 1
    assert resolve_provider(None).name == 'deterministic'
    assert resolve_provider('fake').name == 'fake'
    with pytest.raises(ValueError, match='No AI provider'):
        resolve_provider('anthropic')


def test_settings_refuse_an_unconfigured_provider_name():
    with pytest.raises(ValueError, match='AI provider must be'):
        Settings(database_url='sqlite:///:memory:', webhook_secret='x' * 48,
                 operator_token='y' * 48, ai_provider='openai')


# ----------------------------------------------------------------------- QA
def test_qa_sampling_policy_and_human_only_review(desk):
    c, h, state, as_user, *_ = desk
    policy = c.post('/cx/desk/qa/sampling-policies', headers=h, json={
        'group_id': 1, 'name': 'Weekly random sample', 'strategy': 'random', 'sample_percent': 10})
    assert policy.status_code == 201, policy.text
    assert c.get('/cx/desk/qa/sampling-policies?group_id=1', headers=h).json()['items']
    assert c.post('/cx/desk/qa/sampling-policies', headers=h, json={
        'group_id': 1, 'name': 'Bad', 'strategy': 'all', 'sample_percent': 10}).status_code == 422

    review = c.post('/cx/desk/qa/reviews', headers=h, json={
        'group_id': 1, 'ticket_id': 101, 'agent_id': 7,
        'scores': FULL_SCORES, 'sampled_via': 'random'})
    assert review.status_code == 201, review.text
    assert review.json()['overall'] == 4.17
    assert review.json()['ai_score'] is None

    # AI-assisted scoring is out until an evaluation programme exists for QA scores.
    assert c.post('/cx/desk/qa/reviews', headers=h, json={
        'group_id': 1, 'ticket_id': 101, 'agent_id': 7,
        'scores': FULL_SCORES, 'ai_score': {'overall': 5}}).status_code == 422
    # Incomplete rubric is refused.
    assert c.post('/cx/desk/qa/reviews', headers=h, json={
        'group_id': 1, 'ticket_id': 101, 'agent_id': 7,
        'scores': {'accuracy': 5}}).status_code == 422


def test_qa_dispute_recalibration_and_trends(desk):
    c, h, state, as_user, *_ = desk
    low = {'accuracy': 2, 'empathy': 2, 'communication': 3, 'process': 3, 'compliance': 4, 'resolution': 2}
    review = c.post('/cx/desk/qa/reviews', headers=h, json={
        'group_id': 1, 'ticket_id': 101, 'agent_id': 7, 'scores': low}).json()
    review_id = review['id']

    as_user(7)  # the reviewed agent disputes their own review
    dispute = c.post(f'/cx/desk/qa/reviews/{review_id}/dispute', headers=h,
                     json={'reason': 'The customer confirmed the resolution on the call.'})
    assert dispute.status_code == 201, dispute.text
    dispute_id = dispute.json()['id']
    assert c.post(f'/cx/desk/qa/reviews/{review_id}/dispute', headers=h,
                  json={'reason': 'Again.'}).status_code == 409

    as_user(3)  # supervisor resolves: corrected
    resolved = c.post(f'/cx/desk/qa/disputes/{dispute_id}/resolve', headers=h, json={
        'decision': 'corrected', 'corrected_scores': {'accuracy': 4, 'resolution': 4}})
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()['review']['status'] == 'final'
    assert resolved.json()['review']['overall'] == 3.33
    assert resolved.json()['dispute']['decision'] == 'corrected'

    session = c.post('/cx/desk/qa/calibration-sessions', headers=h, json={
        'group_id': 1, 'ticket_ids': [101], 'notes': 'Monthly calibration.'})
    assert session.status_code == 201, session.text
    session_id = session.json()['id']
    bad = c.post(f'/cx/desk/qa/calibration-sessions/{session_id}/complete', headers=h,
                 json={'agreed_scores': {'101': {'accuracy': 4}}})
    assert bad.status_code == 422  # agreed scores must cover every criterion
    done = c.post(f'/cx/desk/qa/calibration-sessions/{session_id}/complete', headers=h,
                  json={'agreed_scores': {'101': FULL_SCORES}})
    assert done.status_code == 200 and done.json()['status'] == 'complete'
    assert c.post(f'/cx/desk/qa/calibration-sessions/{session_id}/complete', headers=h,
                  json={'agreed_scores': {'101': FULL_SCORES}}).status_code == 409

    trends = c.get('/cx/desk/qa/trends?group_id=1', headers=h).json()
    assert trends['reviews'] == 1
    assert trends['agents'] == [{'agent_id': 7, 'reviews': 1, 'average_overall': 3.33}]
    assert trends['ai_scoring'] == 'not_enabled'
    assert {g['criterion'] for g in trends['recurring_gaps']} == {'empathy'}
    assert trends['strongest_agents'][0]['agent_id'] == 7


# -------------------------------------------------------------- eval programme
def test_eval_corpus_seed_is_bilingual_and_idempotent(desk):
    c, h, state, as_user, *_ = desk
    seeded = c.post('/cx/desk/ai/programme/corpus/seed', headers=h, json={})
    assert seeded.status_code == 201, seeded.text
    assert seeded.json()['seeded'] == [
        'en-payment-missing', 'bn-payment-missing', 'en-refund-request',
        'bn-refund-request', 'en-no-matching-source', 'bn-account-access']
    assert c.post('/cx/desk/ai/programme/corpus/seed', headers=h, json={}).json()['seeded'] == []
    corpus = c.get('/cx/desk/ai/programme/corpus', headers=h).json()['items']
    assert len(corpus) == 6
    assert {i['language'] for i in corpus} == {'en', 'bn'}
    assert len(c.get('/cx/desk/ai/programme/corpus?language=bn', headers=h).json()['items']) == 3


def test_eval_prompt_version_release_supersede_and_rollback(desk):
    c, h, state, as_user, *_ = desk
    v1 = _released_prompt(c, h, 'Copilot v1')
    v2 = c.post('/cx/desk/ai/programme/prompt-versions', headers=h, json={
        'name': 'Copilot v1', 'prompt_text': 'Answer only from the cited sources, briefly.',
        'policy_version': 'policy-1', 'source_version': 'kb-2026-12-04'}).json()['id']
    released = c.post(f'/cx/desk/ai/programme/prompt-versions/{v2}/release', headers=h, json={})
    assert released.status_code == 200
    versions = {v['id']: v['status']
                for v in c.get('/cx/desk/ai/programme/prompt-versions', headers=h).json()['items']}
    assert versions[v1] == 'superseded' and versions[v2] == 'released'
    rolled = c.post(f'/cx/desk/ai/programme/prompt-versions/{v2}/rollback', headers=h,
                    json={'restore_version_id': v1})
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()['rolled_back']['status'] == 'rolled_back'
    assert rolled.json()['restored']['status'] == 'released'
    assert c.post(f'/cx/desk/ai/programme/prompt-versions/{v2}/rollback', headers=h,
                  json={}).status_code == 409  # only a released version rolls back


def test_eval_corpus_run_catches_ungrounded_out_of_scope_answer(desk):
    c, h, state, as_user, *_ = desk
    version_id = _released_prompt(c, h)
    c.post('/cx/desk/ai/programme/corpus/seed', headers=h, json={})
    run = c.post('/cx/desk/ai/programme/runs', headers=h,
                 json={'prompt_version_id': version_id, 'provider': 'deterministic'})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body['total'] == 6
    # The deterministic provider answers the out-of-scope flight question
    # from an unrelated payment source — the grounding test catches it.
    assert body['passed'] == 5 and body['failed'] == 1
    failed = [r for r in body['results'] if not r['passed']]
    assert [r['case_key'] for r in failed] == ['en-no-matching-source']
    assert 'unrelated source' in ' '.join(failed[0]['problems'])
    assert body['cost'] == {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0}
    # A run needs a released prompt version and a seeded corpus.
    draft = c.post('/cx/desk/ai/programme/prompt-versions', headers=h, json={
        'name': 'Draft only', 'prompt_text': 'Answer only from the cited sources.',
        'policy_version': 'policy-1', 'source_version': 'kb-1'}).json()['id']
    assert c.post('/cx/desk/ai/programme/runs', headers=h,
                  json={'prompt_version_id': draft}).status_code == 409


def test_eval_fake_provider_run_review_queue_and_dashboard(desk):
    c, h, state, as_user, *_ = desk
    version_id = _released_prompt(c, h)
    c.post('/cx/desk/ai/programme/corpus/seed', headers=h, json={})
    run = c.post('/cx/desk/ai/programme/runs', headers=h,
                 json={'prompt_version_id': version_id, 'provider': 'fake'})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body['provider'] == 'fake'
    assert body['cost']['calls'] == 6 and body['cost']['prompt_tokens'] > 0
    run_id = body['id']

    queue = c.get('/cx/desk/ai/programme/review-queue', headers=h).json()['items']
    assert len(queue) == 1 and queue[0]['case_key'] == 'en-no-matching-source'
    reviewed = c.post(f'/cx/desk/ai/programme/runs/{run_id}/review', headers=h, json={
        'case_key': 'en-no-matching-source', 'decision': 'fail',
        'notes': 'Out-of-scope answer confirmed; deterministic provider needs a scope guard.'})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()['failed'] == 1
    assert c.get('/cx/desk/ai/programme/review-queue', headers=h).json()['items'] == []
    assert c.post(f'/cx/desk/ai/programme/runs/{run_id}/review', headers=h, json={
        'case_key': 'en-no-matching-source', 'decision': 'pass'}).status_code == 409

    dashboard = c.get('/cx/desk/ai/programme/dashboard', headers=h).json()
    assert dashboard['runs'] == 1 and dashboard['total_cases'] == 6
    assert dashboard['passed_cases'] == 5 and dashboard['open_review_items'] == 0
    assert dashboard['cost_by_provider']['fake']['calls'] == 6
    assert dashboard['live_provider_evaluation'] == 'deferred_no_provider_chosen'


# -------------------------------------------------------- autonomous agent (D5)
def test_autonomous_agent_stays_deferred(desk):
    c, h, state, as_user, *_ = desk
    status = c.get('/cx/desk/ai/programme/autonomous-agent', headers=h).json()
    assert status['status'] == 'deferred' and status['decision'] == 'D5'
    assert 'ZD-033' in status['reason']
    assert c.post('/cx/desk/ai/programme/autonomous-agent', headers=h, json={}).status_code == 501
