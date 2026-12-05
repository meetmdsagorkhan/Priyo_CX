"""Headquarters dashboard, Team Feeds, global search, notification centre
and preferences (Zoho rebuild, increment 17).

Zoho Desk audit sections: top bar (global search, quick-add, notifications,
preferences, app launcher), §1 HQ dashboard (builder, 10 prebuilt
dashboards, KPI cards, widgets/embeds, scope + customize), §2 Team Feeds.

Design rules carried over from the rest of Priyo_CX:
- Nothing here is live-connected or sent anywhere. Feed posts, dashboards
  and preferences are bridge records; the notification centre only reads
  the existing staff-notifications projection.
- Every dashboard widget resolves independently. A failed section returns
  ``{'error': ...}`` for that section only — never a blank page and never
  a whole-dashboard 503 because one native count failed. That is the
  deliberate fix for the audit's "Reports are still loading..." spinner
  and blank-iframe pages.
- No numbers are invented. A KPI or widget whose aggregate does not exist
  yet (today's ticket status/trends, response-time and SLA aggregates)
  is listed in the catalogue as unavailable with the reason, and cannot
  be added — the dashboard never shows a made-up chart.
- All datetime comparisons use ``workspace.timestamp()`` (SQLite drops
  tzinfo on read-back; naive/aware comparisons crash).
- Schema revision stays 6: all new state is ``WorkspaceRecord`` kinds
  (``hq_dashboards``, ``hq_feed_posts``, ``hq_notification_reads``,
  ``hq_preferences``). No migration.
"""
import secrets
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows, person_name, queue_parameters, result, ticket_filter_assets, ticket_summary
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/hq')

MAX_COMPONENTS = 12
MAX_FEED_BODY = 2000
MAX_DASHBOARD_NAME = 80

# ---------------------------------------------------------------------------
# Catalogue: the 10 prebuilt dashboards from the Zoho audit (§1), in Priyo
# wording, plus the KPI-card and widget library. ``available: False`` means
# the underlying aggregate does not exist in the bridge yet (inc-24 owns
# the daily-counts and response/SLA aggregates); those entries are listed
# so the gap is visible, and cannot be added to a dashboard.
# ---------------------------------------------------------------------------

KPI_CARDS = {
    'total': {'slug': 'total', 'name': 'Total tickets', 'hint': 'All tickets visible to you', 'available': True},
    'open': {'slug': 'open', 'name': 'Open tickets', 'hint': 'New and open tickets', 'available': True},
    'unassigned': {'slug': 'unassigned', 'name': 'Unassigned tickets', 'hint': 'Open tickets with no owner', 'available': True},
    'high_priority': {'slug': 'high_priority', 'name': 'High-priority tickets', 'hint': 'Open high-priority tickets', 'available': True},
    'closed': {'slug': 'closed', 'name': 'Closed tickets', 'hint': 'Resolved tickets', 'available': True},
    'happiness': {'slug': 'happiness', 'name': 'Happiness rate', 'hint': 'Satisfied share of CSAT ratings', 'available': True},
}

WIDGETS = {
    'channels': {'slug': 'channels', 'name': 'Workload by channel', 'hint': 'Open tickets per channel', 'available': True},
    'trend': {'slug': 'trend', 'name': 'Queue trend', 'hint': 'Counts per refresh while this page is open (session only)', 'available': True},
    'csat': {'slug': 'csat', 'name': 'Customer satisfaction', 'hint': 'CSAT distribution and recent comments', 'available': True},
    'time': {'slug': 'time', 'name': 'Time & effort', 'hint': 'Logged minutes, total and billable', 'available': True},
    'leaderboard': {'slug': 'leaderboard', 'name': 'Quality recognition', 'hint': 'Agent XP, level and QA averages', 'available': True},
    'knowledge': {'slug': 'knowledge', 'name': 'Knowledge base', 'hint': 'Draft status, published articles, top categories', 'available': True},
    'today_status': {'slug': 'today_status', 'name': "Today's ticket status", 'hint': 'Tickets created today by status', 'available': False, 'needs': 'Daily-counts endpoint (increment 24). No per-day volume history exists yet.'},
    'today_trends': {'slug': 'today_trends', 'name': "Today's ticket trends", 'hint': 'Tickets created today, by hour', 'available': False, 'needs': 'Daily-counts endpoint (increment 24). No per-day volume history exists yet.'},
    'sla': {'slug': 'sla', 'name': 'Ticket SLA details', 'hint': 'SLA breach and response aggregates', 'available': False, 'needs': 'SLA aggregate endpoint (increment 24). Per-ticket SLA status exists; no team aggregate yet.'},
}

PREBUILT = [
    {'slug': 'overview', 'name': 'Overview', 'description': 'Headline queue counts, satisfaction and channel mix.', 'available': True,
     'components': [('kpi', 'total'), ('kpi', 'open'), ('kpi', 'closed'), ('kpi', 'happiness'), ('widget', 'channels'), ('widget', 'trend')]},
    {'slug': 'knowledge', 'name': 'Knowledge base', 'description': 'Article drafts, published articles and top categories.', 'available': True,
     'components': [('widget', 'knowledge'), ('kpi', 'happiness'), ('widget', 'csat')]},
    {'slug': 'agents_performance', 'name': 'Agent performance', 'description': 'Quality recognition and logged effort per agent.', 'available': True,
     'components': [('widget', 'leaderboard'), ('widget', 'time')]},
    {'slug': 'all_tickets', 'name': 'All tickets', 'description': 'Every ticket count, channel mix and satisfaction.', 'available': True,
     'components': [('kpi', 'total'), ('kpi', 'open'), ('kpi', 'closed'), ('widget', 'channels'), ('widget', 'csat')]},
    {'slug': 'ticket_insights', 'name': 'Ticket insights', 'description': 'What customers say and where agent time goes.', 'available': True,
     'components': [('widget', 'csat'), ('widget', 'time'), ('kpi', 'happiness')]},
    {'slug': 'ticket_categories', 'name': 'Ticket categories', 'description': 'Open workload grouped by channel. Ticket categories are not a Priyo field yet, so channels are the grouping.', 'available': True,
     'components': [('widget', 'channels'), ('kpi', 'total'), ('kpi', 'open')]},
    {'slug': 'response_time', 'name': 'Ticket response time', 'description': 'First-response and resolution times across the team.', 'available': False,
     'needs': 'Response/resolution-time aggregate endpoint (increment 24). Only per-ticket SLA clocks exist today.',
     'components': []},
    {'slug': 'agent_load', 'name': 'Agent load', 'description': 'Open tickets per agent and logged effort. Pick a department to load per-agent numbers.', 'available': True,
     'components': [('widget', 'leaderboard'), ('widget', 'time')]},
    {'slug': 'sla_metrics', 'name': 'SLA metrics', 'description': 'SLA performance across policies and teams.', 'available': False,
     'needs': 'SLA aggregate endpoint (increment 24). Per-ticket SLA status exists; no team aggregate yet.',
     'components': []},
    {'slug': 'open_tickets', 'name': 'Open tickets', 'description': 'The open queue at a glance: counts and channel mix.', 'available': True,
     'components': [('kpi', 'open'), ('kpi', 'unassigned'), ('kpi', 'high_priority'), ('widget', 'channels')]},
]


def _catalogue():
    return {
        'prebuilt': [{k: v for k, v in item.items()} for item in PREBUILT],
        'kpi_cards': [dict(KPI_CARDS[key]) for key in KPI_CARDS],
        'widgets': [dict(WIDGETS[key]) for key in WIDGETS],
    }


def _prebuilt(slug):
    return next((item for item in PREBUILT if item['slug'] == slug), None)


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _default_group(user):
    groups = sorted(_readable_groups(user))
    return groups[0] if groups else 1


def _dashboard_view(row):
    data = row.data or {}
    return {
        'id': row.id, 'name': data.get('name'), 'scope': data.get('scope', 'workspace'),
        'owner_id': row.author_id, 'read_only': False,
        'components': list(data.get('components') or []),
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
    }


def _prebuilt_view(item):
    return {
        'id': 'prebuilt:' + item['slug'], 'slug': item['slug'], 'name': item['name'],
        'description': item['description'], 'scope': 'workspace', 'owner_id': None,
        'read_only': True, 'available': item['available'], 'needs': item.get('needs'),
        'components': [{'id': 'prebuilt-' + item['slug'] + '-' + str(n), 'type': kind, 'component': slug}
                       for n, (kind, slug) in enumerate(item['components'])],
    }


def _get_dashboard(db, dashboard_id, user):
    if dashboard_id.startswith('prebuilt:'):
        item = _prebuilt(dashboard_id[len('prebuilt:'):])
        if item is None:
            raise HTTPException(404, 'Dashboard not found.')
        return ('prebuilt', item)
    row = db.get(WorkspaceRecord, dashboard_id)
    if row is None or row.kind != 'hq_dashboards':
        raise HTTPException(404, 'Dashboard not found.')
    if row.group_id not in _readable_groups(user) and row.author_id != user.id:
        raise HTTPException(403, 'You do not have access to this dashboard.')
    return ('custom', row)


# ---------------------------------------------------------------------------
# Dashboards
# ---------------------------------------------------------------------------

class DashboardPayload(StrictModel):
    name: str = Field(min_length=1, max_length=MAX_DASHBOARD_NAME)
    scope: Literal['mine', 'workspace'] = 'workspace'
    copy_from: str = Field(default='', max_length=120)


class DashboardUpdate(StrictModel):
    name: str = Field(min_length=1, max_length=MAX_DASHBOARD_NAME)
    scope: Literal['mine', 'workspace'] = 'workspace'


class ComponentPayload(StrictModel):
    type: Literal['kpi', 'widget']
    component: str = Field(min_length=1, max_length=40)


class MovePayload(StrictModel):
    direction: Literal['up', 'down']


@router.get('/dashboards')
def list_dashboards(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    if not readable:
        return {'catalogue': _catalogue(), 'dashboards': [_prebuilt_view(item) for item in PREBUILT]}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'hq_dashboards', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.updated_at.desc())
        ))
    customs = [_dashboard_view(row) for row in rows
               if row.data.get('scope') == 'workspace' or row.author_id == user.id]
    return {'catalogue': _catalogue(), 'dashboards': [_prebuilt_view(item) for item in PREBUILT] + customs}


@router.post('/dashboards', status_code=201, dependencies=[Depends(mutation)])
def create_dashboard(payload: DashboardPayload, request: Request, user=Depends(identity)):
    components = []
    if payload.copy_from:
        if not payload.copy_from.startswith('prebuilt:'):
            raise HTTPException(422, 'copy_from must name a prebuilt dashboard.')
        item = _prebuilt(payload.copy_from[len('prebuilt:'):])
        if item is None:
            raise HTTPException(404, 'Dashboard template not found.')
        if not item['available']:
            raise HTTPException(422, 'That dashboard is not available yet: ' + (item.get('needs') or 'its data is not built yet.'))
        components = [{'id': secrets.token_hex(8), 'type': kind, 'component': slug} for kind, slug in item['components']]
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='hq_dashboards', group_id=_default_group(user),
        ticket_id=None, author_id=user.id,
        data={'name': payload.name, 'scope': payload.scope, 'components': components},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _dashboard_view(row)


@router.get('/dashboards/{dashboard_id}')
def get_dashboard(dashboard_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
    if kind == 'prebuilt':
        if not target['available']:
            raise HTTPException(422, 'That dashboard is not available yet: ' + (target.get('needs') or 'its data is not built yet.'))
        return _prebuilt_view(target)
    return _dashboard_view(target)


@router.put('/dashboards/{dashboard_id}', dependencies=[Depends(mutation)])
def update_dashboard(dashboard_id: str, payload: DashboardUpdate, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
        if kind == 'prebuilt':
            raise HTTPException(422, 'Prebuilt dashboards cannot be changed. Copy one to customise it.')
        if target.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the dashboard owner or a manager can change it.')
        target.data = {**target.data, 'name': payload.name, 'scope': payload.scope}
        target.updated_at = utcnow()
        db.flush()
        return _dashboard_view(target)


@router.post('/dashboards/{dashboard_id}/delete', dependencies=[Depends(mutation)])
def delete_dashboard(dashboard_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
        if kind == 'prebuilt':
            raise HTTPException(422, 'Prebuilt dashboards cannot be deleted.')
        if target.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the dashboard owner or a manager can delete it.')
        db.delete(target)
    return {'status': 'deleted'}


@router.post('/dashboards/{dashboard_id}/components', status_code=201, dependencies=[Depends(mutation)])
def add_component(dashboard_id: str, payload: ComponentPayload, request: Request, user=Depends(identity)):
    catalogue = KPI_CARDS if payload.type == 'kpi' else WIDGETS
    entry = catalogue.get(payload.component)
    if entry is None:
        raise HTTPException(422, 'Unknown component.')
    if not entry['available']:
        raise HTTPException(422, 'That component is not available yet: ' + (entry.get('needs') or 'its data is not built yet.'))
    with request.app.state.sessions.begin() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
        if kind == 'prebuilt':
            raise HTTPException(422, 'Prebuilt dashboards cannot be changed. Copy one to customise it.')
        if target.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the dashboard owner or a manager can change it.')
        components = list(target.data.get('components') or [])
        if any(item.get('type') == payload.type and item.get('component') == payload.component for item in components):
            raise HTTPException(409, 'That component is already on this dashboard.')
        if len(components) >= MAX_COMPONENTS:
            raise HTTPException(422, f'Dashboards hold at most {MAX_COMPONENTS} components.')
        added = {'id': secrets.token_hex(8), 'type': payload.type, 'component': payload.component}
        components.append(added)
        target.data = {**target.data, 'components': components}
        target.updated_at = utcnow()
        db.flush()
        return {'component': added, 'dashboard': _dashboard_view(target)}


@router.post('/dashboards/{dashboard_id}/components/{component_id}/delete', dependencies=[Depends(mutation)])
def remove_component(dashboard_id: str, component_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
        if kind == 'prebuilt':
            raise HTTPException(422, 'Prebuilt dashboards cannot be changed. Copy one to customise it.')
        if target.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the dashboard owner or a manager can change it.')
        components = list(target.data.get('components') or [])
        kept = [item for item in components if item.get('id') != component_id]
        if len(kept) == len(components):
            raise HTTPException(404, 'Component not found on this dashboard.')
        target.data = {**target.data, 'components': kept}
        target.updated_at = utcnow()
        db.flush()
        return {'dashboard': _dashboard_view(target)}


@router.post('/dashboards/{dashboard_id}/components/{component_id}/move', dependencies=[Depends(mutation)])
def move_component(dashboard_id: str, component_id: str, payload: MovePayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
        if kind == 'prebuilt':
            raise HTTPException(422, 'Prebuilt dashboards cannot be changed. Copy one to customise it.')
        if target.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the dashboard owner or a manager can change it.')
        components = list(target.data.get('components') or [])
        index = next((n for n, item in enumerate(components) if item.get('id') == component_id), None)
        if index is None:
            raise HTTPException(404, 'Component not found on this dashboard.')
        other = index - 1 if payload.direction == 'up' else index + 1
        if other < 0 or other >= len(components):
            raise HTTPException(422, 'That component cannot move further in that direction.')
        components[index], components[other] = components[other], components[index]
        target.data = {**target.data, 'components': components}
        target.updated_at = utcnow()
        db.flush()
        return {'dashboard': _dashboard_view(target)}


# ---------------------------------------------------------------------------
# Dashboard data — each section resolves independently; a failed section
# returns {'error': ...} and the rest still render.
# ---------------------------------------------------------------------------

def _native_count(user, assets, view, owner_id=None):
    params = queue_parameters(user, view=view, assets=assets)
    if params is None:
        return 0
    if owner_id is not None:
        params['condition[ticket.owner_id][operator]'] = 'is'
        params['condition[ticket.owner_id][value][]'] = [str(owner_id)]
    params['only_total_count'] = 'true'
    data = result(user.client.get('/api/v1/tickets/search', params=params))
    if not isinstance(data, dict) or type(data.get('total_count')) is not int or data['total_count'] < 0:
        raise HTTPException(503, 'Native ticket counts are unavailable.')
    return data['total_count']


def _section(call):
    try:
        return call()
    except HTTPException as error:
        return {'error': error.detail if isinstance(error.detail, str) else 'That section could not be loaded.'}
    except Exception:
        return {'error': 'That section could not be loaded.'}


@router.get('/dashboards/{dashboard_id}/data')
def dashboard_data(dashboard_id: str, scope: Literal['mine', 'workspace'] = 'workspace',
                   group_id: int | None = Query(default=None, gt=0),
                   request: Request = None, user=Depends(identity)):
    with request.app.state.sessions() as db:
        kind, target = _get_dashboard(db, dashboard_id, user)
    if kind == 'prebuilt' and not target['available']:
        raise HTTPException(422, 'That dashboard is not available yet: ' + (target.get('needs') or 'its data is not built yet.'))
    dashboard = _prebuilt_view(target) if kind == 'prebuilt' else _dashboard_view(target)
    owner_id = user.id if scope == 'mine' else None
    now = utcnow()

    def counts():
        assets = ticket_filter_assets(user)
        if scope == 'mine':
            return {
                'total': _native_count(user, assets, 'all', owner_id),
                'open': _native_count(user, assets, 'open', owner_id),
                'pending': _native_count(user, assets, 'pending', owner_id),
                'closed': _native_count(user, assets, 'closed', owner_id),
                'unassigned': None, 'high_priority': None,
            }
        return {
            'total': _native_count(user, assets, 'all'),
            'open': _native_count(user, assets, 'open'),
            'unassigned': _native_count(user, assets, 'unassigned'),
            'high_priority': _native_count(user, assets, 'high_priority'),
            'closed': _native_count(user, assets, 'closed'),
            'pending': None,
        }

    def channels():
        assets = ticket_filter_assets(user)
        out = {}
        for source_key in ('email', 'whatsapp', 'facebook', 'telegram', 'sms', 'phone', 'web', 'x', 'chat'):
            params = queue_parameters(user, view='open', source=source_key, assets=assets)
            if params is None:
                out[source_key] = 0
                continue
            if owner_id is not None:
                params['condition[ticket.owner_id][operator]'] = 'is'
                params['condition[ticket.owner_id][value][]'] = [str(owner_id)]
            params['only_total_count'] = 'true'
            data = result(user.client.get('/api/v1/tickets/search', params=params))
            if not isinstance(data, dict) or type(data.get('total_count')) is not int or data['total_count'] < 0:
                raise HTTPException(503, 'Native ticket counts are unavailable.')
            out[source_key] = data['total_count']
        return {'channels': out, 'as_of': now}

    def csat():
        from .portal_csat import csat_report
        return csat_report(request, user)

    def leaderboard():
        from .gamification import leaderboard as board
        return board(request, user)

    def time():
        from .time_tracking import time_report
        return time_report(request, user)

    def knowledge():
        readable = _readable_groups(user)
        drafts = []
        if readable:
            with request.app.state.sessions() as db:
                drafts = list(db.scalars(
                    select(WorkspaceRecord)
                    .where(WorkspaceRecord.kind == 'knowledge_drafts', WorkspaceRecord.group_id.in_(readable))
                ))
        by_status = {}
        for row in drafts:
            status = (row.data or {}).get('status') or 'draft'
            by_status[status] = by_status.get(status, 0) + 1
        items = knowledge_rows(knowledge_assets(user))
        public = [item for item in items if item.get('visibility') == 'public']
        categories = {}
        for item in public:
            label = item.get('category') or 'Knowledge base'
            categories[label] = categories.get(label, 0) + 1
        top = sorted(categories.items(), key=lambda pair: pair[1], reverse=True)[:6]
        return {'drafts_by_status': by_status, 'published': len(public),
                'categories': [{'label': label, 'value': value} for label, value in top]}

    def workload():
        if group_id is None:
            return None
        from .capacity import workload as load
        return load(request, group_id, user)

    return {
        'dashboard': dashboard, 'scope': scope, 'as_of': timestamp(now),
        'counts': _section(counts), 'channels': _section(channels),
        'csat': _section(csat), 'leaderboard': _section(leaderboard),
        'time': _section(time), 'knowledge': _section(knowledge),
        'workload': _section(workload) if group_id is not None else None,
        'unavailable': [
            {'component': slug, 'reason': entry.get('needs') or 'Its data is not built yet.'}
            for slug, entry in WIDGETS.items() if not entry['available']
        ],
    }


# ---------------------------------------------------------------------------
# Team Feeds — internal team posts. No external delivery, no followers
# graph: a post is visible to every agent who can read its department.
# ---------------------------------------------------------------------------

class FeedPayload(StrictModel):
    body: str = Field(min_length=1, max_length=MAX_FEED_BODY)
    group_id: int | None = Field(default=None, gt=0)
    request_id: str = Field(default='', max_length=64)


def _feed_view(row):
    data = row.data or {}
    return {
        'id': row.id, 'group_id': row.group_id, 'author_id': row.author_id,
        'author_name': data.get('author_name', 'Agent'), 'body': data.get('body', ''),
        'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at),
    }


@router.get('/feeds')
def list_feeds(request: Request, q: str = Query(default='', max_length=200),
               filter: Literal['all', 'mine'] = 'all',
               group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    if group_id is not None:
        user.group(group_id)
        readable = {group_id}
    else:
        readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'hq_feed_posts', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(50)
        )) if readable else []
    needle = q.strip().casefold()
    items = []
    for row in rows:
        view = _feed_view(row)
        if filter == 'mine' and view['author_id'] != user.id:
            continue
        if needle and needle not in (view['body'] + ' ' + view['author_name']).casefold():
            continue
        items.append(view)
    return {'items': items}


@router.post('/feeds', status_code=201, dependencies=[Depends(mutation)])
def create_feed(payload: FeedPayload, request: Request, user=Depends(identity)):
    group_id = payload.group_id
    if group_id is not None:
        user.group(group_id, write=True)
    else:
        group_id = _default_group(user)
    with request.app.state.sessions.begin() as db:
        if payload.request_id:
            existing = db.scalars(
                select(WorkspaceRecord)
                .where(WorkspaceRecord.kind == 'hq_feed_posts', WorkspaceRecord.author_id == user.id)
            ).all()
            for row in existing:
                if (row.data or {}).get('request_id') == payload.request_id:
                    return {**_feed_view(row), 'duplicate': True}
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='hq_feed_posts', group_id=group_id,
            ticket_id=None, author_id=user.id,
            data={'body': payload.body.strip(), 'author_name': user.name, 'request_id': payload.request_id or None},
        )
        db.add(row)
        db.flush()
        return {**_feed_view(row), 'duplicate': False}


@router.get('/feeds/{post_id}')
def get_feed(post_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, post_id)
    if row is None or row.kind != 'hq_feed_posts':
        raise HTTPException(404, 'Post not found.')
    if row.group_id not in _readable_groups(user):
        raise HTTPException(403, 'You do not have access to this post.')
    return _feed_view(row)


@router.post('/feeds/{post_id}/delete', dependencies=[Depends(mutation)])
def delete_feed(post_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, post_id)
        if row is None or row.kind != 'hq_feed_posts':
            raise HTTPException(404, 'Post not found.')
        if row.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the author or a manager can delete a post.')
        db.delete(row)
    return {'status': 'deleted'}


# ---------------------------------------------------------------------------
# Global search — one query across tickets, customers, articles and
# community. Each section fails independently; a section error never
# fails the whole search.
# ---------------------------------------------------------------------------

@router.get('/search')
def global_search(q: str = Query(min_length=2, max_length=200), request: Request = None, user=Depends(identity)):
    readable = _readable_groups(user)

    def tickets():
        assets = ticket_filter_assets(user)
        params = queue_parameters(user, view='all', q=q, assets=assets)
        if params is None:
            return {'items': []}
        params['per_page'] = 5
        data = result(user.client.get('/api/v1/tickets/search', params=params))
        if not isinstance(data, list):
            raise HTTPException(503, 'Unexpected native ticket search response.')
        items = []
        for row in data:
            if set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'}):
                items.append(ticket_summary(row))
        return {'items': items}

    def customers():
        rows = result(user.client.get('/api/v1/users/search', params={
            'query': q, 'permissions[]': 'ticket.customer', 'page': 1, 'per_page': 5, 'expand': 'true'}))
        return {'items': [{'id': r['id'], 'name': person_name(r), 'email': r.get('email'), 'phone': r.get('phone'),
                           'organization_id': r.get('organization_id')} for r in rows if r.get('active', True)]}

    def articles():
        items = knowledge_rows(knowledge_assets(user))
        needle = q.casefold()
        found = [row for row in items if row.get('visibility') != 'archived'
                 and needle in (row.get('title', '') + ' ' + row.get('category', '')).casefold()]
        return {'items': [{k: v for k, v in row.items() if k != 'content_id'} for row in found[:5]]}

    def community():
        rows = []
        if readable:
            with request.app.state.sessions() as db:
                rows = list(db.scalars(
                    select(WorkspaceRecord)
                    .where(WorkspaceRecord.kind == 'community_topics', WorkspaceRecord.group_id.in_(readable))
                    .order_by(WorkspaceRecord.created_at.desc())
                ))
        needle = q.casefold()
        items = []
        for row in rows:
            data = row.data or {}
            if needle not in ((data.get('title') or '') + ' ' + (data.get('body') or '')).casefold():
                continue
            items.append({'id': row.id, 'title': data.get('title'), 'category': data.get('category'),
                          'created_at': timestamp(row.created_at)})
            if len(items) >= 5:
                break
        return {'items': items}

    return {
        'q': q,
        'sections': {
            'tickets': _section(tickets), 'customers': _section(customers),
            'articles': _section(articles), 'community': _section(community),
        },
    }


# ---------------------------------------------------------------------------
# Notification centre — read state over the existing staff-notifications
# projection (approvals, incidents, due reminders). The rail "Action
# items" count is unchanged: it counts pending work, not unread items.
# There is no delivery-failure feed in the bridge yet, so that tab is
# honestly disabled in the UI; failed sends are shown per ticket.
# ---------------------------------------------------------------------------

def _reads_id(user):
    return f'hq-reads-{user.id}'


def _read_state(db, user):
    row = db.get(WorkspaceRecord, _reads_id(user))
    if row is None:
        return {'read_ids': [], 'all_read_before': None}
    data = row.data or {}
    return {'read_ids': list(data.get('read_ids') or []), 'all_read_before': data.get('all_read_before')}


@router.get('/notifications/centre')
def notification_centre(request: Request, user=Depends(identity)):
    from .staff_notifications import staff_notifications
    base = staff_notifications(request, user)
    with request.app.state.sessions() as db:
        state = _read_state(db, user)
    read_ids = set(state['read_ids'])
    before = None
    if state['all_read_before']:
        try:
            before = datetime.fromisoformat(str(state['all_read_before']).replace('Z', '+00:00'))
        except ValueError:
            before = None
    if before is not None and before.tzinfo is None:
        before = before.replace(tzinfo=timezone.utc)
    items = []
    for item in base.get('items') or []:
        key = f"{item.get('kind')}:{item.get('id')}"
        updated = item.get('updated_at')
        read = key in read_ids
        if before is not None and isinstance(updated, datetime):
            stamp = updated if updated.tzinfo is not None else updated.replace(tzinfo=timezone.utc)
            if stamp <= before:
                read = True
        items.append({**item, 'key': key, 'read': read})
    unread = sum(1 for item in items if not item['read'])
    return {'items': items, 'count': len(items), 'unread_count': unread}


class ReadPayload(StrictModel):
    item_id: str = Field(default='', max_length=120)
    mark_all: bool = False


@router.post('/notifications/read', dependencies=[Depends(mutation)])
def mark_notifications_read(payload: ReadPayload, request: Request, user=Depends(identity)):
    if not payload.item_id and not payload.mark_all:
        raise HTTPException(422, 'Specify an item_id or mark_all=true.')
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        state = _read_state(db, user)
        if payload.mark_all:
            state = {'read_ids': [], 'all_read_before': timestamp(now).isoformat()}
        else:
            read_ids = list(state['read_ids'])
            if payload.item_id not in read_ids:
                read_ids.append(payload.item_id)
            state = {'read_ids': read_ids[-500:], 'all_read_before': state['all_read_before']}
        row = db.get(WorkspaceRecord, _reads_id(user))
        if row is None:
            db.add(WorkspaceRecord(id=_reads_id(user), kind='hq_notification_reads',
                                   group_id=_default_group(user), ticket_id=None, author_id=user.id, data=state))
        else:
            row.data = state
            row.updated_at = now
    return {'status': 'ok'}


# ---------------------------------------------------------------------------
# Preferences — per-agent display and notification preferences. Stored
# server-side so they follow the agent; the frontend applies them by
# setting data attributes on the document element (see zoho-inc17.css).
# ---------------------------------------------------------------------------

class PreferencesPayload(StrictModel):
    appearance: Literal['light', 'night', 'auto'] = 'light'
    font_size: Literal['s', 'm', 'l'] = 'm'
    left_panel_light: bool = False
    notify_approvals: bool = True
    notify_incidents: bool = True
    notify_reminders: bool = True
    default_scope: Literal['mine', 'workspace'] = 'workspace'


DEFAULT_PREFERENCES = {
    'appearance': 'light', 'font_size': 'm', 'left_panel_light': False,
    'notify_approvals': True, 'notify_incidents': True, 'notify_reminders': True,
    'default_scope': 'workspace',
}


def _prefs_id(user):
    return f'hq-pref-{user.id}'


@router.get('/preferences')
def get_preferences(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, _prefs_id(user))
    stored = dict(row.data) if row is not None else {}
    return {**DEFAULT_PREFERENCES, **{k: v for k, v in stored.items() if k in DEFAULT_PREFERENCES}}


@router.put('/preferences', dependencies=[Depends(mutation)])
def update_preferences(payload: PreferencesPayload, request: Request, user=Depends(identity)):
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _prefs_id(user))
        data = payload.model_dump()
        if row is None:
            db.add(WorkspaceRecord(id=_prefs_id(user), kind='hq_preferences',
                                   group_id=_default_group(user), ticket_id=None, author_id=user.id, data=data))
        else:
            row.data = data
            row.updated_at = now
    return data
