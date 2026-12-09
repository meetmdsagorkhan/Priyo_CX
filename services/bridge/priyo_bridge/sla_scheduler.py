"""In-process periodic background automation for the bridge (M1/M2).

M1 — where the SLA sweep runs
-----------------------------
Here: one asyncio background task started with the bridge, ticking
every ``PRIYO_SLA_SWEEP_INTERVAL_SECONDS`` seconds (recommended
300, five minutes). No new daemon, no new infrastructure — the loop
lives inside the existing bridge process and is started/stopped by
the app lifespan (``api.create_app``). It is off unless the env var
is set to a positive value, so dev and preview never sweep by
accident. The manual ``POST /cx/desk/sla-sweep`` endpoint is
unchanged and still works.

Each tick does two things, in order, under the dedicated service
identity (``service_identity.build_service_identity``):

1. The SLA enforcement sweep (``sla_enforcement.run_sla_sweep``),
   attributed to ``system:sla-sweep``. Breach / near-breach
   escalations are recorded exactly as the manual endpoint records
   them.
2. The routing sweep (``auto_routing.run_routing_sweep``),
   attributed to ``system:webhook-router`` (M2). This is the
   automatic routing path for tickets that arrive via webhooks:
   a provider webhook carries no user session, so nothing could
   route those tickets until this loop existed.

Why this is safe under multiple bridge replicas: both sweeps are
idempotent — escalation ids are deterministic hashes and routing
allocations are keyed on ticket + rule + ``updated_at`` — so two
replicas sweeping at once never duplicate an escalation or assign
a ticket twice. A rare concurrent write can fail one run with a
duplicate-key error; the tick logs it and the next tick retries,
so a lost run is visible in the sweep run records instead of
silent. One tick never blocks the next: each phase is caught
separately, and a failed phase is logged with its reason.

The loop needs the service token
---------------------------------
Both sweeps read native tickets and write native assignments, so
the loop needs a native session. It builds one from the dedicated
Zammad service user (``BRIDGE_SERVICE_API_TOKEN``). When the token
is not configured the tick logs a warning and does nothing — the
bridge keeps serving requests normally, and the manual endpoints
remain the only way to sweep or route.
"""
import asyncio
import logging
from contextlib import suppress
from dataclasses import replace

from .auto_routing import run_routing_sweep
from .service_identity import (
    SLA_SWEEP_ACTOR,
    WEBHOOK_ROUTER_ACTOR,
    build_service_identity,
    sla_sweep_interval_seconds,
)
from .sla_enforcement import run_sla_sweep

log = logging.getLogger('priyo.sla_scheduler')


async def run_scheduled_tick(app):
    """Run one background tick: SLA sweep, then routing sweep.

    Blocking work runs in a thread so the event loop never stalls
    on native calls or database writes. Returns a summary dict;
    never raises — a failed tick is logged and retried next time.
    """
    config = app.state.config
    sessions = app.state.sessions
    transport = getattr(app.state, 'native_transport', None)
    identity = await asyncio.to_thread(
        build_service_identity, config, actor=SLA_SWEEP_ACTOR, transport=transport)
    if identity is None:
        log.warning('sla_scheduler_no_service_identity '
                    'Configure BRIDGE_SERVICE_API_TOKEN to run background sweeps.')
        return {'ran': False, 'reason': 'service_identity_unavailable'}
    try:
        try:
            sla = await asyncio.to_thread(run_sla_sweep, sessions, identity)
        except Exception:  # noqa: BLE001 - one phase must not kill the other
            log.exception('sla_scheduler_sla_sweep_failed')
            sla = {'error': 'sweep_failed'}
        try:
            routing_identity = replace(identity, actor=WEBHOOK_ROUTER_ACTOR)
            routing = await asyncio.to_thread(run_routing_sweep, sessions, routing_identity)
        except Exception:  # noqa: BLE001 - a failed routing sweep is retried next tick
            log.exception('sla_scheduler_routing_sweep_failed')
            routing = {'error': 'sweep_failed'}
        return {'ran': True, 'sla': sla, 'routing': routing}
    finally:
        identity.client.close()


async def sla_sweep_loop(app, interval_seconds):
    """Tick forever until cancelled by the lifespan teardown."""
    while True:
        await asyncio.sleep(interval_seconds)
        await run_scheduled_tick(app)


def start_sla_sweep_loop(app):
    """Start the background loop, or return None when disabled.

    Disabled is the default: PRIYO_SLA_SWEEP_INTERVAL_SECONDS unset
    or zero means no task is created at all.
    """
    interval = sla_sweep_interval_seconds()
    if interval <= 0:
        return None
    task = asyncio.create_task(sla_sweep_loop(app, interval))
    app.state.sla_sweep_task = task
    log.info('sla_scheduler_started interval_seconds=%s', interval)
    return task


async def stop_sla_sweep_loop(app):
    """Cancel the background loop at shutdown, if one is running."""
    task = getattr(app.state, 'sla_sweep_task', None)
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    app.state.sla_sweep_task = None
