"""First-run setup checklist (Additional gaps: onboarding, Wave 3 G3).

One read-only aggregate over real state — channel-platform connections,
staff accounts and widget publish readiness — so the checklist never
claims a step is done from a checkbox. Steps, in order:

1. connect a channel (a live channel-platform connection),
2. invite your team (more than one active staff account),
3. send a test (a connection whose inbound+outbound tests passed, or a
   widget detected on an allowed origin),
4. go live (widget published with an allowed origin and a usable mode,
   or a live channel).

Where the local core cannot answer (non-local backend, no permission
data) the step reports ``unknown`` with the reason instead of guessing.
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select

from .db import WorkspaceRecord
from .native import identity

router = APIRouter(prefix='/cx/desk/onboarding')


def _channel_state(request):
    if request.app.state.config.core_backend != 'local':
        return None, 'Channel connections are managed outside this workspace on this deployment.'
    try:
        from .core import channel_platform as platform
        with request.app.state.sessions() as db:
            cards = [platform.card(c) for c in platform.list_connections(db)]
    except Exception:
        return None, 'Channel connection state could not be read.'
    return cards, ''


def _staff_count(request):
    if request.app.state.config.core_backend != 'local':
        return None, 'Staff accounts are managed outside this workspace on this deployment.'
    try:
        from .core.models import CoreRole, CoreUser, CoreUserRole
        with request.app.state.sessions() as db:
            roles = {r.id: (r.permissions or []) for r in db.scalars(select(CoreRole))}
            staff_ids = set()
            for user_id, role_id in db.execute(select(CoreUserRole.user_id, CoreUserRole.role_id)):
                if {'ticket.agent', 'admin'} & set(roles.get(role_id) or []):
                    staff_ids.add(user_id)
            if not staff_ids:
                return 0, ''
            count = db.scalar(select(func.count()).select_from(CoreUser).where(
                CoreUser.id.in_(staff_ids), CoreUser.active.is_(True)))
            return int(count or 0), ''
    except Exception:
        return None, 'Staff account state could not be read.'


def _widget_state(request):
    try:
        from .widget import readiness, stored_settings
        settings, _ = stored_settings(request)
        ready = readiness(request, settings)
        return {'enabled': settings.enabled, 'origins': list(settings.origins),
                'can_publish': ready['can_publish'], 'items': ready['items']}, ''
    except Exception:
        return None, 'Widget readiness could not be read.'


def checklist(request):
    cards, channel_note = _channel_state(request)
    staff, staff_note = _staff_count(request)
    widget, widget_note = _widget_state(request)

    live = [c for c in cards or [] if c.get('live')]
    tested = [c for c in cards or [] if (c.get('test') or {}).get('inbound') and (c.get('test') or {}).get('outbound')]
    detected = bool(widget) and any(
        item['key'] == 'detected' and item['ok'] for item in widget['items'])
    # Published + origin + mode is not live until the widget is actually
    # seen on an allowed site; otherwise 'Go live — done' lies (A2-D-22).
    widget_live = bool(widget and widget['enabled'] and widget['can_publish'] and detected)

    def step(key, label, href, done, detail):
        status = 'unknown' if done is None else 'done' if done else 'todo'
        return {'key': key, 'label': label, 'href': href, 'status': status, 'detail': detail}

    steps = [
        step('channel', 'Connect a channel', '#setup/channels/email',
             None if cards is None else bool(live),
             channel_note or (f"{len(live)} live channel connection{'s' if len(live)!=1 else ''}: "
                              + ', '.join(c.get('identity') or c.get('kind') for c in live) + '.'
                              if live else
                              f"{len(cards)} connection{'s' if len(cards)!=1 else ''} started, none live yet. A channel is live only after its inbound and outbound tests pass."
                              if cards else
                              'No channel connected yet. Connect email (Google or Microsoft), WhatsApp, Messenger or another channel.')),
        step('team', 'Invite your team', '#setup/helpdesk/staff-and-departments',
             None if staff is None else staff > 1,
             staff_note or (f"{staff} active staff account{'s' if staff!=1 else ''}." if staff and staff > 1 else
                            'Only one staff account so far. Invite teammates so tickets can be assigned and approved.')),
        step('test', 'Send a test message', '#setup/channels/email',
             None if cards is None and widget is None else bool(tested or detected),
             ('A test passed: ' + ', '.join(c.get('identity') or c.get('kind') for c in tested) + '.'
              if tested else 'The support widget has been detected on an allowed website.' if detected
              else 'Use Test on a channel connection, then reply to the test so both directions are proven.')),
        step('live', 'Go live', '#widget-admin',
             bool(live or widget_live),
             ('Live now: ' + ('; '.join(filter(None, [
                 f"{len(live)} channel{'s' if len(live)!=1 else ''}" if live else '',
                 'support widget published and detected on your site' if widget_live else '']))) + '.')
             if (live or widget_live) else
             widget_note or 'Not live yet: finish a live channel, or publish the support widget, add an allowed website origin, and open that site so the widget is detected there.'),
    ]
    done = sum(1 for s in steps if s['status'] == 'done')
    return {'steps': steps, 'done': done, 'total': len(steps),
            'complete': done == len(steps),
            'guides': [
                {'label': 'Connect email, WhatsApp or Messenger', 'href': '#setup/channels/email'},
                {'label': 'Invite staff and set departments', 'href': '#setup/helpdesk/staff-and-departments'},
                {'label': 'Publish the support widget', 'href': '#widget-admin'},
                {'label': 'Write and publish help articles', 'href': '#knowledge'},
                {'label': 'Public help centre (what customers see)', 'href': '/help'},
            ]}


@router.get('')
def onboarding(request: Request, user=Depends(identity)):
    return checklist(request)
