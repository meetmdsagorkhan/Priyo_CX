"""The built-in automation account of the local core.

Background work (SLA escalation, automatic routing, automation rules, snooze wake-ups, staff
notifications) acts through the same checked API as an agent, so it needs an identity. With
Zammad that was a service user whose token the operator put in ``BRIDGE_SERVICE_API_TOKEN``.
On the local core the account is made and kept up to date here, and its token never leaves the
process: each process (bridge, worker) mints its own, keeps only the hash in the database and
replaces it on restart. Nobody can sign in as this account (no password, hidden from staff lists
and people searches), and routing never picks it (it has no capacity profile).
"""
import secrets

from sqlalchemy import delete, select

from ..db import utcnow
from .models import CoreApiToken, CoreCredential, CoreGroup, CoreGroupMember, CoreUser, CoreUserRole
from .reference import ROLE_ADMIN, ROLE_AGENT
from .security import token_hash

SERVICE_EMAIL = 'automation@service.priyo-helpdesk.invalid'
TOKEN_PREFIX = 'in-process:'


def ensure_account(db):
    """The automation account: agent and administrator with full access to every department."""
    user = db.scalars(select(CoreUser).where(CoreUser.email == SERVICE_EMAIL)).first()
    if user is None:
        user = CoreUser(email=SERVICE_EMAIL, firstname='Priyo', lastname='Automation', active=True,
                        note='Built-in account for background work. Cannot sign in.', extra={'service': True})
        db.add(user)
        db.flush()
    user.active = True
    credential = db.get(CoreCredential, user.id)
    if credential is not None and credential.password_hash:
        credential.password_hash = None  # never a password, even if someone set one
    roles = set(db.scalars(select(CoreUserRole.role_id).where(CoreUserRole.user_id == user.id)))
    for role in (ROLE_ADMIN, ROLE_AGENT):
        if role not in roles:
            db.add(CoreUserRole(user_id=user.id, role_id=role))
    members = {m.group_id: m for m in db.scalars(select(CoreGroupMember).where(CoreGroupMember.user_id == user.id))}
    for group_id in db.scalars(select(CoreGroup.id)):
        member = members.get(group_id)
        if member is None:
            db.add(CoreGroupMember(group_id=group_id, user_id=user.id, access='full'))
        elif member.access != 'full':
            member.access = 'full'
    db.flush()
    return user


def mint_token(sessions, role):
    """A fresh token for this process (``role``: 'bridge' or 'worker'); the previous one of that role stops working."""
    token = secrets.token_urlsafe(32)
    with sessions() as db:
        user = ensure_account(db)
        name = TOKEN_PREFIX + role
        db.execute(delete(CoreApiToken).where(CoreApiToken.user_id == user.id, CoreApiToken.name == name))
        db.add(CoreApiToken(token_hash=token_hash(token), user_id=user.id, name=name, created_at=utcnow(),
                            scopes=['read', 'write', 'admin']))  # in-process automation only; never listed
        db.commit()
    return token


def is_service(user_id_or_email):
    return user_id_or_email == SERVICE_EMAIL
