"""Sign-in, sign-out, password reset and two-step sign-in for the local core.

Routes live under ``/cx/auth`` and answer 404 unless
``BRIDGE_CORE_BACKEND=local``. Every write goes through the bridge's
existing ``mutation`` check (same-origin requests only).

Safety rules:
* the same answer and roughly the same time for a wrong email and a
  wrong password, so sign-in cannot be used to discover accounts;
* 5 wrong passwords lock the account for 15 minutes; one address may
  try at most 20 times a minute;
* a reset link works once, for 30 minutes, and is stored only as a hash;
  using it ends every other session of that account;
* an account with two-step sign-in needs a current code, and one code
  cannot be used twice.
"""
import hashlib
import secrets
import threading
import time
from collections import deque
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import Operation, WorkspaceRecord, utcnow
from ..native import forget_sessions, mutation
from . import sessions as core_sessions
from .directory import has_permission, permissions_of
from .models import CoreCredential, CoreOutbox, CoreResetToken, CoreUser
from .reference import setting
from .security import (decrypt, encrypt, hash_password, needs_rehash, new_token, new_totp_secret, password_problem,
                       token_hash, totp_uri, verify_password, verify_totp)

MAX_FAILURES = 5
LOCK = timedelta(minutes=15)
RESET_TTL = timedelta(minutes=30)
INVITE_TTL = timedelta(hours=48)
IP_ATTEMPTS_PER_MINUTE = 20
MFA_PURPOSE = 'core.mfa_secret'

router = APIRouter(prefix='/cx/auth')
_attempts: dict[str, deque] = {}
_attempts_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def _aware(value):
    return core_sessions._aware(value)


def _local(request: Request):
    config = request.app.state.config
    if config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    return config


def _secret_key(config):
    key = config.core_secret_key.get_secret_value() if config.core_secret_key else ''
    if not key:
        raise HTTPException(503, 'Two-step sign-in is not configured on this server (BRIDGE_CORE_SECRET_KEY).')
    return key


def _rate_limited(ip):
    now = time.monotonic()
    with _attempts_lock:
        window = _attempts.setdefault(ip, deque())
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= IP_ATTEMPTS_PER_MINUTE:
            return True
        window.append(now)
        if len(_attempts) > 10_000:
            _attempts.clear()
    return False


def _mfa_secret(key, credential):
    try:
        return decrypt(key, credential.mfa_secret, MFA_PURPOSE)
    except ValueError:
        raise HTTPException(503, 'The stored two-step secret cannot be read with the current server key. Ask an '
                                 'administrator.') from None


def _client_ip(request):
    # D-T4: X-Real-IP/X-Forwarded-For are believed only when a trusted
    # proxy is configured (BRIDGE_TRUSTED_PROXY=true — the shipped
    # Caddy overwrites X-Real-IP and compose sets the flag). Otherwise
    # the socket peer is the identity, so forged headers cannot dodge
    # sign-in rate limits either.
    from ..client_ip import client_ip
    return client_ip(request)[:64]


def _find_user(db, email):
    email = (email or '').strip().casefold()
    from .service_account import SERVICE_EMAIL
    if not email or email == SERVICE_EMAIL:  # the automation account never signs in or resets a password
        return None
    return db.scalar(select(CoreUser).where(CoreUser.email == email))


def _credential(db, user_id):
    row = db.get(CoreCredential, user_id)
    if row is None:
        row = CoreCredential(user_id=user_id, failed_logins=0)
        db.add(row)
        db.flush()
    return row


RECOVERY_CODE_COUNT = 8


def _recovery_record_id(user_id):
    return hashlib.sha256(f'mfa_recovery:{user_id}'.encode()).hexdigest()[:32]


def _recovery_hash(code):
    return hashlib.sha256(('mfa-recovery:' + code.strip().casefold().replace('-', '').replace(' ', '')).encode()).hexdigest()


def issue_recovery_codes(db, user_id):
    """Eight one-time recovery codes; only hashes are stored. Shown once."""
    codes = [f'{secrets.token_hex(2)}-{secrets.token_hex(2)}' for _ in range(RECOVERY_CODE_COUNT)]
    row = db.get(WorkspaceRecord, _recovery_record_id(user_id))
    data = {'hashes': [_recovery_hash(c) for c in codes]}
    if row is None:
        db.add(WorkspaceRecord(id=_recovery_record_id(user_id), kind='mfa_recovery_codes', group_id=0,
                               ticket_id=None, author_id=user_id, data=data))
    else:
        row.data, row.updated_at, row.version = data, utcnow(), row.version + 1
    return codes


def clear_recovery_codes(db, user_id):
    row = db.get(WorkspaceRecord, _recovery_record_id(user_id))
    if row is not None:
        db.delete(row)


def _consume_recovery_code(db, user_id, code):
    if not code or len(code.replace('-', '').replace(' ', '')) != 8:
        return False
    row = db.get(WorkspaceRecord, _recovery_record_id(user_id))
    if row is None or row.kind != 'mfa_recovery_codes':
        return False
    hashes = list((row.data or {}).get('hashes') or [])
    digest = _recovery_hash(code)
    if digest not in hashes:
        return False
    hashes.remove(digest)  # one-time: a used code can never sign in again
    row.data, row.updated_at, row.version = {'hashes': hashes}, utcnow(), row.version + 1
    return True


def recovery_codes_left(db, user_id):
    row = db.get(WorkspaceRecord, _recovery_record_id(user_id))
    return len((row.data or {}).get('hashes') or []) if row is not None else 0


def audit_login(db, action, user_id=None, email=''):
    """Login audit (operations table). Never stores a password or code."""
    subject = f'user:{user_id}' if user_id else 'email:' + hashlib.sha256((email or '').strip().casefold().encode()).hexdigest()[:24]
    db.add(Operation(id=secrets.token_hex(16), action=action, event_id=subject[:64]))


def check_password_login(db, email, password, code, secret_key):
    """Return the user for a correct sign-in or raise AuthError. Commits failure counts."""
    wrong = AuthError(401, 'The email address or password is not correct.')
    user = _find_user(db, email)
    credential = db.get(CoreCredential, user.id) if user else None
    now = utcnow()
    if credential and credential.locked_until and _aware(credential.locked_until) > now:
        verify_password(password, None)  # same work either way
        audit_login(db, 'auth.login_locked', user.id if user else None, email)
        db.commit()
        raise AuthError(429, 'Too many wrong passwords. Try again in 15 minutes or reset your password.')
    ok = verify_password(password, credential.password_hash if credential else None)
    if not ok or user is None or not user.active:
        if credential is not None:
            credential.failed_logins += 1
            if credential.failed_logins >= MAX_FAILURES:
                credential.failed_logins, credential.locked_until = 0, now + LOCK
            db.commit()
        audit_login(db, 'auth.login_failed', user.id if user else None, email)
        db.commit()
        raise wrong
    if credential.mfa_enabled:
        if not code:
            raise AuthError(401, 'Enter the 6-digit code from your authenticator app, or a recovery code.',
                            mfa_required=True)
        if _consume_recovery_code(db, user.id, code):
            audit_login(db, 'auth.recovery_code_used', user.id, email)
            credential.failed_logins, credential.locked_until = 0, None
            return user, True
        try:
            secret = decrypt(secret_key, credential.mfa_secret, MFA_PURPOSE)
        except ValueError:  # no key, or a different key: the code cannot be checked
            raise AuthError(503, 'Two-step sign-in cannot be checked right now: the server encryption key is missing '
                                 'or changed. Ask an administrator.') from None
        counter = verify_totp(secret, code, last_counter=credential.mfa_last_counter)
        if counter is None:
            credential.failed_logins += 1
            if credential.failed_logins >= MAX_FAILURES:
                credential.failed_logins, credential.locked_until = 0, now + LOCK
            audit_login(db, 'auth.mfa_failed', user.id, email)
            db.commit()
            raise AuthError(401, 'That code is not correct or was already used. Wait for a new code.', mfa_required=True)
        credential.mfa_last_counter = counter
    credential.failed_logins, credential.locked_until = 0, None
    audit_login(db, 'auth.login_succeeded', user.id, email)
    if needs_rehash(credential.password_hash):
        credential.password_hash = hash_password(password)
    return user, credential.mfa_enabled


def set_password(db, user, password):
    problem = password_problem(password, user.email or '')
    if problem:
        raise AuthError(422, problem)
    credential = _credential(db, user.id)
    credential.password_hash = hash_password(password)
    credential.password_changed_at = utcnow()
    credential.failed_logins, credential.locked_until = 0, None


def issue_reset(db, user, public_origin, *, purpose='reset'):
    """Create a one-time link and queue the email. Returns the raw token (for the invite command only)."""
    token = new_token()
    ttl = INVITE_TTL if purpose == 'invite' else RESET_TTL
    db.add(CoreResetToken(token_hash=token_hash(token), user_id=user.id, purpose=purpose, expires_at=utcnow() + ttl))
    link = f'{public_origin}/priyo/workspace/#reset={token}'
    product = setting(db, 'product_name') or 'Priyo Helpdesk'
    if purpose == 'invite':
        subject = f'Your {product} account'
        body = (f'Hello {user.firstname or ""},\n\nAn account was created for you on {product}. '
                f'Choose your password here (the link works for 48 hours, once):\n\n{link}\n')
    else:
        subject = f'Reset your {product} password'
        body = (f'Hello {user.firstname or ""},\n\nReset your password here (the link works for 30 minutes, once):\n\n{link}\n\n'
                'If you did not ask for this, ignore this email; your password stays the same.\n')
    db.add(CoreOutbox(request_id=f'{purpose}:{token_hash(token)[:40]}', purpose=f'password_{purpose}', recipient=user.email,
                      payload={'subject': subject, 'body': body}, state='queued'))
    return token


def request_reset(db, email, public_origin):
    """Always succeeds from the caller's view; sends only when the account exists and resets are allowed."""
    if not setting(db, 'user_lost_password'):
        return
    user = _find_user(db, email)
    if user is None or not user.active or not user.email:
        return
    recent = db.scalars(select(CoreResetToken).where(CoreResetToken.user_id == user.id,
                                                     CoreResetToken.created_at > utcnow() - timedelta(hours=1))).all()
    if len(recent) >= 5:
        return
    issue_reset(db, user, public_origin)


def complete_reset(db, token, password):
    row = db.get(CoreResetToken, token_hash(token or ''))
    if row is None or row.used_at is not None or _aware(row.expires_at) <= utcnow():
        raise AuthError(422, 'This link has expired or was already used. Ask for a new one.')
    user = db.get(CoreUser, row.user_id)
    if user is None or not user.active:
        raise AuthError(422, 'This link has expired or was already used. Ask for a new one.')
    set_password(db, user, password)
    row.used_at = utcnow()
    core_sessions.end_all_sessions(db, user.id)
    return user


# ------------------------------------------------------------------ routes

class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    code: str | None = Field(default=None, max_length=20)


class EmailBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetBody(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class ChangeBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class CodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=10)


def _fail(error: AuthError):
    raise HTTPException(error.status, {'message': error.message, **error.extra} if error.extra else error.message)


def _set_cookie(response, config, token):
    response.set_cookie(core_sessions.COOKIE, token, max_age=int(core_sessions.ABSOLUTE.total_seconds()), httponly=True,
                        secure=config.public_origin.startswith('https://'), samesite='lax', path='/')


def _signed_in(request, db):
    user, session = core_sessions.session_actor(db, core_sessions.cookie_token(request.headers.get('cookie', '')))
    if user is None:
        raise HTTPException(401, 'Sign in first.')
    return user, session


def _agent_ticket(request, db, ticket_id, write=False):
    """Thread actions (WhatsApp template, Messenger private reply): a
    signed-in agent with access to the ticket's department. Admins pass.
    Returns (user, ticket); 404 hides tickets outside the agent's groups."""
    _local(request)
    user, _ = _signed_in(request, db)
    permissions = permissions_of(db, user.id)
    if not (has_permission(permissions, 'ticket.agent') or has_permission(permissions, 'admin')):
        raise HTTPException(403, 'Only agents can reply in a conversation.')
    from .directory import user_groups
    from .models import CoreTicket
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None or ticket.deleted_at is not None:
        raise HTTPException(404, 'Ticket not found.')
    if not has_permission(permissions, 'admin'):
        rights = set(user_groups(db, [user.id])[user.id].get(str(ticket.group_id), []))
        needed = {'change', 'full'} if write else {'read', 'change', 'full'}
        if not rights & needed:
            raise HTTPException(404, 'Ticket not found.')
    return user, ticket


@router.post('/login', dependencies=[Depends(mutation)])
def login(body: LoginBody, request: Request, response: Response):
    config = _local(request)
    if _rate_limited(_client_ip(request)):
        raise HTTPException(429, 'Too many sign-in attempts. Wait a minute and try again.')
    with request.app.state.sessions() as db:
        try:
            user, mfa = check_password_login(db, body.email, body.password, body.code,
                                             config.core_secret_key.get_secret_value() if config.core_secret_key else '')
        except AuthError as error:
            _fail(error)
        token = core_sessions.create_session(db, user.id, mfa_verified=mfa, ip=_client_ip(request),
                                             user_agent=request.headers.get('user-agent', ''))
        # Portal registration confirmation is enforced when it was
        # required (a confirmation email was actually sent): sign-in
        # waits for the link. Accounts created without mail, and all
        # staff/agent accounts, are never gated here (A2-D-11). The
        # session just started is ended again so no cookie escapes.
        from ..db import WorkspaceRecord
        from sqlalchemy import select as _select
        for row in db.scalars(_select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'portal_registrations',
                WorkspaceRecord.author_id == user.id)):
            data = row.data or {}
            if data.get('confirmation_required') and data.get('status') != 'verified':
                core_sessions.end_session(db, token)
                db.commit()
                raise HTTPException(403, 'Confirm your email first: open the confirmation link we emailed you, then sign in.')
        permissions = permissions_of(db, user.id)
        db.commit()
    _set_cookie(response, config, token)
    return {'signed_in': True, 'desk': has_permission(permissions, 'ticket.agent'),
            'portal': has_permission(permissions, 'ticket.customer'), 'mfa_enabled': mfa,
            'mfa_setup_needed': has_permission(permissions, 'admin') and not mfa}


@router.post('/logout', dependencies=[Depends(mutation)])
def logout(request: Request, response: Response):
    _local(request)
    with request.app.state.sessions() as db:
        core_sessions.end_session(db, core_sessions.cookie_token(request.headers.get('cookie', '')))
        db.commit()
    forget_sessions()
    response.delete_cookie(core_sessions.COOKIE, path='/')
    return {'signed_in': False}


@router.post('/password/forgot', dependencies=[Depends(mutation)])
def forgot(body: EmailBody, request: Request):
    config = _local(request)
    if _rate_limited(_client_ip(request)):
        raise HTTPException(429, 'Too many requests. Wait a minute and try again.')
    with request.app.state.sessions() as db:
        from .mail import has_sender
        if not has_sender(db):
            # Said to everyone alike (it does not tell whether the account exists): no email can go out, so do
            # not promise one. Nothing is queued; an administrator can make a set-password link instead.
            raise HTTPException(503, 'Password emails cannot be sent yet: no mailbox is set up for sending. Ask an '
                                     'administrator for a set-password link (Setup › Helpdesk › Staff › New link).')
        request_reset(db, body.email, config.public_origin)
        db.commit()
    return {'message': 'If an account exists for that address, a reset link is on its way.'}


@router.post('/password/reset', dependencies=[Depends(mutation)])
def reset(body: ResetBody, request: Request):
    _local(request)
    if _rate_limited(_client_ip(request)):
        raise HTTPException(429, 'Too many requests. Wait a minute and try again.')
    with request.app.state.sessions() as db:
        try:
            complete_reset(db, body.token, body.password)
        except AuthError as error:
            _fail(error)
        db.commit()
    forget_sessions()
    return {'message': 'Your password is set. Sign in with it now.'}


@router.post('/password/change', dependencies=[Depends(mutation)])
def change(body: ChangeBody, request: Request):
    _local(request)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        credential = db.get(CoreCredential, user.id)
        if not verify_password(body.current_password, credential.password_hash if credential else None):
            raise HTTPException(401, 'Your current password is not correct.')
        try:
            set_password(db, user, body.new_password)
        except AuthError as error:
            _fail(error)
        core_sessions.end_all_sessions(db, user.id, keep_token=core_sessions.cookie_token(request.headers.get('cookie', '')))
        db.commit()
    forget_sessions()
    return {'message': 'Password changed. Other devices are signed out.'}


@router.get('/session')
def current(request: Request):
    _local(request)
    with request.app.state.sessions() as db:
        user, session = _signed_in(request, db)
        credential = db.get(CoreCredential, user.id)
        return {'email': user.email, 'mfa_enabled': bool(credential and credential.mfa_enabled),
                'mfa_verified': session.mfa_verified, 'expires_at': session.expires_at}


@router.post('/mfa/setup', dependencies=[Depends(mutation)])
def mfa_setup(request: Request):
    config = _local(request)
    key = _secret_key(config)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        credential = _credential(db, user.id)
        if credential.mfa_enabled:
            raise HTTPException(409, 'Two-step sign-in is already on. Turn it off first to set up a new device.')
        secret = new_totp_secret()
        credential.mfa_secret = encrypt(key, secret, MFA_PURPOSE)
        db.commit()
        return {'secret': secret, 'uri': totp_uri(secret, user.email or str(user.id), setting(db, 'product_name') or 'Priyo Helpdesk')}


@router.post('/mfa/confirm', dependencies=[Depends(mutation)])
def mfa_confirm(body: CodeBody, request: Request):
    config = _local(request)
    key = _secret_key(config)
    with request.app.state.sessions() as db:
        user, session = _signed_in(request, db)
        credential = _credential(db, user.id)
        if credential.mfa_secret is None:
            raise HTTPException(409, 'Start the set-up first.')
        counter = verify_totp(_mfa_secret(key, credential), body.code)
        if counter is None:
            raise HTTPException(422, 'That code is not correct. Check the time on your phone and try the next code.')
        credential.mfa_enabled, credential.mfa_last_counter = True, counter
        session.mfa_verified = True
        codes = issue_recovery_codes(db, user.id)
        audit_login(db, 'auth.mfa_enrolled', user.id, user.email or '')
        db.commit()
    forget_sessions()
    return {'mfa_enabled': True, 'recovery_codes': codes,
            'recovery_note': 'Save these one-time recovery codes somewhere safe. Each works once if you lose your authenticator. They are shown only now.'}


@router.post('/mfa/disable', dependencies=[Depends(mutation)])
def mfa_disable(body: CodeBody, request: Request):
    config = _local(request)
    key = _secret_key(config)
    with request.app.state.sessions() as db:
        user, session = _signed_in(request, db)
        credential = _credential(db, user.id)
        if not credential.mfa_enabled:
            return {'mfa_enabled': False}
        if verify_totp(_mfa_secret(key, credential), body.code, last_counter=credential.mfa_last_counter) is None:
            raise HTTPException(422, 'That code is not correct.')
        credential.mfa_enabled, credential.mfa_secret, credential.mfa_last_counter = False, None, None
        clear_recovery_codes(db, user.id)
        session.mfa_verified = False
        audit_login(db, 'auth.mfa_disabled', user.id, user.email or '')
        db.commit()
    forget_sessions()
    return {'mfa_enabled': False}


@router.post('/mfa/recovery/regenerate', dependencies=[Depends(mutation)])
def mfa_recovery_regenerate(body: CodeBody, request: Request):
    """New recovery codes (old ones stop working); needs a current TOTP code."""
    config = _local(request)
    key = _secret_key(config)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        credential = _credential(db, user.id)
        if not credential.mfa_enabled:
            raise HTTPException(409, 'Two-step sign-in is not on.')
        if verify_totp(_mfa_secret(key, credential), body.code, last_counter=credential.mfa_last_counter) is None:
            raise HTTPException(422, 'That code is not correct.')
        codes = issue_recovery_codes(db, user.id)
        db.commit()
    return {'recovery_codes': codes, 'recovery_codes_left': len(codes)}


@router.get('/sessions')
def list_own_sessions(request: Request):
    """Own sign-in sessions (timeout state included); revoke any of them."""
    _local(request)
    token = core_sessions.cookie_token(request.headers.get('cookie', ''))
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        rows = core_sessions.user_sessions(db, user.id)
        now = utcnow()
        items = [{'id': row.token_hash[:12], 'created_at': row.created_at, 'last_seen_at': row.last_seen_at,
                  'expires_at': row.expires_at, 'idle_expires_at': _aware(row.last_seen_at) + core_sessions.IDLE,
                  'ip': row.ip, 'user_agent': row.user_agent, 'mfa_verified': row.mfa_verified,
                  'current': bool(token) and row.token_hash == token_hash(token),
                  'expired': _aware(row.expires_at) <= now or _aware(row.last_seen_at) + core_sessions.IDLE <= now}
                 for row in rows]
        credential = db.get(CoreCredential, user.id)
        return {'items': items, 'idle_timeout_hours': core_sessions.IDLE.total_seconds() / 3600,
                'absolute_timeout_days': core_sessions.ABSOLUTE.total_seconds() / 86400,
                'mfa_enabled': bool(credential and credential.mfa_enabled),
                'recovery_codes_left': recovery_codes_left(db, user.id)}


@router.delete('/sessions/{session_id}', dependencies=[Depends(mutation)])
def revoke_own_session(session_id: str, request: Request):
    _local(request)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        match = [row for row in core_sessions.user_sessions(db, user.id)
                 if row.token_hash.startswith(session_id) and len(session_id) >= 12]
        if len(match) != 1:
            raise HTTPException(404, 'Session not found.')
        db.delete(match[0])
        audit_login(db, 'auth.session_revoked', user.id, user.email or '')
        db.commit()
    forget_sessions()
    return {'revoked': True}


@router.post('/sessions/revoke-others', dependencies=[Depends(mutation)])
def revoke_other_sessions(request: Request):
    _local(request)
    token = core_sessions.cookie_token(request.headers.get('cookie', ''))
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        before = len(core_sessions.user_sessions(db, user.id))
        core_sessions.end_all_sessions(db, user.id, keep_token=token)
        audit_login(db, 'auth.other_sessions_revoked', user.id, user.email or '')
        db.commit()
        after = len(core_sessions.user_sessions(db, user.id))
    forget_sessions()
    return {'revoked': before - after}
