"""Reports / analytics aggregates for Priyo CX (Increment 24, Zoho rebuild).

This module is the bridge side of the Reports / analytics scope: the five
aggregates increment-13 could not fake, plus the queue-health KPIs the
Overview dashboard needs, knowledge feedback, customer growth and stored
report schedules. It only reads native ticket/user rows and the bridge's
own workspace records; it never invents a number.

Data sources, and what each aggregate honestly rests on
--------------------------------------------------------
* Daily volume, first response, resolution, SLA standing, stages and
  reopened tickets — one paged native ticket search over a UTC date
  window (``GET /reports/analytics``). The search uses Zammad's
  documented advanced-search date range
  (``created_at:[YYYY-MM-DD TO YYYY-MM-DD]``), so it needs the native
  search index enabled (the default in the upstream compose; without
  it the search errors and the endpoint reports the aggregate
  unavailable instead of returning a guessed number). Rows are
  filtered to the window server-side as well, because the search is a
  text query. The fetch is capped at 1,000 tickets; when the cap is
  hit the response says ``sample_capped: true``.
* First response / resolution — wall-clock minutes from the native
  ``first_response_at`` / ``close_at`` timestamps, plus Zammad's own
  business-minute figures (``first_response_in_min`` /
  ``close_in_min``) when the native record carries them. A ticket
  whose native record has no ``first_response_at`` is counted as
  ``not_recorded``, never estimated. No per-ticket article fetch is
  needed: the aggregate reads the timestamps Zammad already stores.
* SLA standing — each sampled ticket is matched to its bridge SLA
  policy (group + priority, falling back to the group default, the
  same match the per-ticket ``/desk/tickets/{id}/sla`` endpoint
  uses) and the business minutes are recomputed with that policy's
  calendar and the ticket's stored pause windows. The live
  "currently paused" window is NOT applied here — the aggregate has
  no per-transition history — so a ticket sitting in a pausing state
  can read a few minutes high against the per-ticket view; the
  response notes this.
* Queue health — the open queue is paged through the existing
  ``queue_parameters`` machinery (``GET /reports/queue-health``);
  overdue / due-today / unassigned-due-within-the-hour come from the
  native ``escalation_at`` on those rows. On-hold is a count-only
  search on the pending view. Capped at 500 open tickets.
* Customer growth — native user search over the same UTC date window
  (``GET /reports/customer-growth``), split into customers / agents by
  the roles' permissions. Same search-index dependency as above.
* Live chat — native Chat::Session records via the native search
  (``GET /reports/chat``), plus visitor ratings captured by Priyo
  itself (``POST /reports/chat/ratings``). Native Zammad has no
  visitor rating, and the audited SalesIQ brand reports showed all
  KPIs 0 after a real test chat — a sync lag. Priyo does not sync:
  volume, first response and missed chats are read from the native
  sessions at request time, and ratings are written to the bridge
  the moment the visitor submits them, so the aggregate reads the
  same table with no lag by construction. See the README section
  "Solving better than Zoho: live-chat reports with no lag".
* Knowledge feedback — there is no native view or helpfulness data
  to aggregate (Zammad exposes no article view counts), so the
  bridge records its own: one view per agent per article per day
  (``POST /desk/knowledge/{id}/view``) and one helpfulness vote per
  agent per article (``POST /desk/knowledge/{id}/helpfulness``).
  The aggregate (``GET /reports/kb-feedback``) only ever reports
  what has been recorded since this release; there is no backfill
  and the response says so.
* Report schedules — fire in the background tick (Wave 3,
  ``run_due_reports``): CSV generated from the local core, stored as a
  downloadable export, emailed via the outbox when a mailbox can send.

Datetime rule (see the increment brief): every comparison here uses
aware datetimes. Native timestamps are parsed to aware UTC; bridge
rows read back from SQLite go through ``workspace.timestamp()``,
which restores the UTC tzinfo SQLite drops.
"""

import hashlib
import math
import re
import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows, queue_parameters, result, ticket_filter_assets
from .native import identity, mutation
from .sla_clocks import BusinessCalendar, business_minutes_between, clock_status
from .workspace import audit, dump, timestamp

router = APIRouter(prefix='/cx/desk')

MAX_DAYS = 90
MAX_PAGES = 10
PAGE_SIZE = 100
MAX_ROWS = MAX_PAGES * PAGE_SIZE
QUEUE_PAGES = 5
QUEUE_PAGE_SIZE = 100
MAX_QUEUE_ROWS = QUEUE_PAGES * QUEUE_PAGE_SIZE
DHAKA = ZoneInfo('Asia/Dhaka')
SCOPE = 'Tickets visible to your account'

KB_VIEW_KIND = 'kb_article_views'
KB_VOTE_KIND = 'kb_article_votes'
CHAT_RATING_KIND = 'chat_ratings'
SCHEDULE_KIND = 'report_schedules'
CHAT_SEARCH_LIMIT = 100

REPORT_IDS = (
    'overview', 'agent-availability', 'agent-performance',
    'incoming-threads', 'lifecycle', 'reopened', 'resolution-time',
    'response-time', 'sla-tickets', 'ticket-stages', 'analytics',
    'customer-growth', 'kb-feedback',
)
EMAIL_RE = re.compile(r'[^\s@<>\x00-\x1f\x7f]+@[^\s@<>\x00-\x1f\x7f]+\.[^\s@<>\x00-\x1f\x7f]+')


def _parse_native(value):
    """Parse a native ISO timestamp to an aware UTC datetime, or None.

    A missing timezone or an unparseable value is not data: the row is
    counted as unrecorded instead of crashing the aggregate.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _percentile(ordered, pct):
    if not ordered:
        return None
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[int(rank)])
    weight = rank - low
    return round(float(ordered[low] * (1 - weight) + ordered[high] * weight), 1)


def _minutes_summary(values):
    """Average / median / p90 of minute values; Nones when nothing recorded."""
    ordered = sorted(values)
    if not ordered:
        return {'count': 0, 'average': None, 'median': None, 'p90': None}
    return {
        'count': len(ordered),
        'average': round(sum(ordered) / len(ordered), 1),
        'median': _percentile(ordered, 50),
        'p90': _percentile(ordered, 90),
    }


def _bucket(minutes):
    if minutes < 60:
        return 'under_1h'
    if minutes < 240:
        return '1_to_4h'
    if minutes < 1440:
        return '4_to_24h'
    return 'over_24h'


def _bucket_counts(values):
    counts = {'under_1h': 0, '1_to_4h': 0, '4_to_24h': 0, 'over_24h': 0}
    for value in values:
        counts[_bucket(value)] += 1
    return counts


def _window(days):
    """The last ``days`` Asia/Dhaka calendar days, today included (D40)."""
    end_day = datetime.now(DHAKA).date()
    start_day = end_day - timedelta(days=days - 1)
    return start_day, end_day


def _day_range(start_day, end_day):
    day = start_day
    while day <= end_day:
        yield day
        day += timedelta(days=1)


def _fetch_window_tickets(user, start_day, end_day):
    """Page native search for tickets created in the UTC date window.

    Stops early once a full page is entirely older than the window
    (the search sorts newest first), and reports ``capped`` when the
    page cap is hit while more rows may exist.
    """
    # Dhaka days straddle UTC dates: widen the native search by a day each
    # side, then filter exactly to Dhaka midnights below.
    query = 'created_at:[%s TO %s]' % ((start_day - timedelta(days=1)).isoformat(),
                                       (end_day + timedelta(days=1)).isoformat())
    rows = []
    capped = False
    for page in range(1, MAX_PAGES + 1):
        params = {
            'query': query, 'page': page, 'per_page': PAGE_SIZE,
            'expand': 'true', 'sort_by': 'created_at', 'order_by': 'desc',
        }
        data = result(user.client.get('/api/v1/tickets/search', params=params))
        if not isinstance(data, list):
            raise HTTPException(503, 'The support service returned an unexpected ticket list.')
        rows.extend(data)
        if len(data) < PAGE_SIZE:
            break
        parsed = [_parse_native(row.get('created_at')) for row in data]
        if parsed and all(moment is not None and moment.astimezone(DHAKA).date() < start_day for moment in parsed):
            break
        if page == MAX_PAGES:
            capped = True
    start_dt = datetime.combine(start_day, time.min, tzinfo=DHAKA)
    end_dt = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=DHAKA)
    kept = []
    for row in rows:
        created = _parse_native(row.get('created_at'))
        if created is None or not start_dt <= created < end_dt:
            continue
        kept.append(row)
    return kept, capped


def _ticket_row(row):
    """Trimmed ticket fields the reports UI needs (no article bodies)."""
    created = _parse_native(row.get('created_at'))
    first_response = _parse_native(row.get('first_response_at'))
    closed = _parse_native(row.get('close_at'))
    return {
        'id': row.get('id'),
        'number': row.get('number'),
        'title': row.get('title'),
        'state': row.get('state'),
        'group_id': row.get('group_id'),
        'owner_id': row.get('owner_id'),
        'priority_id': row.get('priority_id'),
        'created_at': created.isoformat().replace('+00:00', 'Z') if created else None,
        'first_response_at': first_response.isoformat().replace('+00:00', 'Z') if first_response else None,
        'close_at': closed.isoformat().replace('+00:00', 'Z') if closed else None,
    }


def _load_policy_calendars(db, group_ids):
    """Bridge SLA policies per group (newest first) with their calendars."""
    policies = {}
    for gid in group_ids:
        holidays = set()
        for row in db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'sla_holidays', WorkspaceRecord.group_id == gid)):
            try:
                holidays.add(date.fromisoformat(str((row.data or {}).get('date'))))
            except ValueError:
                continue
        group_policies = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'sla_policies', WorkspaceRecord.group_id == gid
        ).order_by(WorkspaceRecord.created_at.desc())))
        calendars = []
        for row in group_policies:
            data = row.data or {}
            try:
                # Explicit None checks, not `or` fallbacks: a start hour
                # of 0 is a real all-day start, and `0 or 9` would
                # silently turn it into 09:00. Same for end hour 24.
                start_hour = data.get('business_start_hour')
                end_hour = data.get('business_end_hour')
                calendar = BusinessCalendar(
                    timezone_name=data.get('timezone') or 'Asia/Dhaka',
                    business_days=data.get('business_days') or [6, 0, 1, 2, 3],
                    start_hour=9 if start_hour is None else start_hour,
                    end_hour=18 if end_hour is None else end_hour,
                    holidays=holidays)
            except ValueError:
                continue
            calendars.append((data, calendar))
        policies[gid] = calendars
    return policies


def _matching_calendar(group_policies, priority_id):
    for data, calendar in group_policies:
        if data.get('priority_id') == priority_id:
            return data, calendar
    for data, calendar in group_policies:
        if data.get('priority_id') is None:
            return data, calendar
    return None, None


@router.get('/reports/analytics')
def analytics(request: Request,
              days: int = Query(default=30, ge=1, le=MAX_DAYS),
              group_id: int | None = Query(default=None, gt=0),
              include_rows: bool = False,
              user=Depends(identity)):
    start_day, end_day = _window(days)
    rows, capped = _fetch_window_tickets(user, start_day, end_day)
    if group_id is not None:
        user.group(group_id)
        rows = [row for row in rows if row.get('group_id') == group_id]
    now = utcnow()

    daily = {day: {'date': day.isoformat(), 'created': 0, 'closed': 0}
             for day in _day_range(start_day, end_day)}
    first_response_minutes = []
    first_response_business = []
    resolution_minutes = []
    resolution_business = []
    stages = {}
    reopened = []
    by_owner_open = {}
    by_group = {}
    by_priority = {}
    parsed_rows = []
    for row in rows:
        created = _parse_native(row.get('created_at'))
        first_response = _parse_native(row.get('first_response_at'))
        closed = _parse_native(row.get('close_at'))
        state = row.get('state') or 'open'
        stages[state] = stages.get(state, 0) + 1
        if created is not None and created.astimezone(DHAKA).date() in daily:
            daily[created.astimezone(DHAKA).date()]['created'] += 1
        if closed is not None and closed.astimezone(DHAKA).date() in daily:
            daily[closed.astimezone(DHAKA).date()]['closed'] += 1
        if first_response is not None and created is not None:
            first_response_minutes.append(round((first_response - created).total_seconds() / 60, 1))
        if isinstance(row.get('first_response_in_min'), (int, float)):
            first_response_business.append(row['first_response_in_min'])
        if closed is not None and created is not None:
            resolution_minutes.append(round((closed - created).total_seconds() / 60, 1))
        if isinstance(row.get('close_in_min'), (int, float)):
            resolution_business.append(row['close_in_min'])
        last_close = _parse_native(row.get('last_close_at'))
        if last_close is not None and state != 'closed':
            reopened.append({
                'id': row.get('id'), 'number': row.get('number'),
                'title': row.get('title'), 'last_close_at': last_close.isoformat().replace('+00:00', 'Z'),
            })
        if state != 'closed' and isinstance(row.get('owner_id'), int) and row['owner_id'] > 1:
            by_owner_open[row['owner_id']] = by_owner_open.get(row['owner_id'], 0) + 1
        if isinstance(row.get('group_id'), int):
            by_group[row['group_id']] = by_group.get(row['group_id'], 0) + 1
        if isinstance(row.get('priority_id'), int):
            by_priority[row['priority_id']] = by_priority.get(row['priority_id'], 0) + 1
        parsed_rows.append((row, created, first_response, closed))

    sla_first = {'met': 0, 'breached': 0, 'waiting': 0, 'no_policy': 0}
    sla_resolution = {'met': 0, 'breached': 0, 'within': 0, 'no_policy': 0, 'not_recorded': 0}
    sla_rows = []
    group_ids = sorted({row.get('group_id') for row in rows if isinstance(row.get('group_id'), int)})
    with request.app.state.sessions() as db:
        policies = _load_policy_calendars(db, group_ids)
        ticket_ids = [row.get('id') for row in rows if isinstance(row.get('id'), int)]
        pauses_by_ticket = {}
        if ticket_ids:
            for pause in db.scalars(select(WorkspaceRecord).where(
                    WorkspaceRecord.kind == 'sla_pause_windows',
                    WorkspaceRecord.ticket_id.in_(ticket_ids))):
                data = pause.data or {}
                start = _parse_native(data.get('starts_at'))
                end = _parse_native(data.get('ends_at'))
                if start is not None and end is not None and end > start:
                    pauses_by_ticket.setdefault(pause.ticket_id, []).append((start, end))
    policy_count = sum(len(entries) for entries in policies.values())
    for row, created, first_response, closed in parsed_rows:
        if created is None:
            continue
        group_policies = policies.get(row.get('group_id'), [])
        policy, calendar = _matching_calendar(group_policies, row.get('priority_id'))
        if policy is None:
            sla_first['no_policy'] += 1
            sla_resolution['no_policy'] += 1
            sla_rows.append({'id': row.get('id'), 'number': row.get('number'), 'title': row.get('title'),
                             'policy': None, 'first_response': 'no_policy', 'resolution': 'no_policy'})
            continue
        pauses = pauses_by_ticket.get(row.get('id'), [])
        warn = policy.get('warn_percent', 80)
        fr_target = policy.get('first_response_minutes')
        if first_response is not None and isinstance(fr_target, (int, float)):
            elapsed = business_minutes_between(created, first_response, calendar, pauses)
            status = clock_status(elapsed, fr_target, warn, True)
            sla_first['met' if status == 'met' else 'breached'] += 1
            fr_status = status
        elif isinstance(fr_target, (int, float)):
            elapsed = business_minutes_between(created, now, calendar, pauses)
            fr_status = clock_status(elapsed, fr_target, warn, False)
            if fr_status == 'breached':
                sla_first['breached'] += 1
            else:
                sla_first['waiting'] += 1
        else:
            fr_status = 'no_target'
        res_target = policy.get('resolution_minutes')
        state = row.get('state') or 'open'
        if state == 'closed' and closed is not None and isinstance(res_target, (int, float)):
            elapsed = business_minutes_between(created, closed, calendar, pauses)
            status = clock_status(elapsed, res_target, warn, True)
            sla_resolution['met' if status == 'met' else 'breached'] += 1
            res_status = status
        elif state == 'closed' and isinstance(res_target, (int, float)):
            sla_resolution['not_recorded'] += 1
            res_status = 'not_recorded'
        elif isinstance(res_target, (int, float)):
            elapsed = business_minutes_between(created, now, calendar, pauses)
            res_status = clock_status(elapsed, res_target, warn, False)
            if res_status == 'breached':
                sla_resolution['breached'] += 1
            else:
                sla_resolution['within'] += 1
        else:
            res_status = 'no_target'
        sla_rows.append({'id': row.get('id'), 'number': row.get('number'), 'title': row.get('title'),
                         'policy': policy.get('name'), 'first_response': fr_status, 'resolution': res_status})

    response = {
        'window_days': days,
        'start_date': start_day.isoformat(),
        'end_date': end_day.isoformat(),
        'tickets_considered': len(rows),
        'sample_capped': capped,
        'daily': [daily[day] for day in _day_range(start_day, end_day)],
        'response': {
            'recorded': len(first_response_minutes),
            'not_recorded': len(rows) - len(first_response_minutes),
            'minutes': _minutes_summary(first_response_minutes),
            'business_minutes': _minutes_summary(first_response_business),
            'buckets': _bucket_counts(first_response_minutes),
        },
        'resolution': {
            'recorded': len(resolution_minutes),
            'not_recorded': len(rows) - len(resolution_minutes),
            'minutes': _minutes_summary(resolution_minutes),
            'business_minutes': _minutes_summary(resolution_business),
            'buckets': _bucket_counts(resolution_minutes),
        },
        'sla': {
            'policies': policy_count,
            'first_response': sla_first,
            'resolution': sla_resolution,
        },
        'stages': stages,
        'reopened': {'total': len(reopened), 'tickets': reopened[:50]},
        'by_owner_open': [{'owner_id': owner, 'open': count}
                          for owner, count in sorted(by_owner_open.items(), key=lambda item: -item[1])[:10]],
        'by_group': by_group,
        'by_priority': by_priority,
        'sla_rows': sla_rows if include_rows else [],
        'rows': [_ticket_row(row) for row, _, _, _ in parsed_rows] if include_rows else [],
        'scope': SCOPE,
        'as_of': now,
        'notes': [
            'First response is recorded for %d of %d tickets in the window; the rest have no native first_response_at.' % (len(first_response_minutes), len(rows)),
            'Resolution is recorded for %d of %d tickets in the window; the rest have no native close_at.' % (len(resolution_minutes), len(rows)),
            'SLA standing uses your bridge policies and business hours with stored pause windows; the live pause window for a ticket currently in a pausing state is not applied, so this can read a few minutes high against the per-ticket SLA view.',
            'Daily counts are Asia/Dhaka calendar days. The window search needs the native search index; without it this endpoint reports unavailable instead of guessing.',
        ],
    }
    return response


@router.get('/reports/queue-health')
def queue_health(user=Depends(identity)):
    assets = ticket_filter_assets(user)
    params = queue_parameters(user, view='open', assets=assets) or {}
    params['per_page'] = QUEUE_PAGE_SIZE
    rows = []
    capped = False
    for page in range(1, QUEUE_PAGES + 1):
        params['page'] = page
        data = result(user.client.get('/api/v1/tickets/search', params=params))
        if not isinstance(data, list):
            raise HTTPException(503, 'The support service returned an unexpected ticket list.')
        rows.extend(data)
        if len(data) < QUEUE_PAGE_SIZE:
            break
        if page == QUEUE_PAGES:
            capped = True
    now = utcnow()
    today = datetime.now(DHAKA).date()
    overdue = 0
    due_today = 0
    unassigned_due_1h = 0
    for row in rows:
        if row.get('state') == 'closed':
            continue
        escalation = _parse_native(row.get('escalation_at'))
        if escalation is None:
            continue
        if escalation < now:
            overdue += 1
        if escalation.astimezone(DHAKA).date() == today:
            due_today += 1
        if row.get('owner_id') == 1 and now < escalation <= now + timedelta(hours=1):
            unassigned_due_1h += 1
    hold_params = queue_parameters(user, view='pending', assets=assets)
    if hold_params is None:
        on_hold = 0
    else:
        hold_params['only_total_count'] = 'true'
        data = result(user.client.get('/api/v1/tickets/search', params=hold_params))
        if not isinstance(data, dict) or type(data.get('total_count')) is not int or data['total_count'] < 0:
            raise HTTPException(503, 'Native ticket counts are unavailable.')
        on_hold = data['total_count']
    return {
        'open_examined': len(rows),
        'sample_capped': capped,
        'overdue': overdue,
        'due_today': due_today,
        'on_hold': on_hold,
        'unassigned_due_1h': unassigned_due_1h,
        'scope': SCOPE,
        'as_of': now,
    }


@router.get('/reports/customer-growth')
def customer_growth(days: int = Query(default=30, ge=1, le=MAX_DAYS), user=Depends(identity)):
    start_day, end_day = _window(days)
    query = 'created_at:[%s TO %s]' % (start_day.isoformat(), end_day.isoformat())
    roles = result(user.client.get('/api/v1/roles', params={'expand': 'true', 'per_page': 1000}))
    if not isinstance(roles, list):
        raise HTTPException(503, 'Could not read native role configuration.')
    customer_role_ids = {row['id'] for row in roles
                         if isinstance(row, dict) and type(row.get('id')) is int
                         and 'ticket.customer' in (row.get('permissions') or [])}
    agent_role_ids = {row['id'] for row in roles
                      if isinstance(row, dict) and type(row.get('id')) is int
                      and 'ticket.agent' in (row.get('permissions') or [])}
    users = []
    capped = False
    for page in range(1, MAX_PAGES + 1):
        data = result(user.client.get('/api/v1/users/search', params={
            'query': query, 'page': page, 'per_page': PAGE_SIZE, 'expand': 'true'}))
        if not isinstance(data, list):
            raise HTTPException(503, 'The support service returned an unexpected user list.')
        users.extend(data)
        if len(data) < PAGE_SIZE:
            break
        if page == MAX_PAGES:
            capped = True
    start_dt = datetime.combine(start_day, time.min, tzinfo=DHAKA)
    end_dt = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=DHAKA)
    daily = {day: {'date': day.isoformat(), 'customers': 0, 'agents': 0, 'other': 0}
             for day in _day_range(start_day, end_day)}
    totals = {'customers': 0, 'agents': 0, 'other': 0}
    for row in users:
        created = _parse_native(row.get('created_at'))
        if created is None or not start_dt <= created < end_dt:
            continue
        role_ids = set(row.get('role_ids') or [])
        if role_ids & customer_role_ids and not role_ids & agent_role_ids:
            kind = 'customers'
        elif role_ids & agent_role_ids:
            kind = 'agents'
        else:
            kind = 'other'
        day = created.astimezone(DHAKA).date()
        if day in daily:
            daily[day][kind] += 1
        totals[kind] += 1
    return {
        'window_days': days,
        'start_date': start_day.isoformat(),
        'end_date': end_day.isoformat(),
        'daily': [daily[day] for day in _day_range(start_day, end_day)],
        'totals': totals,
        'sample_capped': capped,
        'scope': 'Users visible to your account',
        'as_of': utcnow(),
    }


def _fetch_native_chat_sessions(user, start_day, end_day):
    """Native chat sessions created in the UTC date window.

    Uses the native per-model search (``/api/v1/search/chat_session``,
    the canonical way to search one model) with the same documented
    date-range query as the ticket analytics. If that route does not
    match (404/405 — the object name is the one wire-format assumption
    here), falls back to the global search (``/api/v1/search``) and
    keeps only results tagged ``Chat::Session``. Either way the
    response must be a list; anything else is reported unavailable
    instead of guessed. The search caps at 100 rows, and the caller
    says so when the cap is hit.
    """
    query = 'created_at:[%s TO %s]' % (start_day.isoformat(), end_day.isoformat())
    params = {'query': query, 'limit': CHAT_SEARCH_LIMIT, 'expand': 'true'}
    response = user.client.get('/api/v1/search/chat_session', params=params)
    source = 'native-per-model-search'
    if response.status_code in (404, 405):
        response = user.client.get('/api/v1/search', params=params)
        source = 'native-global-search'
    data = result(response)
    if not isinstance(data, list):
        raise HTTPException(503, 'The support service returned an unexpected chat list.')
    sessions = []
    for item in data:
        if not isinstance(item, dict):
            continue
        # Per-model results carry no type; global results are tagged.
        if item.get('type') not in (None, 'Chat::Session'):
            continue
        sessions.append(item)
    return sessions, source, len(data) >= CHAT_SEARCH_LIMIT


def _chat_first_agent_minutes(session):
    """Minutes from session creation to the first agent message.

    Visitor messages carry no agent id (``created_by_id`` null);
    the first message with an agent id is the first response. None
    when no agent message is recorded.
    """
    created = _parse_native(session.get('created_at'))
    if created is None:
        return None
    messages = session.get('messages')
    if not isinstance(messages, list):
        return None
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get('created_by_id') is None:
            continue
        at = _parse_native(message.get('created_at'))
        if at is None:
            continue
        minutes = (at - created).total_seconds() / 60
        return round(minutes, 1) if minutes >= 0 else 0.0
    return None


@router.get('/reports/chat')
def chat_analytics(request: Request, days: int = Query(default=30, ge=1, le=MAX_DAYS), user=Depends(identity)):
    start_day, end_day = _window(days)
    sessions, source, capped = _fetch_native_chat_sessions(user, start_day, end_day)
    start_dt = datetime.combine(start_day, time.min, tzinfo=DHAKA)
    end_dt = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=DHAKA)
    daily = {day: {'date': day.isoformat(), 'started': 0, 'closed': 0, 'missed': 0}
             for day in _day_range(start_day, end_day)}
    first_response_minutes = []
    handle_minutes = []
    by_agent = {}
    totals = {'started': 0, 'closed': 0, 'missed': 0, 'waiting_now': 0}
    kept_ids = set()
    for session in sessions:
        created = _parse_native(session.get('created_at'))
        if created is None or not start_dt <= created < end_dt:
            continue
        kept_ids.add(session.get('session_id'))
        state = session.get('state') or ''
        agent_id = session.get('user_id')
        totals['started'] += 1
        day = created.astimezone(DHAKA).date()
        if day in daily:
            daily[day]['started'] += 1
        updated = _parse_native(session.get('updated_at'))
        if state == 'closed':
            totals['closed'] += 1
            if updated is not None and updated.astimezone(DHAKA).date() in daily:
                daily[updated.astimezone(DHAKA).date()]['closed'] += 1
            if agent_id is None:
                totals['missed'] += 1
                if updated is not None and updated.astimezone(DHAKA).date() in daily:
                    daily[updated.astimezone(DHAKA).date()]['missed'] += 1
        else:
            totals['waiting_now'] += 1
        first = _chat_first_agent_minutes(session)
        if first is not None:
            first_response_minutes.append(first)
            if isinstance(agent_id, int):
                entry = by_agent.setdefault(agent_id, {'handled': 0, 'first_response': []})
                entry['handled'] += 1
                entry['first_response'].append(first)
            if state == 'closed' and updated is not None:
                handle = round((updated - created).total_seconds() / 60 - first, 1)
                if handle >= 0:
                    handle_minutes.append(handle)
    with request.app.state.sessions() as db:
        rating_rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CHAT_RATING_KIND)))
    ratings = {'good': 0, 'okay': 0, 'bad': 0, 'total': 0}
    feedback = []
    for row in rating_rows:
        data = row.data or {}
        if data.get('session_id') not in kept_ids:
            continue
        rating = data.get('rating')
        if rating not in ('good', 'okay', 'bad'):
            continue
        ratings[rating] += 1
        ratings['total'] += 1
        comment = (data.get('feedback') or '').strip()
        if comment:
            feedback.append({
                'rating': rating, 'feedback': comment,
                'rated_at': timestamp(row.created_at).isoformat().replace('+00:00', 'Z'),
            })
    feedback.sort(key=lambda item: item['rated_at'], reverse=True)
    return {
        'window_days': days,
        'start_date': start_day.isoformat(),
        'end_date': end_day.isoformat(),
        'source': source,
        'result_capped': capped,
        'totals': totals,
        'daily': [daily[day] for day in _day_range(start_day, end_day)],
        'first_response': {
            'recorded': len(first_response_minutes),
            'not_recorded': totals['started'] - len(first_response_minutes),
            'minutes': _minutes_summary(first_response_minutes),
            'buckets': _bucket_counts(first_response_minutes),
        },
        'handle': {
            'recorded': len(handle_minutes),
            'minutes': _minutes_summary(handle_minutes),
        },
        'by_agent': [
            {'agent_id': agent, 'handled': entry['handled'],
             'median_first_response': _percentile(sorted(entry['first_response']), 50)}
            for agent, entry in sorted(by_agent.items(), key=lambda item: -item[1]['handled'])[:10]
        ],
        'ratings': ratings,
        'feedback': feedback[:5],
        'scope': 'Native chat sessions visible to your account',
        'as_of': utcnow(),
        'notes': [
            'Volume, first response and missed chats are read from the native chat sessions at request time — there is no sync step and nothing to lag behind live activity.',
            'Missed means closed without an agent ever being assigned (no agent user on the session).',
            'Handle time runs from the first agent message to the session last update, the closest native record to a close time; native chat has no close timestamp.',
            'Ratings are recorded by Priyo itself: the visitor rates the chat after it closes, and the rating lands in the bridge at that moment. The helpdesk has no built-in visitor rating, so an unrated chat has no rating to show.',
        ],
    }


class ChatRatingPayload(StrictModel):
    session_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    rating: Literal['good', 'okay', 'bad']
    feedback: str = Field(default='', max_length=1000)


@router.post('/reports/chat/ratings', status_code=201)
def record_chat_rating(payload: ChatRatingPayload, request: Request):
    """Visitor rating for a closed native chat session.

    Visitor-facing like the chat session creation endpoint: no agent
    identity and no mutation headers, because the call comes from the
    visitor widget on the customer's site. The session id is the
    native unguessable token; one rating per session, and a rating
    that never joins to a native session in the window is invisible
    to the aggregate, so a forged token cannot invent a rating.
    """
    record_id = hashlib.sha256(('chatrating:' + payload.session_id).encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        if db.get(WorkspaceRecord, record_id) is not None:
            raise HTTPException(409, 'This chat has already been rated.')
        db.add(WorkspaceRecord(
            id=record_id, kind=CHAT_RATING_KIND, group_id=0, ticket_id=None,
            author_id=0,
            data={'session_id': payload.session_id, 'rating': payload.rating,
                  'feedback': payload.feedback.strip()}))
        db.commit()
    return {'session_id': payload.session_id, 'rating': payload.rating, 'recorded': True}


def _kb_record_id(prefix, article_id, agent_id, day=None):
    raw = '%s:%s:%s' % (prefix, article_id, agent_id)
    if day is not None:
        raw += ':' + day
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class KbViewPayload(StrictModel):
    """Empty body: the view is identified by the article and the agent."""


@router.post('/knowledge/{id}/view', dependencies=[Depends(mutation)])
def record_kb_view(id: int, payload: KbViewPayload, request: Request, user=Depends(identity)):
    if id <= 0:
        raise HTTPException(422, 'Choose a knowledge article first.')
    day = datetime.now(timezone.utc).date().isoformat()
    record_id = _kb_record_id('kbview', id, user.id, day)
    with request.app.state.sessions() as db:
        if db.get(WorkspaceRecord, record_id) is None:
            db.add(WorkspaceRecord(
                id=record_id, kind=KB_VIEW_KIND, group_id=0, ticket_id=None,
                author_id=user.id,
                data={'article_id': id, 'agent_id': user.id, 'day': day}))
            db.commit()
    return {'article_id': id, 'recorded': True}


class KbHelpfulnessPayload(StrictModel):
    helpful: bool


@router.post('/knowledge/{id}/helpfulness', dependencies=[Depends(mutation)])
def record_kb_helpfulness(id: int, payload: KbHelpfulnessPayload, request: Request, user=Depends(identity)):
    if id <= 0:
        raise HTTPException(422, 'Choose a knowledge article first.')
    record_id = _kb_record_id('kbvote', id, user.id)
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, record_id)
        if row is None:
            db.add(WorkspaceRecord(
                id=record_id, kind=KB_VOTE_KIND, group_id=0, ticket_id=None,
                author_id=user.id,
                data={'article_id': id, 'agent_id': user.id, 'helpful': payload.helpful}))
        else:
            data = dict(row.data or {})
            data['helpful'] = payload.helpful
            row.data = data
        db.commit()
    return {'article_id': id, 'helpful': payload.helpful}


@router.get('/reports/kb-feedback')
def kb_feedback(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        view_rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KB_VIEW_KIND)))
        vote_rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == KB_VOTE_KIND)))
    try:
        articles = {row['id']: row for row in knowledge_rows(knowledge_assets(user))}
        lookup = 'ok'
    except HTTPException:
        articles = {}
        lookup = 'unavailable'
    views = {}
    first_recorded = None
    for row in view_rows:
        data = row.data or {}
        article_id = data.get('article_id')
        if type(article_id) is not int:
            continue
        views[article_id] = views.get(article_id, 0) + 1
        created = timestamp(row.created_at)
        if first_recorded is None or created < first_recorded:
            first_recorded = created
    votes = {}
    helpful_total = 0
    not_helpful_total = 0
    for row in vote_rows:
        data = row.data or {}
        article_id = data.get('article_id')
        if type(article_id) is not int:
            continue
        entry = votes.setdefault(article_id, {'helpful': 0, 'not_helpful': 0})
        if data.get('helpful') is True:
            entry['helpful'] += 1
            helpful_total += 1
        elif data.get('helpful') is False:
            entry['not_helpful'] += 1
            not_helpful_total += 1
        created = timestamp(row.created_at)
        if first_recorded is None or created < first_recorded:
            first_recorded = created
    ranked = []
    for article_id in sorted(set(views) | set(votes), key=lambda aid: -views.get(aid, 0))[:20]:
        entry = votes.get(article_id, {'helpful': 0, 'not_helpful': 0})
        total = entry['helpful'] + entry['not_helpful']
        ranked.append({
            'id': article_id,
            'title': articles.get(article_id, {}).get('title') or 'Article #%d' % article_id,
            'views': views.get(article_id, 0),
            'helpful': entry['helpful'],
            'not_helpful': entry['not_helpful'],
            'helpfulness_percent': round(100 * entry['helpful'] / total, 1) if total else None,
        })
    return {
        'total_views': sum(views.values()),
        'total_votes': helpful_total + not_helpful_total,
        'helpful': helpful_total,
        'not_helpful': not_helpful_total,
        'articles': ranked,
        'first_recorded_at': first_recorded.isoformat().replace('+00:00', 'Z') if first_recorded else None,
        'knowledge_lookup': lookup,
        'as_of': utcnow(),
        'note': 'Views and helpfulness votes are recorded from the day this release is deployed; there is no earlier history to show.',
    }


class ReportSchedulePayload(StrictModel):
    report_id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    cadence: Literal['daily', 'weekly', 'monthly'] = 'weekly'
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    recipients: list[str] = Field(min_length=1, max_length=5)
    # D-T2: recipients who are not staff need this explicit manager
    # approval; it is recorded (with the approver) and audited.
    allow_external_recipients: bool = False

    @field_validator('recipients')
    @classmethod
    def valid_recipients(cls, value):
        if not value or any(not EMAIL_RE.fullmatch(address) for address in value):
            raise ValueError('Recipients must be valid email addresses.')
        return [address.lower() for address in value]

    @model_validator(mode='after')
    def cadence_needs_its_day(self):
        if self.cadence == 'weekly' and self.day_of_week is None:
            raise ValueError('A weekly schedule needs a day of the week.')
        if self.cadence == 'monthly' and self.day_of_month is None:
            raise ValueError('A monthly schedule needs a day of the month.')
        return self


def _require_export_manager(user):
    """D-T2: scheduled reports are exports. Same gate as ticket export
    (manager, and the Viewer read-only cap wins — D-T6), rechecked on
    create, list, run-now and download, never inherited from whoever
    created the schedule."""
    if user.read_only or not user.manager:
        raise HTTPException(403, 'Scheduled reports are exports: a Lead or administrator '
                                 'must manage them.')


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items()
            if {'full', 'change', 'read'}.intersection(rights)}


def _staff_recipients(request, user, recipients):
    """Subset of recipients that are active staff accounts."""
    if request.app.state.config.core_backend == 'local':
        from sqlalchemy import func as _func

        from .core.directory import permissions_of
        from .core.models import CoreUser
        staff = set()
        with request.app.state.sessions() as db:
            rows = list(db.scalars(select(CoreUser).where(
                _func.lower(CoreUser.email).in_(recipients), CoreUser.active.is_(True))))
            for row in rows:
                permissions = permissions_of(db, row.id)
                if 'ticket.agent' in permissions or 'admin' in permissions:
                    staff.add((row.email or '').casefold())
        return staff
    staff = set()
    for address in recipients:
        response = user.client.get('/api/v1/users/search', params={
            'query': address, 'permissions[]': 'ticket.agent', 'per_page': 10, 'page': 1})
        if response.status_code != 200 or not isinstance(response.json(), list):
            raise HTTPException(503, 'Could not verify report recipients. Try again.')
        if any(isinstance(row, dict) and row.get('active')
               and (row.get('email') or '').casefold() == address
               for row in response.json()):
            staff.add(address)
    return staff


def _external_recipients(request, user, recipients):
    return [a for a in recipients if a not in _staff_recipients(request, user, recipients)]


@router.post('/reports/schedules', status_code=201, dependencies=[Depends(mutation)])
def create_schedule(payload: ReportSchedulePayload, request: Request, user=Depends(identity)):
    _require_export_manager(user)
    if payload.report_id not in REPORT_IDS:
        raise HTTPException(422, 'Choose a report that exists.')
    readable = sorted(_readable_groups(user))
    if not readable:
        raise HTTPException(403, 'You do not have access to a department for this report.')
    group_id = readable[0]
    external = _external_recipients(request, user, payload.recipients)
    if external and not payload.allow_external_recipients:
        raise HTTPException(422, 'These recipients are not staff: ' + ', '.join(external)
                            + '. Tick the external-recipient approval to send reports to them.')
    data = payload.model_dump()
    data['external_recipients'] = external
    data['external_approved_by'] = user.id if external else None
    # Wave 3: the schedule fires in the background tick (run_due_reports).
    data['delivery'] = 'scheduled'
    data['next_run_at'] = next_report_run(data, utcnow()).isoformat()
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind=SCHEDULE_KIND, group_id=group_id,
        ticket_id=None, author_id=user.id, data=data)
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'report_schedule.created', {
            'report_id': payload.report_id, 'recipients': payload.recipients,
            'external_recipients': external,
            'external_approved_by': user.id if external else None})
    return dump(row)


@router.get('/reports/schedules')
def list_schedules(request: Request, user=Depends(identity)):
    _require_export_manager(user)
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == SCHEDULE_KIND).order_by(WorkspaceRecord.created_at.desc())))
    items = []
    for row in rows:
        if row.group_id not in readable or (row.data or {}).get('deleted'):
            continue
        items.append(dump(row))
    return {'items': items}


@router.post('/reports/schedules/{id}/delete', dependencies=[Depends(mutation)])
def delete_schedule(id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, id)
        if row is None or row.kind != SCHEDULE_KIND or (row.data or {}).get('deleted'):
            raise HTTPException(404, 'Report schedule not found.')
        if row.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the schedule owner or a supervisor can delete it.')
        # Soft delete: the creation audit row references this record
        # (FK) and the approval evidence must survive deletion.
        row.data = {**(row.data or {}), 'deleted': True, 'delivery': 'deleted'}
        row.updated_at = utcnow()
        audit(db, row, user, 'report_schedule.deleted', {})
        db.commit()
    return {'deleted': True}


# ------------------------------------------------------- scheduled reports (Wave 3)
# A schedule now fires in the background tick: the CSV is generated from the
# local core's tickets, stored as a report_exports record (downloadable from
# Reports), and emailed to the recipients through the outbox when the
# department has a sending mailbox (queued is not delivered; the stored
# export is the record either way).

EXPORT_KIND = 'report_exports'
REPORT_HOUR_DHAKA = 9


def next_report_run(data, after):
    """Next fire instant (aware UTC) for a schedule after ``after``: 09:00 Asia/Dhaka."""
    local = timestamp(after).astimezone(DHAKA)
    candidate = local.replace(hour=REPORT_HOUR_DHAKA, minute=0, second=0, microsecond=0)
    cadence = data.get('cadence') or 'weekly'
    if cadence == 'daily':
        if candidate <= local:
            candidate += timedelta(days=1)
    elif cadence == 'monthly':
        day = min(int(data.get('day_of_month') or 1), 28)
        candidate = candidate.replace(day=day)
        if candidate <= local:
            candidate = (candidate.replace(day=1) + timedelta(days=32)).replace(day=day)
    else:  # weekly, day_of_week 0=Monday
        target = int(data.get('day_of_week') or 0) % 7
        candidate += timedelta(days=(target - candidate.weekday()) % 7)
        if candidate <= local:
            candidate += timedelta(days=7)
    return candidate.astimezone(timezone.utc)


def build_report_csv(db, report_id, group_id, *, days=7, now=None):
    """(csv_text, row_count) from core tickets in the window. Honest columns:
    one row per ticket, or per agent for agent-performance."""
    import csv
    import io

    from .core.models import CoreTicket, CoreUser
    from .db import CustomerSatisfaction

    now = timestamp(now or utcnow())
    since = now - timedelta(days=days)
    tickets = list(db.scalars(select(CoreTicket).where(
        CoreTicket.group_id == group_id, CoreTicket.created_at >= since,
        CoreTicket.deleted_at.is_(None)).order_by(CoreTicket.id)))
    users = {u.id: u for u in db.scalars(select(CoreUser).where(
        CoreUser.id.in_({t.owner_id for t in tickets} | {t.customer_id for t in tickets} or {0})))}
    ratings = {r.ticket_id: r.rating for r in db.scalars(select(CustomerSatisfaction).where(
        CustomerSatisfaction.ticket_id.in_([t.id for t in tickets] or [0])))}
    from .csv_safe import safe_csv_row

    out = io.StringIO()
    _raw_writer = csv.writer(out)

    class _SafeWriter:
        def writerow(self, row):
            _raw_writer.writerow(safe_csv_row(row))

    writer = _SafeWriter()  # D-T3: every report cell formula-neutralised

    def minutes(start, end):
        if start is None or end is None:
            return ''
        return round((timestamp(end) - timestamp(start)).total_seconds() / 60, 1)

    if report_id == 'agent-performance':
        writer.writerow(['agent_id', 'agent', 'tickets', 'closed', 'avg_first_response_minutes',
                         'avg_resolution_minutes', 'csat_responses', 'csat_average'])
        by_agent = {}
        for t in tickets:
            by_agent.setdefault(t.owner_id, []).append(t)
        for agent_id, rows in sorted(by_agent.items()):
            agent = users.get(agent_id)
            fr = [minutes(t.created_at, t.first_response_at) for t in rows if t.first_response_at]
            res = [minutes(t.created_at, t.closed_at) for t in rows if t.closed_at]
            csat = [ratings[t.id] for t in rows if t.id in ratings]
            writer.writerow([agent_id, (agent.email if agent else ''), len(rows),
                             sum(1 for t in rows if t.state == 'closed'),
                             round(sum(fr) / len(fr), 1) if fr else '',
                             round(sum(res) / len(res), 1) if res else '',
                             len(csat), round(sum(csat) / len(csat), 2) if csat else ''])
        return out.getvalue(), len(by_agent)
    writer.writerow(['number', 'title', 'state', 'priority', 'channel', 'owner', 'customer',
                     'created_at', 'closed_at', 'first_response_minutes', 'resolution_minutes', 'csat'])
    for t in tickets:
        owner, customer = users.get(t.owner_id), users.get(t.customer_id)
        writer.writerow([t.number, t.title, t.state, t.priority, t.channel,
                         owner.email if owner and t.owner_id > 1 else '',
                         customer.email if customer else '',
                         timestamp(t.created_at).isoformat(),
                         timestamp(t.closed_at).isoformat() if t.closed_at else '',
                         minutes(t.created_at, t.first_response_at),
                         minutes(t.created_at, t.closed_at),
                         ratings.get(t.id, '')])
    return out.getvalue(), len(tickets)


def _fire_schedule(db, row, now):
    """Generate + store one export for a due schedule; advance it. Returns export id."""
    data = dict(row.data or {})
    due = data.get('next_run_at') or now.isoformat()
    export_id = hashlib.sha256(f'report-export:{row.id}:{due}'.encode()).hexdigest()[:32]
    if db.get(WorkspaceRecord, export_id) is None:
        csv_text, rows = build_report_csv(db, data.get('report_id') or 'overview', row.group_id, now=now)
        filename = f"{data.get('report_id') or 'report'}-{timestamp(now).date().isoformat()}.csv"
        delivery = 'stored'
        try:
            from .core.mail import has_sender
            from .core.models import CoreOutbox
            if has_sender(db, row.group_id):
                for recipient in data.get('recipients') or []:
                    request_id = f'report:{export_id}:{recipient}'
                    if db.query(CoreOutbox.id).filter(CoreOutbox.request_id == request_id).first() is None:
                        db.add(CoreOutbox(request_id=request_id, message_id=None, purpose='report',
                                          recipient=recipient, state='queued',
                                          payload={'subject': f"Priyo Helpdesk report: {data.get('name') or filename}",
                                                   'body': (f"Your scheduled report \"{data.get('name')}\" is ready: "
                                                            f"{rows} rows in {filename}, stored in Reports › Exports "
                                                            "in Priyo Helpdesk.\n")}))
                delivery = 'email-queued'
        except Exception:  # noqa: BLE001 - the stored export stands even if mail cannot queue
            delivery = 'stored'
        db.add(WorkspaceRecord(id=export_id, kind=EXPORT_KIND, group_id=row.group_id, ticket_id=None,
                               author_id=row.author_id,
                               data={'schedule_id': row.id, 'report_id': data.get('report_id'),
                                     'name': data.get('name'), 'filename': filename, 'rows': rows,
                                     'csv': csv_text, 'delivery': delivery,
                                     'recipients': data.get('recipients') or [],
                                     'generated_at': timestamp(now).isoformat()}))
        db.flush()
    data['last_run_at'] = timestamp(now).isoformat()
    data['last_export_id'] = export_id
    data['next_run_at'] = next_report_run(data, now).isoformat()
    data['delivery'] = 'scheduled'
    row.data, row.updated_at = data, utcnow()
    return export_id


def run_due_reports(sessions, now=None):
    """Background-tick phase: fire every due report schedule once."""
    now = timestamp(now or utcnow())
    fired = []
    with sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == SCHEDULE_KIND)))
        for row in rows:
            data = row.data or {}
            if data.get('deleted'):
                continue
            due_raw = data.get('next_run_at')
            due = None
            if isinstance(due_raw, str):
                try:
                    due = timestamp(datetime.fromisoformat(due_raw.replace('Z', '+00:00')))
                except ValueError:
                    due = None
            if due is None:  # schedule saved before Wave 3: start its clock, do not fire late
                data = {**data, 'next_run_at': next_report_run(data, now).isoformat(), 'delivery': 'scheduled'}
                row.data = data
                continue
            if due <= now:
                # D-T2: a schedule created before this gate (or by
                # someone since demoted) must not keep exporting.
                # External recipients without recorded manager
                # approval never fire; on the local core the author
                # must still hold manager permission (Viewer cap
                # included). Blocked schedules stay due, so fixing
                # the approval/role lets them fire again.
                if data.get('external_recipients') and not data.get('external_approved_by'):
                    continue
                if 'external_recipients' not in data and data.get('recipients'):
                    # Pre-gate schedule: recipients were never checked.
                    continue
                try:
                    from .core.directory import permissions_of, user_role_ids
                    author_permissions = permissions_of(db, row.author_id)
                    author_roles = set(user_role_ids(db, [row.author_id])[row.author_id])
                except Exception:  # noqa: BLE001 - non-local core tables absent
                    author_permissions, author_roles = None, set()
                if author_permissions is not None:
                    import json as _json
                    import os as _os
                    try:
                        manager_roles = set(_json.loads(
                            _os.environ.get('BRIDGE_MANAGER_ROLE_IDS') or '[]'))
                    except ValueError:
                        manager_roles = set()
                    if not (({'admin', 'admin.role'} & author_permissions)
                            or author_roles & manager_roles) or (
                            'ticket.viewer' in author_permissions
                            and 'admin' not in author_permissions):
                        continue
                fired.append(_fire_schedule(db, row, now))
        db.commit()
    return {'fired': len(fired), 'exports': fired}


@router.post('/reports/schedules/{id}/run-now', dependencies=[Depends(mutation)])
def run_schedule_now(id: str, request: Request, user=Depends(identity)):
    _require_export_manager(user)
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, id)
        if (row is None or row.kind != SCHEDULE_KIND or (row.data or {}).get('deleted')
                or row.group_id not in _readable_groups(user)):
            raise HTTPException(404, 'Report schedule not found.')
        data0 = row.data or {}
        if data0.get('external_recipients') and not data0.get('external_approved_by'):
            raise HTTPException(422, 'This schedule has external recipients without recorded '
                                     'manager approval. Recreate it with approval to run it.')
        if 'external_recipients' not in data0 and data0.get('recipients'):
            external = _external_recipients(request, user, list(data0['recipients']))
            if external:
                raise HTTPException(422, 'This schedule predates recipient checks and includes '
                                         'non-staff recipients: ' + ', '.join(external)
                                    + '. Recreate it with external-recipient approval.')
        # Run-now is its own occurrence, not the scheduled one.
        data = dict(row.data or {})
        keep_next = data.get('next_run_at')
        data['next_run_at'] = f"manual:{utcnow().isoformat()}"
        row.data = data
        export_id = _fire_schedule(db, row, utcnow())
        restored = dict(row.data or {})
        if keep_next:
            restored['next_run_at'] = keep_next
        row.data = restored
        db.commit()
        export = db.get(WorkspaceRecord, export_id)
        return {'export_id': export_id, 'filename': (export.data or {}).get('filename'),
                'rows': (export.data or {}).get('rows'), 'delivery': (export.data or {}).get('delivery')}


@router.get('/reports/exports')
def list_exports(request: Request, user=Depends(identity)):
    _require_export_manager(user)
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == EXPORT_KIND)
                               .order_by(WorkspaceRecord.created_at.desc()).limit(100)))
    return {'items': [{'id': r.id, **{k: v for k, v in (r.data or {}).items() if k != 'csv'}}
                      for r in rows if r.group_id in readable]}


@router.get('/reports/exports/{export_id}.csv')
def download_export(export_id: str, request: Request, user=Depends(identity)):
    from fastapi.responses import PlainTextResponse
    # D-T2: export permission is rechecked at download time and the
    # export stays inside its creator's department — being its author
    # (e.g. an agent schedule from before this gate) grants nothing.
    _require_export_manager(user)
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, export_id)
        if row is None or row.kind != EXPORT_KIND or row.group_id not in readable:
            raise HTTPException(404, 'Report export not found.')
        data = row.data or {}
    return PlainTextResponse(data.get('csv') or '', media_type='text/csv',
                             headers={'Content-Disposition': f"attachment; filename=\"{data.get('filename') or 'report.csv'}\""})
