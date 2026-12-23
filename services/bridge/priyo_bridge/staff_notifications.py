"""Staff notification center for pending approvals, incident coordination, and guided escalations."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from .activities import due_activity_reminders
from .db import WorkspaceRecord, utcnow
from .inbox import checked
from .native import identity
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


@router.get('/notifications')
def staff_notifications(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)} or {-1}

    with request.app.state.sessions() as db:
        approvals = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'approvals', WorkspaceRecord.group_id.in_(readable))
        ))
        incidents = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'incidents', WorkspaceRecord.group_id.in_(readable))
        ))

        reminders = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'ticket_reminders',
                WorkspaceRecord.author_id == user.id,
            )
        ))

        # Zoho rebuild consolidation — read-side joins (increments 22,
        # 25, 20): contract expiry notices, automation alerts and due
        # activity reminders for the current agent. Each surfaces on
        # its own page too; the bell is the shared surface.
        expiry_notices = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'contract_expiry_notifications',
            )
        ))
        automation_alert_rows = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'automation_alerts',
                WorkspaceRecord.group_id.in_(readable),
            )
        ))
        activity_reminder_rows = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'activities_reminders',
                WorkspaceRecord.author_id == user.id,
            )
        ))
        activity_task_rows = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'activities_tasks',
                WorkspaceRecord.group_id.in_(readable),
            )
        ))

        # Local core: assignments, customer replies, @mentions and snooze wake-ups (core_events.py, inbox mentions).
        agent_rows = list(db.scalars(
            select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'agent_notifications',
                WorkspaceRecord.author_id == user.id,
            ).order_by(WorkspaceRecord.created_at.desc()).limit(200)
        ))

    items = []
    for row in agent_rows:
        data = row.data or {}
        items.append({
            'id': row.id, 'kind': data.get('type') or 'notice', 'title': data.get('title') or 'Ticket update',
            'ticket_id': row.ticket_id,
            'href': f'#tickets?ticket={row.ticket_id}' if row.ticket_id else '#tickets',
            'updated_at': timestamp(row.created_at),
        })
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

    # Reminders are surfaced in-product when due; no external notification
    # delivery or scheduler execution is implied by this read-time projection.
    now = utcnow()
    for row in reminders:
        data = row.data or {}
        if data.get('completed_at') or not row.ticket_id:
            continue
        try:
            due = datetime.fromisoformat(data.get('remind_at', '').replace('Z', '+00:00'))
        except (ValueError, TypeError, AttributeError):
            continue
        if due.tzinfo is None or due.astimezone(timezone.utc) > now:
            continue
        try:
            checked(user, row.ticket_id)
        except HTTPException as error:
            if error.status_code in (403, 404):
                continue
            raise
        items.append({
            'id': row.id, 'kind': 'reminder', 'title': data.get('note', 'Ticket follow-up'),
            'ticket_id': row.ticket_id, 'href': f'#tickets?ticket={row.ticket_id}',
            'updated_at': timestamp(row.updated_at),
        })

    _join_expiry_notices(items, expiry_notices, user)
    _join_automation_alerts(items, automation_alert_rows, user)
    _join_activity_reminders(items, activity_reminder_rows, activity_task_rows, user)

    items.sort(key=lambda item: item['updated_at'], reverse=True)
    return {'items': items, 'count': len(items)}


def _join_expiry_notices(items, rows, user):
    for row in rows:
        data = row.data or {}
        if data.get('agent_id') != user.id or data.get('status') != 'pending':
            continue
        name = data.get('contract_name') or data.get('contract_number') or 'Contract'
        end = data.get('end_date') or ''
        items.append({
            'id': row.id, 'kind': 'contract_expiry',
            'title': f"Contract expiring: {name}" + (f" — ends {end}" if end else ''),
            'ticket_id': data.get('ticket_id'),
            'href': f"#contracts/{data.get('contract_id')}" if data.get('contract_id') else '#contracts',
            'updated_at': timestamp(row.updated_at),
        })


def _join_automation_alerts(items, rows, user):
    for row in rows:
        data = row.data or {}
        if data.get('agent_id') != user.id:
            continue
        message = data.get('message') or data.get('rule_name') or 'Automation alert'
        items.append({
            'id': row.id, 'kind': 'automation_alert',
            'title': message if data.get('message') else f"Automation alert: {message}",
            'ticket_id': row.ticket_id,
            'href': f'#tickets?ticket={row.ticket_id}' if row.ticket_id else '#operations/automation',
            'updated_at': timestamp(row.updated_at),
        })


def _join_activity_reminders(items, reminder_rows, task_rows, user):
    candidates = [(row.id, 'reminder', row.data or {}) for row in reminder_rows]
    for row in task_rows:
        data = row.data or {}
        if data.get('owner_id') != user.id or data.get('status') in ('completed', 'cancelled'):
            continue
        candidates.append((row.id, 'task_reminder', data))
    for item in due_activity_reminders(candidates):
        data = item
        subject = data.get('subject') or data.get('title') or 'Activity reminder'
        ticket_id = data.get('ticket_id')
        items.append({
            'id': item['id'], 'kind': 'activity_reminder',
            'title': f"Activity due: {subject}",
            'ticket_id': ticket_id,
            'href': f'#tickets?ticket={ticket_id}' if ticket_id else '#activities',
            'updated_at': data.get('remind_at') or timestamp(utcnow()),
        })
