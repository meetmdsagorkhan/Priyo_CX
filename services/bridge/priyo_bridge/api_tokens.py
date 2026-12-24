"""Round 2.9 — personal API tokens from the screen instead of the server command line (local core only).

A token acts as the person who made it, on Priyo's own API
(``Authorization: Token token=<token>``), but only within its scopes
(``read`` / ``write`` / ``admin``; least privilege — the screen defaults
to read-only) and until its optional expiry. It is shown once; only its
SHA-256 is stored. Each agent sees and revokes their own tokens (at most
``MAX_PER_PERSON``); administrators see and revoke everyone's, and only
administrators may grant the ``admin`` scope. Revoking deletes the row,
so the token stops working at once, and writes an audit entry. The
built-in automation account's tokens are never listed or revocable here.

A token's public id is the first 16 characters of its hash: enough to name it, useless to sign in.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from datetime import timedelta, timezone

from pydantic import Field, field_validator
from sqlalchemy import select

from .db import utcnow
from .domain import StrictModel
from .native import identity, mutation

router = APIRouter(prefix='/cx/desk')

MAX_PER_PERSON = 10

# Per-token request counts for the HTTP API (sliding minute, per bridge process).
_calls: dict = {}
_calls_lock = __import__('threading').Lock()


def _over_limit(key, limit, now=None):
    """(refused, remaining, retry_after_seconds) for one more call with this token."""
    import time
    from collections import deque
    if limit <= 0:
        return False, None, 0
    now = time.monotonic() if now is None else now
    with _calls_lock:
        window = _calls.setdefault(key, deque())
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= limit:
            return True, 0, max(1, int(window[0] + 60 - now) + 1)
        window.append(now)
        if len(_calls) > 10_000:
            _calls.clear()
            _calls[key] = window
        return False, limit - len(window), 0


def _local(request):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')


def _is_admin(db, user_id):
    from .core.directory import has_permission, permissions_of
    return has_permission(permissions_of(db, user_id), 'admin')


def _rows(db, user_id=None):
    from .core.models import CoreApiToken, CoreUser
    from .core.service_account import SERVICE_EMAIL
    statement = (select(CoreApiToken, CoreUser).join(CoreUser, CoreUser.id == CoreApiToken.user_id)
                 .where(CoreUser.email != SERVICE_EMAIL).order_by(CoreApiToken.created_at.desc()))
    if user_id is not None:
        statement = statement.where(CoreApiToken.user_id == user_id)
    return db.execute(statement).all()


def _json(token, person):
    def iso(v):
        return v.isoformat() if v else None
    return {'id': token.token_hash[:16], 'name': token.name, 'created_at': iso(token.created_at), 'last_used_at': iso(token.last_used_at),
            'scopes': list(token.scopes or []), 'expires_at': iso(token.expires_at),
            'expired': bool(token.expires_at and (token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=timezone.utc)) <= utcnow()),
            'user_id': person.id, 'user_name': ' '.join(p for p in (person.firstname, person.lastname) if p) or person.email or ''}


class TokenIn(StrictModel):
    name: str = Field(min_length=2, max_length=100)
    scopes: list[str] = Field(default_factory=lambda: ['read', 'write'], max_length=3)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)

    @field_validator('scopes')
    @classmethod
    def _known_scopes(cls, value):
        from .core.sessions import TOKEN_SCOPES
        wanted = {str(scope).strip().lower() for scope in value if str(scope).strip()} if value else set()
        # A2-F-8: check membership before sorting by TOKEN_SCOPES.index,
        # whose ValueError leaked "tuple.index(x): x not in tuple".
        if not wanted or not wanted <= set(TOKEN_SCOPES):
            raise ValueError('Choose at least one scope: read, write or admin.')
        return sorted(wanted, key=TOKEN_SCOPES.index)


@router.get('/me/api-tokens')
def my_tokens(request: Request, user=Depends(identity)):
    _local(request)
    with request.app.state.sessions() as db:
        admin = _is_admin(db, user.id)
        mine = [_json(t, p) for t, p in _rows(db, user.id)]
        others = [_json(t, p) for t, p in _rows(db) if p.id != user.id] if admin else []
    return {'items': mine, 'others': others, 'can_manage_all': admin, 'max': MAX_PER_PERSON}


@router.post('/me/api-tokens', dependencies=[Depends(mutation)])
def create_token(payload: TokenIn, request: Request, user=Depends(identity)):
    from .core.models import CoreApiToken, CoreUser
    from .core.directory import has_permission, permissions_of
    from .core.security import new_token, token_hash
    from .workspace import audit
    _local(request)
    with request.app.state.sessions() as db:
        person = db.get(CoreUser, user.id)
        if person is None or not has_permission(permissions_of(db, user.id), 'ticket.agent'):
            raise HTTPException(403, 'Only agents can make API tokens.')
        if len(_rows(db, user.id)) >= MAX_PER_PERSON:
            raise HTTPException(409, f'You already have {MAX_PER_PERSON} tokens. Revoke one you no longer use first.')
        if 'admin' in payload.scopes and not _is_admin(db, user.id):
            raise HTTPException(403, 'Only an administrator can make a token with the admin scope.')
        token = new_token()
        now = utcnow()
        row = CoreApiToken(token_hash=token_hash(token), user_id=user.id, name=payload.name.strip()[:100],
                           scopes=payload.scopes, created_at=now,
                           expires_at=now + timedelta(days=payload.expires_in_days) if payload.expires_in_days else None)
        db.add(row)
        db.flush()
        audit(db, _anchor(db, user.id), user, 'api_token.created',
              {'id': row.token_hash[:16], 'name': row.name, 'scopes': row.scopes,
               'expires_at': row.expires_at.isoformat() if row.expires_at else None})
        db.commit()
        out = _json(row, person)
    return {**out, 'token': token}  # shown this once


def _anchor(db, owner_id):
    """The record a person's token audit entries point at (one per person)."""
    from .db import WorkspaceRecord
    rid = f'api-tokens-{owner_id}'
    row = db.get(WorkspaceRecord, rid)
    if row is None:
        row = WorkspaceRecord(id=rid, kind='api_token_log', group_id=1, ticket_id=None, author_id=owner_id, data={})
        db.add(row)
        db.flush()
    return row


@router.post('/me/api-tokens/{token_id}/revoke', dependencies=[Depends(mutation)])
def revoke_token(token_id: str, request: Request, user=Depends(identity)):
    from .core.models import CoreApiToken
    from .workspace import audit
    _local(request)
    if len(token_id) != 16:
        raise HTTPException(404, 'Token not found.')
    with request.app.state.sessions() as db:
        admin = _is_admin(db, user.id)
        match = [(t, p) for t, p in _rows(db, None if admin else user.id) if t.token_hash.startswith(token_id)]
        if len(match) != 1:
            raise HTTPException(404, 'Token not found.')
        token, person = match[0]
        audit(db, _anchor(db, person.id), user, 'api_token.revoked', {'id': token_id, 'name': token.name, 'owner_id': person.id})
        db.delete(db.get(CoreApiToken, token.token_hash))
        db.commit()
    return {'id': token_id, 'revoked': True}


# ------------------------------------------------------------------ the API itself, over HTTP

public_api = APIRouter(prefix='/cx/api/v1')
MAX_API_BODY = 2_000_000


@public_api.api_route('/{path:path}', methods=['GET', 'POST', 'PUT', 'DELETE'])
async def core_api(path: str, request: Request):
    """``/priyo/cx/api/v1/...``: Priyo's own API (the Zammad-compatible calls in ``core/calls.py``) for other systems.

    Only ``Authorization: Token token=...`` signs in here: cookies are removed, so a web page in an agent's
    browser can never call it with the agent's session. The token's person and their rights decide what is allowed.
    """
    import asyncio

    import httpx
    from fastapi.responses import Response
    _local(request)
    authorization = request.headers.get('authorization', '')
    if not authorization.startswith('Token token='):
        raise HTTPException(401, 'Sign in with an API token: Authorization: Token token=<your token>.')
    body = await request.body()
    if len(body) > MAX_API_BODY:
        raise HTTPException(413, 'Too large')
    with request.app.state.sessions() as db:
        from .core import config as tunables
        from .core.auth import _client_ip, _rate_limited
        from .core.sessions import api_token_actor, token_hash
        if api_token_actor(db, authorization) is None:
            if _rate_limited(_client_ip(request)):  # guessing tokens counts like failed sign-ins
                raise HTTPException(429, 'Too many failed attempts. Wait a minute and try again.')
            raise HTTPException(401, 'Unknown or revoked API token.')
        limit = tunables.get(db, 'api_requests_per_minute')
    refused, remaining, retry_after = _over_limit(token_hash(authorization[len('Token token='):].strip()), limit)
    if refused:
        raise HTTPException(429, f'More than {limit} requests in a minute with this token. Try again in {retry_after} s.',
                            headers={'Retry-After': str(retry_after), 'X-RateLimit-Limit': str(limit), 'X-RateLimit-Remaining': '0'})
    headers = {'authorization': authorization}
    if request.headers.get('content-type'):
        headers['content-type'] = request.headers['content-type']
    outgoing = httpx.Request(request.method, f'http://core.invalid/api/v1/{path}', params=request.query_params.multi_items(),
                             content=body, headers=headers)
    transport = request.app.state.native_transport

    def call():
        return transport.handle_request(outgoing)
    answer = await asyncio.to_thread(call)
    content = answer.read()
    limits = {'X-RateLimit-Limit': str(limit), 'X-RateLimit-Remaining': str(remaining)} if limit > 0 else {}
    return Response(content=content, status_code=answer.status_code, media_type=answer.headers.get('content-type', 'application/json'),
                    headers=limits)
