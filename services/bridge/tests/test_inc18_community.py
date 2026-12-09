"""Increment 18 — Community (forums, topics, dashboard, recycle bin).

Static checks plus pure-helper unit tests. Nothing here needs a database
or a live native service: the route-order and limit checks read the
source with ``ast``, and the helper tests import only the pure functions
from ``priyo_bridge.community`` (no app, no sessions).
"""
import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
COMMUNITY = ROOT / 'services' / 'bridge' / 'priyo_bridge' / 'community.py'


def _tree():
    return ast.parse(COMMUNITY.read_text())


def _routes(tree):
    routes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for deco in node.decorator_list:
                if isinstance(deco, ast.Call) and getattr(deco.func, 'attr', '') in ('get', 'post', 'put', 'delete'):
                    arg = deco.args[0]
                    path = arg.value if isinstance(arg, ast.Constant) else '?'
                    routes.append((deco.func.attr.upper(), path, node.name))
    return routes


def test_community_source_parses():
    assert _tree() is not None


def test_increment_18_routes_present():
    routes = {(method, path) for method, path, _ in _routes(_tree())}
    for expected in (
        ('GET', '/desk/community/forums'),
        ('POST', '/desk/community/forums'),
        ('GET', '/desk/community/forums/{forum_id}'),
        ('PUT', '/desk/community/forums/{forum_id}'),
        ('DELETE', '/desk/community/forums/{forum_id}'),
        ('GET', '/desk/community/dashboard'),
        ('GET', '/portal/community/{topic_id}'),
        ('GET', '/desk/community/{topic_id}'),
        ('POST', '/portal/community/{topic_id}/view'),
        ('POST', '/desk/community/{topic_id}/view'),
        ('POST', '/desk/community'),
        ('POST', '/portal/community/{topic_id}/follow'),
        ('POST', '/desk/community/{topic_id}/follow'),
        ('POST', '/desk/community/{topic_id}/status'),
        ('POST', '/desk/community/{topic_id}/sticky'),
        ('POST', '/desk/community/{topic_id}/attachments'),
        ('POST', '/portal/community/{topic_id}/attachments'),
        ('GET', '/desk/community/{topic_id}/attachments/{filename}'),
        ('GET', '/portal/community/{topic_id}/attachments/{filename}'),
        ('POST', '/desk/community/{topic_id}/featured-image'),
        ('POST', '/portal/community/{topic_id}/featured-image'),
        ('GET', '/desk/community/recycle-bin'),
        ('POST', '/desk/community/topics/{topic_id}/delete'),
        ('POST', '/desk/community/topics/{topic_id}/restore-from-bin'),
        ('POST', '/desk/community/topics/{topic_id}/delete-permanently'),
        ('POST', '/desk/community/replies/{reply_id}/delete'),
        ('POST', '/desk/community/replies/{reply_id}/restore-from-bin'),
        ('POST', '/desk/community/replies/{reply_id}/delete-permanently'),
        ('POST', '/desk/community/recycle-bin/empty'),
    ):
        assert expected in routes, 'missing route %s' % (expected,)


def test_detail_routes_registered_after_fixed_subpaths():
    """FastAPI matches in registration order: the generic /{topic_id}
    detail routes must come after /moderation and /recycle-bin, or those
    fixed pages would be captured as a topic id."""
    routes = _routes(_tree())
    order = {(method, path): index for index, (method, path, _) in enumerate(routes)}
    assert order[('GET', '/desk/community/moderation')] < order[('GET', '/desk/community/{topic_id}')]
    assert order[('GET', '/desk/community/recycle-bin')] < order[('GET', '/desk/community/{topic_id}')]
    assert order[('GET', '/desk/community/dashboard')] < order[('GET', '/desk/community/{topic_id}')]
    assert order[('GET', '/desk/community/forums')] < order[('GET', '/desk/community/{topic_id}')]


def test_limits_match_the_audit():
    src = COMMUNITY.read_text()
    assert 'TOPIC_ATTACHMENT_MAX_FILE_BYTES = 20 * 1024 * 1024' in src
    assert 'TOPIC_ATTACHMENT_MAX_TOTAL_BYTES = 20 * 1024 * 1024' in src
    assert 'FEATURED_IMAGE_MAX_BYTES = 1 * 1024 * 1024' in src
    assert "FEATURED_IMAGE_MIME_TYPES = ('image/jpeg', 'image/png', 'image/gif')" in src
    assert 'MAX_EMAIL_TO = 5' in src
    assert 'MAX_TAGS = 10' in src


def test_escalation_path_still_present_and_receipt_checked():
    src = COMMUNITY.read_text()
    assert 'def escalate_to_ticket' in src
    assert '_escalation_receipt_key' in src
    assert '_recover_escalated_ticket' in src
    assert 'def moderation_queue' in src
    assert 'def suppress_topic' in src
    assert 'def block_user' in src


def test_no_new_schema_migration_needed():
    """New state lives in WorkspaceRecord.data (forums, topic fields,
    recycle-bin flags) — no new tables or columns, so no migration."""
    src = COMMUNITY.read_text()
    assert "kind='community_forums'" in src or 'kind="community_forums"' in src
    assert 'deleted_at' in src


import sys

sys.path.insert(0, str(ROOT / 'services' / 'bridge'))

import priyo_bridge.community as community  # noqa: E402


def test_clean_tags_accepts_and_dedupes():
    assert community._clean_tags(['Billing', ' billing ', 'Refund']) == ['Billing', 'Refund']
    assert community._clean_tags([]) == []


def test_clean_tags_rejects_bad_tags():
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        community._clean_tags(['tag%d' % n for n in range(11)])
    with pytest.raises(HTTPException):
        community._clean_tags(['has,comma'])


def test_clean_email_to_caps_at_five_and_validates():
    from fastapi import HTTPException

    assert community._clean_email_to(['a@priyo.com', ' b@priyo.com ']) == ['a@priyo.com', 'b@priyo.com']
    with pytest.raises(HTTPException):
        community._clean_email_to(['not-an-email'])
    with pytest.raises(HTTPException):
        community._clean_email_to(['a%d@example.com' % n for n in range(6)])


def test_featured_image_magic_bytes():
    from fastapi import HTTPException

    assert community._featured_image_bytes('photo.jpg', b'\xff\xd8\xff' + b'\x00' * 10) == 'image/jpeg'
    assert community._featured_image_bytes('pic.png', b'\x89PNG\r\n\x1a\n' + b'\x00' * 10) == 'image/png'
    assert community._featured_image_bytes('anim.gif', b'GIF89a' + b'\x00' * 10) == 'image/gif'
    with pytest.raises(HTTPException):
        community._featured_image_bytes('photo.png', b'\xff\xd8\xff' + b'\x00' * 10)
    with pytest.raises(HTTPException):
        community._featured_image_bytes('evil.pdf', b'%PDF-1.4' + b'\x00' * 10)
    with pytest.raises(HTTPException):
        community._featured_image_bytes('big.jpg', b'\xff\xd8\xff' + b'\x00' * (1024 * 1024))
