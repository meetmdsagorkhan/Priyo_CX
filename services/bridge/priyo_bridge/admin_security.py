"""Admin security: SSO/MFA configuration + enforcement points, session
policy, field-level masking, tamper-evident audit verification (ZD-042,
modules 16/18).

What the bridge can and cannot do — stated in the code, not just docs:

* SSO: Zammad itself owns authentication. The bridge stores NO provider
  credentials — any payload field that looks like a secret
  (``client_secret``, ``password``, ``private_key``, ``token``) is
  refused with 422, and issuer URLs with embedded credentials are
  refused. What is stored per group: provider type (``none`` | ``saml``
  | ``oidc`` | ``ldap``), enabled flag, issuer/entity URL, and a note
  that enforcement is native. The bridge never claims SSO is enforced
  when only this record exists: ``security-status`` reports
  ``enforcement: native`` and ``verified: false`` until a native check
  confirms it (there is no bridge-visible native SSO state to check
  against — that check is a CI/native-probe item, not a unit test).
* MFA: a per-group policy (which roles must use MFA). The enforcement
  point is real: sensitive admin endpoints (erasure execution,
  retention changes, SSO/MFA policy changes) call
  :func:`require_mfa` with the acting user. The native session reports
  MFA state only if Zammad supplies an ``mfa_verified`` marker on the
  session user object; when the marker is absent the result is
  ``unverifiable`` (409) rather than a silent pass, and when it is
  present and false the result is 403. The policy defaults to OFF, so
  existing flows are unchanged until a supervisor enables it.
* Session policy: per-group idle/absolute timeouts plus a
  ``sensitive_reauth`` flag. Session *lifetime* is enforced by Zammad
  (native), not by the bridge — the bridge holds no sessions. The
  bridge-enforceable part is ``sensitive_reauth``: when on, erasure
  execution requires an explicit ``reauth_confirmed: true`` in the
  request body. The status endpoint reports the configured policy
  alongside that enforcement boundary.
* Masking: a global policy (customer detail is not group-scoped) naming
  which profile fields are masked for non-manager viewers. Managers
  always see the full profile; agents see masked values. Masking is
  applied in ``customers.customer_detail``.
* Audit: the chain itself lives in ``audit_chain``; this module exposes
  verification (``GET /cx/desk/admin/audit-log/verify``) and the
  security-status rollup.

Records (all ``workspace_records`` kinds, audited):
* ``sso_configs`` — one per group (hash id).
* ``mfa_policies`` — one per group (hash id).
* ``session_policies`` — one per group (hash id).
* ``masking_policies`` — one global record (hash id).
"""
import hashlib
import secrets
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import select

from .audit_chain import verify_chain
from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk/admin')

SSO_PROVIDERS = ('none', 'saml', 'oidc', 'ldap')
SECRET_LIKE_KEYS = ('secret', 'password', 'private_key', 'token', 'credential')
MASKABLE_FIELDS = ('email', 'phone', 'firstname', 'lastname', 'note')


def _record_id(prefix: str, key: str) -> str:
    return hashlib.sha256(f'{prefix}:{key}'.encode()).hexdigest()[:32]


def _read_record(db, kind: str, record_id: str):
    row = db.get(WorkspaceRecord, record_id)
    if row is None or row.kind != kind:
        return None
    return row


def read_session_policy(db, group_id: int) -> dict:
    row = _read_record(db, 'session_policies', _record_id('session_policy', group_id))
    if row is None:
        return {'idle_timeout_minutes': 60, 'absolute_timeout_minutes': 480,
                'sensitive_reauth': False}
    return {**{'idle_timeout_minutes': 60, 'absolute_timeout_minutes': 480,
               'sensitive_reauth': False}, **(row.data or {})}


def read_mfa_policy(db, group_id: int) -> dict:
    row = _read_record(db, 'mfa_policies', _record_id('mfa_policy', group_id))
    if row is None:
        return {'require_mfa_for_roles': []}
    return {'require_mfa_for_roles': (row.data or {}).get('require_mfa_for_roles', [])}


def require_mfa(db, group_id: int, user) -> None:
    """Enforcement point for sensitive admin actions.

    Raises 409 when MFA is required for this user's role but the native
    session carries no MFA marker (status cannot be verified — never a
    silent pass), and 403 when the session affirmatively reports MFA
    as not verified.
    """
    policy = read_mfa_policy(db, group_id)
    roles = policy.get('require_mfa_for_roles', [])
    required = ('manager' in roles and user.manager) or ('agent' in roles and not user.manager)
    if not required:
        return
    if user.mfa_verified is None:
        raise HTTPException(
            409,
            'MFA is required for this action, but the session does not report '
            'an MFA verification state. Sign in again with MFA in Priyo Helpdesk.')
    if user.mfa_verified is False:
        raise HTTPException(403, 'MFA verification is required for this action.')


def mask_profile(profile: dict, user, policy: dict | None = None) -> dict:
    """Mask sensitive profile fields for non-manager viewers.

    Managers always see the full profile. With no policy configured the
    default masks email and phone.
    """
    if user.manager:
        return dict(profile)
    fields = (policy or {}).get('masked_fields', ['email', 'phone'])
    masked = dict(profile)
    for field in fields:
        value = profile.get(field)
        if not isinstance(value, str) or not value:
            continue
        if field == 'email' and '@' in value:
            local, domain = value.split('@', 1)
            masked[field] = (local[:1] + '***@' + domain) if local else '***@' + domain
        elif field == 'phone':
            masked[field] = '***' + value[-2:] if len(value) >= 2 else '***'
        else:
            masked[field] = value[:1] + '***' if value else value
    return masked


def read_masking_policy(db) -> dict:
    row = _read_record(db, 'masking_policies', _record_id('masking_policy', 'global'))
    if row is None:
        return {'masked_fields': ['email', 'phone']}
    return {'masked_fields': (row.data or {}).get('masked_fields', ['email', 'phone'])}


# --------------------------------------------------------------------- SSO

class SsoConfigPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    provider: str = Field(pattern='^(none|saml|oidc|ldap)$')
    enabled: bool = False
    issuer_url: str | None = Field(default=None, max_length=500)
    notes: str = Field(default='', max_length=500)


@router.get('/sso-config')
def get_sso_config(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        row = _read_record(db, 'sso_configs', _record_id('sso_config', group_id))
    if row is None:
        return {'group_id': group_id, 'provider': 'none', 'enabled': False,
                'issuer_url': None, 'notes': '', 'enforcement': 'not_available', 'available': False,
                'verified': False}
    return {'group_id': group_id, **(row.data or {}),
            'enforcement': 'not_available', 'available': False, 'verified': False}


@router.put('/sso-config', dependencies=[Depends(mutation)])
def put_sso_config(payload: SsoConfigPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    # No provider credentials ever live in the bridge. Reject anything
    # that looks like one, including credentials embedded in a URL.
    raw = (payload.model_dump(mode='json'))
    for key in raw:
        if any(secret in key.lower() for secret in SECRET_LIKE_KEYS):
            raise HTTPException(422, 'Provider credentials are configured in Priyo Helpdesk, never in the bridge.')
    if payload.issuer_url:
        parsed = urlsplit(payload.issuer_url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise HTTPException(422, 'issuer_url must be an HTTP(S) URL without embedded credentials.')
    if payload.provider == 'none' and payload.enabled:
        raise HTTPException(422, 'Enable SSO only with a provider selected.')
    if payload.enabled:
        # Honesty gate (Wave 3): there is no SSO sign-in flow in the
        # local core yet — no Google/Microsoft/SAML login exists to
        # enable. Recording provider intent is fine; claiming it is
        # on would mislead staff into thinking passwords are bypassed.
        raise HTTPException(422, 'SSO sign-in is not available yet, so it cannot be enabled. '
                                 'Save the provider with SSO off to record the plan; staff keep signing in '
                                 'with email, password and two-step sign-in.')
    rid = _record_id('sso_config', payload.group_id)
    data = {'provider': payload.provider, 'enabled': payload.enabled,
            'issuer_url': payload.issuer_url, 'notes': payload.notes}
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        require_mfa(db, payload.group_id, user)
        row = db.get(WorkspaceRecord, rid)
        if row is None:
            row = WorkspaceRecord(id=rid, kind='sso_configs', group_id=payload.group_id,
                                  ticket_id=None, author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'admin.sso_configured', {'provider': payload.provider})
    return {'group_id': payload.group_id, **data, 'enforcement': 'not_available',
            'available': False, 'verified': False,
            'note': 'SSO sign-in is not available yet. This record only names the planned provider; '
                    'staff sign in with email, password and two-step sign-in.'}


# --------------------------------------------------------------------- MFA

class MfaPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    require_mfa_for_roles: list[str] = Field(default_factory=list, max_length=2)

    @field_validator('require_mfa_for_roles')
    @classmethod
    def valid_roles(cls, value):
        unknown = sorted(set(value) - {'manager', 'agent'})
        if unknown:
            raise ValueError(f"Unknown role for MFA policy: {', '.join(unknown)}")
        if len(value) != len(set(value)):
            raise ValueError('MFA roles must be unique.')
        return value


@router.get('/mfa-policy')
def get_mfa_policy(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        policy = read_mfa_policy(db, group_id)
    return {'group_id': group_id, **policy,
            'enforcement': 'bridge_gate_on_sensitive_admin_actions',
            'session_marker': 'native mfa_verified when Priyo Helpdesk reports it'}


@router.put('/mfa-policy', dependencies=[Depends(mutation)])
def put_mfa_policy(payload: MfaPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    rid = _record_id('mfa_policy', payload.group_id)
    data = {'require_mfa_for_roles': payload.require_mfa_for_roles}
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        # The gate applies to changing the policy too — but only once a
        # policy is already active; otherwise nobody could ever enable it.
        require_mfa(db, payload.group_id, user)
        row = db.get(WorkspaceRecord, rid)
        if row is None:
            row = WorkspaceRecord(id=rid, kind='mfa_policies', group_id=payload.group_id,
                                  ticket_id=None, author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'admin.mfa_policy_set', data)
    return {'group_id': payload.group_id, **data}


# ------------------------------------------------------------ session policy

class SessionPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    idle_timeout_minutes: int = Field(ge=5, le=480, strict=True)
    absolute_timeout_minutes: int = Field(ge=60, le=1440, strict=True)
    sensitive_reauth: bool = False


@router.get('/session-policy')
def get_session_policy(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        policy = read_session_policy(db, group_id)
    return {'group_id': group_id, **policy,
            'enforcement': 'core_session_limits',
            'actual': {'idle_timeout_hours': 8, 'absolute_timeout_days': 7},
            'note': 'Sign-in sessions end after 8 idle hours or 7 days (core limits, shown under actual). '
                    'The per-department numbers above are a policy record and do not change session lifetime yet; '
                    'sensitive_reauth is enforced: when on, erasure execution requires an explicit reauth confirmation.'}


@router.put('/session-policy', dependencies=[Depends(mutation)])
def put_session_policy(payload: SessionPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.absolute_timeout_minutes < payload.idle_timeout_minutes:
        raise HTTPException(422, 'Absolute timeout must be at least the idle timeout.')
    rid = _record_id('session_policy', payload.group_id)
    data = payload.model_dump(exclude={'group_id'})
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, rid)
        if row is None:
            row = WorkspaceRecord(id=rid, kind='session_policies', group_id=payload.group_id,
                                  ticket_id=None, author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'admin.session_policy_set', data)
    return {'group_id': payload.group_id, **data}


# ------------------------------------------------------------------ masking

class MaskingPolicyPayload(StrictModel):
    masked_fields: list[str] = Field(min_length=1, max_length=5)

    @field_validator('masked_fields')
    @classmethod
    def valid_fields(cls, value):
        unknown = sorted(set(value) - set(MASKABLE_FIELDS))
        if unknown:
            raise ValueError(f"Unknown maskable field: {', '.join(unknown)}")
        if len(value) != len(set(value)):
            raise ValueError('Masked fields must be unique.')
        return value


@router.get('/masking-policy')
def get_masking_policy(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        policy = read_masking_policy(db)
    return {**policy, 'applies_to': 'non-manager staff views of customer profiles',
            'managers_see': 'full_profile'}


@router.put('/masking-policy', dependencies=[Depends(mutation)])
def put_masking_policy(payload: MaskingPolicyPayload, request: Request, user=Depends(manager)):
    rid = _record_id('masking_policy', 'global')
    data = {'masked_fields': payload.masked_fields}
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, rid)
        if row is None:
            row = WorkspaceRecord(id=rid, kind='masking_policies', group_id=1,
                                  ticket_id=None, author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'admin.masking_policy_set', data)
    return data


# ------------------------------------------------------- audit + status

@router.get('/audit-log/verify')
def verify_audit_log(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        result = verify_chain(db)
    return result


@router.get('/security-status')
def security_status(request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        sso = _read_record(db, 'sso_configs', _record_id('sso_config', group_id))
        mfa = read_mfa_policy(db, group_id)
        session = read_session_policy(db, group_id)
        masking = read_masking_policy(db)
        chain = verify_chain(db)
        erasure_rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'erasure_requests')))
    executed = sum(1 for r in erasure_rows if (r.data or {}).get('status') == 'executed')
    pending = sum(1 for r in erasure_rows if (r.data or {}).get('status') == 'pending')
    return {
        'group_id': group_id,
        'sso': {'provider': (sso.data or {}).get('provider', 'none') if sso else 'none',
                'enabled': (sso.data or {}).get('enabled', False) if sso else False,
                'enforcement': 'not_available', 'available': False, 'verified': False},
        'mfa_policy': mfa,
        'session_policy': {**session, 'enforcement': 'core_session_limits', 'actual': {'idle_timeout_hours': 8, 'absolute_timeout_days': 7}},
        'masking_policy': masking,
        'audit_chain': {'status': chain['status'], 'total': chain['total'],
                        'chained': chain['chained'], 'legacy': chain['legacy'],
                        'broken_links': len(chain['broken_links']),
                        'erasure_gaps': len(chain['erasure_gaps'])},
        'erasure_requests': {'pending': pending, 'executed': executed,
                             'note': ('Executed erasures remove the core account, its tickets and bridge records, verified by absence.'
                                      if request.app.state.config.core_backend == 'local' else
                                      'Executed erasures cover bridge-held data only; Priyo Helpdesk identity/tickets remain a native-admin action.')},
    }
