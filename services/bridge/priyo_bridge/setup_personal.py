"""Setup — Personalization (Increment 26, GAP-MAP §16l).

The agent's own profile, information and workstation defaults.

Seam with inc-17 (top bar + preferences): inc-17 owns appearance
(theme/font) and the top-bar preferences surface. This module owns the
agent's own contact information and workstation LAYOUT defaults
(default queue, list density, inspector tab, ticket columns). The
``theme`` field stored here is a layout-level preference record that
inc-17's appearance page reads; this page does not render a theme
picker of its own.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import get_singleton, put_singleton
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/setup/personal')

TICKET_COLUMNS = {'number', 'subject', 'customer', 'status', 'priority', 'owner',
                  'created', 'updated', 'channel', 'sla', 'tags'}


class MyInformationPayload(StrictModel):
    display_name: str = Field(default='', max_length=120)
    job_title: str = Field(default='', max_length=80)
    phone: str = Field(default='', max_length=40)
    location: str = Field(default='', max_length=120)
    bio: str = Field(default='', max_length=500)
    avatar_url: str = Field(default='', max_length=500)


class WorkstationPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    # GET returns agent_id; accepting it back (and ignoring it — the
    # session decides whose workstation this is) makes the round-trip
    # work instead of 422 "Agent id: Extra inputs are not permitted".
    agent_id: int | None = Field(default=None, strict=True)
    default_queue: str = Field(default='my_tickets', pattern='^(my_tickets|unassigned|all|mentions)$')
    default_group_id: int = Field(default=0, ge=0, strict=True)
    list_density: str = Field(default='comfortable', pattern='^(comfortable|compact)$')
    inspector_default_tab: str = Field(default='details', pattern='^(details|activity|time|links)$')
    ticket_columns: list[str] = Field(default_factory=list, max_length=11)
    theme: str = Field(default='system', pattern='^(system|light|dark)$')


@router.get('/my-profile')
def my_profile(request: Request, user=Depends(identity)):
    """The signed-in agent, from the native session, plus stored overrides."""
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_my_information', 0, suffix=str(user.id))
    info = saved['data'] if saved else {}
    return {'id': user.id, 'name': user.name, 'manager': user.manager,
            'timezone': user.timezone, 'groups': user.groups,
            'display_name': info.get('display_name') or user.name,
            'job_title': info.get('job_title', ''),
            'phone': info.get('phone', ''), 'location': info.get('location', ''),
            'bio': info.get('bio', ''), 'avatar_url': info.get('avatar_url', '')}


@router.get('/my-information')
def get_my_information(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_my_information', 0, suffix=str(user.id))
    return saved['data'] if saved else {
        'display_name': '', 'job_title': '', 'phone': '',
        'location': '', 'bio': '', 'avatar_url': ''}


@router.put('/my-information', dependencies=[Depends(mutation)])
def put_my_information(payload: MyInformationPayload, request: Request, user=Depends(identity)):
    if payload.avatar_url and not payload.avatar_url.startswith(('https://', '/')):
        raise HTTPException(422, 'Avatar must be an https:// URL or a site-relative path.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_my_information', 0, user,
                              payload.model_dump(), 'setup.my_information_updated',
                              suffix=str(user.id))
    return saved['data']


@router.get('/workstation')
def get_workstation(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_workstation', group_id, suffix=str(user.id))
    if saved:
        data = dict(saved['data'])
        data['agent_id'] = user.id
        return data
    return {'agent_id': user.id, 'default_queue': 'my_tickets', 'default_group_id': 0,
            'list_density': 'comfortable', 'inspector_default_tab': 'details',
            'ticket_columns': ['number', 'subject', 'customer', 'status', 'priority', 'owner'],
            'theme': 'system'}


@router.put('/workstation', dependencies=[Depends(mutation)])
def put_workstation(payload: WorkstationPayload, request: Request, user=Depends(identity)):
    """Per-agent workstation defaults. Stored under the agent's id, so
    one agent's layout never overwrites another's."""
    user.group(payload.group_id)
    if not payload.ticket_columns:
        raise HTTPException(422, 'Choose at least one ticket column.')
    for column in payload.ticket_columns:
        if column not in TICKET_COLUMNS:
            raise HTTPException(422, f'Unknown ticket column: {column}.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_workstation', payload.group_id, user,
                              {**payload.model_dump(exclude={'group_id', 'agent_id'}), 'agent_id': user.id},
                              'setup.workstation_updated', suffix=str(user.id))
    return saved['data']
