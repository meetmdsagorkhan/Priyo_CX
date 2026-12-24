"""KB Insights (Increment 29 — KB Dashboard parity, audit supplement).

Zoho's KB Dashboard, verified in the 2026-12-05 supplement
(ZOHO-AUDIT.md): cards Articles / Likes / Dislikes / Feedback /
Article Usage; Keyword Search Stats (Popular / Failed); Article
Views chart (All Sources / All Users / Registered / Anonymous);
Likes / Dislikes of Registered Users; Article Usage Metrics
("synced every 12 hours"); Time to re-visit; Most Referenced;
Trending (Views / Likes / Dislikes tabs); Article Effectiveness;
date ranges Last 24h / 7d (default) / 30d / 365d / Custom + Refresh.

This module adds what increment 21's KbDashboard does NOT have —
date-range filtering, keyword search stats, a views-over-time series
split by audience, time-to-revisit, trending and effectiveness —
WITHOUT Zoho's bugs, by construction:

* No ~50-minute count lag: every number is computed live from bridge
  rows on each read. There is no sync job and no cached count.
* No "New: undefined / Updated: NaN" first paint: every count is an
  integer that defaults to 0, every percentage is null (shown as "—")
  when there is nothing to divide by, never NaN.
* Agent views ARE counted, honestly: a view event records its source
  (help center / widget / chat / portal / agent) and its audience
  (registered / anonymous). The response says exactly how views are
  counted, in ``counting``.

What is recorded here (new record kinds, no schema change):
* ``knowledge_searches`` — one row per KB keyword search
  {query, results_count, source}. Failed = 0 results.
* ``knowledge_view_events`` — one row per recorded article read
  {article_id (in ``ticket_id``), audience, source}. The matching
  ``knowledge_stats`` counter (increment 21) is incremented at the
  same time, so the two counts never disagree.

Likes / dislikes themselves are cumulative counters in
``knowledge_stats`` (increment 21 records no per-vote timestamp or
audience), so the windowed "Likes / Dislikes of Registered Users"
below is computed from reader feedback rows in the window, and the
response labels it as feedback-based. Per-vote events are a
follow-up, not faked here.
"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_rows, knowledge_assets
from .knowledge_manage import _native_article, _stats_data, _stats_row
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge')

RANGES = ('24h', '7d', '30d', '365d', 'custom')
RANGE_DAYS = {'24h': 1, '7d': 7, '30d': 30, '365d': 365}
AUDIENCES = ('registered', 'anonymous')
VIEW_SOURCES = ('help_center', 'widget', 'chat', 'portal', 'agent')


def _window(range_name, from_iso, to_iso, now):
    if range_name not in RANGES:
        raise HTTPException(422, 'Use a valid date range.')
    if range_name == 'custom':
        if not from_iso or not to_iso:
            raise HTTPException(422, 'A custom range needs both a start and an end date.')
        try:
            start = timestamp(datetime.fromisoformat(from_iso.replace('Z', '+00:00')))
            end = timestamp(datetime.fromisoformat(to_iso.replace('Z', '+00:00')))
        except ValueError:
            raise HTTPException(422, 'Custom range dates must be ISO dates.')
        if end <= start:
            raise HTTPException(422, 'The custom range end must be after its start.')
        if end > now + timedelta(minutes=5):
            raise HTTPException(422, 'The custom range end is in the future.')
        return start, end
    return now - timedelta(days=RANGE_DAYS[range_name]), now


def _in_window(moment, start, end):
    return start <= timestamp(moment) <= end


def _day_buckets(start, end):
    days = []
    day = start.date()
    while day <= end.date():
        days.append(day.isoformat())
        day += timedelta(days=1)
    return days


def _pct(part, whole):
    if not whole:
        return None
    return round(100 * part / whole)


class SearchLogPayload(StrictModel):
    query: str = Field(min_length=1, max_length=200)
    results_count: int = Field(ge=0)
    source: str = Field(default='help_center', pattern='^(help_center|widget|chat|portal|agent)$')


@router.post('/search-log', status_code=201, dependencies=[Depends(mutation)])
def log_search(payload: SearchLogPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_searches',
                              group_id=0, ticket_id=None, author_id=user.id,
                              data={'query': payload.query.strip().casefold(),
                                    'results_count': payload.results_count,
                                    'source': payload.source})
        db.add(row)
    return {'id': row.id, 'query': payload.query.strip().casefold(),
            'results_count': payload.results_count}


class ViewEventPayload(StrictModel):
    audience: str = Field(default='registered', pattern='^(registered|anonymous)$')
    source: str = Field(default='help_center',
                        pattern='^(help_center|widget|chat|portal|agent)$')


@router.post('/articles/{translation_id:int}/view-event', dependencies=[Depends(mutation)])
def record_view_event(translation_id: int, payload: ViewEventPayload,
                      request: Request, user=Depends(identity)):
    """Count one article read with its audience and source, and keep
    the increment-21 cumulative counter in step with it."""
    _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_view_events',
                              group_id=0, ticket_id=translation_id, author_id=user.id,
                              data={'audience': payload.audience, 'source': payload.source})
        db.add(row)
        stats = _stats_row(db, translation_id)
        if stats is None:
            stats = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_stats',
                                    group_id=0, ticket_id=translation_id, author_id=user.id,
                                    data={'views': 1, 'likes': 0, 'dislikes': 0,
                                          'helpful_yes': 0, 'helpful_no': 0})
            db.add(stats)
        else:
            data = dict(stats.data)
            data['views'] = data.get('views', 0) + 1
            stats.data = data
            stats.updated_at = utcnow()
            stats.version += 1
    return {'article_id': translation_id, 'audience': payload.audience,
            'source': payload.source, 'views': _stats_data(stats)['views']}


@router.get('/insights')
def kb_insights(request: Request, range: str = Query(default='7d'),
                from_iso: str | None = Query(default=None),
                to_iso: str | None = Query(default=None),
                user=Depends(identity)):
    """Live KB insights for the requested window. Every count is
    computed from bridge rows at read time — nothing is cached, so
    nothing can lag; every number defaults to 0 and every percentage
    is null when there is nothing to divide by."""
    now = timestamp(utcnow())
    start, end = _window(range, from_iso, to_iso, now)
    with request.app.state.sessions() as db:
        drafts = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_drafts')))
        stats = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_stats')))
        events = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_view_events')))
        searches = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_searches')))
        feedback = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_feedback')))
        comments = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_comments')))
    drafts = [r for r in drafts if not (r.data or {}).get('recycled')]
    window_events = [r for r in events if _in_window(r.created_at, start, end)]
    window_searches = [r for r in searches if _in_window(r.created_at, start, end)]
    window_feedback = [r for r in feedback if _in_window(r.created_at, start, end)]
    new_articles = len([r for r in drafts if _in_window(r.created_at, start, end)])
    updated_articles = len([r for r in drafts
                            if _in_window(r.updated_at, start, end)
                            and not _in_window(r.created_at, start, end)])
    total_views = sum((r.data or {}).get('views', 0) for r in stats)
    total_likes = sum((r.data or {}).get('likes', 0) for r in stats)
    total_dislikes = sum((r.data or {}).get('dislikes', 0) for r in stats)
    helpful_yes = sum((r.data or {}).get('helpful_yes', 0) for r in stats)
    helpful_no = sum((r.data or {}).get('helpful_no', 0) for r in stats)
    # Keyword Search Stats: popular = most-searched queries in the
    # window; failed = searches that returned no results.
    counts: dict[str, int] = {}
    failed_counts: dict[str, int] = {}
    for row in window_searches:
        query = (row.data or {}).get('query', '')
        if not query:
            continue
        counts[query] = counts.get(query, 0) + 1
        if (row.data or {}).get('results_count', 0) == 0:
            failed_counts[query] = failed_counts.get(query, 0) + 1
    total_searches = len(window_searches)
    failed_searches = len([r for r in window_searches
                           if (r.data or {}).get('results_count', 0) == 0])
    popular = [{'query': q, 'searches': n, 'failed': failed_counts.get(q, 0)}
               for q, n in sorted(counts.items(), key=lambda pair: pair[1], reverse=True)[:10]]
    # Article Views chart: daily buckets, split by audience.
    days = _day_buckets(start, end)
    series = []
    for day in days:
        day_events = [r for r in window_events
                      if timestamp(r.created_at).date().isoformat() == day]
        series.append({
            'date': day,
            'all': len(day_events),
            'registered': len([r for r in day_events
                               if (r.data or {}).get('audience') == 'registered']),
            'anonymous': len([r for r in day_events
                              if (r.data or {}).get('audience') == 'anonymous']),
        })
    by_source: dict[str, int] = {}
    for row in window_events:
        source = (row.data or {}).get('source', 'help_center')
        by_source[source] = by_source.get(source, 0) + 1
    # Likes / Dislikes of Registered Users, from reader feedback in
    # the window (feedback rows carry an author id; anonymous feedback
    # has author 0). Votes themselves carry no audience — see module
    # docstring — so this is labelled feedback-based, not vote-based.
    registered_feedback = [r for r in window_feedback if r.author_id]
    registered_helpful = len([r for r in registered_feedback
                              if (r.data or {}).get('helpful') is True])
    registered_unhelpful = len([r for r in registered_feedback
                                if (r.data or {}).get('helpful') is False])
    # Time to re-visit: median days between repeat reads of the same
    # article, from view events. Null until an article is read twice.
    revisits = []
    by_article: dict[int, list] = {}
    for row in events:
        by_article.setdefault(row.ticket_id, []).append(timestamp(row.created_at))
    for moments in by_article.values():
        ordered = sorted(moments)
        for earlier, later in zip(ordered, ordered[1:]):
            revisits.append((later - earlier).total_seconds() / 86400)
    revisits.sort()
    time_to_revisit_days = None
    if revisits:
        middle = len(revisits) // 2
        time_to_revisit_days = round(
            revisits[middle] if len(revisits) % 2 else
            (revisits[middle - 1] + revisits[middle]) / 2, 1)
    # Most used + trending: views in the window, then all-time likes /
    # dislikes from the cumulative counters. Titles come from a live
    # native read; when native is unavailable the article is still
    # listed by id rather than dropped.
    views_in_window: dict[int, int] = {}
    for row in window_events:
        views_in_window[row.ticket_id] = views_in_window.get(row.ticket_id, 0) + 1
    try:
        rows = knowledge_rows(knowledge_assets(user))
        by_id = {row['id']: row for row in rows}
        native_unavailable = False
    except HTTPException:
        by_id = {}
        native_unavailable = True
    seen_answers: dict[int, str] = {}
    for row in by_id.values():
        seen_answers.setdefault(row['answer_id'], row['visibility'])
    article_ids = {r.ticket_id for r in stats} | set(views_in_window)
    ranked = []
    for article_id in article_ids:
        stat = next((r for r in stats if r.ticket_id == article_id), None)
        counts_row = _stats_data(stat)
        article = by_id.get(article_id) or {}
        ranked.append({
            'article_id': article_id,
            'title': article.get('title') or 'Article %d' % article_id,
            'category': article.get('category') or 'Knowledge base',
            'views_in_window': views_in_window.get(article_id, 0),
            'views_total': counts_row['views'],
            'likes': counts_row['likes'], 'dislikes': counts_row['dislikes'],
            'helpfulness_pct': _pct(counts_row['helpful_yes'],
                                    counts_row['helpful_yes'] + counts_row['helpful_no']),
        })
    trending_views = sorted([a for a in ranked if a['views_in_window'] > 0],
                            key=lambda a: a['views_in_window'], reverse=True)[:10]
    trending_likes = sorted([a for a in ranked if a['likes'] > 0],
                            key=lambda a: a['likes'], reverse=True)[:10]
    trending_dislikes = sorted([a for a in ranked if a['dislikes'] > 0],
                               key=lambda a: a['dislikes'], reverse=True)[:10]
    viewed_answers = {(by_id.get(a['article_id']) or {}).get('answer_id', a['article_id'])
                      for a in ranked if a['views_in_window'] > 0}
    viewed_in_window = len(viewed_answers)
    # Reads recorded before view events existed sit in the cumulative
    # counter with no source/day detail; name them instead of letting
    # the total contradict the (empty) series (A2-D-8).
    reads_without_detail = max(0, total_views - len(events))
    return {
        'range': range, 'from': start.isoformat(), 'to': end.isoformat(),
        'native_unavailable': native_unavailable,
        'computed_at': now.isoformat(),
        'counting': ('Views are counted live, one row per recorded read, '
                     'including reads by agents. Each read records its '
                     'audience (registered / anonymous) and its source '
                     '(help center / widget / chat / portal / agent). '
                     'Counts are computed on every read — there is no '
                     'sync delay and no cached total.'),
        'cards': {
            'articles': len(seen_answers),
            'articles_new_in_range': new_articles,
            'articles_updated_in_range': updated_articles,
            'likes_total': total_likes, 'dislikes_total': total_dislikes,
            'feedback_in_range': len(window_feedback),
            'feedback_helpful_in_range': len([r for r in window_feedback
                                              if (r.data or {}).get('helpful') is True]),
            'article_usage_views_in_range': len(window_events),
            'article_usage_views_total': total_views,
        },
        'keyword_search_stats': {
            'total_searches': total_searches,
            'failed_searches': failed_searches,
            'failed_pct': _pct(failed_searches, total_searches),
            'popular': popular,
        },
        'article_views_series': series,
        'views_by_source': [{'source': s, 'views': by_source.get(s, 0)}
                            for s in VIEW_SOURCES],
        'registered_feedback': {
            'helpful': registered_helpful, 'unhelpful': registered_unhelpful,
            'note': ('From reader feedback by signed-in readers in this '
                     'window. Like / dislike votes carry no audience, so '
                     'they are reported as all-time totals above, not '
                     'split by audience.'),
        },
        'article_usage_metrics': {
            'articles_viewed_in_range': viewed_in_window,
            'articles_total': len(seen_answers),
            'viewed_pct': _pct(viewed_in_window, len(seen_answers)),
            'comments_total': len(comments),
            'comments_pending': len([r for r in comments
                                     if (r.data or {}).get('status') == 'pending']),
            'sync_note': 'Updated live on every read.',
            'reads_without_detail': reads_without_detail,
        },
        'time_to_revisit_days': time_to_revisit_days,
        'time_to_revisit_note': ('Median days between repeat reads of the '
                                 'same article. Empty until an article has '
                                 'been read twice.'),
        'most_used': sorted(ranked, key=lambda a: a['views_total'], reverse=True)[:10],
        'trending': {'by_views': trending_views, 'by_likes': trending_likes,
                     'by_dislikes': trending_dislikes},
        'article_effectiveness': {
            'helpfulness_pct': _pct(helpful_yes, helpful_yes + helpful_no),
            'helpful_yes': helpful_yes, 'helpful_no': helpful_no,
            'feedback_total': len(feedback),
        },
    }
