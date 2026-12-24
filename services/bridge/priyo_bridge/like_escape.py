"""Literal LIKE patterns from user text (D-T8).

``%`` and ``_`` typed by a user are text to find, not wildcards:
escape them (and the escape character itself) and pair the pattern
with ``escape='\\\\'`` in the ``like``/``ilike`` call.
"""


def like_contains(term):
    """A ``%term%`` LIKE pattern matching the term literally."""
    escaped = (str(term).replace('\\', '\\\\')
               .replace('%', '\\%').replace('_', '\\_'))
    return f'%{escaped}%'
