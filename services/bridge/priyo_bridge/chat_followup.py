"""After a website chat ends (round 2.5, local core): file it as a ticket, and email the visitor when asked.

Runs in the background tick (``sla_scheduler``), and for a transcript asked for after filing, at once.

* **Filing** — with a department chosen in Setup › Channels › Inbox settings › Website chat, each ended chat with at
  least one visitor message becomes a ticket in it: the customer is found by email (or made; a visitor without an
  email gets a customer of their own), the transcript is a private note with the chat's files attached, the agent
  who took the chat owns it. A chat nobody answered, or whose last word was the visitor's, stays open; otherwise
  it is filed closed. A chat an agent already turned into a ticket is not filed twice: its emails go on that ticket.
* **Transcript** — a visitor who gave an email may ask for one (while chatting or after); it is queued on the ticket.
* **Missed replies** — agent messages the visitor had not seen when the chat ended are emailed to them, unless a
  transcript (which has everything) is going anyway.

Emails are system messages on the ticket, sent by the outbox from the department's mailbox: queued is not
delivered. Each chat is filed once (the chat row is locked and marked in the same transaction).
"""
import logging
import secrets
from datetime import datetime
from email.utils import formataddr

from sqlalchemy import select

from .db import WorkspaceRecord, utcnow

log = logging.getLogger(__name__)
MARKER = '[priyo-chat-session:{}]'


def _parse(value):
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return moment


def _agent_name(db, agent_id, cache):
    from .core.models import CoreUser
    if agent_id not in cache:
        user = db.get(CoreUser, agent_id) if agent_id else None
        cache[agent_id] = (user.firstname or 'Support') if user is not None else 'Support'
    return cache[agent_id]


def _line(db, message, cache, visitor_label):
    who = visitor_label if message.get('sender') == 'visitor' else _agent_name(db, message.get('agent_id'), cache)
    moment = _parse(message.get('created_at'))
    when = moment.strftime('%H:%M') if moment else ''
    body = message.get('body') or ''
    file = message.get('file')
    if isinstance(file, dict):
        body = f"[file: {file.get('name')}]"
    return f'[{when}] {who}: {body}'


def visitor_transcript(db, session):
    """The chat as the visitor saw it (customer-visible text only)."""
    cache = {}
    started = _parse(session.get('created_at'))
    head = [f"Chat on {started.strftime('%d %b %Y') if started else ''} (times in UTC)", '']
    return '\n'.join(head + [_line(db, m, cache, 'You') for m in session.get('messages') or []])


def unseen_replies(session):
    """Agent messages written after the visitor was last seen."""
    seen = _parse(session.get('visitor_seen_at') or '')
    out = []
    for message in session.get('messages') or []:
        if message.get('sender') != 'agent':
            continue
        written = _parse(message.get('created_at') or '')
        if seen is None or (written is not None and written > seen):
            out.append(message)
    return out


def _customer(db, session):
    from .core.mail import _customer as by_email
    from .core.models import CoreUser, CoreUserRole
    from .core.reference import ROLE_CUSTOMER
    email = (session.get('visitor_email') or '').strip().lower()
    name = (session.get('visitor_name') or '').strip()
    if email:
        return by_email(db, email, name)
    first, _, last = (name or 'Website visitor').partition(' ')
    user = CoreUser(email=None, firstname=first[:100], lastname=last[:100], active=True,
                    extra={'source': 'website_chat', 'visitor_id': session.get('visitor_id') or ''})
    db.add(user)
    db.flush()
    db.add(CoreUserRole(user_id=user.id, role_id=ROLE_CUSTOMER))
    return user


def _attach_files(db, message_id, session):
    from .core.models import CoreAttachment, CoreFile
    for item in session.get('messages') or []:
        file = item.get('file')
        if isinstance(file, dict) and db.get(CoreFile, file.get('sha256') or '') is not None:
            db.add(CoreAttachment(message_id=message_id, sha256=file['sha256'], filename=file.get('name') or 'file',
                                  content_type=file.get('type') or 'application/octet-stream', size=file.get('size') or 0,
                                  scan_state='clean'))


def _new_ticket(db, session, group_id):
    from .chat_ops import _conversion_id, format_transcript
    from .core.models import CoreMessage, CoreTicket, CoreTicketEvent
    customer = _customer(db, session)
    messages = session.get('messages') or []
    first = next((m.get('body') or '' for m in messages if m.get('sender') == 'visitor' and not m.get('file')), '')
    name = session.get('visitor_name') or customer.firstname or 'website visitor'
    title = (first.splitlines()[0][:80] if first.strip() else f'Live chat with {name}')
    answered = any(m.get('sender') == 'agent' for m in messages)
    state = 'closed' if answered and messages[-1].get('sender') == 'agent' else 'open'
    owner = session.get('agent_id') if type(session.get('agent_id')) is int else 1
    transcript = format_transcript(session, name)
    if session.get('verified'):
        transcript += f"\nVerified by the website as: {session.get('visitor_identifier')}"
    elif session.get('visitor_identifier'):
        transcript += f"\nThe website's identity signature did not match ({session.get('visitor_identifier')}); details are the visitor's own."
    transcript += '\n\n' + MARKER.format(session['id'])
    now = utcnow()
    ticket = CoreTicket(number='pending-' + secrets.token_hex(10), title=title, group_id=group_id, owner_id=owner,
                        customer_id=customer.id, organization_id=customer.organization_id, state=state, priority=2,
                        channel='chat', fields={}, search_text=transcript[-200_000:])
    db.add(ticket)
    db.flush()
    ticket.number = str(10000 + ticket.id)
    ticket.last_contact_customer_at = now
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='created', field='', old_value='', new_value='website_chat'))
    note = CoreMessage(ticket_id=ticket.id, kind='note', channel='chat', author_id=None, subject=title, body=transcript,
                       content_type='text/plain', body_text=transcript, sender='Website chat', to='', cc='', bcc='',
                       delivery='none', in_reply_to='', preferences={'chat_session_id': session['id']})
    db.add(note)
    db.flush()
    _attach_files(db, note.id, session)
    db.add(WorkspaceRecord(id=_conversion_id(session['id']), kind='chat_conversions', group_id=group_id, ticket_id=ticket.id,
                           author_id=0, data={'ticket_id': ticket.id, 'ticket_number': ticket.number, 'customer_id': customer.id,
                                              'session_id': session['id'], 'filed': 'automatic'}))
    return ticket


def queue_email(db, ticket, session, purpose):
    """Queue the transcript ('chat_transcript') or the missed replies ('chat_followup') on the ticket.

    Returns 'queued', or why not: 'no_email', 'no_mailbox', 'nothing'."""
    from .core.mail import new_message_id, sender_account
    from .core.models import CoreMessage, CoreOutbox
    from .core.reference import setting
    email = (session.get('visitor_email') or '').strip()
    if not email:
        return 'no_email'
    account = sender_account(db, ticket.group_id)
    if account is None or account.mode != 'live':
        return 'no_mailbox'
    product = setting(db, 'product_name') or 'Support'
    if purpose == 'chat_transcript':
        subject = f'Your chat with {product}'
        body = visitor_transcript(db, session)
    else:
        replies = unseen_replies(session)
        if not replies:
            return 'nothing'
        cache = {}
        subject = f'Our reply to your chat with {product}'
        body = ('You left the chat before you saw our reply:\n\n'
                + '\n'.join(_line(db, m, cache, 'You') for m in replies)
                + '\n\nReply to this email to continue.')
    message = CoreMessage(ticket_id=ticket.id, kind='system', channel='email', author_id=None, subject=subject, body=body,
                          content_type='text/plain', body_text=body, sender=formataddr((account.display_name or '', account.email)),
                          to=email, cc='', bcc='', delivery='queued', mail_message_id=new_message_id(account.email),
                          in_reply_to='', preferences={'automatic': purpose, 'chat_session_id': session['id']})
    db.add(message)
    db.flush()
    db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose=purpose, recipient=email,
                      payload={'ticket_id': ticket.id}, state='queued'))
    return 'queued'


def _emails(db, ticket, session, settings):
    """Which email (if any) to queue now for a just-filed chat; returns the 'emails' record."""
    out = dict(session.get('emails') or {})
    if session.get('transcript_requested') and settings['transcript_email'] and 'transcript' not in out:
        out['transcript'] = queue_email(db, ticket, session, 'chat_transcript')
    elif settings['followup_email'] and 'followup' not in out and 'transcript' not in out:
        out['followup'] = queue_email(db, ticket, session, 'chat_followup')
    return out


def file_one(db, session_id, settings):
    """File one ended chat. Returns the ticket id, None when skipped. Commits."""
    from .chat_socket import _lock, _store
    from .core.models import CoreTicket
    from .live_chat import link_ticket
    row = _lock(db, session_id)
    session = dict(row.data or {}) if row is not None else None
    if session is None or session.get('state') != 'closed' or session.get('filed'):
        db.rollback()
        return None
    ticket = None
    if type(session.get('ticket_id')) is int:
        ticket = db.get(CoreTicket, session['ticket_id'])
    elif settings['ticket_group_id'] is not None and any(m.get('sender') == 'visitor' for m in session.get('messages') or []):
        ticket = _new_ticket(db, session, settings['ticket_group_id'])
        session = link_ticket(session, ticket.id)
    if ticket is None:
        session['filed'] = {'skipped': 'no_department' if settings['ticket_group_id'] is None else 'empty', 'at': _now()}
    else:
        session['emails'] = _emails(db, ticket, session, settings)
        session['filed'] = {'ticket_id': ticket.id, 'at': _now()}
    _store(db, row, session, row.author_id)
    db.commit()
    return ticket.id if ticket is not None else None


def _now():
    return utcnow().isoformat().replace('+00:00', 'Z')


def file_closed(sessions, *_args, limit=20):
    """Background phase: file chats that ended since the last tick. Returns counts."""
    from .chat_socket import open_chats
    from .core import website_chat
    with sessions() as db:
        settings = website_chat.get(db)
        ids = [sid for sid, entry in open_chats(db).items() if entry.get('state') == 'closed']
        rows = {r.id: r.data for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.id.in_(ids)))} if ids else {}
    due = [sid for sid in ids if not (rows.get(sid) or {}).get('filed')][:limit]
    filed = skipped = failed = 0
    for session_id in due:
        try:
            with sessions() as db:
                if file_one(db, session_id, settings) is None:
                    skipped += 1
                else:
                    filed += 1
        except Exception:  # noqa: BLE001 - one bad chat must not stop the others; it is tried again next tick
            log.exception('chat_filing_failed session=%s', session_id)
            failed += 1
    return {'filed': filed, 'skipped': skipped, 'failed': failed}


def request_transcript(db, session_id, email=None):
    """A visitor asks for the transcript. Returns 'queued' | 'requested' | 'already'; raises ValueError with a reason."""
    from .chat_socket import EMAIL, _lock, _store
    from .core import website_chat
    from .core.mail import sender_account
    from .core.models import CoreTicket
    settings = website_chat.get(db)
    if not settings['transcript_email'] or settings['ticket_group_id'] is None:
        raise ValueError('Transcripts by email are not available.')
    account = sender_account(db, settings['ticket_group_id'])
    if account is None or account.mode != 'live':
        raise ValueError('Transcripts by email are not available right now.')
    row = _lock(db, session_id)
    if row is None:
        db.rollback()
        raise LookupError('This chat was not found.')
    session = dict(row.data or {})
    if not session.get('visitor_email'):
        if not email or not EMAIL.match(email):
            db.rollback()
            raise ValueError('Enter the email address the transcript should go to.')
        session['visitor_email'] = email[:200]
    emails = dict(session.get('emails') or {})
    if emails.get('transcript') == 'queued' or (session.get('transcript_requested') and not session.get('filed')):
        db.rollback()
        return 'already'
    session['transcript_requested'] = True
    outcome = 'requested'
    filed_ticket = (session.get('filed') or {}).get('ticket_id')
    if filed_ticket:
        ticket = db.get(CoreTicket, filed_ticket)
        if ticket is not None:
            emails['transcript'] = outcome = queue_email(db, ticket, session, 'chat_transcript')
            session['emails'] = emails
            if outcome != 'queued':
                db.rollback()
                raise ValueError('Transcripts by email are not available right now.')
    _store(db, row, session, row.author_id)
    db.commit()
    return outcome
