"""Sign-in sessions and service tokens of the local core.

The browser holds a random session token in the ``priyo_session``
cookie (httpOnly, SameSite=Lax, Secure on https). The database holds
only its SHA-256, so a stolen database copy cannot sign anyone in.
Sessions end after 8 idle hours or 7 days, whichever comes first, and
all of a user's sessions end when the password changes.
"""
from datetime import timedelta
from http.cookies import SimpleCookie

from sqlalchemy import delete, select

from ..db import utcnow
from .models import CoreApiToken, CoreSession, CoreUser
from .security import new_token, token_hash

COOKIE = 'priyo_session'
IDLE = timedelta(hours=8)
ABSOLUTE = timedelta(days=7)
TOUCH_EVERY = timedelta(minutes=1)  # last_seen is written at most this often


def _aware(value):
    from datetime import timezone
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def cookie_token(cookie_header):
    if not cookie_header:
        return None
    jar = SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:  # malformed cookie header: treat as signed out
        return None
    morsel = jar.get(COOKIE)
    return morsel.value if morsel is not None and 20 <= len(morsel.value) <= 200 else None


def create_session(db, user_id, *, mfa_verified, ip='', user_agent=''):
    token = new_token()
    now = utcnow()
    db.add(CoreSession(token_hash=token_hash(token), user_id=user_id, mfa_verified=mfa_verified, created_at=now,
                       last_seen_at=now, expires_at=now + ABSOLUTE, ip=ip[:64], user_agent=user_agent[:512]))
    return token


def session_actor(db, token):
    """(user, session) for a live session token, or (None, None). Expired sessions are removed."""
    if not token:
        return None, None
    row = db.get(CoreSession, token_hash(token))
    if row is None:
        return None, None
    now = utcnow()
    if _aware(row.expires_at) <= now or _aware(row.last_seen_at) + IDLE <= now:
        db.delete(row)
        db.commit()
        return None, None
    user = db.get(CoreUser, row.user_id)
    if user is None or not user.active:
        return None, None
    if _aware(row.last_seen_at) + TOUCH_EVERY <= now:
        row.last_seen_at = now
        db.commit()
    return user, row


TOKEN_SCOPES = ('read', 'write', 'admin')


def api_token(db, authorization):
    """(user, token row) for a live API token, or (None, None).

    Expired tokens are refused exactly like revoked ones; the row stays
    listed so its owner can see it expired instead of wondering.
    """
    if not authorization or not authorization.startswith('Token token='):
        return None, None
    row = db.get(CoreApiToken, token_hash(authorization[len('Token token='):].strip()))
    if row is None:
        return None, None
    now = utcnow()
    if row.expires_at is not None and _aware(row.expires_at) <= now:
        return None, None
    user = db.get(CoreUser, row.user_id)
    if user is None or not user.active:
        return None, None
    if row.last_used_at is None or _aware(row.last_used_at) + TOUCH_EVERY <= now:
        row.last_used_at = now
        db.commit()
    return user, row


def api_token_actor(db, authorization):
    return api_token(db, authorization)[0]


def token_allows(scopes, method, *, admin=False):
    """Scope check for one API call. Session sign-ins pass scopes=None and are not scope-limited."""
    if scopes is None:
        return True
    granted = set(scopes or [])
    if admin and 'admin' not in granted:
        return False
    if (method or 'GET').upper() in ('GET', 'HEAD', 'OPTIONS'):
        return bool(granted & {'read', 'write', 'admin'})
    return bool(granted & {'write', 'admin'})


def end_session(db, token):
    if token:
        db.execute(delete(CoreSession).where(CoreSession.token_hash == token_hash(token)))


def end_all_sessions(db, user_id, keep_token=None):
    statement = delete(CoreSession).where(CoreSession.user_id == user_id)
    if keep_token:
        statement = statement.where(CoreSession.token_hash != token_hash(keep_token))
    db.execute(statement)


def purge_expired(db):
    now = utcnow()
    db.execute(delete(CoreSession).where((CoreSession.expires_at <= now) | (CoreSession.last_seen_at <= now - IDLE)))


def user_sessions(db, user_id):
    return list(db.scalars(select(CoreSession).where(CoreSession.user_id == user_id).order_by(CoreSession.last_seen_at.desc())))
