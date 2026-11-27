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

