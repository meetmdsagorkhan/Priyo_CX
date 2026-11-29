"""Staff notification center for pending approvals, incident coordination, and guided escalations."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from .db import WorkspaceRecord
from .native import identity
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


@router.get('/notifications')
def staff_notifications(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': [], 'count': 0}

    with request.app.state.sessions() as db:
        approvals = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'approvals', WorkspaceRecord.group_id.in_(readable))
        ))
        incidents = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'incidents', WorkspaceRecord.group_id.in_(readable))
        ))

    items = []
    for row in approvals:
        data = row.data or {}
        if data.get('status') == 'pending' and user.id in (data.get('approver_ids') or []):
            step = data.get('step', 0)
            approvers = data.get('approver_ids') or []
            if step < len(approvers) and approvers[step] == user.id:
                items.append({
                    'id': row.id,
                    'kind': 'approval',
                    'title': f"Approval needed: {data.get('title', 'Request')}",
                    'ticket_id': row.ticket_id,
                    'href': f"#operations/approvals/{row.id}",
                    'updated_at': timestamp(row.updated_at),
                })

    for row in incidents:
        data = row.data or {}
        if data.get('status') != 'resolved' and data.get('coordinator_id') == user.id:
            items.append({
                'id': row.id,
                'kind': 'incident',
                'title': f"Coordinating incident: {data.get('title', 'Incident')}",
                'ticket_id': row.ticket_id,
                'href': f"#operations/incidents/{row.id}",
                'updated_at': timestamp(row.updated_at),
            })

    items.sort(key=lambda item: item['updated_at'], reverse=True)
    return {'items': items, 'count': len(items)}
