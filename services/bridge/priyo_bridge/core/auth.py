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
import threading
import time
from collections import deque
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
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
    # The edge (Caddy) always sets X-Real-IP to the visitor's address, worked out from trusted proxies only (see
    # deploy/Caddyfile); the bridge port is not published, so the header is the edge's. Without it (local runs),
    # fall back to the last X-Forwarded-For entry, then the connecting address.
    real = request.headers.get('x-real-ip', '').strip()
    if real:
        return real[:64]
    forwarded = request.headers.get('x-forwarded-for', '')
    return (forwarded.split(',')[-1].strip() if forwarded else (request.client.host if request.client else ''))[:64]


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


def check_password_login(db, email, password, code, secret_key):
    """Return the user for a correct sign-in or raise AuthError. Commits failure counts."""
    wrong = AuthError(401, 'The email address or password is not correct.')
    user = _find_user(db, email)
    credential = db.get(CoreCredential, user.id) if user else None
    now = utcnow()
    if credential and credential.locked_until and _aware(credential.locked_until) > now:
        verify_password(password, None)  # same work either way
        raise AuthError(429, 'Too many wrong passwords. Try again in 15 minutes or reset your password.')
    ok = verify_password(password, credential.password_hash if credential else None)
    if not ok or user is None or not user.active:
        if credential is not None:
            credential.failed_logins += 1
            if credential.failed_logins >= MAX_FAILURES:
                credential.failed_logins, credential.locked_until = 0, now + LOCK
            db.commit()
        raise wrong
    if credential.mfa_enabled:
        if not code:
            raise AuthError(401, 'Enter the 6-digit code from your authenticator app.', mfa_required=True)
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
            db.commit()
            raise AuthError(401, 'That code is not correct or was already used. Wait for a new code.', mfa_required=True)
        credential.mfa_last_counter = counter
    credential.failed_logins, credential.locked_until = 0, None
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
    code: str | None = Field(default=None, max_length=10)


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
        from .mail import sender_account
        if sender_account(db) is None:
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
        db.commit()
    forget_sessions()
    return {'mfa_enabled': True}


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
        session.mfa_verified = False
        db.commit()
    forget_sessions()
    return {'mfa_enabled': False}
