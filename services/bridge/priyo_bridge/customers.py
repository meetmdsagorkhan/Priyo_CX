"""Native customer intake with actor-private, non-replaying creation receipts."""
import hashlib
import json
import re
from uuid import UUID
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from .db import CustomerCreation
from .domain import StrictModel
from .inbox import person_name, result
from .native import identity, mutation

router = APIRouter(prefix='/cx/desk')


class NewCustomer(StrictModel):
    request_id: UUID
    firstname: str = Field(min_length=1, max_length=80)
    lastname: str = Field(default='', max_length=80)
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(default='', max_length=100)

    @field_validator('firstname', 'lastname', 'phone')
    @classmethod
    def no_control_characters(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('Remove control characters from customer details.')
        return value

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r'[^\s@<>\x00-\x1f\x7f]+@[^\s@<>\x00-\x1f\x7f]+\.[^\s@<>\x00-\x1f\x7f]+', value):
            raise ValueError('Enter a valid email address.')
        return value.lower()


def summary(row):
    return {'id': row['id'], 'name': person_name(row), 'email': row.get('email'), 'phone': row.get('phone')}


def creation_access(user):
    if not any(set(rights).intersection({'change', 'full'}) for rights in user.groups.values()):
        raise HTTPException(403, 'Customer creation requires a writable support department.')


def customer_roles(user):
    roles = result(user.client.get('/api/v1/roles', params={'expand': 'true', 'per_page': 1000}))
    if not isinstance(roles, list) or len(roles) >= 1000 or any(not isinstance(role, dict) or type(role.get('id')) is not int or role['id'] <= 0 for role in roles):
        raise HTTPException(503, 'Customer role configuration could not be verified.')
    defaults = [role for role in roles if role.get('active') is True and role.get('default_at_signup') is True]
    permissions = set()
    for role in defaults:
        values = role.get('permissions')
        if not isinstance(values, list) or any(not isinstance(p, str) or (p != 'ticket.customer' and p != 'user_preferences' and not p.startswith('user_preferences.')) for p in values):
            raise HTTPException(409, 'An administrator must configure customer-only default roles before creating customers here.')
        permissions.update(values)
    if 'ticket.customer' not in permissions:
        raise HTTPException(409, 'An administrator must configure a default customer role first.')
    return [role['id'] for role in defaults]


@router.post('/customers', dependencies=[Depends(mutation)])
def create_customer(payload: NewCustomer, request: Request, user=Depends(identity)):
    creation_access(user)
    # No role, password, invitation, group or organization comes from the browser.
    data = {'firstname': payload.firstname, 'lastname': payload.lastname, 'email': payload.email, 'phone': payload.phone, 'active': True}
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    key = str(payload.request_id)
    with request.app.state.sessions() as db:
        receipt = db.get(CustomerCreation, key)
        if receipt is None:
            roles = customer_roles(user)
            receipt = CustomerCreation(id=key, actor_id=user.id, fingerprint=fingerprint, status='pending')
            try:
                db.add(receipt); db.commit()
            except IntegrityError:
                db.rollback(); receipt = db.get(CustomerCreation, key)
        else:
            roles = None
        if receipt.actor_id != user.id or receipt.fingerprint != fingerprint:
            raise HTTPException(409, 'This request identifier was already used for another action.')
        if receipt.status == 'posted':
            row = result(user.client.get('/api/v1/users/' + str(receipt.customer_id)))
            return {'customer': summary(row), 'duplicate': True}
        if roles is None:
            roles = customer_roles(user)
        claim = db.execute(update(CustomerCreation).where(CustomerCreation.id == key, CustomerCreation.status == 'pending').values(status='sending'))
        db.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, 'Customer creation is submitted or uncertain. Check its saved result and directory before starting another request.')
        try:
            response = user.client.post('/api/v1/users', params={'expand': 'true'}, json={**data, 'role_ids': roles})
            if response.status_code not in (200, 201):
                receipt.status = 'unknown' if response.status_code >= 500 else 'rejected'; db.commit()
                raise HTTPException(409, 'Customer creation was not confirmed. Check the saved result and search the directory before starting another request.')
            row = response.json()
            if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] <= 0:
                raise ValueError('Invalid native customer response.')
            returned_roles = row.get('role_ids')
            if not isinstance(returned_roles, list) or not returned_roles or not set(returned_roles).issubset(roles):
                raise ValueError('Unexpected native customer roles.')
        except (httpx.HTTPError, ValueError, TypeError):
            receipt.status = 'unknown'; db.commit()
            raise HTTPException(409, 'The customer result is unconfirmed. Check the directory; this request will not be resent automatically.') from None
        receipt.customer_id = row['id']; receipt.status = 'posted'; db.commit()
        return {'customer': summary(row), 'duplicate': False}


class UpdateCustomer(StrictModel):
    firstname: str = Field(min_length=1, max_length=80)
    lastname: str = Field(default='', max_length=80)
    phone: str = Field(default='', max_length=100)
    note: str = Field(default='', max_length=4000)
    vip: bool | None = None

    @field_validator('firstname', 'lastname', 'phone', 'note')
    @classmethod
    def no_control_characters(cls, value):
        if any(ord(c) < 32 and c not in ('\n', '\t') or ord(c) == 127 for c in value):
            raise ValueError('Remove control characters from customer details.')
        return value


def _customer_profile(row):
    return {
        'id': row['id'],
        'firstname': row.get('firstname') or '',
        'lastname': row.get('lastname') or '',
        'name': person_name(row),
        'email': row.get('email'),
        'phone': row.get('phone') or '',
        'note': row.get('note') or '',
        'vip': bool(row.get('vip')),
        'organization': row.get('organization'),
        'active': bool(row.get('active', True)),
        'updated_at': row.get('updated_at'),
    }


def _verified_customer(user, customer_id: int):
    rows = result(user.client.get('/api/v1/users/search', params={
        'ids[]': customer_id,
        'permissions[]': 'ticket.customer',
        'per_page': 1,
        'page': 1,
        'expand': 'true',
    }))
    if not isinstance(rows, list):
        raise HTTPException(503, 'Could not read customer record.')
    row = next((item for item in rows if isinstance(item, dict) and item.get('id') == customer_id), None)
    if row is None:
        raise HTTPException(404, 'Customer not found.')
    return row


@router.get('/customer-requests/{request_id}')
def customer_request(request_id: UUID, request: Request, user=Depends(identity)):
    creation_access(user)
    with request.app.state.sessions() as db:
        receipt = db.get(CustomerCreation, str(request_id))
        if receipt is None or receipt.actor_id != user.id:
            raise HTTPException(404, 'No saved customer result is available for your account.')
        customer = None
        if receipt.status == 'posted':
            customer = summary(result(user.client.get('/api/v1/users/' + str(receipt.customer_id))))
        return {'status': receipt.status, 'customer': customer}


@router.get('/customers/{id}')
def customer_detail(id: int, request: Request, user=Depends(identity)):
    profile = _customer_profile(_verified_customer(user, id))
    # Phase 7 (ZD-042): field-level masking for non-manager viewers.
    # Managers see the full profile; agents see the masked fields named
    # by the masking policy (default: email + phone).
    from .admin_security import mask_profile, read_masking_policy
    with request.app.state.sessions() as db:
        policy = read_masking_policy(db)
    return mask_profile(profile, user, policy)


@router.put('/customers/{id}', dependencies=[Depends(mutation)])
def update_customer(id: int, payload: UpdateCustomer, user=Depends(identity)):
    creation_access(user)
    _verified_customer(user, id)
    data = payload.model_dump(exclude_none=True)
    row = result(user.client.put(f'/api/v1/users/{id}', params={'expand': 'true'}, json=data))
    return _customer_profile(row)
