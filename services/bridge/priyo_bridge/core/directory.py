"""People, roles, groups and organisations of the local core.

Answers are shaped like Zammad's REST API (``firstname``, ``role_ids``,
``group_ids`` as ``{"1": ["full"]}``, ...) because the bridge's modules
read that shape; see core/accounts.py for the endpoints.
"""
from sqlalchemy import func, or_, select

from ..db import utcnow
from .models import CoreGroup, CoreGroupMember, CoreOrganization, CoreRole, CoreUser, CoreUserRole

# Profile fields a write may set directly on the user row.
USER_FIELDS = {'firstname': 100, 'lastname': 100, 'phone': 40, 'mobile': 40, 'note': 5000}
EXTRA_LIMIT = 40  # most extra profile fields kept per user
ACCESS = ('read', 'change', 'full')


class DirectoryError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def has_permission(granted, wanted):
    """Zammad's rule: a parent permission grants its children ('admin' grants 'admin.role')."""
    parts = wanted.split('.')
    return any('.'.join(parts[:i]) in granted for i in range(1, len(parts) + 1))


def role_rows(db):
    return {role.id: role for role in db.scalars(select(CoreRole))}


def user_role_ids(db, user_ids):
    found = {uid: [] for uid in user_ids}
    if user_ids:
        for link in db.scalars(select(CoreUserRole).where(CoreUserRole.user_id.in_(user_ids)).order_by(CoreUserRole.role_id)):
            found[link.user_id].append(link.role_id)
    return found


def user_groups(db, user_ids):
    found = {uid: {} for uid in user_ids}
    if user_ids:
        for member in db.scalars(select(CoreGroupMember).where(CoreGroupMember.user_id.in_(user_ids))):
            found[member.user_id][str(member.group_id)] = [member.access]
    return found


def permissions_of(db, user_id, roles=None):
    roles = roles if roles is not None else role_rows(db)
    granted = set()
    for role_id in user_role_ids(db, [user_id])[user_id]:
        role = roles.get(role_id)
        if role is not None and role.active:
            granted.update(role.permissions)
    return granted


def user_json(user, role_ids, group_ids, *, mfa_verified=None):
    body = {**(user.extra or {}), 'id': user.id, 'login': user.email or f'user-{user.id}', 'email': user.email or '',
            'firstname': user.firstname, 'lastname': user.lastname, 'phone': user.phone, 'mobile': user.mobile,
            'note': user.note, 'vip': user.vip, 'active': user.active, 'organization_id': user.organization_id,
            'role_ids': role_ids, 'group_ids': group_ids,
            'preferences': {'timezone': user.timezone} if user.timezone else {},
            'created_at': user.created_at, 'updated_at': user.updated_at}
    if mfa_verified is not None:
        body['mfa_verified'] = mfa_verified
    return body


def users_json(db, users):
    ids = [u.id for u in users]
    roles, groups = user_role_ids(db, ids), user_groups(db, ids)
    return [user_json(u, roles[u.id], groups[u.id]) for u in users]


def page_args(query, default=50, limit=500):
    try:
        page = max(1, int(query.get('page') or 1))
        per_page = min(limit, max(1, int(query.get('per_page') or query.get('limit') or default)))
    except ValueError:
        raise DirectoryError(422, 'Invalid paging.') from None
    return page, per_page


def search_users(db, query):
    """GET /users/search and /users: text, ids[], permissions[], role_ids[], paging; stable order by id."""
    from .service_account import SERVICE_EMAIL
    # Never the system user or the built-in automation account.
    statement = select(CoreUser).where(CoreUser.id != 1, or_(CoreUser.email.is_(None), CoreUser.email != SERVICE_EMAIL))
    text = (query.get('query') or query.get('term') or '').strip()
    for word in text.split()[:8]:
        if word == '*':
            continue
        from ..like_escape import like_contains
        like = like_contains(word.casefold())
        statement = statement.where(or_(func.lower(CoreUser.firstname).like(like, escape='\\'),
                                        func.lower(CoreUser.lastname).like(like, escape='\\'),
                                        func.lower(CoreUser.email).like(like, escape='\\'),
                                        CoreUser.phone.like(like, escape='\\'),
                                        CoreUser.mobile.like(like, escape='\\')))
    ids = [int(v) for v in query.getlist('ids[]') if str(v).isdigit()]
    if query.getlist('ids[]'):
        statement = statement.where(CoreUser.id.in_(ids or [-1]))
    roles = role_rows(db)
    wanted_roles = set()
    for permission in query.getlist('permissions[]'):
        wanted_roles |= {rid for rid, role in roles.items() if role.active and any(has_permission({p}, permission) for p in role.permissions)}
    if query.getlist('permissions[]'):
        statement = statement.where(CoreUser.id.in_(select(CoreUserRole.user_id).where(CoreUserRole.role_id.in_(wanted_roles or [-1]))))
    role_filter = [int(v) for v in query.getlist('role_ids[]') if str(v).isdigit()]
    if role_filter:
        statement = statement.where(CoreUser.id.in_(select(CoreUserRole.user_id).where(CoreUserRole.role_id.in_(role_filter))))
    page, per_page = page_args(query)
    rows = list(db.scalars(statement.order_by(CoreUser.id).offset((page - 1) * per_page).limit(per_page)))
    return users_json(db, rows)


def _email(value):
    if value is None or value == '':
        return None
    if not isinstance(value, str) or len(value) > 254 or value.count('@') != 1 or value.startswith('@') or value.endswith('@') or any(c.isspace() for c in value):
        raise DirectoryError(422, 'Enter a valid email address.')
    return value.strip().casefold()


def _set_fields(db, user, data):
    for field, limit in USER_FIELDS.items():
        if field in data:
            value = data[field] if data[field] is not None else ''
            if not isinstance(value, str) or len(value) > limit:
                raise DirectoryError(422, f'Invalid {field}.')
            setattr(user, field, value.strip())
    if 'email' in data:
        email = _email(data['email'])
        clash = db.scalar(select(CoreUser.id).where(CoreUser.email == email, CoreUser.id != (user.id or -1))) if email else None
        if clash:
            raise DirectoryError(422, 'Email address is already used for another user.')
        user.email = email
    for flag in ('active', 'vip'):
        if flag in data:
            if type(data[flag]) is not bool:
                raise DirectoryError(422, f'Invalid {flag}.')
            setattr(user, flag, data[flag])
    if 'organization_id' in data:
        org = data['organization_id']
        if org is not None and (type(org) is not int or db.get(CoreOrganization, org) is None):
            raise DirectoryError(422, 'Unknown organization.')
        user.organization_id = org
    preferences = data.get('preferences')
    if isinstance(preferences, dict) and 'timezone' in preferences:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(preferences['timezone'])
        except (KeyError, ValueError, TypeError):
            raise DirectoryError(422, 'Unknown timezone.') from None
        user.timezone = preferences['timezone']
    skip = set(USER_FIELDS) | {'email', 'active', 'vip', 'organization_id', 'preferences', 'role_ids', 'group_ids', 'password',
                               'id', 'login', 'created_at', 'updated_at', 'roles', 'organization', 'mfa_verified'}
    extra = dict(user.extra or {})
    for key, value in data.items():
        if key in skip or not isinstance(key, str) or len(key) > 64:
            continue
        if not isinstance(value, (str, int, float, bool, type(None))) or (isinstance(value, str) and len(value) > 2000):
            raise DirectoryError(422, f'Invalid {key}.')
        extra[key] = value
    if len(extra) > EXTRA_LIMIT:
        raise DirectoryError(422, 'Too many profile fields.')
    user.extra = extra


def _customer_only(roles, role_ids):
    return all(rid in roles and all(p == 'ticket.customer' or p == 'user_preferences' or p.startswith('user_preferences.')
                                    for p in roles[rid].permissions) for rid in role_ids)


def _set_roles_and_groups(db, user, data, actor_permissions):
    roles = role_rows(db)
    admin = has_permission(actor_permissions, 'admin.user')
    if 'role_ids' in data:
        role_ids = data['role_ids']
        if not isinstance(role_ids, list) or len(role_ids) > 20 or any(type(r) is not int or r not in roles for r in role_ids):
            raise DirectoryError(422, 'Unknown role.')
        if not admin and not _customer_only(roles, role_ids):
            raise DirectoryError(403, 'Only an administrator can give staff roles.')
        for link in db.scalars(select(CoreUserRole).where(CoreUserRole.user_id == user.id)):
            db.delete(link)
        db.flush()
        for role_id in dict.fromkeys(role_ids):
            db.add(CoreUserRole(user_id=user.id, role_id=role_id))
    if 'group_ids' in data:
        if not admin:
            raise DirectoryError(403, 'Only an administrator can change department access.')
        groups = data['group_ids']
        if not isinstance(groups, dict):
            raise DirectoryError(422, 'Invalid department access.')
        for member in db.scalars(select(CoreGroupMember).where(CoreGroupMember.user_id == user.id)):
            db.delete(member)
        db.flush()
        for key, rights in groups.items():
            rights = rights if isinstance(rights, list) else [rights]
            level = 'full' if 'full' in rights else 'change' if 'change' in rights else 'read' if 'read' in rights else None
            if not str(key).isdigit() or level is None or db.get(CoreGroup, int(key)) is None:
                raise DirectoryError(422, 'Invalid department access.')
            db.add(CoreGroupMember(user_id=user.id, group_id=int(key), access=level))


def create_user(db, data, actor_permissions, *, signup_roles=None):
    """POST /users. `signup_roles` set = public self-registration with those roles."""
    if not isinstance(data, dict):
        raise DirectoryError(422, 'Invalid user.')
    user = CoreUser(extra={})
    _set_fields(db, user, data)
    if not (user.email or user.firstname or user.lastname or user.phone or user.mobile):
        raise DirectoryError(422, 'Give at least a name, an email address or a phone number.')
    db.add(user)
    db.flush()
    roles = role_rows(db)
    if signup_roles is not None:
        role_data = {'role_ids': signup_roles}
        _set_roles_and_groups(db, user, role_data, {'admin.user'})
    else:
        role_ids = data.get('role_ids') or [rid for rid, role in roles.items() if role.active and role.default_at_signup]
        _set_roles_and_groups(db, user, {**data, 'role_ids': role_ids}, actor_permissions)
    db.flush()
    return user


def update_user(db, user, data, actor_permissions):
    if not isinstance(data, dict):
        raise DirectoryError(422, 'Invalid user.')
    if user.id == 1:
        raise DirectoryError(403, 'The system user cannot be changed.')
    target_permissions = permissions_of(db, user.id)
    if not has_permission(actor_permissions, 'admin.user') and (has_permission(target_permissions, 'ticket.agent') or has_permission(target_permissions, 'admin')):
        raise DirectoryError(403, 'Only an administrator can change a staff account.')
    _set_fields(db, user, data)
    _set_roles_and_groups(db, user, data, actor_permissions)
    user.updated_at = utcnow()
    db.flush()
    return user


def group_json(group):
    return {'id': group.id, 'name': group.name, 'active': group.active, 'email_address_id': group.id if group.email_address else None,
            'email_address': group.email_address}


def organization_json(org):
    return {'id': org.id, 'name': org.name, 'active': org.active, 'shared': org.shared,
            'created_at': org.created_at, 'updated_at': org.updated_at}
