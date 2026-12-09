import hashlib
import hmac
import json
import secrets
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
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


def create_app(config=None, engine=None, session_factory=None):
    @asynccontextmanager
    async def lifespan(app):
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

    from .body_limit import BodyLimitMiddleware
    app.add_middleware(BodyLimitMiddleware)

    @app.middleware('http')
    async def security_headers(request, call_next):
        response = await call_next(request)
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
        return await request_validation_exception_handler(request, error)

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
        with request.app.state.sessions() as db:
            revision = list(db.scalars(select(SchemaRevision.version)))
            if revision != [REVISION]:
                raise HTTPException(503, 'Database migration is required.')
        return {'status': 'ready', 'schema_revision': REVISION}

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
