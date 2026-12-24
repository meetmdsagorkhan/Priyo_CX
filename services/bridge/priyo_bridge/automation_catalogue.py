"""Automation trigger/action catalogue (Increment 27).

The Flow-equivalent + Zapier-style catalogue: what can START an
automation (triggers) and what an automation can DO (actions). Pure
data plus one pure validator — no execution happens here.

Merge point with Increment 25 (Automation full): inc-25 builds the
visual workflow engine and the event/worker flow. Its hook interface
is THIS module plus the ``automation_recipes`` record shape in
``ecosystem.py``:

* ``TRIGGERS`` / ``ACTIONS`` — the ids inc-25's engine subscribes to
  and dispatches. A trigger id is the event name; an action id is the
  operation the engine performs.
* A recipe record is ``{name, trigger_id, actions: [{action_id,
  params}], enabled, execution: 'not_implemented', status}``. Inc-25
  flips ``execution`` to its engine and starts running enabled
  recipes; until then recipes are stored drafts that never run.
* ``validate_recipe`` is the shared gate: inc-25 reuses it at save
  time and at run time (a recipe that was valid when saved must still
  validate when its trigger fires).

Status vocabulary (honest, no execution claims):

* ``available`` — the underlying bridge capability exists today.
* ``pending`` — needs another increment (named in ``provided_by``).
* ``test_only`` — runs on the test transport only; a live run needs
  live qualification of the integration it touches.

Triggers whose underlying event is only evaluated on read (SLA
breach is a flag, never an executed action — see GAP-MAP §4) are
marked ``pending`` with the worker that will fire them.
"""
# ---------------------------------------------------------------------------
# Triggers
# ---------------------------------------------------------------------------
TRIGGERS = {
    'ticket.created': {
        'label': 'Ticket created', 'source': 'ticket', 'event': 'ticket.created',
        'fields': ['ticket_id', 'number', 'subject', 'channel', 'priority', 'group_id'],
        'status': 'available', 'provided_by': 'inbox.py POST /tickets',
        'note': 'Fires when a ticket is created through the desk.',
    },
    'ticket.updated': {
        'label': 'Ticket updated', 'source': 'ticket', 'event': 'ticket.updated',
        'fields': ['ticket_id', 'number', 'changed_fields'],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Fires on any ticket field change.',
    },
    'ticket.status_changed': {
        'label': 'Ticket status changed', 'source': 'ticket', 'event': 'ticket.status_changed',
        'fields': ['ticket_id', 'number', 'old_status', 'new_status'],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Derived from ticket.updated when the status field changes.',
    },
    'ticket.assigned': {
        'label': 'Ticket assigned', 'source': 'ticket', 'event': 'ticket.assigned',
        'fields': ['ticket_id', 'number', 'owner_id', 'previous_owner_id'],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}; sla_routing.py',
        'note': 'Fires when the ticket owner changes.',
    },
    'ticket.priority_changed': {
        'label': 'Ticket priority changed', 'source': 'ticket', 'event': 'ticket.priority_changed',
        'fields': ['ticket_id', 'number', 'old_priority', 'new_priority'],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Derived from ticket.updated when the priority field changes.',
    },
    'ticket.replied': {
        'label': 'Customer replied', 'source': 'ticket', 'event': 'ticket.replied',
        'fields': ['ticket_id', 'number', 'sender', 'channel'],
        'status': 'available', 'provided_by': 'inbox.py message post',
        'note': 'Fires when a customer message lands on a ticket.',
    },
    'ticket.closed': {
        'label': 'Ticket closed', 'source': 'ticket', 'event': 'ticket.closed',
        'fields': ['ticket_id', 'number', 'closed_by'],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Fires when a ticket moves to a closed state.',
    },
    'ticket.sla_first_response_due': {
        'label': 'First response due soon', 'source': 'ticket', 'event': 'ticket.sla_first_response_due',
        'fields': ['ticket_id', 'number', 'due_in_minutes'],
        'status': 'available', 'provided_by': 'sla_enforcement sweep (background tick)',
        'note': 'Fires as the sla_warning workflow trigger when a clock nears its target.',
    },
    'ticket.sla_breached': {
        'label': 'SLA breached', 'source': 'ticket', 'event': 'ticket.sla_breached',
        'fields': ['ticket_id', 'number', 'clock', 'breach_minutes'],
        'status': 'available', 'provided_by': 'sla_enforcement sweep (background tick)',
        'note': 'Fires as the sla_breach workflow trigger; owner is notified.',
    },
    'customer.created': {
        'label': 'Customer created', 'source': 'customer', 'event': 'customer.created',
        'fields': ['customer_id', 'name', 'email'],
        'status': 'available', 'provided_by': 'customers.py',
        'note': 'Fires when a customer record is created.',
    },
    'customer.consent_changed': {
        'label': 'Customer consent changed', 'source': 'customer', 'event': 'customer.consent_changed',
        'fields': ['customer_id', 'channel', 'consented'],
        'status': 'available', 'provided_by': 'consent.py',
        'note': 'Fires when an email/WhatsApp/SMS consent entry changes.',
    },
    'kb.article_published': {
        'label': 'Knowledge article published', 'source': 'knowledge', 'event': 'kb.article_published',
        'fields': ['article_id', 'title', 'category', 'audience'],
        'status': 'available', 'provided_by': 'knowledge_author.py publish',
        'note': 'Fires when a draft passes four-eyes approval and publishes.',
    },
    'kb.article_expired': {
        'label': 'Knowledge article expired', 'source': 'knowledge', 'event': 'kb.article_expired',
        'fields': ['article_id', 'title', 'expires_at'],
        'status': 'pending', 'provided_by': 'Increment 21 follow-up (expiry sweep)',
        'note': 'Expiry dates exist on drafts; no sweep fires this yet.',
    },
    'chat.session_started': {
        'label': 'Live chat started', 'source': 'chat', 'event': 'chat.session_started',
        'fields': ['session_id', 'visitor_id', 'topic_id'],
        'status': 'available', 'provided_by': 'live_chat.py POST /sessions',
        'note': 'Fires when a visitor opens a chat session.',
    },
    'chat.session_closed': {
        'label': 'Live chat closed', 'source': 'chat', 'event': 'chat.session_closed',
        'fields': ['session_id', 'visitor_id', 'ticket_id'],
        'status': 'available', 'provided_by': 'live_chat.py close',
        'note': 'Fires when a chat session closes.',
    },
    'chat.session_waiting_overdue': {
        'label': 'Chat waiting too long', 'source': 'chat', 'event': 'chat.session_waiting_overdue',
        'fields': ['session_id', 'waiting_seconds'],
        'status': 'pending', 'provided_by': 'Increment 25 (schedules)',
        'note': 'Needs a recurring check; no worker watches the chat queue today.',
    },
    'community.topic_created': {
        'label': 'Community topic created', 'source': 'community', 'event': 'community.topic_created',
        'fields': ['topic_id', 'title', 'category'],
        'status': 'available', 'provided_by': 'community.py',
        'note': 'Fires when a community topic is posted.',
    },
    'community.topic_reported': {
        'label': 'Community topic reported', 'source': 'community', 'event': 'community.topic_reported',
        'fields': ['topic_id', 'report_id', 'reason'],
        'status': 'available', 'provided_by': 'community.py moderation',
        'note': 'Fires when a member reports a topic or reply.',
    },
    'survey.response_received': {
        'label': 'Survey response received', 'source': 'survey', 'event': 'survey.response_received',
        'fields': ['survey_id', 'response_id', 'score'],
        'status': 'available', 'provided_by': 'surveys.py',
        'note': 'Fires when a survey response is recorded.',
    },
    'time_entry.logged': {
        'label': 'Time entry logged', 'source': 'operations', 'event': 'time_entry.logged',
        'fields': ['ticket_id', 'agent_id', 'minutes', 'billable'],
        'status': 'available', 'provided_by': 'time_tracking.py',
        'note': 'Fires when time is logged against a ticket.',
    },
    'webhook.received': {
        'label': 'Webhook received', 'source': 'platform', 'event': 'webhook.received',
        'fields': ['channel', 'provider_message_id', 'type'],
        'status': 'available', 'provided_by': 'webhooks.py generic receiver',
        'note': 'Fires when a verified provider webhook lands. This is the inbound trigger Zapier/Make/n8n/Flow use.',
    },
    'schedule.tick': {
        'label': 'Scheduled time reached', 'source': 'platform', 'event': 'schedule.tick',
        'fields': ['schedule_id', 'schedule_name'],
        'status': 'pending', 'provided_by': 'Increment 25 (schedules)',
        'note': 'Recurring function runs; the schedule runner does not exist yet.',
    },
    'extension.installed': {
        'label': 'Extension installed', 'source': 'platform', 'event': 'extension.installed',
        'fields': ['extension_id', 'name', 'installed_by'],
        'status': 'available', 'provided_by': 'ecosystem.py (this increment)',
        'note': 'Fires when an extension is installed from the marketplace registry.',
    },
    'integration.connected': {
        'label': 'Integration connected', 'source': 'platform', 'event': 'integration.connected',
        'fields': ['integration_id', 'label', 'transport'],
        'status': 'available', 'provided_by': 'ecosystem.py (this increment)',
        'note': 'Fires when an integration connects on the test transport.',
    },
    'zia.anomaly_found': {
        'label': 'Zia found an anomaly', 'source': 'ai', 'event': 'zia.anomaly_found',
        'fields': ['series', 'anomalies'],
        'status': 'pending', 'provided_by': 'Increment 28 (scheduled Zia scan)',
        'note': 'Anomaly detection is on-demand today (zia.py); no scheduled scan fires this yet.',
    },
}

# ---------------------------------------------------------------------------
# Actions. ``params`` describe the inputs the workflow engine must supply;
# ``required`` params missing at save time are validation errors.
# ---------------------------------------------------------------------------
ACTIONS = {
    'ticket.set_status': {
        'label': 'Set ticket status', 'kind': 'ticket',
        'params': [{'name': 'status', 'type': 'string', 'required': True,
                    'help': 'Target status, e.g. Open, Pending, Closed.'}],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Changes status through the normal ticket endpoint.',
    },
    'ticket.set_priority': {
        'label': 'Set ticket priority', 'kind': 'ticket',
        'params': [{'name': 'priority', 'type': 'string', 'required': True,
                    'help': 'Target priority: High, Medium or Low.'}],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Changes priority through the normal ticket endpoint.',
    },
    'ticket.assign_owner': {
        'label': 'Assign ticket owner', 'kind': 'ticket',
        'params': [{'name': 'owner_id', 'type': 'integer', 'required': True,
                    'help': 'Native user id of the new owner.'}],
        'status': 'available', 'provided_by': 'inbox.py PUT /tickets/{id}',
        'note': 'Assigns through the normal ticket endpoint.',
    },
    'ticket.add_private_note': {
        'label': 'Add a private note', 'kind': 'ticket',
        'params': [{'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Note text. Private notes are never sent to customers.'}],
        'status': 'available', 'provided_by': 'inbox.py private-note mode',
        'note': 'Internal only; the note never leaves the desk.',
    },
    'ticket.add_tag': {
        'label': 'Add a tag to the ticket', 'kind': 'ticket',
        'params': [{'name': 'tag', 'type': 'string', 'required': True,
                    'help': 'Tag text, e.g. callback.'}],
        'status': 'pending', 'provided_by': 'Increment 16 (tags)',
        'note': 'Tags land with increment 16; the action is catalogued now so recipes can name it.',
    },
    'ticket.send_reply': {
        'label': 'Send a reply to the customer', 'kind': 'ticket',
        'params': [{'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Reply text. Sent through the ticket channel adapter.'},
                   {'name': 'template', 'type': 'string', 'required': False,
                    'help': 'Saved-reply template id to use instead of raw text.'}],
        'status': 'available', 'provided_by': 'inbox.py message post; channel_adapters.py',
        'note': 'Channel rules apply (windows, consent, scan gate, no auto-retry).',
    },
    'notify.slack': {
        'label': 'Notify a Slack channel', 'kind': 'notify',
        'params': [{'name': 'channel', 'type': 'string', 'required': True,
                    'help': 'Slack channel, e.g. #support.'},
                   {'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Message text.'}],
        'status': 'test_only', 'provided_by': 'slack integration (test-fake)',
        'note': 'Runs the Slack test action until Slack is live-qualified; nothing is posted live.',
    },
    'notify.teams': {
        'label': 'Notify a Teams channel', 'kind': 'notify',
        'params': [{'name': 'channel', 'type': 'string', 'required': True,
                    'help': 'Teams channel name.'},
                   {'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Message text.'}],
        'status': 'test_only', 'provided_by': 'microsoft_teams integration (test-fake)',
        'note': 'Runs the Teams test action until Teams is live-qualified; nothing is posted live.',
    },
    'notify.email': {
        'label': 'Send an email notification', 'kind': 'notify',
        'params': [{'name': 'to', 'type': 'string', 'required': True,
                    'help': 'Recipient email address.'},
                   {'name': 'subject', 'type': 'string', 'required': True,
                    'help': 'Email subject.'},
                   {'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Email body.'}],
        'status': 'available', 'provided_by': 'Priyo Helpdesk email delivery',
        'note': 'Sent as native email. A native "success" is transport acceptance, never recipient delivery.',
    },
    'notify.webhook': {
        'label': 'Call an outbound webhook', 'kind': 'notify',
        'params': [{'name': 'url', 'type': 'string', 'required': True,
                    'help': 'HTTPS URL to call.'},
                   {'name': 'event', 'type': 'string', 'required': False,
                    'help': 'Event name to include in the payload.'}],
        'status': 'test_only', 'provided_by': 'ecosystem.py test record',
        'note': 'Test transport only: the call is recorded, never sent. A live outbound POST does not exist yet.',
    },
    'create.task': {
        'label': 'Create a follow-up task', 'kind': 'work',
        'params': [{'name': 'subject', 'type': 'string', 'required': True,
                    'help': 'Task subject.'},
                   {'name': 'due_date', 'type': 'string', 'required': False,
                    'help': 'Due date (YYYY-MM-DD).'}],
        'status': 'pending', 'provided_by': 'Increment 20 (Activities full)',
        'note': 'Standalone tasks land with increment 20; ticket reminders exist today as the substitute.',
    },
    'create.crm_record': {
        'label': 'Create a CRM record', 'kind': 'integration',
        'params': [{'name': 'record_type', 'type': 'string', 'required': True,
                    'help': 'contact or deal.'}],
        'status': 'test_only', 'provided_by': 'crm integration (test-fake)',
        'note': 'Runs the CRM test action until the CRM is live-qualified; nothing is created live.',
    },
    'create.project_task': {
        'label': 'Create a project task', 'kind': 'integration',
        'params': [{'name': 'project', 'type': 'string', 'required': True,
                    'help': 'Project name or id.'},
                   {'name': 'title', 'type': 'string', 'required': True,
                    'help': 'Task title.'}],
        'status': 'test_only', 'provided_by': 'projects integration (test-fake)',
        'note': 'Runs the Projects test action until Projects is live-qualified.',
    },
    'create.invoice_draft': {
        'label': 'Draft an invoice', 'kind': 'integration',
        'params': [{'name': 'ticket_id', 'type': 'integer', 'required': True,
                    'help': 'Ticket whose time entries become invoice lines.'}],
        'status': 'test_only', 'provided_by': 'invoice integration (test-fake)',
        'note': 'Runs the Invoice test action; no invoice is issued.',
    },
    'send.sms': {
        'label': 'Send an SMS', 'kind': 'integration',
        'params': [{'name': 'to', 'type': 'string', 'required': True,
                    'help': 'Recipient phone number.'},
                   {'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Message text.'}],
        'status': 'test_only', 'provided_by': 'sms channel adapter (test-fake, consent-gated)',
        'note': 'Test transport only, and only with a recorded opt-in consent entry. No live SMS is sent.',
    },
    'schedule.reminder': {
        'label': 'Schedule a ticket reminder', 'kind': 'work',
        'params': [{'name': 'remind_at', 'type': 'string', 'required': True,
                    'help': 'When to remind (ISO timestamp).'},
                   {'name': 'note', 'type': 'string', 'required': False,
                    'help': 'Reminder note.'}],
        'status': 'available', 'provided_by': 'reminders.py',
        'note': 'Creates a ticket follow-up reminder.',
    },
    'zia.suggest_tags': {
        'label': 'Suggest tags with Zia', 'kind': 'ai',
        'params': [],
        'status': 'available', 'provided_by': 'zia.py (this increment, deterministic)',
        'note': 'Deterministic keyword suggestions, labelled model_output, human acceptance required.',
    },
    'kb.suggest_article': {
        'label': 'Suggest a knowledge article', 'kind': 'ai',
        'params': [],
        'status': 'available', 'provided_by': 'knowledge_insert.py',
        'note': 'Suggests approved articles for the ticket; the agent picks one.',
    },
    'escalation.notify_team': {
        'label': 'Notify the team (escalation)', 'kind': 'notify',
        'params': [{'name': 'team', 'type': 'string', 'required': True,
                    'help': 'Team name.'},
                   {'name': 'text', 'type': 'string', 'required': True,
                    'help': 'Escalation message.'}],
        'status': 'available', 'provided_by': 'staff_notifications.py',
        'note': 'In-app staff notification; no external send.',
    },
}


def trigger_view(trigger_id):
    """One trigger with its id, or None."""
    entry = TRIGGERS.get(trigger_id)
    return None if entry is None else {'id': trigger_id, **entry}


def action_view(action_id):
    """One action with its id, or None."""
    entry = ACTIONS.get(action_id)
    return None if entry is None else {'id': action_id, **entry}


def validate_recipe(trigger_id, actions):
    """Validate a recipe: trigger + ordered actions with params.

    ``actions`` is a list of ``{'action_id': ..., 'params': {...}}``.
    Returns ``{'valid', 'errors', 'warnings', 'trigger', 'actions'}``.
    Unknown ids and missing required params are errors. Actions whose
    status is ``pending`` or ``test_only`` are warnings, not errors —
    the recipe may be saved, but it will not run live until its
    provider increment lands or its integration is live-qualified.
    """
    errors = []
    warnings = []
    trigger = TRIGGERS.get(trigger_id)
    if trigger is None:
        errors.append('Unknown trigger: %r.' % (trigger_id,))
    elif trigger['status'] != 'available':
        warnings.append('Trigger %r is %s (%s).' % (trigger_id, trigger['status'], trigger['provided_by']))
    if not isinstance(actions, list) or not actions:
        errors.append('A recipe needs at least one action.')
        actions = []
    checked = []
    for step in actions:
        if not isinstance(step, dict):
            errors.append('Each action must be an object with action_id and params.')
            continue
        action_id = step.get('action_id')
        entry = ACTIONS.get(action_id)
        if entry is None:
            errors.append('Unknown action: %r.' % (action_id,))
            continue
        params = step.get('params') or {}
        if not isinstance(params, dict):
            errors.append('Params for action %r must be an object.' % (action_id,))
            params = {}
        for spec in entry['params']:
            if spec['required'] and (params.get(spec['name']) in (None, '')):
                errors.append('Action %r needs param %r.' % (action_id, spec['name']))
        if entry['status'] != 'available':
            warnings.append('Action %r is %s (%s).' % (action_id, entry['status'], entry['provided_by']))
        checked.append({'action_id': action_id, 'params': params, 'status': entry['status']})
    return {
        'valid': not errors,
        'errors': errors,
        'warnings': warnings,
        'trigger': None if trigger is None else {'id': trigger_id, **trigger},
        'actions': checked,
    }
