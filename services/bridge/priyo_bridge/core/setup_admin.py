"""Setup › Helpdesk for the local core: staff, departments, saved replies and core switches.

Zammad's admin screens did this before; with the local core it happens here.
Administrators only, and only when BRIDGE_CORE_BACKEND=local (404 otherwise).

Inviting a person creates the account with no password and returns a
one-time set-password link (48 hours). The same link is queued as an email;
it is also shown once to the inviting administrator, so an agent can be
onboarded before email is set up.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from ..db import utcnow
from ..native import mutation
from . import sessions as core_sessions
from .auth import _local, _signed_in, issue_reset
from .directory import has_permission, permissions_of
from .models import CoreCredential, CoreGroup, CoreGroupMember, CoreSetting, CoreTextModule, CoreUser, CoreUserRole
from .reference import ROLE_ADMIN, ROLE_AGENT, ROLE_CUSTOMER, SYSTEM_USER_ID

router = APIRouter(prefix='/cx/core')

EMAIL = r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}$'
Access = Literal['read', 'change', 'full']
# The switches an administrator may change here, with their meaning for the Setup screen.
SWITCHES = {
    'email_ack_new_ticket': 'Send “we received your request” to customers who open a ticket by email',
    'email_notify_owner': 'Email an agent when someone else assigns them a ticket',
    'customer_ticket_create': 'Customers can open new requests in the portal',
    'user_create_account': 'Customers can create their own portal account',
    'user_lost_password': 'People can reset a forgotten password by email',
}


class Staff(BaseModel):
    model_config = {'extra': 'forbid'}
    email: str = Field(pattern=EMAIL, max_length=254)
    firstname: str = Field(min_length=1, max_length=100)
    lastname: str = Field(default='', max_length=100)
    admin: bool = False
    agent: bool = True
    departments: dict[str, Access] = Field(default_factory=dict, max_length=200)


class StaffChange(BaseModel):
    model_config = {'extra': 'forbid'}
    firstname: str | None = Field(default=None, min_length=1, max_length=100)
    lastname: str | None = Field(default=None, max_length=100)
    admin: bool | None = None
    agent: bool | None = None
    active: bool | None = None
    departments: dict[str, Access] | None = Field(default=None, max_length=200)


class Department(BaseModel):
    model_config = {'extra': 'forbid'}
    name: str = Field(min_length=1, max_length=160)
    active: bool = True


class Reply(BaseModel):
    model_config = {'extra': 'forbid'}
    name: str = Field(min_length=1, max_length=250)
    keywords: str = Field(default='', max_length=500)
    content: str = Field(min_length=1, max_length=20000)
    active: bool = True
    group_ids: list[int] = Field(default_factory=list, max_length=200)


def _admin(request: Request, db):
    _local(request)
    user, _ = _signed_in(request, db)
    if not has_permission(permissions_of(db, user.id), 'admin'):
        raise HTTPException(403, 'Only administrators change this.')
    return user


def _roles(db, user_id):
    return set(db.scalars(select(CoreUserRole.role_id).where(CoreUserRole.user_id == user_id)))


def _staff_json(db, user):
    roles = _roles(db, user.id)
    credential = db.get(CoreCredential, user.id)
    locked = credential is not None and credential.locked_until is not None and core_sessions._aware(credential.locked_until) > utcnow()
    return {'id': user.id, 'email': user.email, 'firstname': user.firstname, 'lastname': user.lastname, 'active': user.active,
            'admin': ROLE_ADMIN in roles, 'agent': ROLE_AGENT in roles,
            'departments': {str(m.group_id): m.access for m in db.scalars(select(CoreGroupMember).where(CoreGroupMember.user_id == user.id))},
            'password_set': bool(credential and credential.password_hash), 'two_step': bool(credential and credential.mfa_enabled),
            'locked': locked}


def _set_roles(db, user, admin, agent):
    wanted = ({ROLE_ADMIN} if admin else set()) | ({ROLE_AGENT} if agent else set())
    if not wanted:
        raise HTTPException(422, 'A staff member is an agent, an administrator or both.')
    db.execute(delete(CoreUserRole).where(CoreUserRole.user_id == user.id, CoreUserRole.role_id.in_([ROLE_ADMIN, ROLE_AGENT, ROLE_CUSTOMER])))
    for role in wanted:
        db.add(CoreUserRole(user_id=user.id, role_id=role))


def _set_departments(db, user, departments):
    groups = {g.id for g in db.scalars(select(CoreGroup))}
    wanted = {}
    for key, access in departments.items():
        if not key.isdigit() or int(key) not in groups:
            raise HTTPException(422, 'Unknown department.')
        wanted[int(key)] = access
    db.execute(delete(CoreGroupMember).where(CoreGroupMember.user_id == user.id))
    for group_id, access in wanted.items():
        db.add(CoreGroupMember(group_id=group_id, user_id=user.id, access=access))


from .service_account import SERVICE_EMAIL as _SERVICE_EMAIL  # noqa: E402


def _service(user):
    return user.email == _SERVICE_EMAIL


def _admins_left(db, excluding):
    return db.scalar(select(func.count()).select_from(CoreUserRole).join(CoreUser, CoreUser.id == CoreUserRole.user_id)
                     .where(CoreUserRole.role_id == ROLE_ADMIN, CoreUser.active.is_(True), CoreUser.id != excluding,
                            or_(CoreUser.email.is_(None), CoreUser.email != _SERVICE_EMAIL)))


def _link(request, token):
    return f'{request.app.state.config.public_origin}/priyo/workspace/#reset={token}'


@router.get('/staff')
def staff(request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        ids = set(db.scalars(select(CoreUserRole.user_id).where(CoreUserRole.role_id.in_([ROLE_ADMIN, ROLE_AGENT]))))
        from .service_account import SERVICE_EMAIL
        users = db.scalars(select(CoreUser).where(CoreUser.id.in_(ids or {-1}), CoreUser.id != SYSTEM_USER_ID,
                                                  CoreUser.email != SERVICE_EMAIL).order_by(CoreUser.id))
        return {'items': [_staff_json(db, u) for u in users],
                'departments': [{'id': g.id, 'name': g.name, 'active': g.active, 'email_address': g.email_address}
                                for g in db.scalars(select(CoreGroup).order_by(CoreGroup.id))]}


@router.post('/staff', status_code=201, dependencies=[Depends(mutation)])
def invite(body: Staff, request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        email = body.email.strip().lower()
        user = db.scalar(select(CoreUser).where(func.lower(CoreUser.email) == email))
        if user is not None:
            if _roles(db, user.id) & {ROLE_ADMIN, ROLE_AGENT}:
                raise HTTPException(409, 'This person is already on the staff list.')
            # A customer becoming staff keeps their account; they choose a new password through the link.
        else:
            user = CoreUser(email=email, firstname=body.firstname.strip(), lastname=body.lastname.strip(), active=True, extra={})
            db.add(user)
            db.flush()
        user.firstname, user.lastname, user.active = body.firstname.strip(), body.lastname.strip(), True
        _set_roles(db, user, body.admin, body.agent)
        _set_departments(db, user, body.departments)
        token = issue_reset(db, user, request.app.state.config.public_origin, purpose='invite')
        db.commit()
        return {'staff': _staff_json(db, user), 'link': _link(request, token)}


@router.put('/staff/{user_id}', dependencies=[Depends(mutation)])
def change(user_id: int, body: StaffChange, request: Request):
    with request.app.state.sessions() as db:
        actor = _admin(request, db)
        user = db.get(CoreUser, user_id)
        if user is None or user.id == SYSTEM_USER_ID or _service(user) or not _roles(db, user.id) & {ROLE_ADMIN, ROLE_AGENT}:
            raise HTTPException(404, 'Not found')
        roles = _roles(db, user.id)
        admin = ROLE_ADMIN in roles if body.admin is None else body.admin
        agent = ROLE_AGENT in roles if body.agent is None else body.agent
        active = user.active if body.active is None else body.active
        if (not admin or not active) and ROLE_ADMIN in roles and not _admins_left(db, user.id):
            raise HTTPException(409, 'Keep at least one active administrator.')
        if user.id == actor.id and (not admin or not active):
            raise HTTPException(409, 'You cannot remove your own administrator access.')
        if body.firstname is not None:
            user.firstname = body.firstname.strip()
        if body.lastname is not None:
            user.lastname = body.lastname.strip()
        _set_roles(db, user, admin, agent)
        if body.departments is not None:
            _set_departments(db, user, body.departments)
        if not active and user.active:
            core_sessions.end_all_sessions(db, user.id)  # a deactivated person is signed out everywhere
        user.active = active
        db.commit()
        return _staff_json(db, user)


@router.post('/staff/{user_id}/invite', dependencies=[Depends(mutation)])
def reinvite(user_id: int, request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        user = db.get(CoreUser, user_id)
        if user is None or not user.active or _service(user) or not _roles(db, user.id) & {ROLE_ADMIN, ROLE_AGENT}:
            raise HTTPException(404, 'Not found')
        token = issue_reset(db, user, request.app.state.config.public_origin, purpose='invite')
        db.commit()
        return {'link': _link(request, token)}


@router.post('/customers/{user_id}/portal-link', dependencies=[Depends(mutation)])
def customer_portal_link(user_id: int, request: Request):
    """One-time link for a customer to choose a password and use the customer portal (administrators only).

    Needed while no mailbox can send password emails: support creates the link and gives it to the customer.
    Staff accounts are refused here; they get their links from the staff list.
    """
    with request.app.state.sessions() as db:
        _admin(request, db)
        user = db.get(CoreUser, user_id)
        if user is None or not user.active or _service(user) or user.id == SYSTEM_USER_ID:
            raise HTTPException(404, 'Not found')
        roles = _roles(db, user.id)
        if roles & {ROLE_ADMIN, ROLE_AGENT}:
            raise HTTPException(409, 'This is a staff account. Use the staff list in Setup for its link.')
        if not (user.email or '').strip():
            raise HTTPException(422, 'Add an email address to this customer first: they sign in with it.')
        if ROLE_CUSTOMER not in roles:
            db.add(CoreUserRole(user_id=user.id, role_id=ROLE_CUSTOMER))
        token = issue_reset(db, user, request.app.state.config.public_origin, purpose='invite')
        db.commit()
        return {'link': _link(request, token), 'email': user.email}


@router.post('/staff/{user_id}/unlock', dependencies=[Depends(mutation)])
def unlock(user_id: int, request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        credential = db.get(CoreCredential, user_id)
        if credential is not None:
            credential.failed_logins, credential.locked_until = 0, None
        db.commit()
        return {'unlocked': True}


@router.post('/departments', status_code=201, dependencies=[Depends(mutation)])
def add_department(body: Department, request: Request):
    with request.app.state.sessions() as db:
        actor = _admin(request, db)
        if db.scalar(select(CoreGroup.id).where(func.lower(CoreGroup.name) == body.name.strip().lower())) is not None:
            raise HTTPException(409, 'A department with this name exists.')
        group = CoreGroup(name=body.name.strip(), active=body.active, email_address='')
        db.add(group)
        db.flush()
        if has_permission(permissions_of(db, actor.id), 'ticket.agent'):
            db.add(CoreGroupMember(group_id=group.id, user_id=actor.id, access='full'))
        db.commit()
        return {'id': group.id, 'name': group.name, 'active': group.active, 'email_address': group.email_address}


@router.put('/departments/{group_id}', dependencies=[Depends(mutation)])
def change_department(group_id: int, body: Department, request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        group = db.get(CoreGroup, group_id)
        if group is None:
            raise HTTPException(404, 'Not found')
        clash = db.scalar(select(CoreGroup.id).where(func.lower(CoreGroup.name) == body.name.strip().lower(), CoreGroup.id != group_id))
        if clash is not None:
            raise HTTPException(409, 'A department with this name exists.')
        group.name, group.active = body.name.strip(), body.active
        db.commit()
        return {'id': group.id, 'name': group.name, 'active': group.active, 'email_address': group.email_address}


def _reply_json(row):
    return {'id': row.id, 'name': row.name, 'keywords': row.keywords, 'content': row.content, 'active': row.active,
            'group_ids': list(row.group_ids or [])}


@router.get('/replies')
def replies(request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        return {'items': [_reply_json(r) for r in db.scalars(select(CoreTextModule).order_by(CoreTextModule.name, CoreTextModule.id))]}


def _save_reply(request, reply_id, body):
    with request.app.state.sessions() as db:
        _admin(request, db)
        groups = {g for g in db.scalars(select(CoreGroup.id))}
        if any(g not in groups for g in body.group_ids):
            raise HTTPException(422, 'Unknown department.')
        row = db.get(CoreTextModule, reply_id) if reply_id else CoreTextModule()
        if row is None:
            raise HTTPException(404, 'Not found')
        row.name, row.keywords, row.content, row.active = body.name.strip(), body.keywords.strip(), body.content, body.active
        row.group_ids, row.updated_at = sorted(set(body.group_ids)), utcnow()
        db.add(row)
        db.commit()
        return _reply_json(row)


@router.post('/replies', status_code=201, dependencies=[Depends(mutation)])
def add_reply(body: Reply, request: Request):
    return _save_reply(request, None, body)


@router.put('/replies/{reply_id}', dependencies=[Depends(mutation)])
def change_reply(reply_id: int, body: Reply, request: Request):
    return _save_reply(request, reply_id, body)


@router.post('/replies/{reply_id}/delete', dependencies=[Depends(mutation)])
def delete_reply(reply_id: int, request: Request):
    with request.app.state.sessions() as db:
        _admin(request, db)
        row = db.get(CoreTextModule, reply_id)
        if row is None:
            raise HTTPException(404, 'Not found')
        db.delete(row)
        db.commit()
        return {'deleted': True}


@router.get('/settings')
def settings_list(request: Request):
    from .reference import setting
    with request.app.state.sessions() as db:
        _admin(request, db)
        return {'items': [{'key': key, 'label': label, 'value': bool(setting(db, key))} for key, label in SWITCHES.items()]}


class Switch(BaseModel):
    model_config = {'extra': 'forbid'}
    value: bool


@router.put('/settings/{key}', dependencies=[Depends(mutation)])
def settings_change(key: str, body: Switch, request: Request):
    if key not in SWITCHES:
        raise HTTPException(404, 'Not found')
    with request.app.state.sessions() as db:
        _admin(request, db)
        row = db.get(CoreSetting, key)
        if row is None:
            db.add(CoreSetting(key=key, value={'value': body.value}))
        else:
            row.value = {'value': body.value}
        db.commit()
        return {'key': key, 'value': body.value}
