"""Dedicated non-human service identity for background automation (M1/M2).

Why this module exists
-----------------------
Two background paths need a native session but have no user in the
room: the in-process SLA sweep loop (M1) and routing for tickets
that arrive via webhooks (M2). The bridge authorises agent actions
through per-user native cookie sessions (``native.py``) and holds no
shared service token by design — so the only honest way to give
those paths a session is a dedicated Zammad service user: a real
Zammad agent account, created by the operator for automation only,
whose personal API token is supplied server-side via
``BRIDGE_SERVICE_API_TOKEN``. The token is held in the bridge
config, never sent to the browser, and the service user should hold
manager rights only for the departments it sweeps and routes.

The actor label is what the audit trail shows. Automated routing
and sweeps are recorded under ``system:webhook-router`` /
``system:sla-sweep`` — never under a real agent's name — so the
audit stays truthful about who (or what) acted. The numeric
``author_id``/``actor_id`` on records is still the native service
user's id; the label rides in the audit ``detail`` (see
``workspace.audit``), which the chain hash covers.

Per-channel override
---------------------
A channel connection record may set ``webhook_route_actor`` to a
different label (for example a named on-call agent). The label is
validated (printable, no whitespace, at most 128 characters); an
invalid or missing value falls back to the default service
identity. The override changes only the recorded actor label — it
does not grant the channel any extra capability: routing still runs
under the service identity's native session, route/assign only.
"""
import logging
import os

import httpx
from fastapi import HTTPException

from .connections import connection_record_id
from .db import WorkspaceRecord
from .native import build_identity

log = logging.getLogger('priyo.service_identity')

# M2: the default actor for automated webhook routing.
WEBHOOK_ROUTER_ACTOR = 'system:webhook-router'
# M1: the actor for the background SLA enforcement sweep.
SLA_SWEEP_ACTOR = 'system:sla-sweep'
# The recommended sweep cadence. The loop itself is off unless
# PRIYO_SLA_SWEEP_INTERVAL_SECONDS is set to a positive value; 300
# is the value operators should set for the recommended 5 minutes.
DEFAULT_SLA_SWEEP_INTERVAL_SECONDS = 300
MAX_SLA_SWEEP_INTERVAL_SECONDS = 86400


def sla_sweep_interval_seconds():
    """Parse PRIYO_SLA_SWEEP_INTERVAL_SECONDS.

    Unset, empty, unparsable, zero or negative means the background
    loop is disabled (the dev/preview default). A positive value is
    the tick interval in seconds, capped at one day.
    """
    raw = os.environ.get('PRIYO_SLA_SWEEP_INTERVAL_SECONDS', '')
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return 0
    if value <= 0:
        return 0
    return min(value, MAX_SLA_SWEEP_INTERVAL_SECONDS)


def valid_actor_label(value):
    """A usable actor label, or None.

    Printable, no whitespace, 1-128 characters. Anything else is
    not an actor identity — callers fall back to the default.
    """
    if not isinstance(value, str):
        return None
    label = value.strip()
    if not label or len(label) > 128:
        return None
    if any(char.isspace() or ord(char) < 32 for char in label):
        return None
    return label


def webhook_actor_for_record(record):
    """Actor label for a channel from its stored connection record."""
    if not isinstance(record, dict):
        return WEBHOOK_ROUTER_ACTOR
    return valid_actor_label(record.get('webhook_route_actor')) or WEBHOOK_ROUTER_ACTOR


def resolve_webhook_actor(sessions, channel):
    """Actor label for a channel: its per-channel override, or the
    default service identity. Never raises — a storage failure falls
    back to the default rather than refusing the webhook."""
    try:
        with sessions() as db:
            row = db.get(WorkspaceRecord, connection_record_id(channel))
            record = dict(row.data) if row is not None else None
    except Exception:  # noqa: BLE001 - actor resolution must not fail a webhook
        return WEBHOOK_ROUTER_ACTOR
    return webhook_actor_for_record(record)


def build_service_identity(config, *, actor=WEBHOOK_ROUTER_ACTOR, transport=None, sessions=None, role='bridge'):
    """Build a native Identity for the configured service user.

    Returns None when no service token is configured (the normal
    dev/preview state) or when the token cannot be verified against
    Zammad — the caller treats None as "background automation is
    off" and logs it, never as an error that fails a request. The
    caller owns the returned Identity's native client and must close
    it when done. Token authentication needs no CSRF token; the
    Identity is authorised exactly like an agent session through
    ``native.build_identity`` (same permission gate, same manager
    flag, same group rights).
    """
    token = config.service_api_token
    secret = token.get_secret_value() if token is not None else ''
    if not secret and sessions is not None and config.core_backend == 'local':
        # Local core: the built-in automation account, with a token that never leaves this process.
        from .core.service_account import mint_token
        secret = mint_token(sessions, role)  # one row, replaced on every tick: nothing to leak or go stale
    if not secret:
        return None
    client = httpx.Client(
        base_url=config.zammad_url,
        headers={'Authorization': 'Token token=' + secret,
                 'Accept': 'application/json',
                 'User-Agent': 'Priyo CX service'},
        timeout=httpx.Timeout(45, connect=5),
        follow_redirects=False, trust_env=False, transport=transport)
    try:
        response = client.get('/api/v1/users/me')
        if response.status_code != 200:
            log.warning('service_identity_unavailable status=%s', response.status_code)
            client.close()
            return None
        user = response.json()
        if not isinstance(user, dict) or user.get('active') is not True \
                or type(user.get('id')) is not int or user['id'] <= 0:
            log.warning('service_identity_unavailable reason=invalid_service_user')
            client.close()
            return None
        return build_identity(client, user, config, 'ticket.agent', actor=actor)
    except (httpx.HTTPError, HTTPException, ValueError, KeyError, TypeError):
        log.warning('service_identity_unavailable reason=verification_failed')
        client.close()
        return None
