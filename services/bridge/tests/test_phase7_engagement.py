"""Phase 7 — engagement, workforce, admin (trimmed scope).

Local-only tests against the native-API test double in test_inbox.py.
Live native-Zammad verification is deferred to scripts/test_native.py
in CI at the final push (no Docker on this VM).

Named evidence per test:
* test_survey_suppressed_customer_never_receives_invitation — a
  suppressed customer gets 409 'suppressed' and no invitation record
  exists; removing the suppression re-allows the send.
* test_survey_unsubscribed_email_customer_is_not_sent — email opt-out
  in the consent ledger blocks an email survey (409 'unsubscribed').
* test_survey_frequency_cap_blocks_second_invitation — the default
  1-per-30-days cap (and an explicit policy) refuse a second survey.
* test_survey_nps_trigger_requires_closed_ticket — a ticket_closed
  survey refuses an open ticket (409) and accepts a closed one.
* test_csat_eligible_while_closed_through_replies_and_not_after_reopen —
  a ticket closed in Phase 5 stays closed (and CSAT-eligible) through a
  customer follow-up and an agent public reply — real Zammad 7.3.0 never
  reopens a closed ticket on new articles — and eligibility ends only
  on a genuine reopen (CI run 11, PR #6).
* test_survey_nps_response_and_detractor_followup — NPS 0-10 response,
  duplicate refused, detractor (<=6) opens a follow-up, report shows
  NPS -100 and a 100% response rate.
* test_survey_ces_response_range_and_followup — CES 1-7 range, score 8
  refused (422), high-effort (<=2) opens a follow-up.
* test_campaign_preview_excludes_suppressed_customer — suppression
  list removes a customer from a campaign audience preview.
* test_coaching_session_links_calibrated_review — coaching links a
  Phase 6 QA review (same group + agent); a review for another agent
  is refused (422).
* test_coaching_detail_surfaces_dispute — session detail shows the
  linked review and its dispute, before and after resolution.
* test_coaching_trends_reuse_qa_averages — trends reuse QA averages
  and acknowledgement rates; effectiveness is reported not_measured.
* test_workforce_roster_overlap_refused_and_rotation — overlapping
  shifts refused (409); a 2-week rotation applies only in rotation
  weeks, shown by coverage.
* test_workforce_coverage_flags_leave — a leave window removes an
  agent from available coverage for that day.
* test_workforce_forecast_moving_average — 7-day moving average,
  growth adjustment, required agents; duplicate history dates refused.
* test_workforce_handover_flow — named owners, acknowledgement by the
  incoming owner only, completion by a supervisor; same-agent refused.
* test_admin_sso_config_refuses_credentials_and_reports_native — SSO
  config stores provider + issuer only, refuses embedded credentials,
  reports enforcement native / verified false.
* test_admin_mfa_policy_gate — with MFA required for managers, an
  erasure execute with no MFA marker is 409, with mfa_verified false
  is 403, with true succeeds.
* test_admin_session_policy_reauth_required_for_erasure — sensitive
  re-auth requires an explicit confirmation on erasure execution.
* test_admin_masking_masks_email_for_agents — agents see a masked
  customer email, managers see the full profile.
* test_audit_chain_verifies_and_survives_erasure_gap — the chain
  verifies 'valid', and after erasure deletes a chained audit row it
  verifies 'valid_with_erasure_gaps' with exactly one explained gap.
* test_admin_security_status_rollup — one status view for SSO, MFA,
  session policy, masking, audit chain and erasure counts.
* test_erasure_deletes_bridge_records_verified_by_absence — consent,
  CSAT, community topic + replies, survey records and custom-object
  records for the customer are actually gone (DB reads, not the 200);
  native erasure stays pending_native_admin; a second execute is 409.
* test_leaderboard_counts_final_qa_reviews — the quality leaderboard
  (trimmed scope, D7) counts final Phase 6 QA reviews and excludes
  disputed ones until resolved.
* test_community_report_suppress_and_block — report, suppress, restore;
  a suppressed topic hides from the portal and refuses new replies.
* test_community_block_prevents_posting — a blocked user gets 403 on
  posting and their topics hide from the portal; unblock restores.
* test_community_report_duplicate_and_resolve_dismiss — duplicate open
  report refused (409); dismiss resolves it and the queue empties.
* test_community_reply_suppress_and_block_author — a suppressed reply
  hides from the portal; resolving a report with block_author blocks
  the reply author.
"""
import secrets
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.db import CustomerSatisfaction, WorkspaceAudit, WorkspaceRecord
from test_inbox import desk, search_users  # noqa: F401

FULL_SCORES = {'accuracy': 4, 'empathy': 5, 'communication': 4,
               'process': 3, 'compliance': 5, 'resolution': 4}
PERFECT_SCORES = {'accuracy': 5, 'empathy': 5, 'communication': 5,
                  'process': 5, 'compliance': 5, 'resolution': 5}


@pytest.fixture
def phase7(desk):
    """desk fixture, plus users/search answers for agent 8 and customer 9.

    The shared desk mock only ever returns agent 7 from users/search,
    so a second agent (handover incoming owner) and a second customer
    (survey respondent 9) need answers here. This patch answers ids 8
    and 9 only and delegates everything else to the original handler
    (same pattern as the Phase 5 fixture).
    """
    client, headers, state, as_user, sessions, engine = desk
    original = client.app.state.native_transport.handler

    def handler(request):
        if (request.url.path == '/api/v1/users/search'
                and request.url.params.get('ids[]') == '8'):
            return httpx.Response(200, json=search_users([{
                'id': 8, 'active': True, 'firstname': 'Agent Two',
                'role_ids': [2]}], request.url.params))
        if (request.url.path == '/api/v1/users/search'
                and request.url.params.get('ids[]') == '9'):
            return httpx.Response(200, json=search_users([{
                'id': 9, 'active': True, 'firstname': 'Customer Nine',
                'email': 'nine@example.invalid', 'role_ids': [3]}], request.url.params))
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def _survey(c, h, kind='nps', trigger='manual', channel='portal'):
    created = c.post('/cx/desk/surveys/definitions', headers=h, json={
        'group_id': 1, 'name': f'Synthetic {kind} survey', 'kind': kind,
        'trigger': trigger, 'channel': channel})
    assert created.status_code == 201, created.text
    return created.json()['id']


def _invite(c, h, survey_id, customer_id=30, ticket_id=None):
    return c.post('/cx/desk/surveys/invitations', headers=h, json={
        'survey_id': survey_id, 'customer_id': customer_id,
        'ticket_id': ticket_id})


def _qa_review(c, h, agent_id=7, scores=None):
    created = c.post('/cx/desk/qa/reviews', headers=h, json={
        'group_id': 1, 'ticket_id': 101, 'agent_id': agent_id,
        'scores': scores or FULL_SCORES, 'sampled_via': 'random'})
    assert created.status_code == 201, created.text
    return created.json()


def _second_manager(state, as_user, mfa_verified=None):
    """Sign in as a second supervisor (id 4) via session overrides.

    The test double only recognises cookie uids 3, 7, 8 and 9, so the
    second supervisor rides on uid 7's cookie while the session-user
    and session-role overrides supply id 4 with admin permissions.
    """
    session_user = {'id': 4, 'active': True, 'firstname': 'Second',
                    'role_ids': [1], 'group_ids': {'1': ['full']}}
    if mfa_verified is not None:
        session_user['mfa_verified'] = mfa_verified
    state['session_user'] = session_user
    state['session_role'] = {'active': True,
                             'permissions': ['ticket.agent', 'admin']}
    as_user(7)


def _erasure_request_for_30(c, h, sessions):
    req = c.post('/cx/desk/privacy/erasure-requests', headers=h, json={
        'group_id': 1, 'customer_id': 30, 'reason': 'Synthetic erasure check.'})
    assert req.status_code == 201, req.text
    req_id = req.json()['id']
    with sessions.begin() as db:
        db.get(WorkspaceRecord, req_id).author_id = 700  # another supervisor
    return req_id


# ------------------------------------------------------------------ surveys

def test_survey_suppressed_customer_never_receives_invitation(phase7):
    c, h, state, as_user, *_ = phase7
    survey_id = _survey(c, h)
    suppressed = c.post('/cx/desk/surveys/suppressions', headers=h, json={
        'customer_id': 30, 'channel': 'all',
        'reason': 'Customer asked to stop all surveys.'})
    assert suppressed.status_code == 201, suppressed.text
    # Second identical suppression is a duplicate.
    assert c.post('/cx/desk/surveys/suppressions', headers=h, json={
        'customer_id': 30, 'channel': 'all', 'reason': 'Again.'}).status_code == 409

    response = _invite(c, h, survey_id)
    assert response.status_code == 409, response.text
    assert 'suppressed' in response.json()['detail']
    # No invitation record exists: the send never happened.
    assert c.get('/cx/desk/surveys/invitations?group_id=1', headers=h).json()['items'] == []

    removed = c.post(
        f"/cx/desk/surveys/suppressions/{suppressed.json()['id']}/remove",
        headers=h, json={})
    assert removed.status_code == 200 and removed.json()['status'] == 'removed'
    assert c.post(
        f"/cx/desk/surveys/suppressions/{suppressed.json()['id']}/remove",
        headers=h, json={}).status_code == 409
    invited = _invite(c, h, survey_id)
    assert invited.status_code == 201, invited.text
    assert invited.json()['status'] == 'invited'
    assert invited.json()['delivery'] == 'pending_provider'


def test_survey_unsubscribed_email_customer_is_not_sent(phase7):
    c, h, state, as_user, *_ = phase7
    updated = c.put('/cx/desk/customers/30/consent', headers=h, json={
        'email_updates': False, 'whatsapp_updates': False,
        'sms_updates': False, 'proactive_campaigns': False,
        'suppression_reason': ''})
    assert updated.status_code == 200, updated.text
    survey_id = _survey(c, h, channel='email')
    response = _invite(c, h, survey_id)
    assert response.status_code == 409, response.text
    assert 'unsubscribed' in response.json()['detail']
    assert c.get('/cx/desk/surveys/invitations?group_id=1', headers=h).json()['items'] == []


def test_survey_frequency_cap_blocks_second_invitation(phase7):
    c, h, state, as_user, *_ = phase7
    policy = c.put('/cx/desk/surveys/frequency-policy', headers=h, json={
        'group_id': 1, 'max_surveys': 1, 'window_days': 30})
    assert policy.status_code == 200, policy.text
    assert c.get('/cx/desk/surveys/frequency-policy?group_id=1',
                 headers=h).json()['max_surveys'] == 1
    first = _survey(c, h, kind='nps')
    second = _survey(c, h, kind='ces')
    assert _invite(c, h, first).status_code == 201
    response = _invite(c, h, second)
    assert response.status_code == 409, response.text
    assert 'frequency_cap' in response.json()['detail']


def test_survey_nps_trigger_requires_closed_ticket(phase7):
    c, h, state, as_user, *_ = phase7
    survey_id = _survey(c, h, trigger='ticket_closed')
    assert state['ticket']['state'] == 'open'
    assert state['ticket']['customer_id'] == 30
    refused = _invite(c, h, survey_id, ticket_id=101)
    assert refused.status_code == 409, refused.text
    assert 'not closed yet' in refused.json()['detail']
    state['ticket']['state'] = 'closed'
    invited = _invite(c, h, survey_id, ticket_id=101)
    assert invited.status_code == 201, invited.text


def _real_zammad_ticket_shape(c, state):
    """Shape ticket reads like real Zammad 7.3.0.

    The plain ticket read returns columns only (``state_id``, no
    ``state`` name); the name appears only with ``expand=true``, per
    ``attributes_with_association_names``. Both the shared unit-test
    double and the preview fake native invent a ``state`` field on the
    plain read, which masked the trigger check reading a field real
    Zammad never sends (CI run 9: the invitation on the already-closed
    ticket was refused 409). The expanded read derives the name from
    the current ``state_id``, so a close via the bridge PUT is visible
    to it exactly as it is to real Zammad.
    """
    original = c.app.state.native_transport.handler
    names = {1: 'new', 2: 'open', 3: 'pending reminder', 4: 'closed'}
    columns = ('id', 'number', 'title', 'group_id', 'owner_id', 'customer_id',
               'state_id', 'priority_id', 'created_at', 'updated_at', 'escalation_at')

    def handler(request):
        if request.url.path == '/api/v1/tickets/101' and request.method == 'GET':
            ticket = state['ticket']
            if request.url.params.get('expand') == 'true':
                return httpx.Response(200, json={
                    **ticket, 'state': names[ticket['state_id']],
                    'state_type': names[ticket['state_id']],
                    'priority': '2 normal', 'group': 'Support',
                    'owner': 'Agent', 'customer': 'Customer'})
            return httpx.Response(200, json={
                key: ticket[key] for key in columns if key in ticket})
        return original(request)

    c.app.state.native_transport = httpx.MockTransport(handler)


def _close_ticket_101(c, h):
    """Close ticket 101 the way the native probe does: bridge PUT with state_id."""
    current = c.get('/cx/desk/tickets/101', headers=h).json()
    closed = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': current['ticket']['updated_at'], 'state_id': 4})
    assert closed.status_code == 200, closed.text


def test_survey_trigger_resolves_closed_state_from_real_zammad_shape(phase7):
    c, h, state, as_user, *_ = phase7
    _real_zammad_ticket_shape(c, state)
    survey_id = _survey(c, h, trigger='ticket_closed')
    refused = _invite(c, h, survey_id, ticket_id=101)
    assert refused.status_code == 409, refused.text
    assert 'not closed yet' in refused.json()['detail']
    _close_ticket_101(c, h)
    assert state['ticket']['state_id'] == 4
    assert c.post('/cx/desk/surveys/suppressions', headers=h, json={
        'customer_id': 30, 'channel': 'all',
        'reason': 'Synthetic suppression.'}).status_code == 201
    assert _invite(c, h, survey_id, ticket_id=101).status_code == 409, \
        'Suppressed customer was offered a survey.'
    assert c.get('/cx/desk/surveys/invitations?group_id=1', headers=h).json()['items'] == []
    supps = c.get('/cx/desk/surveys/suppressions?customer_id=30', headers=h).json()['items']
    assert len(supps) == 1
    assert c.post(f"/cx/desk/surveys/suppressions/{supps[0]['id']}/remove",
                  headers=h, json={}).status_code == 200
    invited = _invite(c, h, survey_id, ticket_id=101)
    assert invited.status_code == 201, invited.text
    assert invited.json()['delivery'] == 'pending_provider'
    assert _invite(c, h, survey_id, ticket_id=101).status_code == 409, \
        'Frequency cap did not refuse a second survey.'


def test_feedback_trigger_resolves_closed_state_from_real_zammad_shape(phase7):
    c, h, state, as_user, *_ = phase7
    _real_zammad_ticket_shape(c, state)
    survey_id = _survey(c, h, trigger='ticket_closed')
    refused = c.post('/cx/desk/tickets/101/feedback', headers=h,
                     json={'survey_id': survey_id})
    assert refused.status_code == 409, refused.text
    assert 'not closed yet' in refused.json()['detail']
    _close_ticket_101(c, h)
    invited = c.post('/cx/desk/tickets/101/feedback', headers=h,
                     json={'survey_id': survey_id})
    assert invited.status_code == 201, invited.text
    assert invited.json()['status'] == 'invited', invited.text


def test_csat_eligible_while_closed_through_replies_and_not_after_reopen(phase7):
    """CSAT eligibility follows the real closed state (CI run 11, PR #6).

    Real Zammad 7.3.0 never reopens a closed ticket on new articles:
    ``Ticket::Article::ResetsTicketState`` returns early unless the
    sender is Agent AND the current state is default_create ``new`` —
    it only moves new -> open on an agent reply — and customer articles
    never reset the state. A ticket closed in Phase 5 therefore stays
    closed (and CSAT-eligible) through the customer follow-up and the
    agent public reply, exactly as the native probe drives them; the
    probe's old pre-close check (``eligible is False`` before its
    temporary close) encoded the opposite, wrong model. Eligibility
    ends only when the ticket is genuinely reopened.
    """
    c, h, state, as_user, *_ = phase7
    _real_zammad_ticket_shape(c, state)
    # The double only answers /api/v1/users/30; the probe's customer is
    # a real native user, so answer the customer read for uid 9 the same way.
    original = c.app.state.native_transport.handler

    def handler(request):
        if request.url.path == '/api/v1/users/9' and request.method == 'GET':
            return httpx.Response(200, json={
                'id': 9, 'firstname': 'Customer', 'lastname': 'Nine',
                'email': 'nine@example.invalid', 'role_ids': [3], 'active': True})
        return original(request)

    c.app.state.native_transport = httpx.MockTransport(handler)
    _close_ticket_101(c, h)
    assert state['ticket']['state_id'] == 4

    as_user(9)
    state['ticket']['customer_id'] = 9
    reply = c.post('/cx/portal/tickets/101/messages', headers=h, json={
        'request_id': str(uuid4()), 'body': 'Customer public follow-up'})
    assert reply.status_code == 200, reply.text
    as_user(3)
    response = c.post('/cx/desk/tickets/101/messages', headers=h, json={
        'request_id': str(uuid4()), 'mode': 'web',
        'body': 'Agent public portal response'})
    assert response.status_code == 200, response.text

    # Still closed, so CSAT is still eligible — and submittable.
    as_user(9)
    assert c.get('/cx/portal/tickets/101/csat', headers=h).json()['eligible'] is True
    created = c.post('/cx/portal/tickets/101/csat', headers=h, json={
        'rating': 5, 'comment': 'Helpful native support'})
    assert created.status_code == 201, created.text
    assert c.post('/cx/portal/tickets/101/csat', headers=h, json={
        'rating': 2, 'comment': 'Duplicate'}).status_code == 409

    # Only a genuine reopen ends eligibility.
    as_user(3)
    current = c.get('/cx/desk/tickets/101', headers=h).json()
    reopened = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': current['ticket']['updated_at'], 'state_id': 2})
    assert reopened.status_code == 200, reopened.text
    assert state['ticket']['state_id'] == 2
    as_user(9)
    assert c.get('/cx/portal/tickets/101/csat', headers=h).json()['eligible'] is False
    assert c.post('/cx/portal/tickets/101/csat', headers=h, json={
        'rating': 5, 'comment': 'Too early'}).status_code == 422


def test_survey_nps_response_and_detractor_followup(phase7):
    c, h, state, as_user, *_ = phase7
    survey_id = _survey(c, h)
    invited = _invite(c, h, survey_id, customer_id=9)
    assert invited.status_code == 201, invited.text
    invitation_id = invited.json()['id']
    as_user(9)
    answered = c.post(f'/cx/portal/surveys/invitations/{invitation_id}/respond',
                      headers=h, json={'score': 3})
    assert answered.status_code == 201, answered.text
    assert answered.json()['followup_opened'] is True
    assert answered.json()['followup_id']
    # One response per invitation.
    assert c.post(f'/cx/portal/surveys/invitations/{invitation_id}/respond',
                  headers=h, json={'score': 9}).status_code == 409
    as_user(3)
    followups = c.get('/cx/desk/surveys/followups?group_id=1', headers=h).json()['items']
    assert len(followups) == 1 and followups[0]['reason'] == 'detractor'
    assert followups[0]['status'] == 'open'
    actioned = c.post(f"/cx/desk/surveys/followups/{followups[0]['id']}/action",
                      headers=h, json={})
    assert actioned.status_code == 200 and actioned.json()['status'] == 'actioned'
    assert c.post(f"/cx/desk/surveys/followups/{followups[0]['id']}/action",
                  headers=h, json={}).status_code == 409
    report = c.get('/cx/desk/surveys/report?group_id=1', headers=h).json()
    assert report['invitations'] == 1 and report['responses'] == 1
    assert report['response_rate_percent'] == 100.0
    assert report['nps_score'] == -100.0  # one detractor, no promoters
    assert report['followups_open'] == 0
    assert report['delivery'] == 'pending_provider'


def test_survey_ces_response_range_and_followup(phase7):
    c, h, state, as_user, *_ = phase7
    survey_id = _survey(c, h, kind='ces')
    invitation_id = _invite(c, h, survey_id, customer_id=9).json()['id']
    as_user(9)
    assert c.post(f'/cx/portal/surveys/invitations/{invitation_id}/respond',
                  headers=h, json={'score': 8}).status_code == 422
    answered = c.post(f'/cx/portal/surveys/invitations/{invitation_id}/respond',
                      headers=h, json={'score': 2})
    assert answered.status_code == 201, answered.text
    assert answered.json()['followup_opened'] is True
    as_user(3)
    report = c.get('/cx/desk/surveys/report?group_id=1', headers=h).json()
    assert report['ces_average'] == 2.0 and report['ces_responses'] == 1
    assert report['followups_open'] == 1


def test_campaign_preview_excludes_suppressed_customer(phase7):
    c, h, state, as_user, *_ = phase7
    c.put('/cx/desk/customers/30/consent', headers=h, json={
        'email_updates': True, 'whatsapp_updates': False,
        'sms_updates': False, 'proactive_campaigns': True,
        'suppression_reason': ''})
    campaign = c.post('/cx/desk/campaigns', headers=h, json={
        'group_id': 1, 'title': 'Synthetic notice', 'channel': 'email',
        'subject': 'Notice', 'body': 'A notice for customers.',
        'customer_ids': [30]})
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()['id']
    preview = c.get(f'/cx/desk/campaigns/{campaign_id}/audience-preview', headers=h).json()
    assert preview['eligible_customer_ids'] == [30]
    assert c.post('/cx/desk/surveys/suppressions', headers=h, json={
        'customer_id': 30, 'channel': 'email',
        'reason': 'Complaint about email volume.'}).status_code == 201
    preview = c.get(f'/cx/desk/campaigns/{campaign_id}/audience-preview', headers=h).json()
    assert preview['eligible_customer_ids'] == []
    assert preview['suppressed'][0]['customer_id'] == 30


# ----------------------------------------------------------------- coaching

def test_coaching_session_links_calibrated_review(phase7):
    c, h, state, as_user, *_ = phase7
    review = _qa_review(c, h, agent_id=7)
    session = c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1, 'agent_id': 7, 'ticket_id': 101,
        'focus_area': 'Empathy on first replies',
        'action_plan': 'Mirror the customer concern before troubleshooting.',
        'review_id': review['id']})
    assert session.status_code == 201, session.text
    assert session.json()['review_id'] == review['id']
    # A review for another agent cannot back a session for this agent.
    assert c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1, 'agent_id': 8, 'ticket_id': 101,
        'focus_area': 'Empathy on first replies',
        'action_plan': 'Mirror the customer concern first.',
        'review_id': review['id']}).status_code == 422
    assert c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1, 'agent_id': 7, 'ticket_id': 101,
        'focus_area': 'Empathy on first replies',
        'action_plan': 'Mirror the customer concern first.',
        'review_id': 'missing-review-id'}).status_code == 404
    detail = c.get(f"/cx/desk/coaching/sessions/{session.json()['id']}", headers=h).json()
    assert detail['review']['id'] == review['id']
    assert detail['review']['overall'] == 4.17
    assert detail['dispute'] is None


def test_coaching_detail_surfaces_dispute(phase7):
    c, h, state, as_user, *_ = phase7
    review = _qa_review(c, h, agent_id=7)
    session = c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1, 'agent_id': 7, 'ticket_id': 101,
        'focus_area': 'Process adherence',
        'action_plan': 'Follow the escalation checklist.',
        'review_id': review['id']}).json()
    as_user(7)
    dispute = c.post(f"/cx/desk/qa/reviews/{review['id']}/dispute", headers=h,
                     json={'reason': 'The process score misses the checklist update.'})
    assert dispute.status_code == 201, dispute.text
    as_user(3)
    detail = c.get(f"/cx/desk/coaching/sessions/{session['id']}", headers=h).json()
    assert detail['review']['status'] == 'disputed'
    assert detail['dispute']['status'] == 'open'
    resolved = c.post(f"/cx/desk/qa/disputes/{dispute.json()['id']}/resolve",
                      headers=h, json={'decision': 'corrected',
                                       'corrected_scores': {'process': 5}})
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()['review']['overall'] == 4.5
    detail = c.get(f"/cx/desk/coaching/sessions/{session['id']}", headers=h).json()
    assert detail['review']['status'] == 'final'
    assert detail['dispute']['decision'] == 'corrected'


def test_coaching_trends_reuse_qa_averages(phase7):
    c, h, state, as_user, *_ = phase7
    review = _qa_review(c, h, agent_id=7)
    session = c.post('/cx/desk/coaching/sessions', headers=h, json={
        'group_id': 1, 'agent_id': 7, 'ticket_id': 101,
        'focus_area': 'Empathy on first replies',
        'action_plan': 'Mirror the customer concern first.',
        'review_id': review['id']}).json()
    as_user(7)
    ack = c.post(f"/cx/desk/coaching/sessions/{session['id']}/acknowledge",
                 headers=h, json={})
    assert ack.status_code == 200, ack.text
    as_user(3)
    trends = c.get('/cx/desk/coaching/trends?group_id=1', headers=h).json()
    assert trends['sessions'] == 1
    assert trends['effectiveness'] == 'not_measured'
    agent = trends['agents'][0]
    assert agent['agent_id'] == 7 and agent['sessions'] == 1
    assert agent['acknowledged'] == 1 and agent['acknowledgement_rate'] == 100.0
    assert agent['linked_reviews'] == 1 and agent['qa_reviews'] == 1
    assert agent['qa_average_overall'] == 4.17
    assert trends['focus_areas'] == [{'focus_area': 'Empathy on first replies', 'sessions': 1}]


# ---------------------------------------------------------------- workforce

def _roster(c, h, agent_id=7, weekday=0, start='09:00', end='13:00', **extra):
    return c.post('/cx/desk/workforce/rosters', headers=h, json={
        'group_id': 1, 'agent_id': agent_id, 'weekday': weekday,
        'start_time': start, 'end_time': end, **extra})


def test_workforce_roster_overlap_refused_and_rotation(phase7):
    c, h, state, as_user, *_ = phase7
    assert _roster(c, h).status_code == 201
    assert _roster(c, h, start='12:00', end='17:00').status_code == 409
    assert _roster(c, h, start='14:00', end='18:00').status_code == 201
    assert _roster(c, h, start='18:00', end='09:00').status_code == 422
    # 2-week rotation starting Monday 2026-11-23.
    assert _roster(c, h, agent_id=8, start='09:00', end='17:00',
                   rotation_weeks=2, rotation_start='2026-11-23').status_code == 201
    assert _roster(c, h, agent_id=8, rotation_weeks=2).status_code == 422
    week0 = c.get('/cx/desk/workforce/coverage?group_id=1&on=2026-11-23', headers=h).json()
    assert {s['agent_id'] for s in week0['on_shift']} == {7, 8}
    week1 = c.get('/cx/desk/workforce/coverage?group_id=1&on=2026-11-30', headers=h).json()
    assert {s['agent_id'] for s in week1['on_shift']} == {7}
    assert week1['understaffed'] is False  # agent 7 still covers the default minimum of 1
    week2 = c.get('/cx/desk/workforce/coverage?group_id=1&on=2026-12-07', headers=h).json()
    assert {s['agent_id'] for s in week2['on_shift']} == {7, 8}
    assert c.get('/cx/desk/workforce/coverage?group_id=1&on=not-a-date',
                 headers=h).status_code == 422


def test_workforce_coverage_flags_leave(phase7):
    c, h, state, as_user, *_ = phase7
    assert _roster(c, h).status_code == 201
    leave = c.post('/cx/desk/workforce/leave', headers=h, json={
        'group_id': 1, 'agent_id': 7,
        'starts_at': '2026-11-23T00:00:00+06:00',
        'ends_at': '2026-11-23T23:59:00+06:00', 'reason': 'Annual leave.'})
    assert leave.status_code == 201, leave.text
    day = c.get('/cx/desk/workforce/coverage?group_id=1&on=2026-11-23', headers=h).json()
    assert day['on_shift'][0]['on_leave'] is True
    assert day['available'] == 0 and day['understaffed'] is True
    assert day['shortfall'] == 1 and day['on_leave_agent_ids'] == [7]
    next_day = c.get('/cx/desk/workforce/coverage?group_id=1&on=2026-11-24', headers=h).json()
    assert next_day['on_shift'] == []  # Tuesday has no roster entry


def test_workforce_forecast_moving_average(phase7):
    c, h, state, as_user, *_ = phase7
    history = [{'date': f'2026-11-{day:02d}', 'tickets': count}
               for day, count in zip(range(17, 24), [10, 12, 8, 10, 14, 6, 10])]
    result = c.post('/cx/desk/workforce/forecast', headers=h, json={
        'group_id': 1, 'history': history, 'tickets_per_agent_per_day': 8,
        'growth_percent': 0}).json()
    assert result['history_days_used'] == 7
    assert result['average_daily_tickets'] == 10.0
    assert result['forecast_daily_tickets'] == 10.0
    assert result['required_agents'] == 2  # ceil(10 / 8)
    assert '7-day moving average' in result['method']
    grown = c.post('/cx/desk/workforce/forecast', headers=h, json={
        'group_id': 1, 'history': history, 'tickets_per_agent_per_day': 8,
        'growth_percent': 10}).json()
    assert grown['forecast_daily_tickets'] == 11.0
    assert grown['required_agents'] == 2
    short = c.post('/cx/desk/workforce/forecast', headers=h, json={
        'group_id': 1, 'history': history[:3],
        'tickets_per_agent_per_day': 8}).json()
    assert short['history_days_used'] == 3
    assert short['average_daily_tickets'] == 10.0
    dup = c.post('/cx/desk/workforce/forecast', headers=h, json={
        'group_id': 1, 'history': [history[0], history[0], history[1]],
        'tickets_per_agent_per_day': 8})
    assert dup.status_code == 422
    assert c.post('/cx/desk/workforce/forecast', headers=h, json={
        'group_id': 1, 'history': history[:2],
        'tickets_per_agent_per_day': 8}).status_code == 422


def test_workforce_handover_flow(phase7):
    c, h, state, as_user, *_ = phase7
    assert c.post('/cx/desk/workforce/handovers', headers=h, json={
        'group_id': 1, 'outgoing_agent_id': 7, 'incoming_agent_id': 7,
        'ticket_ids': [101], 'notes': 'Same owner is not a handover.',
        'shift_date': '2026-11-25'}).status_code == 422
    created = c.post('/cx/desk/workforce/handovers', headers=h, json={
        'group_id': 1, 'outgoing_agent_id': 7, 'incoming_agent_id': 8,
        'ticket_ids': [101], 'notes': 'Follow up on the payment trace.',
        'shift_date': '2026-11-25'})
    assert created.status_code == 201, created.text
    handover_id = created.json()['id']
    assert created.json()['status'] == 'open'
    as_user(7)
    assert c.post(f'/cx/desk/workforce/handovers/{handover_id}/acknowledge',
                  headers=h, json={}).status_code == 403
    as_user(8)
    ack = c.post(f'/cx/desk/workforce/handovers/{handover_id}/acknowledge',
                 headers=h, json={})
    assert ack.status_code == 200 and ack.json()['status'] == 'acknowledged'
    assert c.post(f'/cx/desk/workforce/handovers/{handover_id}/acknowledge',
                  headers=h, json={}).status_code == 409
    as_user(3)
    done = c.post(f'/cx/desk/workforce/handovers/{handover_id}/complete',
                  headers=h, json={})
    assert done.status_code == 200 and done.json()['status'] == 'complete'
    assert c.post(f'/cx/desk/workforce/handovers/{handover_id}/complete',
                  headers=h, json={}).status_code == 409
    listed = c.get('/cx/desk/workforce/handovers?group_id=1&status=complete',
                   headers=h).json()['items']
    assert [i['id'] for i in listed] == [handover_id]


# ------------------------------------------------------------- admin security

def test_admin_sso_config_refuses_credentials_and_reports_not_available(phase7):
    c, h, state, as_user, *_ = phase7
    # Wave 3 honesty: no SSO sign-in flow exists, so enabling is refused;
    # recording the planned provider with SSO off is allowed.
    refused = c.put('/cx/desk/admin/sso-config', headers=h, json={
        'group_id': 1, 'provider': 'saml', 'enabled': True,
        'issuer_url': 'https://idp.example.invalid/saml'})
    assert refused.status_code == 422 and 'not available' in refused.json()['detail']
    config = c.put('/cx/desk/admin/sso-config', headers=h, json={
        'group_id': 1, 'provider': 'saml', 'enabled': False,
        'issuer_url': 'https://idp.example.invalid/saml',
        'notes': 'Planned provider.'})
    assert config.status_code == 200, config.text
    body = config.json()
    assert body['provider'] == 'saml' and body['enabled'] is False
    assert body['enforcement'] == 'not_available' and body['available'] is False
    assert body['verified'] is False
    assert 'client_secret' not in body and 'password' not in body
    stored = c.get('/cx/desk/admin/sso-config?group_id=1', headers=h).json()
    assert stored['provider'] == 'saml' and stored['verified'] is False
    # Credentials embedded in the issuer URL are refused.
    assert c.put('/cx/desk/admin/sso-config', headers=h, json={
        'group_id': 1, 'provider': 'oidc', 'enabled': False,
        'issuer_url': 'https://user:pass@idp.example.invalid/'}).status_code == 422
    # Enabled with no provider is refused.
    assert c.put('/cx/desk/admin/sso-config', headers=h, json={
        'group_id': 1, 'provider': 'none', 'enabled': True}).status_code == 422
    # A non-manager cannot read or change SSO config.
    as_user(7)
    assert c.get('/cx/desk/admin/sso-config?group_id=1', headers=h).status_code == 200
    assert c.put('/cx/desk/admin/sso-config', headers=h, json={
        'group_id': 1, 'provider': 'none', 'enabled': False}).status_code == 403


def test_admin_mfa_policy_gate(phase7):
    c, h, state, as_user, sessions, *_ = phase7
    req_id = _erasure_request_for_30(c, h, sessions)
    policy = c.put('/cx/desk/admin/mfa-policy', headers=h, json={
        'group_id': 1, 'require_mfa_for_roles': ['manager']})
    assert policy.status_code == 200, policy.text
    # No MFA marker on the session: unverifiable, never a silent pass.
    assert c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                  headers=h, json={}).status_code == 409
    # Session affirmatively without MFA: refused.
    _second_manager(state, as_user, mfa_verified=False)
    assert c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                  headers=h, json={}).status_code == 403
    # Session verified with MFA: the second supervisor may execute.
    _second_manager(state, as_user, mfa_verified=True)
    executed = c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                      headers=h, json={})
    assert executed.status_code == 200, executed.text
    assert executed.json()['status'] == 'executed'


def test_admin_session_policy_reauth_required_for_erasure(phase7):
    c, h, state, as_user, sessions, *_ = phase7
    policy = c.put('/cx/desk/admin/session-policy', headers=h, json={
        'group_id': 1, 'idle_timeout_minutes': 30,
        'absolute_timeout_minutes': 480, 'sensitive_reauth': True})
    assert policy.status_code == 200, policy.text
    assert c.put('/cx/desk/admin/session-policy', headers=h, json={
        'group_id': 1, 'idle_timeout_minutes': 60,
        'absolute_timeout_minutes': 30,
        'sensitive_reauth': False}).status_code == 422
    req_id = _erasure_request_for_30(c, h, sessions)
    assert c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                  headers=h, json={}).status_code == 409
    executed = c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                      headers=h, json={'reauth_confirmed': True})
    assert executed.status_code == 200, executed.text


def test_admin_masking_masks_email_for_agents(phase7):
    c, h, state, as_user, *_ = phase7
    as_user(8)
    agent_view = c.get('/cx/desk/customers/30', headers=h)
    assert agent_view.status_code == 200, agent_view.text
    assert agent_view.json()['email'] == 'c***@example.invalid'
    as_user(3)
    manager_view = c.get('/cx/desk/customers/30', headers=h).json()
    assert manager_view['email'] == 'customer@example.invalid'
    assert manager_view['firstname'] == 'Synthetic'
    policy = c.put('/cx/desk/admin/masking-policy', headers=h, json={
        'masked_fields': ['email', 'phone', 'firstname']})
    assert policy.status_code == 200, policy.text
    as_user(8)
    assert c.get('/cx/desk/customers/30', headers=h).json()['firstname'] == 'S***'
    as_user(7)
    assert c.get('/cx/desk/admin/masking-policy', headers=h).status_code == 403


def test_audit_chain_verifies_and_survives_erasure_gap(phase7):
    c, h, state, as_user, sessions, *_ = phase7
    survey_id = _survey(c, h)
    assert _invite(c, h, survey_id).status_code == 201
    _qa_review(c, h, agent_id=7)
    before = c.get('/cx/desk/admin/audit-log/verify', headers=h).json()
    assert before['status'] == 'valid', before
    assert before['chained'] >= 2 and before['broken_links'] == []
    req_id = _erasure_request_for_30(c, h, sessions)
    executed = c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                      headers=h, json={})
    assert executed.status_code == 200, executed.text
    after = c.get('/cx/desk/admin/audit-log/verify', headers=h).json()
    assert after['status'] == 'valid_with_erasure_gaps', after
    assert len(after['erasure_gaps']) == 1
    assert after['broken_links'] == []


def test_admin_security_status_rollup(phase7):
    c, h, state, as_user, *_ = phase7
    status = c.get('/cx/desk/admin/security-status?group_id=1', headers=h).json()
    assert status['sso']['provider'] == 'none'
    assert status['sso']['enforcement'] == 'not_available'
    assert status['sso']['available'] is False
    assert status['sso']['verified'] is False
    assert status['mfa_policy']['require_mfa_for_roles'] == []
    assert status['session_policy']['sensitive_reauth'] is False
    assert status['masking_policy']['masked_fields'] == ['email', 'phone']
    assert status['audit_chain']['status'] == 'empty'
    assert status['erasure_requests'] == {
        'pending': 0, 'executed': 0,
        'note': 'Executed erasures cover bridge-held data only; Priyo Helpdesk identity/tickets remain a native-admin action.'}
    as_user(7)
    assert c.get('/cx/desk/admin/security-status?group_id=1', headers=h).status_code == 403


# ------------------------------------------------------------------- erasure

def test_erasure_deletes_bridge_records_verified_by_absence(phase7):
    c, h, state, as_user, sessions, *_ = phase7
    # Seed every bridge store that holds customer 30 data.
    consent = c.put('/cx/desk/customers/30/consent', headers=h, json={
        'email_updates': True, 'whatsapp_updates': True, 'sms_updates': False,
        'proactive_campaigns': True, 'suppression_reason': ''})
    assert consent.status_code == 200, consent.text
    survey_id = _survey(c, h)
    assert _invite(c, h, survey_id).status_code == 201
    assert c.post('/cx/desk/surveys/suppressions', headers=h, json={
        'customer_id': 30, 'channel': 'email',
        'reason': 'Synthetic suppression.'}).status_code == 201
    schema = c.post('/cx/desk/custom-objects/schemas', headers=h, json={
        'group_id': 1, 'name': 'Plan',
        'fields': [{'key': 'plan', 'label': 'Plan', 'type': 'text'}]})
    assert schema.status_code == 201, schema.text
    record = c.post('/cx/desk/custom-objects/records', headers=h, json={
        'schema_id': schema.json()['id'], 'customer_id': 30,
        'values': {'plan': 'Pro'}})
    assert record.status_code == 201, record.text
    record_id = record.json()['id']
    topic_id = secrets.token_hex(16)
    reply_id = secrets.token_hex(16)
    with sessions.begin() as db:
        db.add(CustomerSatisfaction(ticket_id=101, customer_id=30, group_id=1,
                                    rating=4, comment='Synthetic CSAT'))
        db.add(WorkspaceRecord(id=topic_id, kind='community_topics', group_id=1,
                               ticket_id=None, author_id=30,
                               data={'title': 'Synthetic topic', 'body': 'Help please.',
                                     'category': 'General', 'author_name': 'Customer',
                                     'voter_ids': [], 'accepted_reply_id': None}))
        db.add(WorkspaceRecord(id=reply_id, kind='community_replies', group_id=1,
                               ticket_id=None, author_id=7,
                               data={'topic_id': topic_id, 'body': 'Staff reply.',
                                     'author_name': 'Agent', 'staff': True}))

    req_id = _erasure_request_for_30(c, h, sessions)
    executed = c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                      headers=h, json={})
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body['status'] == 'executed'
    assert body['bridge_erased']['csat_responses'] == 1
    assert body['bridge_erased']['community_topics'] == 1
    assert body['bridge_erased']['community_replies'] == 1
    assert body['bridge_erased']['survey_records'] == 2  # invitation + suppression
    assert body['bridge_erased']['custom_object_records'] == 1
    assert body['native_erasure_required'] is True
    assert body['native_erasure'] == 'pending_native_admin'
    # Verified by absence, not by the 200.
    assert c.get('/cx/desk/customers/30/consent', headers=h).json()['updated_at'] is None
    with sessions() as db:
        assert db.get(CustomerSatisfaction, 101) is None
        assert db.get(WorkspaceRecord, topic_id) is None
        assert db.get(WorkspaceRecord, reply_id) is None
        assert db.get(WorkspaceRecord, record_id) is None
        assert list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'survey_invitations'))) == []
        assert list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'survey_suppressions'))) == []
    export = c.get('/cx/desk/privacy/export/30', headers=h).json()
    assert export['csat_responses'] == [] and export['community_topics'] == []
    assert export['consent']['updated_at'] is None
    assert c.post(f'/cx/desk/privacy/erasure-requests/{req_id}/execute',
                  headers=h, json={}).status_code == 409
    listed = c.get('/cx/desk/privacy/erasure-requests', headers=h).json()['items']
    assert [i['status'] for i in listed] == ['executed']


# -------------------------------------------------------------- gamification

def test_leaderboard_counts_final_qa_reviews(phase7):
    c, h, state, as_user, *_ = phase7
    review = _qa_review(c, h, agent_id=7, scores=PERFECT_SCORES)
    board = c.get('/cx/desk/gamification/leaderboard', headers=h).json()
    assert len(board['agents']) == 1
    agent = board['agents'][0]
    assert agent['agent_id'] == 7 and agent['qa_count'] == 1
    assert agent['qa_average'] == 100.0 and agent['xp'] == 25
    assert 'Quality Champion' in agent['badges']
    # A disputed review stops counting until the dispute is resolved.
    as_user(7)
    dispute = c.post(f"/cx/desk/qa/reviews/{review['id']}/dispute", headers=h,
                     json={'reason': 'The perfect score cannot be right.'})
    assert dispute.status_code == 201, dispute.text
    as_user(3)
    assert c.get('/cx/desk/gamification/leaderboard', headers=h).json()['agents'] == []
    resolved = c.post(f"/cx/desk/qa/disputes/{dispute.json()['id']}/resolve",
                      headers=h, json={'decision': 'upheld'})
    assert resolved.status_code == 200, resolved.text
    board = c.get('/cx/desk/gamification/leaderboard', headers=h).json()
    assert len(board['agents']) == 1 and board['agents'][0]['xp'] == 25


# ------------------------------------------------------- community moderation

def _portal_topic(c, h, title='Synthetic question'):
    created = c.post('/cx/portal/community', headers=h, json={
        'title': title, 'body': 'Please help with this question.',
        'category': 'General'})
    assert created.status_code == 201, created.text
    return created.json()['id']


def test_community_report_suppress_and_block(phase7):
    c, h, state, as_user, *_ = phase7
    as_user(9)
    topic_id = _portal_topic(c, h)
    as_user(7)
    report = c.post('/cx/desk/community/reports', headers=h, json={
        'target': 'topic', 'target_id': topic_id, 'reason': 'Spam link posted.'})
    assert report.status_code == 201, report.text
    report_id = report.json()['id']
    as_user(3)
    resolved = c.post(f'/cx/desk/community/reports/{report_id}/resolve',
                      headers=h, json={'action': 'suppress_topic'})
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()['status'] == 'resolved'
    assert c.post(f'/cx/desk/community/reports/{report_id}/resolve',
                  headers=h, json={'action': 'dismiss'}).status_code == 409
    as_user(9)
    portal = c.get('/cx/portal/community', headers=h).json()['items']
    assert [t['id'] for t in portal] == []
    as_user(3)
    desk = c.get('/cx/desk/community', headers=h).json()['items']
    assert desk[0]['moderation'] == 'suppressed'
    # A suppressed topic refuses new replies.
    assert c.post(f'/cx/desk/community/{topic_id}/replies', headers=h,
                  json={'body': 'Late reply.'}).status_code == 409
    restored = c.post(f'/cx/desk/community/topics/{topic_id}/restore',
                      headers=h, json={})
    assert restored.status_code == 200
    as_user(9)
    assert [t['id'] for t in c.get('/cx/portal/community', headers=h).json()['items']] == [topic_id]


def test_community_block_prevents_posting(phase7):
    c, h, state, as_user, *_ = phase7
    as_user(9)
    topic_id = _portal_topic(c, h)
    as_user(3)
    blocked = c.post('/cx/desk/community/users/9/block', headers=h, json={
        'reason': 'Repeated spam.'})
    assert blocked.status_code == 201, blocked.text
    assert c.post('/cx/desk/community/users/9/block', headers=h, json={
        'reason': 'Again.'}).status_code == 409
    assert c.post('/cx/desk/community/users/3/block', headers=h, json={
        'reason': 'Self block.'}).status_code == 422
    as_user(9)
    assert c.post('/cx/portal/community', headers=h, json={
        'title': 'Another question', 'body': 'Please help again.',
        'category': 'General'}).status_code == 403
    portal = c.get('/cx/portal/community', headers=h).json()['items']
    assert [t['id'] for t in portal] == []  # blocked author's topic hidden
    as_user(3)
    desk = c.get('/cx/desk/community', headers=h).json()['items']
    assert desk[0]['author_blocked'] is True
    queue = c.get('/cx/desk/community/moderation', headers=h).json()
    assert [b['user_id'] for b in queue['active_blocks']] == [9]
    assert c.post('/cx/desk/community/users/9/unblock', headers=h, json={}).status_code == 200
    assert c.post('/cx/desk/community/users/9/unblock', headers=h, json={}).status_code == 409
    as_user(9)
    second = c.post('/cx/portal/community', headers=h, json={
        'title': 'Another question', 'body': 'Please help again.',
        'category': 'General'})
    assert second.status_code == 201, second.text
    assert {t['id'] for t in c.get('/cx/portal/community', headers=h).json()['items']} == {topic_id, second.json()['id']}


def test_community_report_duplicate_and_resolve_dismiss(phase7):
    c, h, state, as_user, *_ = phase7
    as_user(9)
    topic_id = _portal_topic(c, h)
    report = c.post('/cx/portal/community/reports', headers=h, json={
        'target': 'topic', 'target_id': topic_id, 'reason': 'Offensive content.'})
    assert report.status_code == 201, report.text
    assert c.post('/cx/portal/community/reports', headers=h, json={
        'target': 'topic', 'target_id': topic_id,
        'reason': 'Offensive content again.'}).status_code == 409
    assert c.post('/cx/portal/community/reports', headers=h, json={
        'target': 'topic', 'target_id': 'missing-topic-id',
        'reason': 'No such topic.'}).status_code == 404
    as_user(3)
    queue = c.get('/cx/desk/community/moderation', headers=h).json()
    assert len(queue['open_reports']) == 1
    resolved = c.post(f"/cx/desk/community/reports/{report.json()['id']}/resolve",
                      headers=h, json={'action': 'dismiss', 'notes': 'Reviewed: fine.'})
    assert resolved.status_code == 200 and resolved.json()['decision'] == 'dismiss'
    queue = c.get('/cx/desk/community/moderation', headers=h).json()
    assert queue['open_reports'] == [] and len(queue['resolved_reports']) == 1


def test_community_reply_suppress_and_block_author(phase7):
    c, h, state, as_user, *_ = phase7
    as_user(9)
    topic_id = _portal_topic(c, h)
    as_user(7)
    reply = c.post(f'/cx/desk/community/{topic_id}/replies', headers=h,
                   json={'body': 'Staff answer with a bad link.'})
    assert reply.status_code == 201, reply.text
    reply_id = reply.json()['id']
    report = c.post('/cx/desk/community/reports', headers=h, json={
        'target': 'reply', 'target_id': reply_id, 'reason': 'Suspicious link.'})
    assert report.status_code == 201, report.text
    as_user(3)
    suppressed = c.post(f'/cx/desk/community/replies/{reply_id}/suppress',
                        headers=h, json={})
    assert suppressed.status_code == 200, suppressed.text
    assert c.post(f'/cx/desk/community/replies/{reply_id}/suppress',
                  headers=h, json={}).status_code == 409
    as_user(9)
    portal = c.get('/cx/portal/community', headers=h).json()['items']
    assert portal[0]['replies'] == []  # suppressed reply hidden in portal
    as_user(3)
    desk = c.get('/cx/desk/community', headers=h).json()['items']
    assert desk[0]['replies'][0]['moderation'] == 'suppressed'
    resolved = c.post(f"/cx/desk/community/reports/{report.json()['id']}/resolve",
                      headers=h, json={'action': 'block_author'})
    assert resolved.status_code == 200, resolved.text
    queue = c.get('/cx/desk/community/moderation', headers=h).json()
    assert [b['user_id'] for b in queue['active_blocks']] == [7]
    as_user(7)
    assert c.post(f'/cx/desk/community/{topic_id}/replies', headers=h,
                  json={'body': 'Trying again.'}).status_code == 403
