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

    def group(self, group_id, write=False):
        rights = self.groups.get(group_id, [])
        allowed = {'full', 'change'} if write else {'full', 'change', 'read'}
        if not allowed.intersection(rights):
            raise HTTPException(403, 'You do not have access to this support group.')

    def ticket(self, ticket_id):
        if ticket_id not in self.tickets:
            response = self.client.get(f'/api/v1/tickets/{ticket_id}')
            if response.status_code in (401, 403, 404):
                raise HTTPException(403, 'You do not have access to the linked ticket.')
            if response.status_code != 200:
                raise HTTPException(503, 'Could not verify ticket access. Try again.')
            self.tickets[ticket_id] = response.json()
        return self.tickets[ticket_id]


def identity(request: Request):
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
            if not user.get('active') or not isinstance(user.get('id'), int):
                raise HTTPException(403, 'Your account is not active.')
            permissions, role_ids = set(), user.get('role_ids', [])
            if len(role_ids) > 64:
                raise HTTPException(403, 'Account role configuration needs administrator review.')
            for role_id in role_ids:
                if not isinstance(role_id, int) or role_id <= 0:
                    raise HTTPException(403, 'Invalid account role.')
                role = client.get(f'/api/v1/roles/{role_id}', params={'expand': 'true'})
                if role.status_code != 200:
                    raise HTTPException(503, 'Could not verify account permissions.')
                role = role.json()
                if role.get('active'):
                    permissions.update(p for p in role.get('permissions', []) if isinstance(p, str))
            manager = bool({'admin', 'admin.role'}.intersection(permissions) or set(role_ids).intersection(config.manager_role_ids))
            if 'ticket.agent' not in permissions:
                raise HTTPException(403, 'This workspace is for support staff. Use the customer portal for your requests.')
            groups = {int(key): value for key, value in user.get('group_ids', {}).items() if str(key).isdigit() and isinstance(value, list)}
            zone = user.get('preferences', {}).get('timezone', config.organization_timezone)
            try:
                from zoneinfo import ZoneInfo
                ZoneInfo(zone)
            except (KeyError, ValueError, TypeError):
                zone = config.organization_timezone
            yield Identity(permissions=permissions, timezone=zone, supervisor_role_ids=config.manager_role_ids, id=user['id'], name=' '.join(filter(None, [user.get('firstname'), user.get('lastname')])) or user.get('login', 'Agent'), manager=manager, groups=groups, client=client)
    except httpx.HTTPError:
        raise HTTPException(503, 'Could not verify your support session. Try again shortly.') from None
    except (ValueError, KeyError, TypeError):
        raise HTTPException(503, 'The support service returned an invalid authorization response.') from None


def manager(user=Depends(identity)):
    if not user.manager:
        raise HTTPException(403, 'A supervisor must perform this action.')
    return user


def mutation(request: Request):
    if request.headers.get('origin') != request.app.state.config.public_origin or request.headers.get('x-priyo-request') != '1':
        raise HTTPException(403, 'Refresh the workspace and try again from its configured address.')
    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
        raise HTTPException(415, 'Send application/json.')
