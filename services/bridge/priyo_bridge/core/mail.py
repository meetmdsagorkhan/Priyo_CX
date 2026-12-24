"""Phase 3: email in and out for the local core. Runs in the worker, never inside a web request.

Outbound (the outbox):
* a row is claimed, marked ``sending`` and committed *before* the
  connection opens, so a crash can never lead to a silent second send:
  a row left in ``sending`` becomes ``uncertain``;
* anything that fails before the server is handed the message body
  (connection, sign-in, sender or recipient refused) is retried with
  back-off, because nothing was transmitted;
* an explicit reply to the body (``SMTPDataError``) is final: 4xx is
  retried, 5xx fails;
* anything else while the body is being transmitted (time-out,
  disconnect) is **uncertain** and is never retried automatically;
  an operator decides (``operator_decision``);
* "sent" means the mail server accepted it, not that the customer got
  it; a later bounce marks the message failed.

Inbound:
* a live mailbox starts with mail that arrives after it was switched on
  (or last saved before its first read); mail already in the folder is
  left alone, so nobody gets an automatic answer to an old message. An
  import-only mailbox reads the whole folder and never sends;
* raw mail is stored first (``core_inbound_mail`` + ``core_files``),
  deduplicated on Message-ID, then parsed; parsing can be re-run;
* threading: In-Reply-To/References to a message we stored, else the
  ticket number in the subject (``[#10001]``) only when the sender is
  already on that ticket, else a new ticket;
* our own messages, mail from our own addresses, and automatic mail
  (Auto-Submitted, Precedence bulk/list/junk, List-Id, mailer daemons)
  never open tickets: loops are impossible by construction;
* delivery reports (bounces) mark the original message failed.

Secrets: the mailbox password is decrypted only here, just before use,
and never logged; errors are recorded as short codes without server text.
"""
import email
import hashlib
import imaplib
import logging
import re
import secrets
import smtplib
import socket
import ssl
import time
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, getaddresses, make_msgid, parseaddr

from sqlalchemy import func, or_, select

from ..db import utcnow
from .models import (CoreAttachment, CoreFile, CoreGroup, CoreInboundMail, CoreMailAccount, CoreMessage, CoreOutbox,
                     CoreTicket, CoreTicketEvent, CoreUser, CoreUserRole)
from .reference import ROLE_CUSTOMER
from . import config
from .security import decrypt, encrypt

log = logging.getLogger('priyo.core.mail')

SECRET_PURPOSE = 'core.mail_password'
SMTP_PURPOSE = 'core.mail_smtp_password'
# Tries, back-off, time-outs, attachment size and the automatic email texts are settings (core/config.py),
# edited in Setup › Channels › Advanced. TIMEOUT is only the fallback when a connection is made outside a round.
MAX_RAW = 40 * 1024 * 1024
MAX_BODY = 1_000_000
TIMEOUT = 30
NUMBER_IN_SUBJECT = re.compile(r'\[#(\d{5,12})\]')
OUR_ID = re.compile(r'<?priyo\.[0-9a-f]{8,}\.[^@>\s]+@[^>\s]+>?', re.I)
AUTOMATIC_SENDERS = re.compile(r'^(mailer-daemon|postmaster|no-?reply|do-?not-?reply|bounces?)[@+]', re.I)


class MailConfigError(Exception):
    pass


# ------------------------------------------------------------------ accounts

def set_password(account, master_key, password):
    account.secret = encrypt(master_key, password, SECRET_PURPOSE) if password else None


def set_smtp_password(account, master_key, password):
    account.smtp_secret = encrypt(master_key, password, SMTP_PURPOSE) if password else None


def _smtp_password(account, master_key):
    """The SMTP password: its own when set (relay services), else the mailbox password."""
    if account.smtp_secret:
        if not master_key:
            raise MailConfigError('no_secret_key')
        return _readable(master_key, account.smtp_secret, SMTP_PURPOSE)
    return _password(account, master_key)


def _readable(master_key, blob, purpose):
    try:
        return decrypt(master_key, blob, purpose)
    except ValueError:  # SecretUnreadable: the key changed; say so on the mailbox instead of stopping every round
        raise MailConfigError('secret_unreadable') from None


def _password(account, master_key):
    if not account.secret:
        raise MailConfigError('no_password')
    if not master_key:
        raise MailConfigError('no_secret_key')
    return _readable(master_key, account.secret, SECRET_PURPOSE)


def account_json(account):
    return {'id': account.id, 'email': account.email, 'display_name': account.display_name, 'group_id': account.group_id,
            'username': account.username, 'has_password': bool(account.secret), 'imap_host': account.imap_host,
            'imap_port': account.imap_port, 'imap_folder': account.imap_folder, 'smtp_host': account.smtp_host,
            'smtp_port': account.smtp_port, 'smtp_security': account.smtp_security, 'smtp_username': account.smtp_username,
            'has_smtp_password': bool(account.smtp_secret), 'mode': account.mode, 'active': account.active,
            'last_fetch_at': account.last_fetch_at, 'last_error': account.last_error}


def _our_addresses(db):
    return {a.lower() for a in db.scalars(select(CoreMailAccount.email))}


def _suppression_id(address):
    return hashlib.sha256(f'email-suppression:{address.strip().lower()}'.encode()).hexdigest()[:32]


def suppress_address(db, address, reason='bounced'):
    """Never email this address again (bounce / spam report). Idempotent."""
    from ..db import WorkspaceRecord
    address = (address or '').strip().lower()
    if '@' not in address:
        return None
    row = db.get(WorkspaceRecord, _suppression_id(address))
    if row is None:
        row = WorkspaceRecord(id=_suppression_id(address), kind='email_suppressions', group_id=1,
                              ticket_id=None, author_id=1,
                              data={'address': address, 'reason': reason})
        db.add(row)
        db.flush()
    return row


def is_suppressed(db, address):
    from ..db import WorkspaceRecord
    if not address or '@' not in address:
        return False
    row = db.get(WorkspaceRecord, _suppression_id(address))
    return row is not None and row.kind == 'email_suppressions'


def sender_account(db, group_id=None):
    """The mailbox to send from: the department's own, else the first live sending mailbox."""
    rows = list(db.scalars(select(CoreMailAccount).where(CoreMailAccount.active.is_(True), CoreMailAccount.smtp_host != '',
                                                         CoreMailAccount.mode == 'live')  # import-only never sends
                           .order_by(CoreMailAccount.id)))
    if group_id is not None:
        group = db.get(CoreGroup, group_id)
        for row in rows:
            if row.group_id == group_id or (group is not None and group.email_address and row.email.lower() == group.email_address.lower()):
                return row
    return rows[0] if rows else None


def has_sender(db, group_id=None):
    """Any way to send email: a legacy mailbox or a live channel connection."""
    if sender_account(db, group_id) is not None:
        return True
    from . import channel_integration
    return channel_integration.live_email_connection(db, group_id) is not None


def _domain(address):
    return address.rpartition('@')[2] or 'priyo.invalid'


def new_message_id(account_email):
    return f'<priyo.{secrets.token_hex(8)}.{secrets.token_hex(4)}@{_domain(account_email)}>'


# ------------------------------------------------------------------ outbound

def _smtp_connect(account, password):
    context = ssl.create_default_context()
    if account.smtp_security == 'ssl':
        smtp = smtplib.SMTP_SSL(account.smtp_host, account.smtp_port, timeout=_timeout(account), context=context)
    else:
        smtp = smtplib.SMTP(account.smtp_host, account.smtp_port, timeout=_timeout(account))
        smtp.ehlo()
        smtp.starttls(context=context)  # never send a password in the clear
        smtp.ehlo()
    smtp.login(account.smtp_username or account.username, password)
    return smtp


def _timeout(account):
    return getattr(account, 'timeout_seconds', None) or TIMEOUT


def _subject_with_number(subject, ticket):
    subject = (subject or '').strip() or ticket.title
    tag = f'[#{ticket.number}]'
    return subject if tag in subject else f'{subject} {tag}'


def _thread_ids(db, ticket_id, exclude_id=None):
    ids = [m for m in db.scalars(select(CoreMessage.mail_message_id).where(CoreMessage.ticket_id == ticket_id,
                                                                        CoreMessage.mail_message_id.is_not(None),
                                                                        CoreMessage.id != (exclude_id or -1))
                                 .order_by(CoreMessage.id))]
    return ids


def build_email(db, row, account):
    """The EmailMessage for an outbox row; also returns the envelope recipients."""
    mail = EmailMessage()
    sender = formataddr((account.display_name or '', account.email))
    if row.message_id is not None:
        message = db.get(CoreMessage, row.message_id)
        ticket = db.get(CoreTicket, message.ticket_id)
        if message.kind == 'note':
            raise MailConfigError('private_note')  # cannot happen through the API; refuse anyway
        mail['Subject'] = _subject_with_number(message.subject, ticket)
        mail['From'] = sender
        mail['To'] = message.to
        if message.cc:
            mail['Cc'] = message.cc
        mail['Message-ID'] = message.mail_message_id
        if message.kind == 'system':
            mail['Auto-Submitted'] = 'auto-replied'  # other systems must not answer it automatically
        thread = _thread_ids(db, ticket.id, exclude_id=message.id)
        if thread:
            mail['In-Reply-To'] = message.in_reply_to or thread[-1]
            mail['References'] = ' '.join(thread[-20:])
        mail.set_content(message.body_text or ' ')
        if message.content_type == 'text/html' and message.body:
            mail.add_alternative(message.body, subtype='html')
        for attachment in db.scalars(select(CoreAttachment).where(CoreAttachment.message_id == message.id).order_by(CoreAttachment.id)):
            if attachment.scan_state == 'infected':
                continue
            maintype, _, subtype = (attachment.content_type or 'application/octet-stream').partition('/')
            mail.add_attachment(db.get(CoreFile, attachment.sha256).content, maintype=maintype or 'application',
                                subtype=subtype or 'octet-stream', filename=attachment.filename)
        recipients = [a for _, a in getaddresses([v for v in (message.to, message.cc, message.bcc) if v]) if a]
    else:
        payload = row.payload or {}
        mail['Subject'] = payload.get('subject') or 'Priyo Helpdesk'
        mail['From'] = sender
        mail['To'] = row.recipient
        mail['Message-ID'] = new_message_id(account.email)
        mail['Auto-Submitted'] = 'auto-generated'  # tells other systems not to auto-reply
        mail.set_content(payload.get('body') or ' ')
        recipients = [row.recipient]
    mail['Date'] = format_datetime(utcnow())
    if not recipients:
        raise MailConfigError('no_recipient')
    return mail, recipients


class _Outcome:
    SENT, RETRY, FAILED, UNCERTAIN, HELD = 'sent', 'retry', 'failed', 'uncertain', 'held'


def _transmit(account, password, mail, recipients, connect):
    """One SMTP attempt, split so we know whether the body could have reached the server."""
    try:
        smtp = connect(account, password)
    except smtplib.SMTPAuthenticationError:
        return _Outcome.RETRY, 'smtp_auth_refused'
    except (OSError, smtplib.SMTPException):
        return _Outcome.RETRY, 'smtp_connect_failed'
    try:
        try:
            code, _ = smtp.mail(account.email)
            if code != 250:
                return (_Outcome.FAILED if code >= 500 else _Outcome.RETRY), f'smtp_sender_{code}'
            for recipient in recipients:
                try:
                    code, _ = smtp.rcpt(recipient)
                except UnicodeError:  # e.g. an address with non-ASCII letters; no body was sent
                    smtp.rset()
                    return _Outcome.FAILED, 'smtp_recipient_not_ascii'
                if code not in (250, 251):
                    smtp.rset()
                    return (_Outcome.FAILED if code >= 500 else _Outcome.RETRY), f'smtp_recipient_{code}'
        except (OSError, smtplib.SMTPException):
            return _Outcome.RETRY, 'smtp_envelope_failed'  # nothing of the body was sent yet
        try:
            smtp.data(mail.as_bytes(policy=policy.SMTP))
        except smtplib.SMTPDataError as error:
            # The server answered the body explicitly: it did not take it.
            return (_Outcome.FAILED if error.smtp_code >= 500 else _Outcome.RETRY), f'smtp_data_{error.smtp_code}'
        except (OSError, smtplib.SMTPException):
            return _Outcome.UNCERTAIN, 'smtp_no_answer_after_body'  # it may have been accepted: never resend by itself
        return _Outcome.SENT, ''
    finally:
        try:
            smtp.quit()
        except (OSError, smtplib.SMTPException):
            pass


def _record(db, row, outcome, error):
    now = utcnow()
    row.last_error = error[:500]
    message = db.get(CoreMessage, row.message_id) if row.message_id else None
    if outcome == _Outcome.RETRY and row.attempts < config.get(db, 'delivery_max_attempts'):
        row.state = 'queued'
        row.next_attempt_at = now + config.backoff(db, row.attempts)
        return
    if outcome == _Outcome.RETRY:
        outcome = _Outcome.FAILED
    row.state = outcome
    if outcome == _Outcome.SENT:
        row.sent_at = now
    if message is None:
        return
    message.delivery = outcome
    preferences = dict(message.preferences or {})
    preferences['delivery_retry'] = row.attempts
    preferences['delivery_status_date'] = now.isoformat().replace('+00:00', 'Z')
    if outcome == _Outcome.SENT:
        preferences['delivery_status'] = 'success'  # the mail server accepted it; a bounce can still follow
    elif outcome == _Outcome.FAILED:
        preferences['delivery_status'] = 'fail'
    else:
        preferences.pop('delivery_status', None)
        preferences['delivery_uncertain'] = True
    message.preferences = preferences
    db.add(CoreTicketEvent(ticket_id=message.ticket_id, actor_id=None, action='delivery', field='message', old_value=str(message.id),
                           new_value=outcome))


def recover_stale(sessions, now=None):
    """Rows left in 'sending' (the worker stopped mid-send) become uncertain, never resent."""
    now = now or utcnow()
    with sessions() as db:
        stale = timedelta(minutes=config.get(db, 'delivery_stale_minutes'))
        rows = list(db.scalars(select(CoreOutbox).where(CoreOutbox.channel == 'email', CoreOutbox.state == 'sending',
                                                        CoreOutbox.next_attempt_at < now - stale)))
        for row in rows:
            _record(db, row, _Outcome.UNCERTAIN, 'worker_stopped_during_send')
        db.commit()
        return len(rows)


def _claim(sessions, now, limit):
    """Claim due rows. A live channel connection (Google/Microsoft/
    SendGrid/SMTP) for the department sends simple replies; the legacy
    mailbox keeps attachments/cc/bcc and is the fallback. Returns
    [(row_id, mailbox_id|None, connection_id|None)]."""
    from . import channel_integration
    with sessions() as db:
        statement = (select(CoreOutbox).where(CoreOutbox.channel == 'email', CoreOutbox.state == 'queued', CoreOutbox.next_attempt_at <= now)
                     .order_by(CoreOutbox.id).limit(limit))
        if db.bind.dialect.name == 'postgresql':
            statement = statement.with_for_update(skip_locked=True)
        rows = list(db.scalars(statement))
        held = timedelta(minutes=config.get(db, 'delivery_held_minutes'))
        claimed = []
        for row in rows:
            if is_suppressed(db, row.recipient):
                row.state, row.last_error = 'failed', 'recipient_suppressed'
                message = db.get(CoreMessage, row.message_id) if row.message_id else None
                if message is not None:
                    message.delivery = 'failed'
                    message.preferences = {**(message.preferences or {}),
                                           'delivery_status': 'fail',
                                           'delivery_status_message': 'recipient suppressed after a bounce'}
                continue
            account = sender_account(db, _group_of(db, row))
            message = db.get(CoreMessage, row.message_id) if row.message_id else None
            simple = message is None or (not message.cc and not message.bcc and
                                         db.scalar(select(CoreAttachment.id).where(
                                             CoreAttachment.message_id == message.id).limit(1)) is None)
            conn = channel_integration.live_email_connection(db, _group_of(db, row)) if simple else None
            if conn is None and (account is None or account.mode != 'live'):
                row.last_error = 'no_sending_mailbox' if simple else 'connection_cannot_send_attachments'
                row.next_attempt_at = now + held  # held, not an attempt
                continue
            row.state = 'sending'
            row.attempts += 1
            row.next_attempt_at = now
            if row.message_id:
                if message is not None and not message.mail_message_id:
                    sender = conn['identity'] if conn is not None else account.email
                    message.mail_message_id = new_message_id(sender)
            claimed.append((row.id, None if conn is not None else account.id,
                            conn['id'] if conn is not None else None))
        db.commit()  # 'sending' is on disk before any connection opens
        return claimed


def _group_of(db, row):
    if not row.message_id:
        return None
    message = db.get(CoreMessage, row.message_id)
    ticket = db.get(CoreTicket, message.ticket_id) if message else None
    return ticket.group_id if ticket else None



def _send_via_connection(db, row, connection_id, master_key, channel_ctx):
    """One outbox row through a live channel connection (Wave 2). The
    subject keeps its ticket number; threading headers are kept. ``sent``
    means the provider accepted it, never that it was delivered."""
    from . import channel_integration, channel_platform as platform
    conn = platform.get_connection(db, connection_id)
    if conn is None or conn['status'] == 'disconnected':
        return _Outcome.RETRY, 'connection_disconnected'
    ctx = channel_ctx or channel_integration.make_ctx(None, master_key)
    if not ctx.master_key:
        ctx.master_key = master_key
    message = db.get(CoreMessage, row.message_id) if row.message_id else None
    if message is not None:
        if message.kind == 'note':
            return _Outcome.FAILED, 'private_note'
        ticket = db.get(CoreTicket, message.ticket_id)
        subject = _subject_with_number(message.subject, ticket) if ticket else (message.subject or 'Priyo Helpdesk')
        body = message.body_text or ' '
        thread = _thread_ids(db, message.ticket_id, exclude_id=message.id)
        in_reply_to = message.in_reply_to or (thread[-1] if thread else '')
        references = ' '.join(thread[-20:])
        to = row.recipient or message.to
    else:
        payload = row.payload or {}
        subject = payload.get('subject') or 'Priyo Helpdesk'
        body = payload.get('body') or ' '
        in_reply_to, references, to = '', '', row.recipient
    outcome, code, _provider_id = channel_integration.send_via_connection(
        db, ctx, conn, to=to, subject=subject, body=body,
        in_reply_to=in_reply_to, references=references)
    return {'sent': _Outcome.SENT, 'retry': _Outcome.RETRY,
            'failed': _Outcome.FAILED, 'uncertain': _Outcome.UNCERTAIN}[outcome], code


def send_due(sessions, master_key, *, connect=_smtp_connect, now=None, limit=20, channel_ctx=None):
    """Send what is due. Returns {'sent': n, 'retry': n, 'failed': n, 'uncertain': n}."""
    now = now or utcnow()
    counts = {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}
    for row_id, account_id, connection_id in _claim(sessions, now, limit):
        with sessions() as db:
            row = db.get(CoreOutbox, row_id)
            if connection_id is not None:
                outcome, code = _send_via_connection(db, row, connection_id, master_key, channel_ctx)
                _record(db, row, outcome, code)
                db.commit()
                counts['retry' if row.state == 'queued' else row.state] += 1
                if code:
                    log.info('core_mail_send outbox=%s outcome=%s code=%s', row_id, row.state, code)
                continue
            account = db.get(CoreMailAccount, account_id)
            account.timeout_seconds = config.get(db, 'delivery_timeout_seconds')
            try:
                mail, recipients = build_email(db, row, account)
                password = _smtp_password(account, master_key)
            except MailConfigError as error:
                outcome, code = _Outcome.FAILED if str(error) in ('private_note', 'no_recipient') else _Outcome.RETRY, str(error)
            except (ValueError, TypeError) as error:  # a message that cannot be built (bad header): never sent
                log.warning('core_mail_build_failed outbox=%s error=%s', row_id, type(error).__name__)
                outcome, code = _Outcome.FAILED, 'message_not_buildable'
            else:
                try:
                    outcome, code = _transmit(account, password, mail, recipients, connect)
                except Exception as error:  # noqa: BLE001 — unknown failure mid-send: may have gone out, never resend
                    log.warning('core_mail_send_error outbox=%s error=%s', row_id, type(error).__name__)
                    outcome, code = _Outcome.UNCERTAIN, 'unexpected_error'
            _record(db, row, outcome, code)
            if outcome != _Outcome.SENT and code.startswith('smtp_auth'):
                account.last_error = code
            db.commit()
            counts['retry' if row.state == 'queued' else row.state] += 1
            if code:
                log.info('core_mail_send outbox=%s outcome=%s code=%s', row_id, row.state, code)
    return counts


def operator_decision(db, row, decision):
    """An operator's decision on an uncertain or failed send. Returns the new state."""
    if row.state not in ('uncertain', 'failed'):
        raise ValueError('Only an uncertain or failed send needs a decision.')
    if decision == 'confirmed_sent':
        _record(db, row, _Outcome.SENT, 'operator_confirmed')
    elif decision == 'resend':
        row.state, row.next_attempt_at, row.last_error = 'queued', utcnow(), 'operator_resend'
    elif decision == 'abandon':
        _record(db, row, _Outcome.FAILED, 'operator_abandoned')
    else:
        raise ValueError('Unknown decision.')
    return row.state


# ------------------------------------------------------------------ inbound: fetching

def _imap_connect(account, password):
    imap = imaplib.IMAP4_SSL(account.imap_host, account.imap_port, ssl_context=ssl.create_default_context(), timeout=_timeout(account))
    imap.login(account.username, password)
    return imap


def _store_file(db, content):
    digest = hashlib.sha256(content).hexdigest()
    if db.get(CoreFile, digest) is None:
        db.add(CoreFile(sha256=digest, content=content, size=len(content)))
        db.flush()
    return digest


def store_raw(db, account, raw):
    """Keep one raw email (deduplicated). Returns the CoreInboundMail row, or None for a duplicate."""
    header = email.message_from_bytes(raw[:65536], policy=policy.compat32)
    message_id = (header.get('Message-ID') or '').strip()
    key = hashlib.sha256((message_id or raw.hex()[:4096] + str(len(raw))).encode('utf-8', 'replace')).hexdigest()
    exists = db.scalar(select(CoreInboundMail.id).where(CoreInboundMail.account_id == account.id, CoreInboundMail.message_key == key))
    if exists is not None:
        return None
    row = CoreInboundMail(account_id=account.id, message_key=key, raw_sha256=_store_file(db, raw), state='new')
    db.add(row)
    db.flush()
    return row


def fetch(sessions, account_id, master_key, *, connect=_imap_connect):
    """Fetch new mail of one mailbox. Mail stays on the server and is marked read. Returns the number stored."""
    with sessions() as db:
        account = db.get(CoreMailAccount, account_id)
        if account is None or not account.active or not account.imap_host:
            return 0
        account.timeout_seconds = config.get(db, 'delivery_timeout_seconds')
        try:
            password = _password(account, master_key)
            imap = connect(account, password)
        except MailConfigError as error:
            account.last_error = str(error)
            db.commit()
            return 0
        except imaplib.IMAP4.error:
            account.last_error = 'imap_sign_in_refused'
            db.commit()
            return 0
        except (OSError, socket.timeout):
            account.last_error = 'imap_connect_failed'
            db.commit()
            return 0
        stored = 0
        try:
            status, _ = imap.select(_quote(account.imap_folder))
            if status != 'OK':
                account.last_error = 'imap_folder_missing'
                db.commit()
                return 0
            validity = _uid_validity(imap)
            rebuilt = validity is not None and validity != account.uid_validity
            if account.mode == 'live' and account.last_fetch_at is None and not account.last_uid:
                account.last_uid = _uid_before(imap, _utc(account.updated_at) - START_GRACE)
            elif rebuilt and account.mode == 'live':
                # The server renumbered the folder: go back one day (Message-ID dedup prevents doubles), never to old mail.
                since = _utc(account.last_fetch_at or account.updated_at) - timedelta(days=1)
                account.last_uid = _uid_before(imap, max(since, _utc(account.created_at) - START_GRACE))
            elif rebuilt:
                account.last_uid = 0  # import only: read it all again; Message-ID dedup prevents doubles
            if rebuilt:
                account.uid_validity = validity
            status, data = imap.uid('SEARCH', None, f'UID {account.last_uid + 1}:*')
            uids = sorted(int(u) for u in (data[0] or b'').split() if int(u) > account.last_uid) if status == 'OK' else []
            for uid in uids[:200]:
                status, sized = imap.uid('FETCH', str(uid), '(RFC822.SIZE)')
                size = _size(sized)
                if size is not None and size > MAX_RAW:
                    log.info('core_mail_skipped_large uid=%s size=%s', uid, size)
                else:
                    status, parts = imap.uid('FETCH', str(uid), '(BODY.PEEK[])')
                    raw = next((p[1] for p in parts or [] if isinstance(p, tuple) and isinstance(p[1], bytes)), None)
                    if status != 'OK' or raw is None:
                        break  # try again next round from this uid
                    if store_raw(db, account, raw) is not None:
                        stored += 1
                    imap.uid('STORE', str(uid), '+FLAGS', '(\\Seen)')
                account.last_uid = uid
                db.commit()  # each mail is safe on disk before the next one is fetched
            account.last_fetch_at, account.last_error = utcnow(), ''
            db.commit()
        except (imaplib.IMAP4.error, OSError, socket.timeout):
            db.rollback()
            account = db.get(CoreMailAccount, account_id)
            account.last_error = 'imap_fetch_interrupted'
            db.commit()
        finally:
            try:
                imap.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
        return stored


def _quote(folder):
    return '"' + folder.replace('\\', '\\\\').replace('"', '\\"') + '"'


START_GRACE = timedelta(minutes=2)  # the mail server's clock may differ a little from ours
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _uid_before(imap, since):
    """The last UID of the open folder that arrived before ``since``: reading continues after it.

    IMAP can only search by day, so the arrival times of the last days' mail are compared here. Raises
    ``IMAP4.error`` when the server does not answer: the next round tries again rather than guessing.
    """
    _, data = imap.response('UIDNEXT')  # answered when the folder was opened, so later mail is always above it
    try:
        newest = int(data[0]) - 1
    except (TypeError, ValueError, IndexError):
        newest = max(_search(imap, 'ALL'), default=0)
    day = since - timedelta(days=1)  # the server compares in its own time zone
    recent = _search(imap, f'SINCE {day.day}-{MONTHS[day.month - 1]}-{day.year}')
    if not recent:
        return newest
    status, rows = imap.uid('FETCH', f'{min(recent)}:{max(recent)}', '(INTERNALDATE)')
    if status != 'OK':
        raise imaplib.IMAP4.error('INTERNALDATE')
    arrived = []
    for row in rows or []:
        line = row[0] if isinstance(row, tuple) else row
        uid, moment = re.search(rb'UID (\d+)', line or b''), imaplib.Internaldate2tuple(line or b'')
        if uid and moment and datetime.fromtimestamp(time.mktime(moment), timezone.utc) >= since:
            arrived.append(int(uid[1]))
    return min(arrived) - 1 if arrived else max(newest, max(recent))


def _search(imap, criteria):
    status, data = imap.uid('SEARCH', None, criteria)
    if status != 'OK':
        raise imaplib.IMAP4.error('SEARCH')
    return [int(uid) for uid in (data[0] or b'').split()]


def _uid_validity(imap):
    status, data = imap.response('UIDVALIDITY')
    try:
        return int(data[0]) if data and data[0] else None
    except (TypeError, ValueError):
        return None


def _size(parts):
    for part in parts or []:
        text = part[0] if isinstance(part, tuple) else part
        match = re.search(rb'RFC822\.SIZE (\d+)', text or b'')
        if match:
            return int(match[1])
    return None


# ------------------------------------------------------------------ inbound: filing

def _automatic(mail):
    auto = (mail.get('Auto-Submitted') or 'no').strip().lower()
    precedence = (mail.get('Precedence') or '').strip().lower()
    _, sender = parseaddr(mail.get('From') or '')
    return (auto != 'no' or precedence in ('bulk', 'list', 'junk', 'auto_reply') or bool(mail.get('List-Id'))
            or bool(mail.get('X-Autoreply')) or bool(mail.get('X-Autorespond')) or bool(AUTOMATIC_SENDERS.match(sender or '')))


def _is_bounce(mail):
    return mail.get_content_type() == 'multipart/report' and (mail.get_param('report-type') or '').lower() == 'delivery-status'


def _bounced_ids(mail):
    ids = set()
    for part in mail.walk():
        if part.get_content_type() in ('message/rfc822', 'text/rfc822-headers', 'message/rfc822-headers'):
            payload = part.get_payload()
            if isinstance(payload, list):
                for inner in payload:
                    if inner.get('Message-ID'):
                        ids.add(inner['Message-ID'].strip())
            else:
                text = part.get_content() if not isinstance(payload, str) else payload
                ids.update(m.strip() for m in re.findall(r'(?im)^Message-ID:\s*(<[^>]+>)', str(text)))
    return ids


def _body(mail):
    from ..inbox import sanitize_html_body  # the desk's allow-list sanitiser
    part = mail.get_body(preferencelist=('plain', 'html'))
    if part is None:
        return '', 'text/plain'
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = part.get_payload(decode=True).decode('utf-8', 'replace')
    if part.get_content_type() == 'text/html':
        return sanitize_html_body(text)[:MAX_BODY], 'text/html'
    return text[:MAX_BODY], 'text/plain'


def _sender_on_ticket(db, ticket_id, sender):
    """Whether this exact address is already on the ticket (sender, To or Cc of a public message). LIKE only narrows
    the search, with wildcards escaped; the decision compares parsed addresses, so 'From: %@%' matches nothing."""
    if not sender or '@' not in sender:
        return False
    pattern = '%' + sender.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    rows = db.execute(select(CoreMessage.sender, CoreMessage.to, CoreMessage.cc).where(
        CoreMessage.ticket_id == ticket_id, CoreMessage.kind != 'note',
        or_(func.lower(CoreMessage.sender).like(pattern, escape='\\'), func.lower(CoreMessage.to).like(pattern, escape='\\'),
            func.lower(CoreMessage.cc).like(pattern, escape='\\'))).limit(50)).all()
    return any(sender in {address.lower() for _, address in getaddresses([value or '' for value in row])} for row in rows)


def _find_thread(db, mail, sender):
    references = re.findall(r'<[^>]+>', f"{mail.get('In-Reply-To') or ''} {mail.get('References') or ''}")
    if references:
        ticket_id = db.scalar(select(CoreMessage.ticket_id).where(CoreMessage.mail_message_id.in_(references[-50:]))
                              .order_by(CoreMessage.id.desc()).limit(1))
        if ticket_id is not None:
            return db.get(CoreTicket, ticket_id)
    match = NUMBER_IN_SUBJECT.search(mail.get('Subject') or '')
    if match:
        ticket = db.scalar(select(CoreTicket).where(CoreTicket.number == match[1]))
        if ticket is not None:
            # A number in the subject is guessable: accept it only from someone already on the ticket.
            customer = db.get(CoreUser, ticket.customer_id)
            if (customer is not None and (customer.email or '').lower() == sender) or _sender_on_ticket(db, ticket.id, sender):
                return ticket
    return None


def _customer(db, address, display_name):
    user = db.scalar(select(CoreUser).where(func.lower(CoreUser.email) == address))
    if user is not None:
        from .contacts import current
        return current(db, user)  # a merged customer's address files under the customer it was merged into
    first, _, last = (display_name or address.partition('@')[0]).strip().partition(' ')
    user = CoreUser(email=address, firstname=first[:100] or address[:100], lastname=last[:100], active=True, extra={'source': 'email'})
    db.add(user)
    db.flush()
    db.add(CoreUserRole(user_id=user.id, role_id=ROLE_CUSTOMER))
    return user


def _is_spam(mail):
    """Provider spam verdict headers. Only a clear YES / high score counts."""
    flag = (mail.get('X-Spam-Flag') or '').strip().lower()
    if flag in ('yes', 'true'):
        return True
    status = (mail.get('X-Spam-Status') or '').strip().lower()
    if status.startswith('yes'):
        return True
    score = mail.get('X-Spam-Score') or mail.get('X-Spam-Level') or ''
    try:
        return float(str(score).strip().strip('*')) >= 8 if str(score).strip() else False
    except ValueError:
        return len(str(score).strip()) >= 8 and set(str(score).strip()) == {'*'}


FORWARD_PREFIX = re.compile(r'^\s*(fwd?|fw)\s*:\s*', re.I)


def _forwarded(mail, subject):
    return bool(FORWARD_PREFIX.match(subject or '')) or bool(mail.get('X-Forwarded-For'))


def file_one(db, row):
    """Parse one stored email and file it. Sets row.state, row.reason and row.ticket_id."""
    from .tickets import plain_text
    account = db.get(CoreMailAccount, row.account_id)
    raw = db.get(CoreFile, row.raw_sha256).content
    mail = email.message_from_bytes(raw, policy=policy.default)
    message_id = (mail.get('Message-ID') or '').strip()[:255]
    display, sender = parseaddr(mail.get('From') or '')
    sender = sender.lower()
    if message_id and OUR_ID.fullmatch(message_id):
        row.state, row.reason = 'ignored', 'our own message'
        return
    if message_id and db.scalar(select(CoreMessage.id).where(CoreMessage.mail_message_id == message_id)) is not None:
        row.state, row.reason = 'ignored', 'already filed (reached more than one mailbox)'
        return
    if _is_bounce(mail):
        failed = 0
        for original in _bounced_ids(mail):
            message = db.scalar(select(CoreMessage).where(CoreMessage.mail_message_id == original))
            if message is None:
                continue
            preferences = dict(message.preferences or {})
            preferences.update({'delivery_status': 'fail', 'delivery_status_message': 'bounced',
                                'delivery_status_date': utcnow().isoformat().replace('+00:00', 'Z')})
            preferences.pop('delivery_uncertain', None)
            message.preferences, message.delivery = preferences, 'failed'
            db.add(CoreTicketEvent(ticket_id=message.ticket_id, actor_id=None, action='delivery', field='message',
                                   old_value=str(message.id), new_value='bounced'))
            recipient = ''
            for part in mail.walk():
                final = part.get('Final-Recipient') or ''
                if ';' in final:
                    recipient = final.split(';', 1)[1].strip().lower()
                    break
            recipient = recipient or (message.to or '').strip().lower()
            if recipient:
                suppress_address(db, recipient, 'bounced')
            note = (f"Email to {recipient or 'the customer'} bounced and will not be retried. "
                    "The address is suppressed, so no further automatic email goes to it; "
                    "check the address with the customer another way.")
            db.add(CoreMessage(ticket_id=message.ticket_id, kind='note', channel='email', author_id=None,
                               subject='Email bounced', body=note, content_type='text/plain',
                               body_text=note, sender='', to='', cc='', bcc='', delivery='none',
                               preferences={'bounce_for_message': message.id, 'suppressed': recipient}))
            row.ticket_id = message.ticket_id
            failed += 1
        row.state, row.reason = ('filed', 'bounce') if failed else ('ignored', 'bounce for an unknown message')
        return
    if not sender or '@' not in sender:
        row.state, row.reason = 'ignored', 'no sender address'
        return
    if sender in _our_addresses(db):
        row.state, row.reason = 'ignored', 'sent from our own mailbox'
        return
    ticket = _find_thread(db, mail, sender)
    if ticket is not None and ticket.state == 'merged' and ticket.merged_into_id:
        ticket = db.get(CoreTicket, ticket.merged_into_id) or ticket
    automatic = _automatic(mail)
    spam = _is_spam(mail)
    if ticket is None and spam:
        row.state, row.reason = 'ignored', 'spam (no ticket opened)'
        return
    if ticket is None and automatic:
        row.state, row.reason = 'ignored', 'automatic message (no ticket opened)'
        return
    body, content_type = _body(mail)
    subject = (mail.get('Subject') or '').strip()[:250]
    forwarded = _forwarded(mail, subject)
    clean_subject = FORWARD_PREFIX.sub('', subject).strip()[:250] if forwarded else subject
    customer = _customer(db, sender, display)
    now = utcnow()
    new_ticket = ticket is None
    if ticket is None:
        ticket = CoreTicket(number='pending-' + secrets.token_hex(10), title=clean_subject or '(no subject)', group_id=account.group_id,
                            owner_id=1, customer_id=customer.id, organization_id=customer.organization_id, state='new', priority=2,
                            channel='email', fields={}, search_text='')
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='created', field='', old_value='', new_value='email'))
    elif ticket.state in ('closed', 'pending close', 'pending reminder') and not automatic:
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='state', field='state', old_value=ticket.state, new_value='open'))
        ticket.state, ticket.pending_until = 'open', None  # a customer follow-up reopens the ticket
    text = plain_text(body, content_type)
    message = CoreMessage(ticket_id=ticket.id, kind='customer', channel='email', author_id=customer.id, subject=subject, body=body,
                          content_type=content_type, body_text=text, sender=(mail.get('From') or '')[:254],
                          to=(mail.get('To') or '')[:1000], cc=(mail.get('Cc') or '')[:1000],
                          bcc=(mail.get('Bcc') or '')[:1000], delivery='none',
                          mail_message_id=message_id or None, in_reply_to=(mail.get('In-Reply-To') or '').strip()[:255],
                          preferences={**({'automatic': True} if automatic else {}),
                                       **({'forwarded': True} if forwarded else {}),
                                       **({'spam_flagged': True} if spam else {}),
                                       **({'cc': [a.lower() for _, a in getaddresses([mail.get('Cc') or '']) if a]}
                                          if mail.get('Cc') else {})})
    db.add(message)
    db.flush()
    for part in mail.iter_attachments():
        try:
            content = part.get_payload(decode=True) or b''
        except (LookupError, ValueError):
            continue
        if not content or len(content) > config.get(db, 'attachment_max_mb') * 1024 * 1024:
            continue
        name = (part.get_filename() or 'attachment').replace('/', '_').replace('\\', '_')[:255]
        db.add(CoreAttachment(message_id=message.id, sha256=_store_file(db, content), filename=name,
                              content_type=part.get_content_type()[:127], size=len(content), scan_state='pending'))
    ticket.search_text = (ticket.search_text + '\n' + text)[-200_000:]
    ticket.updated_at = now
    ticket.last_contact_customer_at = now
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='message', field='kind', old_value='', new_value='customer'))
    if new_ticket and not automatic and not spam:
        from . import inboxes
        purpose, text = inboxes.now_text(db, 'mail', account.id, now)
        acknowledge(db, account, ticket, customer, message, text=text, purpose=purpose)
    row.state, row.reason, row.ticket_id = 'filed', '', ticket.id


def acknowledge(db, account, ticket, customer, incoming, text=None, purpose=None):
    """Queue the automatic first answer, stored on the ticket as a system message.

    ``text`` is this mailbox's greeting or away message (core/inboxes.py), sent whatever the
    helpdesk-wide acknowledgement switch says; without it, the helpdesk acknowledgement is sent
    when that switch is on. Never from an import-only mailbox.
    """
    from .inboxes import render_values
    from .reference import setting
    if account.mode != 'live' or not customer.email or (text is None and not setting(db, 'email_ack_new_ticket')):
        return None
    values = render_values(db, ticket, customer)
    subject = config.render(config.get(db, 'mail_ack_subject'), **values)[:250]
    body = config.render(text if text is not None else config.get(db, 'mail_ack_body'), **values)
    message = CoreMessage(ticket_id=ticket.id, kind='system', channel='email', author_id=None, subject=subject, body=body,
                          content_type='text/plain', body_text=body, sender=formataddr((account.display_name or '', account.email)),
                          to=customer.email, cc='', bcc='', delivery='queued', mail_message_id=None, in_reply_to=incoming.mail_message_id or '',
                          preferences={'automatic': purpose or 'acknowledgement'})
    db.add(message)
    db.flush()
    db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose='acknowledgement', recipient=customer.email,
                      payload={'ticket_id': ticket.id}, state='queued'))
    return message


def notify_owner(db, ticket, owner, actor):
    """Tell an agent they were given a ticket. System mail (no ticket message), automatic, through the outbox."""
    from .reference import setting
    if not setting(db, 'email_notify_owner') or owner is None or not owner.email or not owner.active or owner.id == actor.id:
        return None
    from ..notification_prefs import wants
    if not wants(db, owner.id, 'assigned', 'email'):
        return None  # the agent turned assignment emails off (Setup › Personal › Notifications)
    if not has_sender(db, ticket.group_id):
        return None
    values = {'actor_name': ' '.join(p for p in (actor.firstname, actor.lastname) if p) or actor.email or '',
              'number': ticket.number, 'title': ticket.title}
    body = config.render(config.get(db, 'mail_assign_body'), **values)
    subject = config.render(config.get(db, 'mail_assign_subject'), **values)[:200]
    row = CoreOutbox(request_id=f'owner:{ticket.id}:{owner.id}:{secrets.token_hex(6)}', message_id=None, purpose='notification',
                     recipient=owner.email, payload={'subject': subject, 'body': body},
                     state='queued')
    db.add(row)
    return row


def file_pending(sessions, limit=50):
    """File stored mail, one transaction each; a mail that cannot be parsed is marked failed, never lost."""
    with sessions() as db:
        ids = list(db.scalars(select(CoreInboundMail.id).where(CoreInboundMail.state == 'new').order_by(CoreInboundMail.id).limit(limit)))
    done = 0
    for row_id in ids:
        with sessions() as db:
            row = db.get(CoreInboundMail, row_id)
            try:
                file_one(db, row)
                db.commit()
            except Exception:
                db.rollback()
                row = db.get(CoreInboundMail, row_id)
                row.state, row.reason = 'failed', 'could not be parsed'
                db.commit()
                log.exception('core_mail_file_failed inbound=%s', row_id)
            done += 1
    return done


# ------------------------------------------------------------------ the worker's round

class MailRound:
    """Called often by the worker; sends every few seconds and fetches every `fetch_every`."""

    def __init__(self, sessions, master_key, *, fetch_every=None, smtp=_smtp_connect, imap=_imap_connect, config=None):
        # fetch_every: None = the "Check mailboxes every" setting, read each round.
        self.sessions, self.master_key, self.fetch_every = sessions, master_key, fetch_every
        self.config = config
        self.smtp, self.imap = smtp, imap
        self.last_fetch = None

    def run(self, now=None):
        now = now or utcnow()
        recover_stale(self.sessions, now)
        from . import channel_integration
        ctx = channel_integration.make_ctx(self.config, self.master_key) if self.config is not None else None
        result = send_due(self.sessions, self.master_key, connect=self.smtp, now=now, channel_ctx=ctx)
        every = self.fetch_every
        if every is None:
            with self.sessions() as db:
                every = timedelta(seconds=config.get(db, 'mail_fetch_seconds'))
        if self.last_fetch is None or now - self.last_fetch >= every:
            self.last_fetch = now
            with self.sessions() as db:
                accounts = list(db.scalars(select(CoreMailAccount.id).where(CoreMailAccount.active.is_(True), CoreMailAccount.imap_host != '')))
            result['fetched'] = sum(fetch(self.sessions, account_id, self.master_key, connect=self.imap) for account_id in accounts)
        result['filed'] = file_pending(self.sessions)
        return result
