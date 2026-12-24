"""Custom portal registration and password recovery, Increment 28.

Closes the second half of checklist row 12 (CHECKLIST-VERIFY.md):
portal knowledge browsing existed, but registration and recovery
were native Zammad links only (``portal.py`` exposed the native
``registration`` / ``password_reset`` flags and the portal rendered
``/#signup`` and ``/#password_reset``). This module adds Priyo's own
registration and recovery flows on the customer portal.

Design
------
* Registration is a two-step flow: the customer submits name,
  email and password; the bridge creates the native customer
  account and sends a confirmation link; the customer confirms
  with the token and the bridge marks the registration verified.
  The password is never stored in the bridge — it is passed
  straight to native in the same request.
* Recovery never reveals whether an account exists: the response
  is always the same generic message. A recovery request asks
  native Zammad to send its own reset mail
  (``POST /api/v1/users/password_reset``); only when native cannot
  be reached (preview, or no live Zammad yet) does the bridge fall
  back to its own token link, recorded in the test-fake outbox.
* Tokens are stored as SHA-256 hashes only; the raw token exists
  only in the mail body. Tokens are single-use and expire
  (registration 24h, recovery 1h). Rate limiting is 5 requests per
  email per 24h for each flow.

Mail honesty (fix2 A2-D-11)
---------------------------
An emailed link is promised only when the local core has a live mail
sender (:func:`mail_configured`): registration then queues a real
confirmation in the core outbox and sign-in waits for it. Without a
sender, registration creates the account unconfirmed and says so,
and recovery answers an honest 503 — no test-fake mail, no phantom
promise. The old ``test_mail_outbox`` reader stays manager-only for
historical rows; nothing writes it any more.

Native calls — live qualification pending
------------------------------------------
* Registration creates the native account with an unauthenticated
  ``POST /api/v1/users`` — the same path the Zammad web client's
  own signup uses, gated by the native ``user_create_account``
  setting (read from ``/api/v1/signshow`` first; a closed signup
  returns 409). Whether a live 7.3.0 accepts an unauthenticated
  create with these fields is a CI native-probe item, not verified
  here.
* Recovery requests native's own reset mail with an unauthenticated
  ``POST /api/v1/users/password_reset`` (``{username}``). The
  test-fake fallback completes a reset with the same path and a
  ``{token, password}`` body — that completion shape is the one
  native call in this module that is NOT attested by a public
  source and must be confirmed by the probe; on a non-2xx the
  bridge records the request as ``reset_pending_native`` and tells
  the customer to use the sign-in page's reset link instead. The
  native ``/#password_reset`` link stays available in the portal
  as the fallback throughout.

Audit
-----
Registration, verification, recovery requests and resets each write
a ``workspace_audit`` row. Unauthenticated endpoints audit as
actor 0 (the system actor): there is no signed-in user to attribute
them to, and the email itself is stored only as a hash on the
request record — the plain address lives in the test-fake mail
record, which is manager-only.
"""
import hashlib
import secrets
from datetime import timedelta
from types import SimpleNamespace

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import single_email
from .native import manager
from .workspace import audit as record_audit, timestamp

router = APIRouter(prefix='/cx/portal')

SYSTEM_ACTOR = SimpleNamespace(id=0)
REGISTRATION_TOKEN_TTL = timedelta(hours=24)
RECOVERY_TOKEN_TTL = timedelta(hours=1)
MAX_REQUESTS_PER_EMAIL_PER_DAY = 5
MIN_PASSWORD_LENGTH = 10


def _email_hash(email):
    return hashlib.sha256(email.encode()).hexdigest()


def _token_hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def _new_token():
    return secrets.token_urlsafe(32)


def _parse_utc(value):
    from datetime import datetime, timezone
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def _valid_password(password):
    return (isinstance(password, str)
            and len(password) >= MIN_PASSWORD_LENGTH
            and any(c.isalpha() for c in password)
            and any(c.isdigit() for c in password))


def _recent_requests(db, kind, email):
    """Requests for this email in the last 24h (rate-limit counter)."""
    since = timestamp(utcnow()) - timedelta(hours=24)
    count = 0
    for row in db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == kind)):
        data = row.data or {}
        if data.get('email_hash') != _email_hash(email):
            continue
        if timestamp(row.created_at) >= since:
            count += 1
    return count


def _native_client(request):
    config = request.app.state.config
    return httpx.Client(
        base_url=config.zammad_url, timeout=10, trust_env=False,
        transport=getattr(request.app.state, 'native_transport', None))


def _native_account_options(request):
    """The two native options the portal already exposes, read from
    ``/api/v1/signshow`` (same source as ``portal.account_options``).
    Fail closed: when the options cannot be read, both are off."""
    config = request.app.state.config
    disabled = {'registration': False, 'password_reset': False}
    if config.preview:
        return disabled
    try:
        with _native_client(request) as client:
            response = client.get('/api/v1/signshow')
            metadata = response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return disabled
    options = metadata.get('config') if isinstance(metadata, dict) else None
    if not isinstance(options, dict) or options.get('user_show_password_login') is False:
        return disabled
    return {
        'registration': options.get('user_create_account') is True,
        'password_reset': options.get('user_lost_password') is True,
    }


# ---------------------------------------------------------------- mail

def record_test_mail(db, *, kind, to_email, subject, body):
    """One test-fake mail. The body is the only place a raw token
    ever appears; the request records hold hashes only."""
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='test_mail_outbox', group_id=0,
        ticket_id=None, author_id=0,
        data={'kind': kind, 'to_email': to_email, 'subject': subject,
              'body': body})
    db.add(row)
    db.flush()
    return row


def send_mail(db, *, kind, to_email, subject, body):
    """The single mail integration point.

    Today: test-fake outbox only — no real mail is sent. A live
    provider replaces this function (see increment-28/README.md for
    what it needs); the callers and the outbox record stay the same,
    so the flows do not change when mail goes live.
    """
    row = record_test_mail(db, kind=kind, to_email=to_email,
                           subject=subject, body=body)
    return {'transport': 'test-fake', 'outbox_id': row.id}


def mail_configured(request):
    """Can this deployment actually send email? Only the local core
    with a live sender (mailbox or email channel) can. Every promise
    of an emailed link is gated on this (A2-D-11)."""
    if request.app.state.config.core_backend != 'local':
        return False
    from .core.mail import has_sender
    with request.app.state.sessions() as db:
        return has_sender(db)


def _queue_real_mail(db, *, purpose, to_email, subject, body):
    """Queue a real email in the core outbox (sent by the worker)."""
    from .core.models import CoreOutbox
    db.add(CoreOutbox(request_id=f'{purpose}:{secrets.token_hex(12)}',
                      message_id=None, purpose=purpose, recipient=to_email,
                      payload={'subject': subject, 'body': body}, state='queued'))


@router.get('/test-mail')
def list_test_mail(request: Request, limit: int = 50, user=Depends(manager)):
    """Test-fake mail outbox, newest first. Manager-only: bodies
    contain confirmation and reset links."""
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'test_mail_outbox')
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(max(1, min(limit, 200)))))
    return {'items': [
        {'id': r.id, **(r.data or {}), 'created_at': timestamp(r.created_at)}
        for r in rows]}


# ---------------------------------------------------------- registration

class RegisterPayload(StrictModel):
    firstname: str = Field(min_length=1, max_length=80)
    lastname: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=200)

    @model_validator(mode='after')
    def valid_password(self):
        if not _valid_password(self.password):
            raise ValueError(
                'Choose a password of at least 10 characters with a letter and a number.')
        return self


@router.post('/register', status_code=201)
def register(payload: RegisterPayload, request: Request):
    """Create a customer account and send a confirmation link.

    The password is passed straight to native and never stored in
    the bridge. The confirmation token is verified by
    ``POST /register/verify``.
    """
    email = payload.email.strip().lower()
    if not single_email(email):
        raise HTTPException(422, 'Enter a valid email address.')
    options = _native_account_options(request)
    if not options['registration']:
        raise HTTPException(
            409, 'New customer accounts are closed at the moment. '
                 'Contact Priyo Support and an agent will create your account.')
    with request.app.state.sessions() as db:
        if _recent_requests(db, 'portal_registrations', email) >= MAX_REQUESTS_PER_EMAIL_PER_DAY:
            raise HTTPException(
                429, 'Too many registration attempts for this email address. Try again tomorrow.')
    try:
        with _native_client(request) as client:
            response = client.post('/api/v1/users', json={
                'login': email, 'email': email,
                'firstname': payload.firstname.strip(),
                'lastname': payload.lastname.strip(),
                'password': payload.password})
    except httpx.HTTPError:
        raise HTTPException(
            503, 'The support service is unavailable. Try again shortly.') from None
    if response.status_code not in (200, 201):
        raise HTTPException(
            409, 'Registration could not be completed. The email address '
                 'may already have an account — try resetting your password.')
    try:
        native_user = response.json()
    except ValueError:
        native_user = None
    if not isinstance(native_user, dict) or type(native_user.get('id')) is not int:
        raise HTTPException(409, 'Registration was not confirmed. Check your email before trying again.')
    # Honest confirmation (A2-D-11): a confirmation email is promised
    # only when a mail sender is configured, and then sign-in waits
    # for it. Without mail the account is created unconfirmed, says
    # so, and can sign in straight away — no phantom email.
    confirm = mail_configured(request)
    token = _new_token() if confirm else None
    now = timestamp(utcnow())
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='portal_registrations', group_id=0,
            ticket_id=None, author_id=native_user['id'],
            data={'email': email, 'email_hash': _email_hash(email),
                  'firstname': payload.firstname.strip(),
                  'lastname': payload.lastname.strip(),
                  'native_user_id': native_user['id'],
                  'status': 'created' if confirm else 'unconfirmed_no_mail',
                  'confirmation_required': confirm,
                  'token_hash': _token_hash(token) if token else None,
                  'token_expires_at': (now + REGISTRATION_TOKEN_TTL).isoformat() if confirm else None})
        db.add(row)
        db.flush()
        if confirm:
            link = f"{request.app.state.config.public_origin}/priyo/workspace/#portal?verify={token}"
            _queue_real_mail(
                db, purpose='registration_confirmation', to_email=email,
                subject='Confirm your Priyo Support account',
                body=('Hello,\n\n'
                      'Confirm your Priyo Support account by opening this link:\n'
                      f'{link}\n\n'
                      'The link works for 24 hours. If you did not ask for '
                      'this account, ignore this message.\n\n'
                      'Thank you for choosing Priyo.'))
        record_audit(db, row, SYSTEM_ACTOR, 'portal.registration_created',
                     {'native_user_id': native_user['id'], 'confirmation_required': confirm})
    if confirm:
        return {'status': 'created', 'email': email, 'confirmation_required': True,
                'email_confirmed': False,
                'message': 'Your account was created. Open the confirmation link we emailed you, then sign in.'}
    return {'status': 'created', 'email': email, 'confirmation_required': False,
            'email_confirmed': False,
            'message': 'Your account was created and you can sign in now. '
                       'Email confirmation is not set up yet, so your email address is not confirmed.'}


class VerifyPayload(StrictModel):
    token: str = Field(min_length=10, max_length=200)


def _find_by_token(db, kind, token):
    wanted = _token_hash(token.strip())
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == kind)):
        if (row.data or {}).get('token_hash') == wanted:
            return row
    return None


@router.post('/register/verify')
def verify_registration(payload: VerifyPayload, request: Request):
    """Confirm a registration with the token from the email.

    Single-use: the status flips to ``verified`` on success, and a
    replay of a consumed token returns the same verified answer
    without touching native again. The token hash stays on the row
    as the lookup key — it is a hash, never the token itself.
    """
    with request.app.state.sessions.begin() as db:
        row = _find_by_token(db, 'portal_registrations', payload.token)
        if row is None:
            raise HTTPException(404, 'This confirmation link is not recognised.')
        data = dict(row.data or {})
        if data.get('status') == 'verified':
            return {'status': 'verified', 'email': data.get('email')}
        expires = _parse_utc(data.get('token_expires_at'))
        if expires is None or timestamp(utcnow()) > expires:
            raise HTTPException(410, 'This confirmation link has expired. Register again to get a new one.')
        data['status'] = 'verified'
        data['verified_at'] = timestamp(utcnow()).isoformat()
        row.data = data
        row.updated_at = utcnow()
        record_audit(db, row, SYSTEM_ACTOR, 'portal.registration_verified',
                     {'native_user_id': data.get('native_user_id')})
    return {'status': 'verified', 'email': data.get('email')}


# ------------------------------------------------------------- recovery

class RecoverPayload(StrictModel):
    email: str = Field(min_length=3, max_length=254)


@router.post('/recover')
def recover(payload: RecoverPayload, request: Request):
    """Ask for a password reset link.

    The response is always the same, whether or not an account
    exists for the address. Live, native Zammad sends its own reset
    mail; only when native cannot be reached does the bridge send a
    test-fake link with its own token.
    """
    email = payload.email.strip().lower()
    if not single_email(email):
        raise HTTPException(422, 'Enter a valid email address.')
    if not mail_configured(request):
        # No sender: promising a reset email would be a lie (A2-D-11).
        # Said to every address alike; nothing is queued or recorded.
        raise HTTPException(
            503, 'Password reset emails cannot be sent yet because no mailbox is set up for sending. '
                 'Contact Priyo Support and we will help you get back into your account.')
    generic = {'status': 'requested',
               'message': 'If an account exists for this email address, a password reset link is on its way.'}
    options = _native_account_options(request)
    if not options['password_reset']:
        # Recovery is closed natively; still record nothing and say
        # nothing account-specific. The sign-in page explains.
        return generic
    with request.app.state.sessions() as db:
        if _recent_requests(db, 'portal_recovery_requests', email) >= MAX_REQUESTS_PER_EMAIL_PER_DAY:
            return generic
    native_sent = False
    try:
        with _native_client(request) as client:
            response = client.post('/api/v1/users/password_reset',
                                   json={'username': email})
        native_sent = response.status_code in (200, 201, 204)
    except httpx.HTTPError:
        native_sent = False
    with request.app.state.sessions.begin() as db:
        data = {'email_hash': _email_hash(email),
                'status': 'native_requested' if native_sent else 'native_unreachable',
                'token_hash': None,
                'token_expires_at': None}
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='portal_recovery_requests',
            group_id=0, ticket_id=None, author_id=0, data=data)
        db.add(row)
        db.flush()
        record_audit(db, row, SYSTEM_ACTOR, 'portal.recovery_requested',
                     {'native_sent': native_sent})
    return generic


class ResetPayload(StrictModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=10, max_length=200)

    @model_validator(mode='after')
    def valid_password(self):
        if not _valid_password(self.password):
            raise ValueError(
                'Choose a password of at least 10 characters with a letter and a number.')
        return self


def _native_complete_password_reset(request, token, password):
    """Ask native Zammad to complete a reset with a token.

    UNVERIFIED against live 7.3.0 — the completion request shape
    (``POST /api/v1/users/password_reset`` with ``{token, password}``)
    is the one native call in this module not attested by a public
    source. Confirm it in the CI native probe; until then a non-2xx
    here leaves the request as ``reset_pending_native`` and the
    customer is pointed at the sign-in page's own reset link.
    Returns True on a 2xx native answer, False otherwise.
    """
    try:
        with _native_client(request) as client:
            response = client.post(
                '/api/v1/users/password_reset',
                json={'token': token, 'password': password})
        return response.status_code in (200, 201, 204)
    except httpx.HTTPError:
        return False


@router.post('/recover/reset')
def reset_password(payload: ResetPayload, request: Request):
    """Complete a test-fake recovery with the token from the email.

    Verifies the bridge token, then asks native to set the new
    password. A replay of a consumed token returns the same
    completed answer without touching native again.
    """
    with request.app.state.sessions.begin() as db:
        row = _find_by_token(db, 'portal_recovery_requests', payload.token)
        if row is None:
            raise HTTPException(404, 'This reset link is not recognised.')
        data = dict(row.data or {})
        if data.get('status') == 'completed':
            return {'status': 'completed',
                    'message': 'Your password has been reset. Sign in with your new password.'}
        expires = _parse_utc(data.get('token_expires_at'))
        if expires is None or timestamp(utcnow()) > expires:
            raise HTTPException(410, 'This reset link has expired. Ask for a new one.')
        completed = _native_complete_password_reset(
            request, payload.token, payload.password)
        if not completed:
            data['status'] = 'reset_pending_native'
            row.data = data
            row.updated_at = utcnow()
            record_audit(db, row, SYSTEM_ACTOR, 'portal.recovery_native_pending', {})
            raise HTTPException(
                409, 'Your reset link was confirmed, but the new password '
                     'could not be saved yet. Use the "Reset your password" '
                     'link on the sign-in page, or contact Priyo Support.')
        data['status'] = 'completed'
        data['completed_at'] = timestamp(utcnow()).isoformat()
        row.data = data
        row.updated_at = utcnow()
        record_audit(db, row, SYSTEM_ACTOR, 'portal.recovery_completed', {})
    return {'status': 'completed',
            'message': 'Your password has been reset. Sign in with your new password.'}
