"""Phase 1: the account calls of the Zammad API, answered by the local core.

Who is asking comes from the same place Zammad read it: the browser's
session cookie that native.py forwards, or a service token in the
Authorization header. Access rules follow Zammad's:

* agents read and search people; customers read only themselves;
* agents create and edit customers; only administrators create or edit
  staff, give staff roles or change department access, or delete people;
* without a session, only the public settings (signshow), self-sign-up
  (when an administrator opened it) and password reset are available.
"""
import json
import logging

import httpx
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import sessions as core_sessions
from .auth import AuthError, complete_reset, request_reset, set_password
from .directory import (DirectoryError, create_user, group_json, has_permission, organization_json, page_args,
                        permissions_of, role_rows, search_users, update_user, user_groups, user_json, user_role_ids,
                        users_json)
from .models import CoreGroup, CoreOrganization, CoreUser
from .reference import ARTICLE_TYPES, DEFAULT_SETTINGS, TICKET_STATES, setting
from .transport import handles, json_response


log = logging.getLogger('priyo.core')


class _Query:
    def __init__(self, params):
        self.params = params

    def get(self, key, default=None):
        return self.params.get(key, default)

    def getlist(self, key):
        return self.params.get_list(key)


def _context(request, app, db):
    session = None
    user, token_row = core_sessions.api_token(db, request.headers.get('authorization', ''))
    if user is None:
        user, session = core_sessions.session_actor(db, core_sessions.cookie_token(request.headers.get('cookie', '')))
    permissions = permissions_of(db, user.id) if user is not None else set()
    return SimpleNamespace(user=user, session=session, permissions=permissions, query=_Query(request.url.params),
                           body=_body(request), app=app, db=db,
                           token_scopes=list(token_row.scopes or []) if token_row is not None else None)


def _body(request):
    if not request.content:
        return {}
    try:
        return json.loads(request.content)
    except ValueError:
        return None


def endpoint(method, pattern, *, signed_in=True, agent=False, admin=False):
    """Register a handler with its access rule; DirectoryError/AuthError become Zammad-style JSON errors."""
    def register(fn):
        @handles(method, pattern)
        def handler(request, app):
            with app.state.sessions() as db:
                ctx = _context(request, app, db)
                if signed_in and ctx.user is None:
                    return json_response(401, {'error': 'authentication failed'})
                if agent and not has_permission(ctx.permissions, 'ticket.agent') and not has_permission(ctx.permissions, 'admin'):
                    return json_response(403, {'error': 'Not authorized'})
                if admin and not has_permission(ctx.permissions, 'admin.user'):
                    return json_response(403, {'error': 'Not authorized'})
                if ('ticket.viewer' in ctx.permissions and 'admin' not in ctx.permissions
                        and request.method not in ('GET', 'HEAD', 'OPTIONS')):
                    # Viewer is read-only even on the direct core API;
                    # editing your own profile name/phone stays allowed.
                    own_profile = (request.method == 'PUT' and ctx.user is not None
                                   and request.url.path.rstrip('/').endswith(f'/users/{ctx.user.id}'))
                    if not own_profile:
                        return json_response(403, {'error': 'The Viewer role is read-only.'})
                if not core_sessions.token_allows(ctx.token_scopes, request.method, admin=admin):
                    return json_response(403, {'error': 'This API token does not have the scope for that call. '
                                                       'Make a token with the scope it needs.'})
                if ctx.body is None:
                    return json_response(422, {'error': 'Invalid JSON'})
                try:
                    answer = fn(ctx, request.url.path)
                    db.commit()
                    if isinstance(answer, httpx.Response):
                        return answer  # raw bytes (attachment downloads)
                    status, body = answer
                except (DirectoryError, AuthError) as error:
                    db.rollback()
                    return json_response(error.status, {'error': error.message})
                except IntegrityError:
                    db.rollback()
                    return json_response(422, {'error': 'This change conflicts with existing records.'})
                except Exception:
                    # A bug must look like a server error to the caller (which then records the write as
                    # uncertain and never retries it), and nothing half-done may be saved.
                    db.rollback()
                    log.exception('core_handler_failed method=%s pattern=%s', method, pattern)
                    return json_response(500, {'error': 'The helpdesk core could not complete this request.'})
                return json_response(status, body)
        return fn
    return register


def _id(path):
    return int(path.rstrip('/').rsplit('/', 1)[1])


def _require_admin_scope(ctx):
    """A2-C-3: user/organization administration on an API token needs
    the admin scope. A read-and-write token acts for tickets, not for
    staff administration; session sign-ins (token_scopes None) keep
    their existing permission checks."""
    if ctx.token_scopes is not None and 'admin' not in ctx.token_scopes:
        raise DirectoryError(403, 'This API token does not have the admin scope needed to '
                                  'administer users. Make a token with the admin scope.')


def _me_json(ctx):
    user = ctx.user
    roles, groups = user_role_ids(ctx.db, [user.id]), user_groups(ctx.db, [user.id])
    return user_json(user, roles[user.id], groups[user.id], mfa_verified=ctx.session.mfa_verified if ctx.session else None)


@endpoint('GET', '/api/v1/users/me')
def me(ctx, path):
    return 200, _me_json(ctx)


@endpoint('GET', '/api/v1/signshow', signed_in=False)
def signshow(ctx, path):
    config = {key: setting(ctx.db, key) for key in DEFAULT_SETTINGS}
    body = {'config': config, 'assets': {
        'TicketArticleType': {str(i): {'id': i, 'name': name, 'active': True} for i, name in enumerate(ARTICLE_TYPES, 1)},
        'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in TICKET_STATES},
        'TicketState': {str(i): {'id': i, 'name': name, 'state_type_id': i, 'active': True} for i, name in TICKET_STATES},
    }}
    if ctx.user is not None:
        body['session'] = _me_json(ctx)
    return 200, body


@endpoint('GET', '/api/v1/roles')
def roles(ctx, path):
    return 200, [{'id': r.id, 'name': r.name, 'active': r.active, 'permissions': list(r.permissions),
                  'default_at_signup': r.default_at_signup} for r in sorted(role_rows(ctx.db).values(), key=lambda r: r.id)]


@endpoint('GET', '/api/v1/roles/{id}')
def role(ctx, path):
    found = role_rows(ctx.db).get(_id(path))
    if found is None:
        return 404, {'error': 'Not found'}
    return 200, {'id': found.id, 'name': found.name, 'active': found.active, 'permissions': list(found.permissions),
                 'default_at_signup': found.default_at_signup}


def _groups(ctx):
    page, per_page = page_args(ctx.query, default=100)
    rows = ctx.db.scalars(select(CoreGroup).order_by(CoreGroup.id).offset((page - 1) * per_page).limit(per_page))
    return 200, [group_json(g) for g in rows]


endpoint('GET', '/api/v1/groups')(lambda ctx, path: _groups(ctx))


@endpoint('GET', '/api/v1/groups/{id}')
def group(ctx, path):
    found = ctx.db.get(CoreGroup, _id(path))
    return (200, group_json(found)) if found is not None else (404, {'error': 'Not found'})


@endpoint('GET', '/api/v1/email_addresses/{id}', agent=True)
def email_address(ctx, path):
    # A department's sender address; its id is the department's id (see directory.group_json).
    found = ctx.db.get(CoreGroup, _id(path))
    if found is None or not found.email_address:
        return 404, {'error': 'Not found'}
    return 200, {'id': found.id, 'email': found.email_address, 'active': found.active}


def _visible_user(ctx, target):
    if has_permission(ctx.permissions, 'ticket.agent') or has_permission(ctx.permissions, 'admin'):
        return True
    if target.id == ctx.user.id:
        return True
    if target.organization_id and target.organization_id == ctx.user.organization_id:
        org = ctx.db.get(CoreOrganization, target.organization_id)
        return bool(org and org.shared)
    return False


@endpoint('GET', '/api/v1/users/{id}')
def get_user(ctx, path):
    target = ctx.db.get(CoreUser, _id(path))
    if target is None:
        return 404, {'error': 'Not found'}
    if not _visible_user(ctx, target):
        return 403, {'error': 'Not authorized'}
    return 200, users_json(ctx.db, [target])[0]


@endpoint('GET', '/api/v1/users/search', agent=True)
def users_search(ctx, path):
    return 200, search_users(ctx.db, ctx.query)


def _list_users(ctx):
    return 200, search_users(ctx.db, ctx.query)


endpoint('GET', '/api/v1/users', agent=True)(lambda ctx, path: _list_users(ctx))


@endpoint('POST', '/api/v1/users', signed_in=False)
def post_user(ctx, path):
    data = ctx.body
    if ctx.user is None:
        # Public self-registration, only when an administrator opened it.
        if not setting(ctx.db, 'user_create_account'):
            return 403, {'error': 'Registration is closed.'}
        if not isinstance(data.get('email'), str) or '@' not in data['email']:
            raise DirectoryError(422, 'An email address is needed to register.')
        signup = [r.id for r in role_rows(ctx.db).values() if r.active and r.default_at_signup]
        user = create_user(ctx.db, {k: data.get(k) for k in ('email', 'firstname', 'lastname') if k in data}, set(), signup_roles=signup)
        set_password(ctx.db, user, data.get('password') or '')
        return 201, users_json(ctx.db, [user])[0]
    if not (has_permission(ctx.permissions, 'ticket.agent') or has_permission(ctx.permissions, 'admin.user')):
        return 403, {'error': 'Not authorized'}
    _require_admin_scope(ctx)  # creating a user is administration (A2-C-3)
    password = data.pop('password', None) if isinstance(data, dict) else None
    user = create_user(ctx.db, data, ctx.permissions)
    if password:
        if not has_permission(ctx.permissions, 'admin.user'):
            raise DirectoryError(403, 'Only an administrator can set a password for someone else.')
        set_password(ctx.db, user, password)
    return 201, users_json(ctx.db, [user])[0]


@endpoint('PUT', '/api/v1/users/{id}')
def put_user(ctx, path):
    target = ctx.db.get(CoreUser, _id(path))
    if target is None:
        return 404, {'error': 'Not found'}
    own = target.id == ctx.user.id
    staff = has_permission(ctx.permissions, 'ticket.agent') or has_permission(ctx.permissions, 'admin.user')
    if not staff and not own:
        return 403, {'error': 'Not authorized'}
    data = dict(ctx.body)
    if 'password' in data:
        return 422, {'error': 'Change passwords with the password page, not a profile edit.'}
    profile_fields = ('firstname', 'lastname', 'phone', 'mobile', 'preferences')
    if own and set(data) <= set(profile_fields):
        # Everyone may edit their own name, phone and timezone, never their own roles, access or status.
        update_user(ctx.db, target, data, {'admin.user'})
    elif own and not has_permission(ctx.permissions, 'admin.user'):
        data = {k: v for k, v in data.items() if k in profile_fields}
        update_user(ctx.db, target, data, {'admin.user'})
    else:
        # Editing someone else — deactivating them, changing roles or
        # department access included — is administration (A2-C-3), as
        # is changing your own roles/status through a token.
        _require_admin_scope(ctx)
        update_user(ctx.db, target, data, ctx.permissions)
    return 200, users_json(ctx.db, [target])[0]


@endpoint('DELETE', '/api/v1/users/{id}', admin=True)
def delete_user(ctx, path):
    target = ctx.db.get(CoreUser, _id(path))
    if target is None:
        return 404, {'error': 'Not found'}
    if target.id == ctx.user.id or target.id == 1:
        return 422, {'error': 'This account cannot be deleted.'}
    ctx.db.delete(target)
    ctx.db.flush()  # a person with tickets fails here (IntegrityError -> 422)
    return 200, {}


@endpoint('POST', '/api/v1/users/password_reset', signed_in=False)
def password_reset(ctx, path):
    data = ctx.body
    if data.get('token'):
        complete_reset(ctx.db, str(data['token']), str(data.get('password') or ''))
        return 200, {'message': 'ok'}
    request_reset(ctx.db, str(data.get('username') or ''), ctx.app.state.config.public_origin)
    return 200, {'message': 'ok'}


@endpoint('GET', '/api/v1/organizations/{id}', agent=True)
def organization(ctx, path):
    org = ctx.db.get(CoreOrganization, _id(path))
    if org is None:
        return 404, {'error': 'Not found'}
    members = list(ctx.db.scalars(select(CoreUser.id).where(CoreUser.organization_id == org.id).order_by(CoreUser.id).limit(1000)))
    return 200, {**organization_json(org), 'member_ids': members}


@endpoint('GET', '/api/v1/organizations/search', agent=True)
def organization_search(ctx, path):
    page, per_page = page_args(ctx.query, default=20)
    statement = select(CoreOrganization)
    for word in (ctx.query.get('query') or '').split()[:8]:
        from ..like_escape import like_contains
        statement = statement.where(func.lower(CoreOrganization.name).like(
            like_contains(word.casefold()), escape='\\'))
    rows = ctx.db.scalars(statement.order_by(CoreOrganization.name).offset((page - 1) * per_page).limit(per_page))
    return 200, [organization_json(org) for org in rows]


@endpoint('POST', '/api/v1/organizations', agent=True)
def create_organization(ctx, path):
    _require_admin_scope(ctx)  # directory administration, like user create (A2-C-3)
    name = ctx.body.get('name')
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
        return 422, {'error': 'Give the organization a name.'}
    if ctx.db.scalar(select(CoreOrganization.id).where(func.lower(CoreOrganization.name) == name.strip().casefold())):
        return 422, {'error': 'An organization with this name already exists.'}
    org = CoreOrganization(name=name.strip(), active=ctx.body.get('active', True) is not False,
                           shared=ctx.body.get('shared') is True)
    ctx.db.add(org)
    ctx.db.flush()
    return 201, organization_json(org)
