import hashlib
import hmac
import json
import secrets
from contextlib import asynccontextmanager
import anyio.to_thread
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from .attachments import (
    ATTACHMENT_WRITE_PATH,
    get_quarantine,
    list_quarantine,
    purge_expired_quarantine,
    scanner_database_fresh,
    scanner_reply,
)
from .scanner_updater import latest_updater_run
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from . import __version__
from .db import InboxEvent, Operation, SchemaRevision, connect, utcnow
from .events import normalize
from .migrate import REVISION
from .native import mutation
from .settings import settings


BRIDGE_THREADS = 80


def _freeze_modules(app, config):
    """Skip the routers of modules the owner switched off (BRIDGE_FROZEN_MODULES).

    Frozen modules keep their code and data; their pages simply answer
    404 until they are switched back on. See LIGHTWEIGHT_CORE_PLAN.md §4.
    """
    if config is None:
        try:
            config = settings()
        except ValidationError:
            return  # startup (lifespan) reports the configuration error
    frozen = {f'{__package__}.{name}' for name in config.frozen_modules}
    if not frozen:
        return
    include = app.include_router

    def include_unless_frozen(router, *args, **kwargs):
        modules = {getattr(getattr(route, 'endpoint', None), '__module__', None) for route in router.routes}
        if modules & frozen:
            return None
        return include(router, *args, **kwargs)
    app.include_router = include_unless_frozen


def create_app(config=None, engine=None, session_factory=None):
    @asynccontextmanager
    async def lifespan(app):
        # Every workspace route is a sync handler that waits on Zammad, so each in-flight request holds a worker thread.
        # 15 agents opening the desk is ~150 requests at once; the default 40 threads queued most of them.
        anyio.to_thread.current_default_thread_limiter().total_tokens = BRIDGE_THREADS
        app.state.config = config or settings()
        owned = engine is None
        app.state.engine, app.state.sessions = (engine, session_factory) if engine is not None else connect(app.state.config.database_url.get_secret_value())
        if app.state.config.preview:
            # Vercel / review preview only: there is no real Zammad and
            # no managed database, so the bridge migrates a local
            # SQLite database, seeds synthetic workspace records once,
            # and serves the fake native service in-process (see
            # priyo_bridge.preview). Production never takes this path:
            # explicit migration is mandatory there and no preview
            # transport is installed.
            import logging
            from .migrate import migrate
            from .preview import preview_transport, seed
            from .db import WorkspaceRecord
            migrate(app.state.engine)
            app.state.native_transport = preview_transport()
            try:
                with app.state.sessions() as db:
                    empty = db.scalar(select(func.count()).select_from(WorkspaceRecord)) == 0
                if empty:
                    seed(app.state.sessions)
            except Exception:
                logging.getLogger('priyo.preview').exception('preview_seed_failed')
        elif app.state.config.core_backend == 'local':
            # Lightweight core: Zammad calls are answered in-process from
            # Priyo's own tables (priyo_bridge.core). No Zammad needed.
            from .core.transport import local_transport
            app.state.native_transport = local_transport(app)
        # M1: in-process SLA sweep loop. Off unless
        # PRIYO_SLA_SWEEP_INTERVAL_SECONDS is set (dev/preview
        # default); started here so it dies with the process.
        from .sla_scheduler import start_sla_sweep_loop, stop_sla_sweep_loop
        start_sla_sweep_loop(app)
        try:
            yield
        finally:
            await stop_sla_sweep_loop(app)
            if owned:
                app.state.engine.dispose()

    app = FastAPI(title='Priyo CX Bridge', version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    if config is not None:
        app.state.config = config  # middleware may run before lifespan
    _freeze_modules(app, config)

    from .body_limit import BodyLimitMiddleware
    app.add_middleware(BodyLimitMiddleware)

    _export_hits = {}

    # D-T4: only real export downloads count — exact routes, never a
    # substring. Listing exports/schedules and refused (403) exports
    # do not burn quota; only successful (200) downloads are counted.
    import re as _re
    _export_download = _re.compile(
        r'^/cx/desk/(?:tickets/export|customer-directory/export'
        r'|setup/privacy/audit-log/export|privacy/export/\d+'
        r'|reports/exports/[^/]+\.csv)$')

    @app.middleware('http')
    async def security_headers(request, call_next):
        import logging as _logging
        import time as _time
        request_id = secrets.token_hex(8)
        # Bulk-export rate limit: 30 successful export downloads per
        # minute per caller. The caller is the socket peer unless a
        # trusted proxy is configured (client_ip.py) — forged
        # X-Real-IP/X-Forwarded-For headers mint no fresh buckets.
        export_ip = None
        if request.method == 'GET' and _export_download.match(request.url.path):
            from .client_ip import client_ip
            export_ip = client_ip(request)
            now = _time.monotonic()
            hits = [t for t in _export_hits.get(export_ip, []) if t > now - 60]
            _export_hits[export_ip] = hits
            if len(hits) >= 30:
                return JSONResponse({'detail': 'Too many exports. Wait a minute and try again.'},
                                    status_code=429, headers={'Retry-After': '60',
                                                              'X-Request-Id': request_id})
        response = await call_next(request)
        if export_ip is not None and response.status_code == 200:
            _export_hits.setdefault(export_ip, []).append(_time.monotonic())
            if len(_export_hits) > 10000:
                _export_hits.clear()
        response.headers['X-Request-Id'] = request_id
        if response.status_code >= 500:
            _logging.getLogger('priyo.bridge').error(
                'request_failed request_id=%s method=%s path=%s status=%s',
                request_id, request.method, request.url.path, response.status_code)
            from .platform_ops import record_error
            record_error(request_id, request.method, request.url.path, response.status_code)
        if request.url.path.startswith('/workspace/assets/') and response.status_code == 200:
            # Vite names every built asset by its content hash, so a changed file is a new URL: cache it for good
            # instead of re-sending the whole bundle on every visit. HTML and API answers stay no-store.
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        else:
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'; object-src 'none'"
        response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
        if request.url.path in ('/workspace/widget.js', '/workspace/widget.html'):
            response.headers['Cross-Origin-Resource-Policy'] = 'cross-origin'
        if request.url.path == '/workspace/widget.html':
            from .widget import stored_settings
            widget, _ = stored_settings(request)
            origins = ' '.join(widget.origins) if widget.enabled else ''
            socket_origin = request.app.state.config.public_origin.replace('http', 'ws', 1)
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                f"img-src 'self' data:; connect-src 'self' {socket_origin}; base-uri 'none'; form-action 'self'; object-src 'none'; "
                f"frame-ancestors 'self' {origins}"
            ).rstrip()
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        if request.method == 'POST' and ATTACHMENT_WRITE_PATH.fullmatch(request.url.path):
            # Validation errors can contain the raw message and base64 payload.
            return JSONResponse({'detail': 'Check the message and attachment limits.'}, status_code=422)
        # R-6: never leak validator internals ("Value error, …" prefix,
        # regex patterns) in the 422 copy; loc/type stay for clients.
        from fastapi.encoders import jsonable_encoder
        detail = []
        for item in error.errors():
            item = dict(item)
            item.pop('ctx', None)  # validator internals (pattern, error object)
            msg = str(item.get('msg') or '')
            if item.get('type') == 'string_pattern_mismatch':
                msg = 'Choose a valid value for this field.'
            elif msg.startswith('Value error, '):
                msg = msg[len('Value error, '):]
            item['msg'] = msg
            detail.append(item)
        return JSONResponse({'detail': jsonable_encoder(detail)}, status_code=422)

    @app.exception_handler(SQLAlchemyError)
    async def db_error(request, error):
        # Never return database URLs, queries, credentials or raw webhook content.
        return JSONResponse({'detail': 'Storage is unavailable. Retry this request.'}, status_code=503)

    def operator(request: Request):
        expected = 'Bearer ' + request.app.state.config.operator_token.get_secret_value()
        supplied = request.headers.get('authorization', '')
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(401, 'An operator token is required.')

    @app.get('/health/live')
    def live():
        return {'status': 'alive', 'version': __version__}

    @app.get('/health/ready')
    def ready(request: Request):
        checks = {'database': 'ok', 'schema': 'ok', 'worker': 'unknown'}
        try:
            with request.app.state.sessions() as db:
                revision = list(db.scalars(select(SchemaRevision.version)))
        except SQLAlchemyError:
            raise HTTPException(503, 'Database is unavailable.') from None
        if revision != [REVISION]:
            raise HTTPException(503, 'Database migration is required.')
        from .platform_ops import WORKER_STALE_SECONDS, in_process_tick_running, worker_heartbeat_age
        age = worker_heartbeat_age()
        # Worker state is reported, not gated: the web process can
        # serve while the worker restarts, and /admin/reliability is
        # where the alert lives. Local core ticks in-process (R-2).
        checks['worker'] = ('in-process' if in_process_tick_running(request.app)
                            else 'unknown' if age is None
                            else 'stale' if age > WORKER_STALE_SECONDS else 'ok')
        return {'status': 'ready', 'schema_revision': REVISION,
                'core_backend': request.app.state.config.core_backend, 'checks': checks,
                'worker_heartbeat_age_seconds': None if age is None else round(age, 1)}

    # Preview-only sample sessions (Vercel review deployments and the
    # local preview app). The frontend's "Open sample workspace" button
    # posts here; the cookie is what the fake native service in
    # priyo_bridge.preview checks. These routes are 404 unless
    # BRIDGE_PREVIEW=true, so production sign-in is never affected.
    @app.post('/cx/preview/session', dependencies=[Depends(mutation)])
    def preview_session(request: Request):
        if not request.app.state.config.preview:
            raise HTTPException(404, 'Preview is not enabled.')
        response = JSONResponse({'sample_session': True})
        response.set_cookie('priyo_preview', 'sample-supervisor', httponly=True, samesite='strict', path='/')
        return response

    @app.post('/cx/preview/customer-session', dependencies=[Depends(mutation)])
    def preview_customer_session(request: Request):
        if not request.app.state.config.preview:
            raise HTTPException(404, 'Preview is not enabled.')
        response = JSONResponse({'sample_session': True})
        response.set_cookie('priyo_preview', 'sample-customer', httponly=True, samesite='strict', path='/')
        return response

    @app.post('/webhooks/zammad', status_code=202)
    async def webhook(request: Request):
        config = request.app.state.config
        parts, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > config.max_body_bytes:
                raise HTTPException(413, 'Webhook payload exceeds the configured limit.')
            parts.append(chunk)
        raw = b''.join(parts)
        expected = 'sha256=' + hmac.new(config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(request.headers.get('x-hub-signature-256', '').encode(), expected.encode()):
            import logging as _logging
            _logging.getLogger('priyo.bridge').warning(
                'webhook_signature_rejected path=%s bytes=%s', request.url.path, size)
            raise HTTPException(401, 'Invalid webhook signature.')
        try:
            event_id, ticket = normalize(json.loads(raw))
        except (ValueError, ValidationError, RecursionError):
            raise HTTPException(422, 'A ticket with a valid id and timezone-aware updated_at is required.')
        with request.app.state.sessions() as db:
            event = InboxEvent(id=event_id, ticket_id=ticket['id'], source_updated_at=ticket['updated_at'], metadata_json=ticket)
            db.add(event)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                if db.get(InboxEvent, event_id) is None:
                    raise
                return {'event_id': event_id, 'duplicate': True}
        return {'event_id': event_id, 'duplicate': False}

    @app.get('/ops/queue', dependencies=[Depends(operator)])
    def queue(request: Request):
        with request.app.state.sessions() as db:
            counts = dict(db.execute(select(InboxEvent.status, func.count()).group_by(InboxEvent.status)).all())
            oldest = db.scalar(select(func.min(InboxEvent.received_at)).where(InboxEvent.status.in_(['pending', 'processing'])))
            return {'counts': counts, 'oldest_outstanding_received_at': oldest}

    @app.get('/ops/events', dependencies=[Depends(operator)])
    def events(request: Request, status: str | None = None, limit: int = 50):
        if limit < 1 or limit > 200 or status not in (None, 'pending', 'processing', 'processed', 'dead'):
            raise HTTPException(422, 'Use a valid status and a limit between 1 and 200.')
        query = select(InboxEvent).order_by(InboxEvent.received_at.desc()).limit(limit)
        if status:
            query = query.where(InboxEvent.status == status)
        with request.app.state.sessions() as db:
            return [{'id': e.id, 'ticket_id': e.ticket_id, 'status': e.status, 'attempts': e.attempts, 'received_at': e.received_at, 'error_code': e.error_code} for e in db.scalars(query)]

    @app.post('/ops/events/{event_id}/replay', dependencies=[Depends(operator)])
    def replay(event_id: str, request: Request):
        with request.app.state.sessions() as db:
            event = db.scalar(select(InboxEvent).where(InboxEvent.id == event_id).with_for_update())
            if event is None:
                raise HTTPException(404, 'Event not found.')
            if event.status not in ('dead', 'processed'):
                raise HTTPException(409, 'Only dead or processed events can be replayed.')
            event.status, event.attempts, event.error_code = 'pending', 0, None
            event.available_at, event.lease_until, event.lease_owner, event.processed_at = utcnow(), None, None, None
            db.add(Operation(id=secrets.token_hex(16), action='event.replay', event_id=event_id))
            db.commit()
        return {'event_id': event_id, 'status': 'pending'}

    # --- Scanner + quarantine operator routes (Phase 3) -------------------
    @app.get('/ops/scanner/status', dependencies=[Depends(operator)])
    def scanner_status_route(request: Request):
        """Operator-visible scanner health: freshness, database age, last update.

        The freshness gate is always reported as enforced. ``PING`` or
        an updater process running is never reported as freshness —
        only the daemon's loaded VERSION timestamp counts, and a stale
        or unconfirmed database still blocks every file release.
        """
        from datetime import datetime, timezone

        import socket as _socket

        config = request.app.state.config
        version = None
        if config.clamd_host:
            try:
                with _socket.create_connection((config.clamd_host, config.clamd_port), timeout=5) as connection:
                    connection.sendall(b'zVERSION\0')
                    version = scanner_reply(connection)
            except OSError:
                version = None
        moment = datetime.now(timezone.utc)
        with request.app.state.sessions() as db:
            last_update = latest_updater_run(db)
        from .scanner_updater import database_age_seconds

        return {
            'database_fresh': bool(version) and scanner_database_fresh(version, moment),
            'database_age_seconds': database_age_seconds(version, moment),
            'freshness_gate': 'enforced',
            'clamd_configured': bool(config.clamd_host),
            'last_update': last_update,
            'checked_at': moment.isoformat(),
        }

    @app.get('/ops/quarantine', dependencies=[Depends(operator)])
    def quarantine_list(request: Request, channel: str | None = None, status: str | None = 'quarantined', limit: int = 50):
        """List quarantined-file metadata (never bytes) for operator retrieval."""
        if limit < 1 or limit > 200 or (channel is not None and channel not in ('whatsapp', 'messenger', 'email', 'native', 'note', 'web', 'instagram', 'telegram', 'facebook', 'line', 'wechat', 'wecom', 'x', 'discord', 'sms', 'phone', 'webform')):
            raise HTTPException(422, 'Use a valid channel and a limit between 1 and 200.')
        with request.app.state.sessions() as db:
            return {'items': list_quarantine(db, channel=channel, status=status, limit=limit)}

    @app.get('/ops/quarantine/{record_id}', dependencies=[Depends(operator)])
    def quarantine_get(record_id: str, request: Request):
        """One quarantine record: metadata + storage_ref + retained_until.

        The bytes live in the operator-held quarantine store at
        ``storage_ref``; this route never returns file bytes.
        """
        with request.app.state.sessions() as db:
            record = get_quarantine(db, record_id)
        if record is None:
            raise HTTPException(404, 'Quarantine record not found.')
        return record

    @app.post('/ops/quarantine/purge-expired', dependencies=[Depends(operator)])
    def purge_expired(request: Request):
        """Purge quarantine metadata past the 90-day retention rule.

        Bridge bytes are never stored, so there are no bytes to delete
        here; the operator-held quarantine store must be purged
        alongside — see docs/OPERATIONS.md.
        """
        with request.app.state.sessions() as db:
            purged = purge_expired_quarantine(db)
            db.commit()
        return {'purged': purged, 'retention_days': 90}

    # Wave 3 platform ops first: /tickets/export must win over /tickets/{id}.
    from .platform_ops import router as platform_ops_router
    app.include_router(platform_ops_router)
    from .workspace import router
    app.include_router(router)
    from .inbox import router as inbox_router
    app.include_router(inbox_router)
    from .customers import router as customer_router
    app.include_router(customer_router)
    # Zoho rebuild consolidation — increment 19 (customer directory)
    # and increment 22 (contracts + support plans; contracts is
    # registered before any route that could shadow
    # /desk/contracts/{contract_id}).
    from .customer_directory import router as customer_directory_router
    app.include_router(customer_directory_router)
    from .customer_merge import router as customer_merge_router
    app.include_router(customer_merge_router)
    from .inbox_assignment import admin_router as inbox_admin_router, router as inbox_team_router
    app.include_router(inbox_admin_router)
    app.include_router(inbox_team_router)
    from .labels import router as labels_router
    app.include_router(labels_router)
    from .composer_extras import router as composer_extras_router
    app.include_router(composer_extras_router)
    from .chat_extras import admin_router as website_chat_router, router as chat_extras_router
    app.include_router(chat_extras_router)
    app.include_router(website_chat_router)
    from .csat_email import router as csat_email_router
    app.include_router(csat_email_router)
    from .contracts import router as contracts_router
    app.include_router(contracts_router)
    # Zoho rebuild consolidation — increment 20 (activities).
    from .activities import router as activities_router
    app.include_router(activities_router)
    # Zoho rebuild consolidation — increment 24 (reports / analytics).
    from .reports_analytics import router as reports_analytics_router
    app.include_router(reports_analytics_router)
    from .saved_replies import router as saved_replies_router
    app.include_router(saved_replies_router)
    from .knowledge_insert import router as knowledge_insert_router
    app.include_router(knowledge_insert_router)
    from .portal import router as portal_router
    app.include_router(portal_router)
    from .onboarding import router as onboarding_router
    app.include_router(onboarding_router)
    from .portal_reply import router as portal_reply_router
    app.include_router(portal_reply_router)
    from .portal_create import router as portal_create_router
    app.include_router(portal_create_router)
    from .portal_notifications import router as portal_notifications_router
    app.include_router(portal_notifications_router)
    from .portal_csat import router as portal_csat_router
    app.include_router(portal_csat_router)
    from .case_links import router as case_links_router
    app.include_router(case_links_router)
    from .bulk_actions import router as bulk_actions_router
    app.include_router(bulk_actions_router)
    # Zoho rebuild consolidation — increment 16 (tickets core).
    from .ticket_fields import router as ticket_fields_router
    app.include_router(ticket_fields_router)
    from .ticket_merge import router as ticket_merge_router
    app.include_router(ticket_merge_router)
    from .ticket_duplicates import router as ticket_duplicates_router
    app.include_router(ticket_duplicates_router)
    from .ticket_collaboration import router as ticket_collaboration_router
    app.include_router(ticket_collaboration_router)
    from .ticket_resolutions import router as ticket_resolutions_router
    app.include_router(ticket_resolutions_router)
    from .scheduled_replies import router as scheduled_replies_router
    app.include_router(scheduled_replies_router)
    from .ticket_queues import router as ticket_queues_router
    app.include_router(ticket_queues_router)
    from .ticket_views import router as ticket_views_router
    app.include_router(ticket_views_router)
    from .ticket_actions import router as ticket_actions_router
    app.include_router(ticket_actions_router)
    from .macros import router as macros_router
    app.include_router(macros_router)
    from .ticket_attributes import router as ticket_attributes_router  # round 2.6: custom attribute values
    app.include_router(ticket_attributes_router)
    from .agent_status import router as agent_status_router  # round 2.7: agent status and auto-away
    app.include_router(agent_status_router)
    from .notification_prefs import router as notification_prefs_router  # round 2.8: notification choices
    app.include_router(notification_prefs_router)
    from .api_tokens import router as api_tokens_router  # round 2.9: personal API tokens
    from .api_tokens import public_api as core_public_api_router
    app.include_router(api_tokens_router)
    app.include_router(core_public_api_router)
    from .reports_inbox import router as inbox_reports_router  # round 2.10
    app.include_router(inbox_reports_router)
    from .sla_routing import router as sla_routing_router
    app.include_router(sla_routing_router)
    # Zoho rebuild consolidation — increment 28 (SLA enforcement,
    # auto-routing, presence, portal accounts), after sla_routing.
    from .sla_enforcement import router as sla_enforcement_router
    app.include_router(sla_enforcement_router)
    from .auto_routing import router as auto_routing_router
    app.include_router(auto_routing_router)
    from .presence import router as presence_router
    app.include_router(presence_router)
    from .portal_account import router as portal_account_router
    app.include_router(portal_account_router)
    # Zoho rebuild consolidation — increment 25 (automation).
    from .automation import router as automation_router
    app.include_router(automation_router)
    from .gamification import router as gamification_router
    app.include_router(gamification_router)
    from .consent import router as consent_router
    app.include_router(consent_router)
    from .community import router as community_router
    app.include_router(community_router)
    from .copilot import router as copilot_router
    app.include_router(copilot_router)
    from .custom_objects import router as custom_objects_router
    app.include_router(custom_objects_router)
    from .capacity import router as capacity_router
    app.include_router(capacity_router)
    from .campaigns import router as campaigns_router
    app.include_router(campaigns_router)
    from .migrations import router as migrations_router
    app.include_router(migrations_router)
    from .ai_eval import router as ai_eval_router
    app.include_router(ai_eval_router)
    from .ai_eval_programme import router as ai_eval_programme_router
    app.include_router(ai_eval_programme_router)
    from .qa_calibration import router as qa_calibration_router
    app.include_router(qa_calibration_router)
    from .privacy import router as privacy_router
    app.include_router(privacy_router)
    from .staff_notifications import router as staff_notifications_router
    app.include_router(staff_notifications_router)
    from .knowledge_author import router as knowledge_author_router
    app.include_router(knowledge_author_router)
    from .knowledge_manage import router as knowledge_manage_router
    app.include_router(knowledge_manage_router)
    from .knowledge_guided import router as knowledge_guided_router
    app.include_router(knowledge_guided_router)
    # Zoho rebuild consolidation — increment 29 (KB gallery, KB
    # insights, chat operations), after the knowledge routers.
    from .kb_gallery import router as kb_gallery_router
    app.include_router(kb_gallery_router)
    from .kb_insights import router as kb_insights_router
    app.include_router(kb_insights_router)
    from .chat_ops import router as chat_ops_router
    app.include_router(chat_ops_router)
    from .time_tracking import router as time_tracking_router
    app.include_router(time_tracking_router)
    from .coaching import router as coaching_router
    app.include_router(coaching_router)
    from .channel_adapter import router as channel_adapter_router
    app.include_router(channel_adapter_router)
    from .connections import router as connections_router
    app.include_router(connections_router)
    # Zoho rebuild consolidation — increment 23 (social + IM hub) and
    # increment 27 (ecosystem / marketplace), next to connections.
    from .social import router as social_router
    app.include_router(social_router)
    from .im_hub import router as im_hub_router
    app.include_router(im_hub_router)
    from .ecosystem import router as ecosystem_router
    app.include_router(ecosystem_router)
    from .webhooks import router as webhooks_router
    app.include_router(webhooks_router)
    # Zoho rebuild consolidation — increment 17 (HQ dashboard, Team
    # Feeds, top bar).
    from .hq import router as hq_router
    app.include_router(hq_router)
    # Zoho rebuild consolidation — increment 26 (Settings / admin):
    # seven setup routers.
    from .setup_org import router as setup_org_router
    app.include_router(setup_org_router)
    from .setup_people import router as setup_people_router
    app.include_router(setup_people_router)
    from .setup_custom import router as setup_custom_router
    app.include_router(setup_custom_router)
    from .setup_data import router as setup_data_router
    app.include_router(setup_data_router)
    from .setup_dev import router as setup_dev_router
    app.include_router(setup_dev_router)
    from .setup_privacy import router as setup_privacy_router
    app.include_router(setup_privacy_router)
    from .setup_personal import router as setup_personal_router
    app.include_router(setup_personal_router)
    from .live_chat import router as live_chat_router
    app.include_router(live_chat_router)
    from .admin_governance import router as admin_governance_router
    app.include_router(admin_governance_router)
    from .surveys import router as surveys_router
    app.include_router(surveys_router)
    from .workforce import router as workforce_router
    app.include_router(workforce_router)
    from .admin_security import router as admin_security_router
    app.include_router(admin_security_router)
    from .reminders import router as reminders_router
    app.include_router(reminders_router)
    from .widget import router as widget_router
    app.include_router(widget_router)
    from .outbound_guard import router as outbound_guard_router
    app.include_router(outbound_guard_router)
    # Lightweight core sign-in (404 unless BRIDGE_CORE_BACKEND=local).
    from .core.auth import router as core_auth_router
    app.include_router(core_auth_router)
    from .core.mail_admin import router as core_mail_router
    app.include_router(core_mail_router)
    # Wave 2 E2: SendGrid API + Custom SMTP (Advanced) email connections.
    from .core.sendgrid import hooks as core_sendgrid_hooks, router as core_sendgrid_router
    app.include_router(core_sendgrid_router)
    app.include_router(core_sendgrid_hooks)
    from .core.smtp_advanced import router as core_smtp_advanced_router
    app.include_router(core_smtp_advanced_router)
    # Wave 2 integration: SendGrid/SMTP providers on the E1 platform.
    from .core import channel_integration  # noqa: F401
    from .core.knowledge import router as core_help_router
    app.include_router(core_help_router)
    from .core.setup_admin import router as core_setup_router
    app.include_router(core_setup_router)
    from .core.channels_admin import hooks as core_channel_hooks, router as core_channels_router
    app.include_router(core_channels_router)
    app.include_router(core_channel_hooks)
    # Channel platform (Wave 2 E1): connection cards, token vault, webhook
    # gateway, Google/Microsoft OAuth email + forwarding address.
    from .core.channel_platform_admin import hooks as channel_platform_hooks, router as channel_platform_router
    app.include_router(channel_platform_router)
    app.include_router(channel_platform_hooks)
    from .core.messenger import hooks as core_messenger_hooks, router as core_messenger_router
    app.include_router(core_messenger_router)
    app.include_router(core_messenger_hooks)
    # WhatsApp Embedded Signup + shared Meta webhook (core/whatsapp.py).
    from .core.whatsapp import hooks as whatsapp_hooks, router as whatsapp_router
    app.include_router(whatsapp_router)
    app.include_router(whatsapp_hooks)
    from .core.import_admin import router as core_import_router
    app.include_router(core_import_router)
    # Website live chat socket (/ws); answers only with BRIDGE_CORE_BACKEND=local.
    from .chat_socket import router as chat_socket_router
    app.include_router(chat_socket_router)
    # Live desk updates (server-sent events); answers only with BRIDGE_CORE_BACKEND=local.
    from .desk_stream import router as desk_stream_router
    app.include_router(desk_stream_router)
    from pathlib import Path
    static = Path(__file__).parent / "static"
    if static.is_dir():
        from fastapi.staticfiles import StaticFiles
        app.mount("/workspace", StaticFiles(directory=static, html=True), name="workspace")
    from fastapi.responses import FileResponse
    license_path = Path(__file__).parent.parent / "LICENSE"
    if license_path.is_file():
        @app.get("/license")
        def license_text():
            return FileResponse(license_path, media_type="text/plain")

    class StripPriyoPrefixMiddleware:
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            if scope['type'] in ('http', 'websocket'):
                path = scope.get('path', '')
                if path == '/priyo' or path.startswith('/priyo/'):
                    scope = dict(scope)
                    scope['path'] = path[6:] or '/'
                    raw_path = scope.get('raw_path')
                    if isinstance(raw_path, (bytes, bytearray)) and raw_path.startswith(b'/priyo'):
                        scope['raw_path'] = raw_path[6:] or b'/'
            await self.inner(scope, receive, send)

    app.add_middleware(StripPriyoPrefixMiddleware)
    return app


app = create_app()
