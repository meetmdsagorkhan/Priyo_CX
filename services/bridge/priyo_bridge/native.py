"""Request-scoped Zammad session authorization. No shared agent/service token."""
from dataclasses import dataclass, field
import httpx
from fastapi import Depends, HTTPException, Request


@dataclass
class Identity:
    id: int
    name: str
    manager: bool
    groups: dict[int, list[str]]
    client: httpx.Client
    timezone: str = 'Asia/Dhaka'
    supervisor_role_ids: list[int] = field(default_factory=list)
    tickets: dict = field(default_factory=dict)
    permissions: set[str] = field(default_factory=set)
    # MFA verification state as reported by the native session, if
    # Zammad reports it at all. None means "unknown, not verified" —
    # never treat it as verified. Phase 7 (ZD-042) enforcement point
    # for sensitive admin actions; see admin_security.require_mfa.
    mfa_verified: bool | None = None
    # Non-human actor label for background automation (M1/M2). None
    # for a real agent session. When set (e.g.
    # 'system:webhook-router'), workspace.audit() records it in the
    # audit detail so automated actions are never attributed to a
    # real agent. The numeric id is still the native service user's
    # id; the label is the human-readable actor.
    actor: str | None = None

    def group(self, group_id, write=False):
        rights = self.groups.get(group_id, [])
        allowed = {'full', 'change'} if write else {'full', 'change', 'read'}
        if not allowed.intersection(rights):
            raise HTTPException(403, 'You do not have access to this support group.')

    def fresh_ticket(self, ticket_id):
        """Re-read a ticket from Zammad, bypassing the request cache.

        Increment 1: the cached read in ``ticket()`` cannot see a
        change that landed after the first read in this request.
        Use this immediately before a write and after a write.
        """
        self.tickets.pop((ticket_id, False), None)
        self.tickets.pop((ticket_id, True), None)
        return self.ticket(ticket_id, expand=True)

    def ticket(self, ticket_id, *, expand=False):
        key = (ticket_id, expand)
        if key not in self.tickets:
            response = self.client.get(f'/api/v1/tickets/{ticket_id}', params={'expand':'true'} if expand else None)
            if response.status_code in (401, 403, 404):
                raise HTTPException(403, 'You do not have access to the linked ticket.')
            if response.status_code != 200:
                raise HTTPException(503, 'Could not verify ticket access. Try again.')
            self.tickets[key] = response.json()
        return self.tickets[key]


def build_identity(client, user, config, permission, *, actor=None):
    """Resolve roles/groups for an already-authenticated native user
    and build its Identity.

    Shared by the per-user cookie session (``_session_identity``) and
    the dedicated service user (``service_identity``): the permission
    gate, the manager flag, group rights, timezone, display name and
    MFA state resolve identically either way, so a background action
    is authorised exactly like an agent action. ``actor`` is the
    non-human actor label for a service identity, or None for a real
    agent. Raises the same HTTPExceptions the session path raised.
    """
    permissions, role_ids = set(), user.get('role_ids', [])
    if not isinstance(role_ids, list) or len(role_ids) > 64:
        raise HTTPException(403, 'Account role configuration needs administrator review.')
    permission_assets = None
    for role_id in role_ids:
        if type(role_id) is not int or role_id <= 0:
            raise HTTPException(403, 'Invalid account role.')
        role = client.get(f'/api/v1/roles/{role_id}', params={'expand': 'true'})
        if role.status_code != 200:
            raise HTTPException(503, 'Could not verify account permissions.')
        role = role.json()
        if not isinstance(role, dict) or type(role.get('active')) is not bool:
            raise HTTPException(503, 'Could not verify account permissions.')
        names = role.get('permissions')
        if names is None:
            # Native customer field scoping returns permission IDs even
            # with expand=true. Resolve only those IDs against current
            # authenticated session assets, never a hard-coded seed ID.
            ids = role.get('permission_ids')
            if not isinstance(ids, list) or len(ids) > 2048 or any(type(value) is not int or value <= 0 for value in ids):
                raise HTTPException(503, 'Could not verify account permissions.')
            if permission_assets is None:
                session = client.get('/api/v1/signshow')
                if session.status_code != 200:
                    raise HTTPException(503, 'Could not verify account permissions.')
                session = session.json()
                if not isinstance(session, dict) or not isinstance(session.get('session'), dict) or type(session['session'].get('id')) is not int or session['session']['id'] != user['id']:
                    raise HTTPException(503, 'Could not verify the current account.')
                assets = session.get('assets')
                permission_assets = assets.get('Permission') if isinstance(assets, dict) else None
                if not isinstance(permission_assets, dict):
                    raise HTTPException(503, 'Could not verify account permissions.')
            names = []
            for value in ids:
                item = permission_assets.get(str(value))
                if not isinstance(item, dict) or type(item.get('id')) is not int or item['id'] != value or type(item.get('active')) is not bool or not isinstance(item.get('name'), str):
                    raise HTTPException(503, 'Could not verify account permissions.')
                if item['active']:
                    names.append(item['name'])
        if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
            raise HTTPException(503, 'Could not verify account permissions.')
        if role['active']:
            permissions.update(names)
    manager = bool({'admin', 'admin.role'}.intersection(permissions) or set(role_ids).intersection(config.manager_role_ids))
    if permission not in permissions:
        raise HTTPException(403, 'This workspace is for support staff. Use the customer portal for your requests.' if permission == 'ticket.agent' else 'A customer account is required for personal support requests.')
    native_groups = user.get('group_ids', {})
    preferences = user.get('preferences', {})
    if not isinstance(native_groups, dict) or not isinstance(preferences, dict):
        raise HTTPException(503, 'The support service returned invalid account metadata.')
    groups = {int(key): value for key, value in native_groups.items() if str(key).isdigit() and int(key) > 0 and isinstance(value, list) and all(isinstance(right, str) for right in value)}
    zone = preferences.get('timezone', config.organization_timezone)
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(zone)
    except (KeyError, ValueError, TypeError):
        zone = config.organization_timezone
    name = ' '.join(part for part in (user.get('firstname'), user.get('lastname')) if isinstance(part, str) and part)
    login = user.get('login')
    mfa_verified = user.get('mfa_verified')
    if not isinstance(mfa_verified, bool):
        mfa_verified = None
    return Identity(permissions=permissions, timezone=zone, supervisor_role_ids=config.manager_role_ids, id=user['id'], name=name or (login if isinstance(login, str) and login else 'Account'), manager=manager, groups=groups, client=client, mfa_verified=mfa_verified, actor=actor)


def _session_identity(request: Request, permission: str):
    config = request.app.state.config
    cookies = request.headers.get('cookie', '')
    if not cookies:
        raise HTTPException(401, 'Sign in to your Priyo CX account first.')
    try:
        with httpx.Client(base_url=config.zammad_url, headers={'Cookie': cookies, 'Accept': 'application/json', 'User-Agent': request.headers.get('user-agent', 'Priyo CX workspace')[:512]}, timeout=httpx.Timeout(45, connect=5), follow_redirects=False, trust_env=False, transport=getattr(request.app.state, 'native_transport', None)) as client:
            response = client.get('/api/v1/users/me')
            if response.status_code in (401, 403, 302):
                raise HTTPException(401, 'Your session has expired. Sign in again.')
            if response.status_code != 200:
                raise HTTPException(503, 'The support service is unavailable. Try again shortly.')
            # Native writes retain the session CSRF token supplied by Zammad.
            if response.headers.get('csrf-token'):
                client.headers['X-CSRF-Token'] = response.headers['csrf-token']
            user = response.json()
            if not isinstance(user, dict) or user.get('active') is not True or type(user.get('id')) is not int or user['id'] <= 0:
                raise HTTPException(403, 'Your account is not active.')
            yield build_identity(client, user, config, permission)
    except httpx.HTTPError:
        raise HTTPException(503, 'Could not verify your support session. Try again shortly.') from None
    except (ValueError, KeyError, TypeError):
        raise HTTPException(503, 'The support service returned an invalid authorization response.') from None


def identity(request: Request):
    # A fixed server-side permission; no query/body field can change the gate.
    yield from _session_identity(request, 'ticket.agent')


def customer_identity(request: Request):
    yield from _session_identity(request, 'ticket.customer')


def manager(user=Depends(identity)):
    if not user.manager:
        raise HTTPException(403, 'A supervisor must perform this action.')
    return user


def mutation(request: Request):
    config = request.app.state.config
    origin = request.headers.get('origin', '')
    if config.preview:
        # Preview/review deployments (Vercel) get a fresh URL per
        # deployment, so a fixed public_origin cannot be the CSRF
        # check there. Accept an Origin that is the request's own
        # host (same-origin), or the configured public_origin.
        # Preview holds only synthetic data, no real Zammad and no
        # customer data, so the risk of accepting a same-origin
        # write is confined to the sample workspace.
        from urllib.parse import urlsplit
        host = request.headers.get('host', '')
        parsed = urlsplit(origin) if origin else None
        same_origin = bool(parsed and parsed.scheme in ('http', 'https') and parsed.netloc == host)
        if origin != config.public_origin and not same_origin:
            raise HTTPException(403, 'Refresh the workspace and try again from its configured address.')
    elif origin != config.public_origin:
        raise HTTPException(403, 'Refresh the workspace and try again from its configured address.')
    if request.headers.get('x-priyo-request') != '1':
        raise HTTPException(403, 'Refresh the workspace and try again from its configured address.')
    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
        raise HTTPException(415, 'Send application/json.')
