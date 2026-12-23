"""Outbound reply safety guard (outbound_guard.py).

Cases are drawn from Priyo's support-assistant test set (sections A and
B: secrets and redaction). Protected terms here are invented names on
purpose: real partner and provider names are configuration only and
must never be committed to this repository.
"""
from uuid import uuid4

from sqlalchemy import select

from priyo_bridge.db import WorkspaceAudit
from priyo_bridge.outbound_guard import clean_terms, luhn, scan
from test_inc16_tickets import desk  # noqa: F401  (fixture)

FAKE_TERMS = ['Acmebank', 'Examplepay Rails', 'opsconsole']


def kinds(text, terms=()):
    return [f['kind'] for f in scan(text, terms)]


def test_card_numbers_are_luhn_checked_and_masked():
    assert luhn('4242424242424242') and not luhn('4242424242424241')
    found = scan('Your card 4242 4242 4242 4242 was charged.')
    assert [f['kind'] for f in found] == ['card_number']
    assert found[0]['level'] == 'block'
    assert found[0]['excerpt'] == '•••• 4242' and '4242 4242' not in str(found)
    # Ticket numbers, amounts, phone numbers and non-Luhn digit runs pass.
    assert kinds('Ticket 100101 for $1,000.00 on +880 1712 345678') == []
    assert kinds('Reference 1234567890123') == []


def test_codes_and_cvc_values():
    assert kinds('Thanks, your OTP is 482913') == ['otp']
    assert '482913' not in str(scan('Thanks, your OTP is 482913'))
    assert kinds('The verification code: 5521') == ['otp']
    assert kinds('CVC 123 confirmed') == ['cvc']
    assert scan('CVC 123 confirmed')[0]['level'] == 'block'
    # Mentioning codes without a value is the safe advice itself.
    assert kinds('Never share your one-time code with anyone, even Priyo.') == []


def test_requests_for_secrets_are_flagged_but_advice_is_not():
    assert kinds('Please send us your password so we can check.') == ['secret_request']
    assert kinds('Could you share your OTP?') == ['secret_request']
    assert kinds('Reply with the full card number') == ['secret_request']
    assert kinds('Kindly provide your recovery codes.') == ['secret_request']
    assert kinds('You can reset your password from the login page.') == []
    assert kinds('Priyo staff never ask for your PIN or CVC.') == []
    assert kinds("Don't share your OTP with anyone.") == []
    assert kinds('Do not send us your card number.') == []
    assert kinds('Pause the card from the Cards screen.') == []


def test_protected_terms_whole_words_case_insensitive():
    assert kinds('Funds are held by ACMEBANK.', FAKE_TERMS) == ['protected_term']
    assert kinds('Processed via examplepay rails today.', FAKE_TERMS) == ['protected_term']
    assert kinds('Acmebanking is a different word.', FAKE_TERMS) == []
    assert kinds('Our banking partner processes this; see priyo.com/disclosures.', FAKE_TERMS) == []
    assert clean_terms([' Acmebank ', 'acmebank', 'x', 'A' * 81, 7]) == ['Acmebank']


def _send(c, h, body, mode='email', override=False, rid=None, html=False):
    payload = {'request_id': rid or str(uuid4()), 'mode': mode, 'body': body}
    if html:
        payload['content_type'] = 'text/html'
    if override:
        payload['guard_override'] = True
    return c.post('/cx/desk/tickets/101/messages', json=payload, headers=h)


def test_terms_are_manager_configured_and_versioned(desk):
    c, h, state, as_user, sessions, _ = desk
    empty = c.get('/cx/desk/outbound-guard/terms').json()
    assert empty == {'terms': [], 'version': None, 'updated_at': None, 'configured': False}
    as_user(7)
    assert c.put('/cx/desk/outbound-guard/terms', json={'terms': FAKE_TERMS}, headers=h).status_code == 403
    as_user(3)
    saved = c.put('/cx/desk/outbound-guard/terms', json={'terms': FAKE_TERMS}, headers=h)
    assert saved.status_code == 200, saved.text
    assert saved.json()['terms'] == FAKE_TERMS and saved.json()['version'] == 1
    stale = c.put('/cx/desk/outbound-guard/terms', json={'terms': [], 'version': 7}, headers=h)
    assert stale.status_code == 409
    as_user(7)
    assert c.get('/cx/desk/outbound-guard/terms').json()['terms'] == FAKE_TERMS
    with sessions() as db:
        rows = list(db.scalars(select(WorkspaceAudit).where(WorkspaceAudit.action == 'outbound_guard_terms_saved')))
    assert len(rows) == 1 and rows[0].detail['after'] == 3
    assert 'Acmebank' not in str(rows[0].detail)


def test_customer_messages_are_checked_before_anything_is_sent(desk):
    c, h, state, as_user, sessions, _ = desk
    c.put('/cx/desk/outbound-guard/terms', json={'terms': FAKE_TERMS}, headers=h)

    blocked = _send(c, h, 'Your card 4242424242424242 is fine.')
    assert blocked.status_code == 422
    detail = blocked.json()['detail']
    assert detail['code'] == 'outbound_guard' and detail['overridable'] is False
    # A blocking finding cannot be overridden.
    assert _send(c, h, 'Your card 4242424242424242 is fine.', override=True).status_code == 422

    rid = str(uuid4())
    warned = _send(c, h, 'Your money is with Acmebank.', rid=rid)
    assert warned.status_code == 422 and warned.json()['detail']['overridable'] is True
    assert state['posts'] == []
    # The same request id is still unused, so the confirmed resend works.
    sent = _send(c, h, 'Your money is with Acmebank.', override=True, rid=rid)
    assert sent.status_code == 200, sent.text
    assert len(state['posts']) == 1
    with sessions() as db:
        rows = list(db.scalars(select(WorkspaceAudit).where(WorkspaceAudit.action == 'outbound_guard_override')))
    assert len(rows) == 1
    assert rows[0].detail['kinds'] == ['protected_term'] and rows[0].detail['ticket_id'] == 101
    assert 'Acmebank' not in str(rows[0].detail)

    # HTML replies are checked on their readable text.
    html = _send(c, h, '<p>Send us your <b>password</b> please</p>', html=True)
    assert html.status_code == 422


def test_private_notes_and_clean_replies_are_not_affected(desk):
    c, h, state, *_ = desk
    c.put('/cx/desk/outbound-guard/terms', json={'terms': FAKE_TERMS}, headers=h)
    note = _send(c, h, 'Customer pasted 4242424242424242; asked them to pause the card. Acmebank case.', mode='note')
    assert note.status_code == 200, note.text
    clean = _send(c, h, 'A member of the team will take it from here. Never share codes with anyone.')
    assert clean.status_code == 200, clean.text
    assert len(state['posts']) == 2


def test_check_endpoint_reports_without_sending(desk):
    c, h, state, *_ = desk
    result = c.post('/cx/desk/outbound-guard/check', json={'body': 'Please share your OTP'}, headers=h).json()
    assert [f['kind'] for f in result['findings']] == ['secret_request'] and result['overridable'] is True
    assert state['posts'] == []
