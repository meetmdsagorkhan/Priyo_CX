"""Quality-based agent recognition and engagement metrics (never raw ticket volume).

Phase 7 (decision D7, trimmed scope): the leaderboard is quality-only
and now reads the Phase 6 human QA reviews (``qa_reviews``, overall
1-5, scaled x20 to the 0-100 score used here) in addition to the
legacy published weighted reviews (``reviews``). Only final QA reviews
count; disputed reviews are excluded until resolved. No badges,
challenges, achievements, rankings beyond this board, opt-out/appeals
or anti-gaming scope are built — that is the trim, not an omission.
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from .db import CustomerSatisfaction, WorkspaceRecord
from .native import identity

router = APIRouter(prefix='/cx/desk')


@router.get('/gamification/leaderboard')
def leaderboard(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'agents': [], 'team_csat': {'responses': 0, 'satisfied_percent': None}, 'current_user_id': user.id}

    with request.app.state.sessions() as db:
        reviews = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'reviews', WorkspaceRecord.group_id.in_(readable))
        ))
        qa_reviews = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'qa_reviews', WorkspaceRecord.group_id.in_(readable))
        ))
        guides = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'guide_sessions', WorkspaceRecord.group_id.in_(readable))
        ))
        csat_rows = list(db.scalars(
            select(CustomerSatisfaction).where(CustomerSatisfaction.group_id.in_(readable))
        ))

    stats: dict[int, dict] = {}

    def entry(agent_id: int):
        if agent_id not in stats:
            stats[agent_id] = {
                'agent_id': agent_id,
                'xp': 0,
                'qa_scores': [],
                'guided_resolutions': 0,
                'badges': [],
            }
        return stats[agent_id]

    for row in reviews:
        data = row.data or {}
        if data.get('status') != 'published':
            continue
        agent_id = data.get('agent_id')
        score = data.get('score')
        if type(agent_id) is not int or agent_id <= 0 or not isinstance(score, (int, float)):
            continue
        rec = entry(agent_id)
        rec['qa_scores'].append(float(score))
        if score >= 80:
            rec['xp'] += 25
        elif score >= 60:
            rec['xp'] += 10

    # Phase 6 human QA reviews: final only (disputed reviews are
    # excluded until resolved), overall 1-5 scaled to 0-100.
    for row in qa_reviews:
        data = row.data or {}
        if data.get('status') != 'final':
            continue
        agent_id = data.get('agent_id')
        overall = data.get('overall')
        if type(agent_id) is not int or agent_id <= 0 or not isinstance(overall, (int, float)):
            continue
        score = float(overall) * 20
        rec = entry(agent_id)
        rec['qa_scores'].append(score)
        if score >= 80:
            rec['xp'] += 25
        elif score >= 60:
            rec['xp'] += 10

    for row in guides:
        data = row.data or {}
        if data.get('status') != 'resolved':
            continue
        rec = entry(row.author_id)
        rec['guided_resolutions'] += 1
        rec['xp'] += 10

    agents = []
    for rec in stats.values():
        scores = rec.pop('qa_scores')
        qa_count = len(scores)
        qa_avg = round(sum(scores) / qa_count, 1) if qa_count else None
        badges = []
        if qa_avg is not None and qa_avg >= 90 and qa_count >= 1:
            badges.append('Quality Champion')
        if rec['guided_resolutions'] >= 3:
            badges.append('Guide Specialist')
        if qa_count >= 3:
            badges.append('Consistent Performer')
        rec['qa_count'] = qa_count
        rec['qa_average'] = qa_avg
        rec['level'] = 1 + rec['xp'] // 100
        rec['badges'] = badges
        agents.append(rec)

    agents.sort(key=lambda item: (-item['xp'], -(item['qa_average'] or 0), item['agent_id']))
    total_csat = len(csat_rows)
    satisfied_pct = round(100 * sum(1 for r in csat_rows if r.rating >= 4) / total_csat, 1) if total_csat else None
    return {
        'agents': agents,
        'team_csat': {'responses': total_csat, 'satisfied_percent': satisfied_pct},
        'current_user_id': user.id,
        'policy': 'Quality and successful resolution drive recognition; raw ticket volume does not.',
    }
