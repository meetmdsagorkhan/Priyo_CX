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
        build_service_identity, config, actor=SLA_SWEEP_ACTOR, transport=transport, sessions=sessions)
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
        summary = {'ran': True, 'sla': sla, 'routing': routing}
        try:  # P0-12: due automation schedules run unattended, logged.
            from .automation import run_due
            summary['schedules'] = await asyncio.to_thread(run_due, sessions, identity)
            if summary['schedules'].get('ran'):
                log.info('automation_schedules_ran count=%s', summary['schedules']['ran'])
        except Exception:  # noqa: BLE001 - one phase must not stop the others
            log.exception('automation_schedules_failed')
            summary['schedules'] = {'error': 'failed'}
        if config.core_backend == 'local':
            # The core fires no webhooks: follow its own event history instead (core_events.py).
            from . import agent_status, core_events
            try:  # round 2.7: idle agents Away first, so the events below do not assign to them
                summary['away'] = await asyncio.to_thread(agent_status.sweep, sessions)
            except Exception:  # noqa: BLE001 - one phase must not stop the others
                log.exception('core_background_away_failed')
                summary['away'] = {'error': 'failed'}
            for name, work in (('events', core_events.process_events), ('snooze', core_events.wake_snoozed)):
                try:
                    summary[name] = await asyncio.to_thread(work, sessions, replace(identity, actor=WEBHOOK_ROUTER_ACTOR))
                except Exception:  # noqa: BLE001 - one phase must not stop the others
                    log.exception('core_background_%s_failed', name)
                    summary[name] = {'error': 'failed'}
            from . import chat_followup, csat_email, reports_analytics, webhooks_out
            for name, work, kwargs in (('chats', chat_followup.file_closed, {}),
                                       ('new_customers', webhooks_out.enqueue_new_customers, {}),
                                       ('reports', reports_analytics.run_due_reports, {}),
                                       ('csat', csat_email.send_due, {'public_origin': config.public_origin})):
                try:
                    summary[name] = await asyncio.to_thread(work, sessions, **kwargs)
                except Exception:  # noqa: BLE001 - one phase must not stop the others
                    log.exception('core_background_%s_failed', name)
                    summary[name] = {'error': 'failed'}
            try:  # Wave 2: renew Gmail/Graph watches + webhook retry queue
                from .core import channel_integration
                key = config.core_secret_key.get_secret_value() if config.core_secret_key else ''
                summary['channels'] = await asyncio.to_thread(
                    channel_integration.channel_maintenance, sessions, config, master_key=key)
            except Exception:  # noqa: BLE001 - one phase must not stop the others
                log.exception('core_background_channels_failed')
                summary['channels'] = {'error': 'failed'}
            try:
                summary['pruned'] = await asyncio.to_thread(core_events.prune_notifications, sessions)
            except Exception:  # noqa: BLE001
                log.exception('core_background_prune_failed')
        return summary
    finally:
        identity.client.close()


async def sla_sweep_loop(app, interval_seconds):
    """Tick forever until cancelled by the lifespan teardown."""
    while True:
        await asyncio.sleep(interval_seconds or _local_interval(app))
        try:
            await run_scheduled_tick(app)
        except Exception:  # noqa: BLE001 - a failed tick is retried on the next one
            log.exception('sla_scheduler_tick_failed')


def _local_interval(app):
    """Local core: Setup › Channels › Advanced › Background work (read every tick, so a change applies at once)."""
    from .core import config as tunables
    try:
        with app.state.sessions() as db:
            return tunables.get(db, 'background_tick_seconds')
    except Exception:  # noqa: BLE001 - e.g. before migration
        return 60


def start_sla_sweep_loop(app):
    """Start the background loop, or return None when disabled.

    Disabled is the default: PRIYO_SLA_SWEEP_INTERVAL_SECONDS unset
    or zero means no task is created at all.
    """
    interval = sla_sweep_interval_seconds()
    local = app.state.config.core_backend == 'local' and getattr(app.state, 'native_transport', None) is not None
    if interval <= 0 and not local:
        return None
    if local and getattr(app.state.config, 'background_work', True) is False:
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
