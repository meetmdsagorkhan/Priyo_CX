"""Outbound reply safety guard.

Checks a customer-facing message (email, public web reply, forward,
live-chat agent message) before it leaves the bridge. Private notes are
never checked: the guard is about what reaches a customer.

The rules come from Priyo's support knowledge base (README "Rules for
the assistant" and "Redaction rules") and its support-assistant test
set: staff never ask for, and never repeat, a password, one-time code,
recovery code, PIN, CVC, seed phrase or full card number, and replies
never name partners or providers that customers are not shown.

Two kinds of finding:

* ``block`` - a full card number (Luhn-valid) or a CVC value in the
  text. The agent must rephrase (for example "the card ending 4242");
  there is no override, because repeating a card number is never
  acceptable.
* ``warn`` - a one-time code value, a request for a secret, or a
  protected term. The agent may send anyway with an explicit override,
  which is written to the tamper-evident audit.

Protected terms (partner, provider and internal system names) are
configuration, not source: this repository may be public, and the
names must not be published by committing them. Supervisors maintain
the list in Setup; agents can read it so the composer can explain a
finding. A finding never echoes a card number or code back in full.
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk/outbound-guard')

TERMS_ID = 'outbound-guard-terms'
TERMS_KIND = 'outbound_guard_terms'
MAX_TERMS = 200

CARD_CANDIDATE = re.compile(r'(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])')
CVC_VALUE = re.compile(r'\b(?:cvc|cvv|cvv2|cvc2|card\s+security\s+code)\b\W{0,3}(?:is\W{0,2})?\d{3,4}\b', re.I)
OTP_VALUE = re.compile(
    r'\b(?:otp|one[\s-]*time\s+(?:pass)?code|one[\s-]*time\s+password|verification\s+code|'
    r'2fa\s+code|authenticator\s+code|login\s+code|security\s+code)\b\W{0,3}(?:is\W{0,2})?\d{4,8}\b', re.I)
SECRET_WORDS = (r'password|passcode|otp|one[\s-]*time\s+(?:pass)?code|verification\s+code|recovery\s+codes?|'
                r'pin|cvc|cvv|seed\s+phrase|full\s+card\s+number|card\s+number|2fa\s+code|authenticator\s+code')
SECRET_REQUEST = re.compile(
    r'\b(?:send|share|tell|give|provide|confirm|reply\s+with|type|enter\s+here|forward)\b'
    r'(?:\s+(?:us|me|our\s+team))?(?:\s+(?:your|the))?\s+(?:' + SECRET_WORDS + r')\b', re.I)

NEGATION = re.compile(r"\b(?:never|not|don't|dont|do\s+not|no\s+one|nobody|without)\W+(?:\w+\W+){0,2}$", re.I)

LABELS = {
    'card_number': 'A full card number',
    'cvc': 'A card security code (CVC)',
    'otp': 'A one-time or verification code',
    'secret_request': 'A request for a password, code, PIN or card detail',
    'protected_term': 'A partner, provider or internal name customers are not shown',
}
GUIDANCE = {
    'card_number': 'Refer to the card by its last four digits only.',
    'cvc': 'Remove the security code. Staff never need it.',
    'otp': 'Remove the code and tell the customer never to share codes, even with Priyo.',
    'secret_request': 'Priyo staff never ask for these. Remove the request.',
    'protected_term': 'Describe the service instead (for example "our banking partner") and point to priyo.com/disclosures.',
}
BLOCKING = {'card_number', 'cvc'}


def luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _mask(digits: str) -> str:
    return '•••• ' + digits[-4:]


def clean_terms(terms) -> list[str]:
    seen, result = set(), []
    for term in terms or []:
        if not isinstance(term, str):
            continue
        value = ' '.join(term.split())
        if len(value) < 2 or len(value) > 80:
            continue
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result[:MAX_TERMS]


def scan(text: str, terms=()) -> list[dict]:
    """Return findings for a customer-facing text. Pure: no I/O."""
    findings: list[dict] = []
    text = text or ''

    def add(kind: str, excerpt: str):
        findings.append({'kind': kind, 'level': 'block' if kind in BLOCKING else 'warn',
                         'label': LABELS[kind], 'guidance': GUIDANCE[kind], 'excerpt': excerpt})

    for match in CARD_CANDIDATE.finditer(text):
        digits = re.sub(r'\D', '', match.group(0))
        if 13 <= len(digits) <= 19 and luhn(digits):
            add('card_number', _mask(digits))
    if CVC_VALUE.search(text):
        add('cvc', 'CVC •••')
    for match in OTP_VALUE.finditer(text):
        add('otp', re.sub(r'\d', '•', match.group(0))[:60])
        break
    for request_match in SECRET_REQUEST.finditer(text):
        # "Never share your code" is the advice the knowledge base asks
        # staff to give, not a request: skip a negated verb.
        before = text[max(0, request_match.start() - 24):request_match.start()]
        if NEGATION.search(before):
            continue
        add('secret_request', request_match.group(0)[:80])
        break
    folded = text.casefold()
    for term in clean_terms(terms):
        pattern = r'(?<![\w])' + re.escape(term.casefold()) + r'(?![\w])'
        if re.search(pattern, folded):
            add('protected_term', term)
    return findings


def load_terms(db) -> list[str]:
    row = db.get(WorkspaceRecord, TERMS_ID)
    if row is None or row.kind != TERMS_KIND:
        return []
    return clean_terms((row.data or {}).get('terms'))


def enforce(db, user, text: str, override: bool, ticket_id: int | None, channel: str) -> None:
    """Raise 422 with structured findings, or record an override.

    ``block`` findings can never be overridden. ``warn`` findings pass
    only with ``override`` and leave an audit row naming the finding
    kinds (never the text itself).
    """
    findings = scan(text, load_terms(db))
    if not findings:
        return
    blocking = [f for f in findings if f['level'] == 'block']
    if blocking or not override:
        raise HTTPException(422, {
            'code': 'outbound_guard',
            'message': 'This message was not sent. Check it before it reaches the customer.',
            'overridable': not blocking,
            'findings': findings,
        })
    row = _terms_row(db, user, create=True)
    audit(db, row, user, 'outbound_guard_override', {
        'ticket_id': ticket_id, 'channel': channel,
        'kinds': sorted({f['kind'] for f in findings}),
    })
    db.commit()


def _terms_row(db, user, create=False):
    row = db.get(WorkspaceRecord, TERMS_ID)
    if row is None and create:
        now = utcnow()
        row = WorkspaceRecord(id=TERMS_ID, kind=TERMS_KIND, group_id=1, ticket_id=None,
                              author_id=user.id, data={'terms': []}, version=0,
                              created_at=now, updated_at=now)
        db.add(row)
        db.flush()
    return row


class TermsPayload(StrictModel):
    terms: list[str] = Field(default_factory=list, max_length=MAX_TERMS)
    version: int | None = Field(default=None, ge=1)


class CheckPayload(StrictModel):
    body: str = Field(max_length=40000)


def _view(row) -> dict:
    if row is None:
        return {'terms': [], 'version': None, 'updated_at': None, 'configured': False}
    return {'terms': clean_terms(row.data.get('terms')), 'version': row.version,
            'updated_at': timestamp(row.updated_at), 'configured': bool(row.version)}


@router.get('/terms')
def read_terms(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _view(db.get(WorkspaceRecord, TERMS_ID))


@router.put('/terms', dependencies=[Depends(mutation)])
def save_terms(payload: TermsPayload, request: Request, user=Depends(manager)):
    terms = clean_terms(payload.terms)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, TERMS_ID)
        if row is not None and payload.version is not None and (row.version or None) != payload.version:
            raise HTTPException(409, {'message': 'Someone else changed the protected terms. Reload and try again.',
                                      'current': jsonable_encoder(_view(row))})
        before = len(clean_terms(row.data.get('terms'))) if row is not None else 0
        row = _terms_row(db, user, create=True)
        row.data = {'terms': terms}
        row.version = (row.version or 0) + 1
        row.updated_at = utcnow()
        # Counts only: the audit never stores the names themselves.
        audit(db, row, user, 'outbound_guard_terms_saved', {'before': before, 'after': len(terms)})
        db.flush()
        return _view(row)


@router.post('/check')
def check(payload: CheckPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        findings = scan(payload.body, load_terms(db))
    return {'findings': findings, 'overridable': not any(f['level'] == 'block' for f in findings)}
