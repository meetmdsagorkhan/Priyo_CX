"""Platform operations (Wave 3): ticket export + reliability surface.

* ``GET /cx/desk/tickets/export`` — manager-only CSV/JSON export of
  tickets in departments the manager can read (server-side gate; a
  plain agent or Viewer calling it directly gets 403). Capped and
  audited. Local core only: the rows come from core tables.
* ``GET /cx/desk/admin/reliability`` — manager-only alert surface:
  worker heartbeat age, outbox/inbox queue states, dead-letter
  counts, recent structured server errors (in-process ring buffer,
  see api.py), and a plain ``alerts`` list. No external monitoring
  service is claimed; this is the in-admin surface an operator checks.
"""
import csv
import io
import os
import secrets
import time
from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select

from .db import InboxEvent, Operation, utcnow
from .native import manager
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')
EXPORT_CAP = 5000
WORKER_HEARTBEAT = '/tmp/priyo-worker-heartbeat'
WORKER_STALE_SECONDS = 180

# Recent server errors, filled by api.py's middleware (structured log
# hook). Bounded ring; process-local by design and labelled as such.
RECENT_ERRORS = []
RECENT_ERRORS_CAP = 50


def record_error(request_id, method, path, status):
    RECENT_ERRORS.append({'request_id': request_id, 'method': method, 'path': path,
                          'status': status, 'at': timestamp(utcnow())})
    del RECENT_ERRORS[:-RECENT_ERRORS_CAP]


def _readable(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


@router.get('/tickets/export')
def export_tickets(request: Request, format: str = Query(default='csv', pattern='^(csv|json)$'),
                   state: str = Query(default='', max_length=20),
                   limit: int = Query(default=EXPORT_CAP, ge=1, le=EXPORT_CAP),
                   user=Depends(manager)):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(409, 'Ticket export needs the local core.')
    from .core.models import CoreGroup, CoreTicket, CoreUser
    readable = _readable(user)
    with request.app.state.sessions.begin() as db:
        query = (select(CoreTicket).where(CoreTicket.group_id.in_(readable or {-1}),
                                          CoreTicket.deleted_at.is_(None))
                 .order_by(CoreTicket.id).limit(limit))
        if state:
            query = query.where(CoreTicket.state == state)
        tickets = list(db.scalars(query))
        groups = {g.id: g.name for g in db.scalars(select(CoreGroup))}
        people = {u.id: (f'{u.firstname} {u.lastname}'.strip() or u.email or '')
                  for u in db.scalars(select(CoreUser).where(
                      CoreUser.id.in_({t.customer_id for t in tickets} | {t.owner_id for t in tickets} or {-1})))}
        rows = [{'id': t.id, 'number': t.number, 'title': t.title, 'state': t.state,
                 'priority': t.priority, 'department': groups.get(t.group_id, ''),
                 'customer': people.get(t.customer_id, ''), 'owner': people.get(t.owner_id, ''),
                 'channel': t.channel, 'created_at': timestamp(t.created_at),
                 'updated_at': timestamp(t.updated_at)} for t in tickets]
        db.add(Operation(id=secrets.token_hex(16), action='tickets.exported',
                         event_id=f'user:{user.id}'))
    if format == 'json':
        return {'items': rows, 'count': len(rows), 'cap': EXPORT_CAP}
    buffer = io.StringIO()
    fields = ['id', 'number', 'title', 'state', 'priority', 'department', 'customer',
              'owner', 'channel', 'created_at', 'updated_at']
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    from .csv_safe import safe_csv_dict
    writer.writerows(safe_csv_dict(row) for row in rows)  # D-T3
    return Response(content=buffer.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="priyo-tickets.csv"'})


def worker_heartbeat_age(path=WORKER_HEARTBEAT):
    try:
        return max(0.0, time.time() - os.path.getmtime(path))
    except OSError:
        return None


def in_process_tick_running(app):
    """Local core runs background work in-process (sla_scheduler tick);
    the heartbeat file belongs to the separate worker container, which
    local core does not have. Alerting on the missing file while the
    tick demonstrably runs is a false positive (R-2)."""
    if getattr(app.state.config, 'core_backend', None) != 'local':
        return False
    task = getattr(app.state, 'sla_sweep_task', None)
    return task is not None and not task.done()


@router.get('/admin/reliability')
def reliability(request: Request, user=Depends(manager)):
    alerts = []
    age = worker_heartbeat_age()
    tick_running = in_process_tick_running(request.app)
    if tick_running:
        pass  # background work runs in this process; no worker file expected
    elif age is None:
        alerts.append('Worker heartbeat not seen on this host; background mail/automation may not be running.')
    elif age > WORKER_STALE_SECONDS:
        alerts.append(f'Worker heartbeat is {int(age)}s old; background work may be stuck.')
    with request.app.state.sessions() as db:
        inbox = dict(db.execute(select(InboxEvent.status, func.count()).group_by(InboxEvent.status)).all())
        outbox, jobs, pipeline = {}, {}, None
        if request.app.state.config.core_backend == 'local':
            # A2-F-4: automation/notification backlog must be visible
            # here, not inferred from empty counts.
            from .core_events import event_pipeline_status
            pipeline = event_pipeline_status(db)
            from .core.models import CoreJob, CoreOutbox
            outbox = dict(db.execute(select(CoreOutbox.state, func.count()).group_by(CoreOutbox.state)).all())
            stuck_jobs = db.scalar(select(func.count()).select_from(CoreJob)
                                   .where(CoreJob.attempts >= 5)) or 0
            jobs = {'total': db.scalar(select(func.count()).select_from(CoreJob)) or 0,
                    'attempts_5_or_more': stuck_jobs}
            if stuck_jobs:
                alerts.append(f'{stuck_jobs} background job(s) have failed 5+ times; see last_error on core_jobs.')
    if inbox.get('dead'):
        alerts.append(f"{inbox['dead']} webhook event(s) are dead-lettered; replay from /ops/events.")
    if outbox.get('failed') or outbox.get('uncertain'):
        alerts.append(f"Outbox has {outbox.get('failed', 0)} failed and {outbox.get('uncertain', 0)} "
                      'uncertain message(s); check delivery before resending.')
    if pipeline is not None and pipeline['stalled']:
        alerts.append(f"Event pipeline is behind: {pipeline['backlog']} event(s) waiting"
                      + (f", oldest {int(pipeline['oldest_backlog_age_seconds'])}s old"
                         if pipeline['oldest_backlog_age_seconds'] is not None else '')
                      + '; automation and notifications are delayed.')
    if pipeline is not None and pipeline['dead_lettered_count']:
        alerts.append(f"{pipeline['dead_lettered_count']} event(s) were dead-lettered after repeated "
                      'failures; see event_pipeline.dead_lettered.')
    recent = list(reversed(RECENT_ERRORS[-20:]))
    if recent:
        alerts.append(f'{len(recent)} recent server error(s) in this process; see recent_errors (request_id in logs).')
    return {'checked_at': timestamp(utcnow()),
            'worker': {'heartbeat_age_seconds': None if age is None else round(age, 1),
                       'stale_after_seconds': WORKER_STALE_SECONDS,
                       'status': 'in-process' if tick_running else 'unknown' if age is None else 'stale' if age > WORKER_STALE_SECONDS else 'ok'},
            'inbox_events': inbox, 'outbox': outbox, 'jobs': jobs,
            'event_pipeline': pipeline,
            'recent_errors': recent, 'recent_errors_scope': 'this process only, last 50',
            'alerts': alerts,
            'health': {'live': '/health/live', 'ready': '/health/ready'}}
