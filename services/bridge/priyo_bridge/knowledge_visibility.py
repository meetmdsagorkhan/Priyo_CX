"""Fail-closed native article publication classification."""
from datetime import datetime, timezone


def effective_visibility(answer):
    """Unknown/scheduled/archived status never establishes public publication."""
    if answer.get('archived_at'):
        return 'archived'
    def effective(value):
        if not isinstance(value, str):
            return False
        try:
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return stamp.tzinfo is not None and stamp <= datetime.now(timezone.utc)
        except ValueError:
            return False
    if effective(answer.get('published_at')):
        return 'public'
    return 'internal' if effective(answer.get('internal_at')) else 'draft'


def summarize_visibility(rows):
    """Count native article rows by effective visibility.

    Increment 21: used by the KB dashboard. Rows are the
    ``knowledge_rows`` shape (each carries a ``visibility`` string);
    unknown values count as drafts — never as published.
    """
    counts = {'public': 0, 'internal': 0, 'draft': 0, 'archived': 0}
    for row in rows or []:
        visibility = row.get('visibility')
        counts[visibility if visibility in counts else 'draft'] += 1
    return counts


def helpfulness_pct(helpful_yes, helpful_no):
    """Share of helpful answers as a whole percent, or None when nobody
    has answered yet. Increment 21: shared by the dashboard and the
    article insights tab so the two can never disagree."""
    total = (helpful_yes or 0) + (helpful_no or 0)
    if not total:
        return None
    return round(100 * (helpful_yes or 0) / total)
