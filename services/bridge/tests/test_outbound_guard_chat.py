"""Outbound safety guard on live-chat agent messages.

Visitor messages are never checked (a customer may paste anything; the
agent must not repeat it). Protected terms are invented names.
"""
from test_inbox import desk  # noqa: F401  (fixture)
from test_inc29_closers import _chat


def test_agent_chat_messages_are_guarded_and_visitor_messages_are_not(desk):
    c, h, state, as_user, *_ = desk
    session_id = _chat(c, h, state, as_user, messages=('My card is 4242 4242 4242 4242 and OTP 482913',))
    assert c.put('/cx/desk/outbound-guard/terms', json={'terms': ['Acmebank']}, headers=h).status_code == 200
    url = f'/cx/chat/sessions/{session_id}/messages'

    blocked = c.post(url, headers=h, json={'sender': 'agent', 'body': 'Is 4242424242424242 your card?'})
    assert blocked.status_code == 422 and blocked.json()['detail']['overridable'] is False

    warned = c.post(url, headers=h, json={'sender': 'agent', 'body': 'Please share your OTP.'})
    assert warned.status_code == 422 and warned.json()['detail']['overridable'] is True

    term = c.post(url, headers=h, json={'sender': 'agent', 'body': 'Acmebank holds it.', 'guard_override': True})
    assert term.status_code == 201, term.text

    safe = c.post(url, headers=h, json={'sender': 'agent',
                                        'body': "Please don't share codes or card numbers here. Pause the card in the app."})
    assert safe.status_code == 201, safe.text
