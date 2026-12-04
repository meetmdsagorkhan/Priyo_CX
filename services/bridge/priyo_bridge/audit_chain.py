"""Tamper-evident hash chain for the bridge audit log (ZD-042).

Every audit row written through :func:`priyo_bridge.workspace.audit`
carries, inside its JSON ``detail``, a ``chain`` entry::

    {"prev": <hash of the previous chained row, or "GENESIS">,
     "hash": <sha256(prev | action | actor_id | record_id | detail | created_at)>}

No schema change: the chain lives in the existing ``detail`` JSON
column, so the bridge schema stays at revision 6. Rows written before
Phase 7 (or written directly without this helper) have no ``chain``
entry and are reported as ``legacy`` by verification — they are not
treated as broken, they are simply unchained.

Erasure interaction: erasure (``privacy.execute_erasure``) deletes the
erased customer's own audit rows. Deleting a chained row breaks exactly
one link — the link from the first surviving row after the gap, whose
``prev`` still points at the deleted row's hash. Erasure therefore
records, in its own audit row, ``deleted_head_hash``: the chain hash of
the last deleted chained row. Verification treats a ``prev`` mismatch
as an *explained erasure gap* when the expected hash equals a recorded
``deleted_head_hash``; any other mismatch is reported broken.

Limitations, stated plainly: the chain detects tampering with the
surviving rows in the bridge database; it is not a cryptographic
guarantee against an attacker who can rewrite the whole log (they could
recompute the chain). It orders rows by ``(created_at, id)``; two rows
created in the same microsecond order by id, which is random, so a
same-microsecond pair could verify in a different order than it was
written. The chain is evidence, not proof — pair it with database
backups and access control, not instead of them.
"""
import hashlib
import json

GENESIS = 'GENESIS'


def _canonical(detail: dict) -> str:
    return json.dumps(detail, sort_keys=True, separators=(',', ':'), default=str)


def chain_hash(prev: str, action: str, actor_id: int, record_id: str,
               detail: dict, created_at_iso: str) -> str:
    """Hash one chain link. ``detail`` must NOT already contain ``chain``."""
    payload = '|'.join([
        prev,
        action,
        str(actor_id),
        record_id,
        _canonical(detail),
        created_at_iso,
    ])
    return hashlib.sha256(payload.encode()).hexdigest()


def latest_chained_hash(db, limit: int = 200) -> str:
    """Hash of the most recent chained audit row, or GENESIS.

    Legacy rows (no ``chain`` entry) are skipped: the chain is defined
    over chained rows only, so a legacy row interleaved between two
    chained rows does not break the link.
    """
    from .db import WorkspaceAudit
    from sqlalchemy import select

    rows = list(db.scalars(
        select(WorkspaceAudit)
        .order_by(WorkspaceAudit.created_at.desc(), WorkspaceAudit.id.desc())
        .limit(limit)
    ))
    for row in rows:
        chain = (row.detail or {}).get('chain') or {}
        if isinstance(chain.get('hash'), str):
            return chain['hash']
    return GENESIS


def verify_chain(db):
    """Walk the audit log in order and check every chained link.

    Returns a dict with counts and a status:
    * ``valid`` — every chained link matches, no gaps.
    * ``valid_with_erasure_gaps`` — every mismatch is explained by a
      recorded erasure (``deleted_head_hash``).
    * ``broken`` — at least one mismatch has no erasure explanation.
    * ``empty`` — no audit rows at all.
    """
    from .db import WorkspaceAudit
    from sqlalchemy import select

    rows = list(db.scalars(
        select(WorkspaceAudit)
        .order_by(WorkspaceAudit.created_at.asc(), WorkspaceAudit.id.asc())
    ))
    if not rows:
        return {'status': 'empty', 'total': 0, 'chained': 0, 'legacy': 0,
                'broken_links': [], 'erasure_gaps': []}

    erasure_heads = set()
    for row in rows:
        detail = row.detail or {}
        if row.action == 'privacy.erasure_executed':
            head = detail.get('deleted_head_hash')
            if isinstance(head, str):
                erasure_heads.add(head)

    expected = GENESIS
    chained = 0
    legacy = 0
    broken = []
    gaps = []
    for row in rows:
        chain = (row.detail or {}).get('chain') or {}
        prev = chain.get('prev')
        digest = chain.get('hash')
        if not isinstance(prev, str) or not isinstance(digest, str):
            legacy += 1
            continue
        chained += 1
        if prev != expected:
            if prev in erasure_heads:
                gaps.append({'record_id': row.record_id, 'action': row.action,
                             'expected_prev': expected, 'erased_prev': prev})
            else:
                broken.append({'record_id': row.record_id, 'action': row.action,
                               'expected_prev': expected, 'actual_prev': prev})
        expected = digest
    status = 'broken' if broken else ('valid_with_erasure_gaps' if gaps else 'valid')
    return {'status': status, 'total': len(rows), 'chained': chained,
            'legacy': legacy, 'broken_links': broken, 'erasure_gaps': gaps}
