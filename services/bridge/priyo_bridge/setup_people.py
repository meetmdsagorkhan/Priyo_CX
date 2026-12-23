"""Setup — User management (Increment 26, GAP-MAP §16b).

Agents and roles are NATIVE-OWNED: Zammad 7.3.0 is authoritative for
identity and roles. Priyo does not fork that — the agent directory is a
read-through of the native users search (same route family as
``workspace.people``), and the role tree is a Priyo-side catalogue for
display and assignment whose enforcement stays native; creating or
changing a native role happens in native /manage, not here.

Teams, profiles and data-sharing rules are Priyo-built records.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import (
    create_named, get_named, get_singleton, list_kind, put_singleton,
    soft_delete, update_named,
)

router = APIRouter(prefix='/cx/desk/setup/people')

CHANNELS = ['email', 'phone', 'chat', 'web', 'whatsapp', 'messenger', 'instagram',
            'telegram', 'sms', 'facebook', 'portal', 'community']


class TeamPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default='', max_length=500)
    sources: list[str] = Field(default_factory=list, max_length=20)
    member_ids: list[int] = Field(default_factory=list, max_length=200)
    auto_assign: bool = False  # give tickets handed to the team to its members in turn (inbox_assignment)


class RolePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    parent_id: str = Field(default='', max_length=32)
    description: str = Field(default='', max_length=300)


class ProfilePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default='', max_length=300)
    based_on_role: str = Field(default='', max_length=80)
    permissions: dict = Field(default_factory=dict)


class DataSharingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    rule: str = Field(default='group_only', pattern='^(group_only|all_groups|team_only)$')
    applies_to: list[str] = Field(default_factory=list, max_length=20)
    active: bool = True


SEEDED_ROLES = [
    {'id': 'role-ceo', 'name': 'CEO', 'parent_id': '', 'description': 'Organisation head (built-in role).'},
    {'id': 'role-manager', 'name': 'Manager', 'parent_id': 'role-ceo', 'description': 'Support supervisor (built-in role).'},
    {'id': 'role-agent', 'name': 'Agent', 'parent_id': 'role-manager', 'description': 'Support agent (built-in role).'},
]


# --- Agents (native-owned read-through) -----------------------------------

@router.get('/agents')
def list_agents(request: Request, q: str = Query(min_length=2, max_length=100), user=Depends(identity)):
    """Agent directory straight from native Zammad users search.

    No create/deactivate/state change here: agent administration is
    native /manage. ``native_owned: true`` says so on every response.
    """
    response = user.client.get('/api/v1/users/search', params={
        'query': q, 'permissions[]': 'ticket.agent', 'per_page': 20, 'page': 1, 'expand': 'true'})
    if response.status_code != 200 or not isinstance(response.json(), list):
        raise HTTPException(503, 'Could not search the agent directory.')
    agents = []
    for row in response.json():
        if not row.get('active', True):
            continue
        agents.append({
            'id': row['id'],
            'name': ' '.join(filter(None, [row.get('firstname'), row.get('lastname')]))
                    or row.get('login', 'Agent'),
            'email': row.get('email', ''),
            'login': row.get('login', ''),
            'active': bool(row.get('active', True)),
            'roles': [r.get('name') for r in row.get('roles', []) if isinstance(r, dict)],
        })
    return {'items': agents, 'native_owned': True,
            'note': 'Agents are managed in Priyo Helpdesk (/manage). Priyo lists them read-only.'}


# --- Teams -----------------------------------------------------------------

@router.get('/team-assignment')
def get_team_assignment(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_team_assignment', group_id)
    return saved['data'] if saved else {'enabled': True}


class TeamAssignmentPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    enabled: bool = True


@router.put('/team-assignment', dependencies=[Depends(mutation)])
def put_team_assignment(payload: TeamAssignmentPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_team_assignment', payload.group_id, user,
                              {'enabled': payload.enabled}, 'setup.team_assignment_updated')
    return saved['data']


@router.get('/teams')
def list_teams(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_teams', group_id)}


@router.post('/teams', status_code=201, dependencies=[Depends(mutation)])
def create_team(payload: TeamPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    for source in payload.sources:
        if source not in CHANNELS:
            raise HTTPException(422, f'Unknown channel source: {source}.')
    if any(not isinstance(m, int) or m <= 0 for m in payload.member_ids):
        raise HTTPException(422, 'member_ids must be native agent ids.')
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_teams', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.team_created')


@router.put('/teams/{team_id}', dependencies=[Depends(mutation)])
def update_team(team_id: str, payload: TeamPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    for source in payload.sources:
        if source not in CHANNELS:
            raise HTTPException(422, f'Unknown channel source: {source}.')
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_teams', team_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.team_updated')


@router.post('/teams/{team_id}/delete', dependencies=[Depends(mutation)])
def delete_team(team_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_teams', team_id, group_id, user, 'setup.team_deleted')


# --- Roles (Priyo catalogue; enforcement stays native) ---------------------

@router.get('/roles')
def list_roles(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        stored = list_kind(db, 'setup_roles', group_id)
    stored_ids = {item['id'] for item in stored}
    items = stored + [r for r in SEEDED_ROLES if r['id'] not in stored_ids]
    return {'items': items, 'native_owned': True,
            'note': 'Role enforcement is Priyo Helpdesk. This catalogue is for display and '
                    'assignment; create or change a native role in /manage.'}


@router.post('/roles', status_code=201, dependencies=[Depends(mutation)])
def create_role(payload: RolePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        if payload.parent_id:
            parent = db.get(WorkspaceRecord, payload.parent_id)
            known = {r['id'] for r in SEEDED_ROLES}
            if parent is None and payload.parent_id not in known:
                raise HTTPException(422, 'Parent role does not exist.')
        return create_named(db, 'setup_roles', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.role_created')


@router.post('/roles/{role_id}/delete', dependencies=[Depends(mutation)])
def delete_role(role_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    if role_id in {r['id'] for r in SEEDED_ROLES}:
        raise HTTPException(409, 'Seeded roles cannot be deleted. Hide them with a profile instead.')
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_roles', role_id, group_id, user, 'setup.role_deleted')


# --- Profiles ---------------------------------------------------------------

@router.get('/profiles')
def list_profiles(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_profiles', group_id)}


@router.post('/profiles', status_code=201, dependencies=[Depends(mutation)])
def create_profile(payload: ProfilePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_permissions(payload.permissions)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_profiles', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.profile_created')


@router.put('/profiles/{profile_id}', dependencies=[Depends(mutation)])
def update_profile(profile_id: str, payload: ProfilePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_permissions(payload.permissions)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_profiles', profile_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.profile_updated')


@router.post('/profiles/{profile_id}/delete', dependencies=[Depends(mutation)])
def delete_profile(profile_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_profiles', profile_id, group_id, user, 'setup.profile_deleted')


def _check_permissions(permissions):
    allowed = {'none', 'read', 'write'}
    for module, level in (permissions or {}).items():
        if not isinstance(module, str) or level not in allowed:
            raise HTTPException(422, 'Permissions map module names to none, read or write.')


# --- Data sharing -----------------------------------------------------------

@router.get('/data-sharing')
def list_data_sharing(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_data_sharing', group_id)}


@router.post('/data-sharing', status_code=201, dependencies=[Depends(mutation)])
def create_data_sharing(payload: DataSharingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_data_sharing', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.data_sharing_created')


@router.put('/data-sharing/{rule_id}', dependencies=[Depends(mutation)])
def update_data_sharing(rule_id: str, payload: DataSharingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_data_sharing', rule_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.data_sharing_updated')


@router.post('/data-sharing/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_data_sharing(rule_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_data_sharing', rule_id, group_id, user, 'setup.data_sharing_deleted')
