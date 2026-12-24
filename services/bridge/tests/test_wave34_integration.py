"""Wave 3/4 integration: post-send attachment removal (fixtures only).

Agent with change access removes a sent attachment (any scan state —
removal never releases bytes); it is audited in ticket history and the
workspace audit log; shared file content survives while referenced; a
portal customer has no route to remove an agent attachment.
"""
import hashlib

from sqlalchemy import select

from priyo_bridge.core.models import (CoreAttachment, CoreFile, CoreMessage,
                                      CoreTicketEvent)
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401


def _seed_attachment(sessions, ticket_id, *, filename='statement.txt',
                     content=b'hello statement', scan_state='blocked'):
    sha = hashlib.sha256(content).hexdigest()
    with sessions() as db:
        if db.get(CoreFile, sha) is None:
            db.add(CoreFile(sha256=sha, content=content, size=len(content)))
        message = CoreMessage(ticket_id=ticket_id, kind='reply', channel='web',
                              body='See attached.', body_text='See attached.')
        db.add(message)
        db.flush()
        attachment = CoreAttachment(message_id=message.id, sha256=sha,
                                    filename=filename, size=len(content),
                                    scan_state=scan_state)
        db.add(attachment)
        db.commit()
        return message.id, attachment.id, sha


def test_agent_removes_sent_attachment_audited_and_portal_cannot(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    message_id, attachment_id, sha = _seed_attachment(sessions, ticket['id'])

    # Portal customer: no delete route under /cx/portal, and the desk
    # route refuses a customer session. The file stays either way.
    portal_try = portal.post(
        f"/cx/portal/tickets/{ticket['id']}/articles/{message_id}"
        f"/attachments/{attachment_id}/delete", json={}, headers=WRITE)
    assert portal_try.status_code in (403, 404, 405), portal_try.text
    desk_try = portal.post(
        f"/cx/desk/tickets/{ticket['id']}/articles/{message_id}"
        f"/attachments/{attachment_id}/delete", json={}, headers=WRITE)
    assert desk_try.status_code in (401, 403, 404), desk_try.text
    with sessions() as db:
        assert db.get(CoreAttachment, attachment_id) is not None

    # Agent (change access) removes it — even though scan_state=blocked,
    # because removal releases no bytes.
    removed = client.post(
        f"/cx/desk/tickets/{ticket['id']}/articles/{message_id}"
        f"/attachments/{attachment_id}/delete", json={}, headers=WRITE)
    assert removed.status_code == 200, removed.text
    body = removed.json()
    assert body['removed'] is True and body['filename'] == 'statement.txt'
    assert body['scan_state'] == 'blocked'
    with sessions() as db:
        assert db.get(CoreAttachment, attachment_id) is None
        assert db.get(CoreFile, sha) is None  # unreferenced content deleted
        event = db.scalars(select(CoreTicketEvent).where(
            CoreTicketEvent.ticket_id == ticket['id'],
            CoreTicketEvent.action == 'attachment_removed')).one()
        assert event.old_value == 'statement.txt'
        record = db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'attachment_removals',
            WorkspaceRecord.ticket_id == ticket['id'])).one()
        audit = db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id == record.id,
            WorkspaceAudit.action == 'ticket.attachment_removed')).one()
        assert audit.detail['filename'] == 'statement.txt'

    # Removing again is a plain 404, not a silent success.
    again = client.post(
        f"/cx/desk/tickets/{ticket['id']}/articles/{message_id}"
        f"/attachments/{attachment_id}/delete", json={}, headers=WRITE)
    assert again.status_code == 404


def test_shared_file_content_survives_while_referenced(desk):
    client, _, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    first = _seed_attachment(sessions, ticket['id'], filename='a.txt')
    second = _seed_attachment(sessions, ticket['id'], filename='b.txt')
    assert first[2] == second[2]  # same content, one stored file
    removed = client.post(
        f"/cx/desk/tickets/{ticket['id']}/articles/{first[0]}"
        f"/attachments/{first[1]}/delete", json={}, headers=WRITE)
    assert removed.status_code == 200, removed.text
    with sessions() as db:
        assert db.get(CoreFile, first[2]) is not None
        assert db.get(CoreAttachment, second[1]) is not None
