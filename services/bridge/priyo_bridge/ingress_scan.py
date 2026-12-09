"""Scan-before-release for provider ingress and native clients (Phase 3).

Phase 2 left two gaps, recorded in docs/OPERATIONS.md: native Zammad
clients and provider ingress had no scan-before-release coverage — a
file could reach an agent or a customer without ever passing the
scanner. This module closes both, reusing the Phase 2 ``media_gate()``
hook and ``attachments.scan()``:

* **Provider ingress** (WhatsApp / Messenger / email): media arriving
  from a provider is fetched, scanned, and only then normalized into
  an article payload. A blocked, unscannable or unfetchable file is
  quarantined (metadata record, never bytes in the bridge) and no
  article is produced — the file is never delivered.
* **Native clients**: files Zammad already holds (native uploads,
  provider mail fetched natively) are re-scanned by the bridge before
  release to an agent or customer through a workspace download. The
  download path already called ``scan()``; ``gate_native_delivery()``
  keeps that call and adds the quarantine record on a block, so a
  blocked native file leaves an operator-retrievable trail.

Nothing here disables the freshness gate: a stale or unconfirmed
scanner still blocks release (``scan()`` raises 424), and a blocked
file still raises 422. Messenger and email provider adapters are
still 501, so their ingress entry points exist but are unreachable
until a live adapter exists — that is recorded, not simulated.
"""
from fastapi import HTTPException

from .attachments import media_gate, quarantine_record, scan

# Channels whose ingress media must pass this gate before release.
INGRESS_CHANNELS = ('whatsapp', 'messenger', 'email')


class IngressScanBlocked(Exception):
    """Provider-ingress media was blocked or could not be confirmed clean.

    ``quarantine_id`` is the operator-retrievable record, or None when
    nothing could be recorded (e.g. no database session available —
    callers with a session must always pass one).
    """

    def __init__(self, message, quarantine_id=None):
        super().__init__(message)
        self.quarantine_id = quarantine_id


def scan_ingress_media(channel, filename, content, *, scan_fn, db=None, ticket_id=None, author_id=0):
    """Scan one provider-ingress file before release. Returns a decision dict.

    ``scan_fn(content)`` is the scan proof — normally
    ``attachments.scan(request, content)``; it raises HTTPException on
    a block (422) or an unavailable/stale scanner (424). Any refusal
    quarantines the file (metadata only) and returns
    ``{'allowed': False, 'quarantined': True, ...}``; the caller must
    not deliver the file. A clean scan returns ``allowed: True`` via
    the Phase 2 ``media_gate()`` (per-channel size limits still apply).
    Text-only ingress (no file) never reaches this function.
    """
    if channel not in INGRESS_CHANNELS:
        raise ValueError('Unknown ingress channel: %r.' % (channel,))
    if not isinstance(content, (bytes, bytearray)) or not content:
        raise IngressScanBlocked('Ingress media was empty and cannot be released.')
    try:
        scan_fn(bytes(content))
    except HTTPException as error:
        quarantine_id = None
        if db is not None:
            quarantine_id = quarantine_record(
                db, channel=channel, filename=filename, size=len(content),
                reason='Blocked by scan gate: %s' % (error.detail,),
                scan_verdict='blocked' if error.status_code == 422 else 'unconfirmed',
                ticket_id=ticket_id, author_id=author_id)
            db.commit()
        raise IngressScanBlocked(
            'Ingress media was blocked by scanning and quarantined.', quarantine_id) from error
    decision = media_gate(channel, filename, bytes(content), scanned=True)
    if not decision['allowed']:
        quarantine_id = None
        if db is not None:
            quarantine_id = quarantine_record(
                db, channel=channel, filename=filename, size=len(content),
                reason=decision['reason'], scan_verdict='blocked',
                ticket_id=ticket_id, author_id=author_id)
            db.commit()
        return {'allowed': False, 'quarantined': True, 'quarantine_id': quarantine_id, 'reason': decision['reason']}
    return {'allowed': True, 'quarantined': False, 'quarantine_id': None, 'reason': ''}


def scan_inbound_media(event, *, fetch_media, scan_fn, db=None, ticket_id=None, author_id=0):
    """Scan-before-release for one inbound provider media event.

    ``fetch_media(media_id) -> bytes`` downloads the provider's bytes;
    when the bytes cannot be fetched the file is quarantined by
    metadata (provider id + reason) and the event is refused — an
    unscanned file is never normalized into an article. Returns the
    ``scan_ingress_media`` decision; raises :class:`IngressScanBlocked`
    when the file must not be released.
    """
    channel = {'whatsapp': 'whatsapp', 'messenger': 'messenger'}.get(event.get('provider', 'whatsapp'), 'whatsapp')
    media_id = event.get('media_id')
    if not media_id:
        raise IngressScanBlocked('Ingress media event has no provider media id.')
    try:
        content = fetch_media(media_id)
    except Exception as error:  # noqa: BLE001 - any fetch failure blocks release
        quarantine_id = None
        if db is not None:
            quarantine_id = quarantine_record(
                db, channel=channel, filename=str(media_id), size=0,
                reason='Provider media bytes could not be fetched for scanning: %s' % (error,),
                scan_verdict='unconfirmed', ticket_id=ticket_id, author_id=author_id)
            db.commit()
        raise IngressScanBlocked('Ingress media bytes could not be fetched for scanning.', quarantine_id) from error
    filename = event.get('filename') or str(media_id)
    return scan_ingress_media(channel, filename, content, scan_fn=scan_fn, db=db, ticket_id=ticket_id, author_id=author_id)


def gate_native_delivery(request, content, *, channel='native', filename='attachment', ticket_id=None, db=None):
    """Re-scan a native-held file before releasing it to an agent/customer.

    Wraps ``attachments.scan()``: a clean scan returns None (release),
    a block or an unavailable/stale scanner re-raises the HTTPException
    (422 / 424) after recording a quarantine record when a session is
    available. Callers must not return the bytes when this raises.
    """
    try:
        scan(request, bytes(content))
    except HTTPException as error:
        session = db
        own_session = False
        if session is None:
            try:
                session = request.app.state.sessions()
                own_session = True
            except Exception:  # noqa: BLE001 - quarantine is best-effort here
                session = None
        if session is not None:
            try:
                quarantine_record(
                    session, channel=channel, filename=filename, size=len(content),
                    reason='Blocked before native delivery: %s' % (error.detail,),
                    scan_verdict='blocked' if error.status_code == 422 else 'unconfirmed',
                    ticket_id=ticket_id)
                if own_session:
                    session.commit()
                    session.close()
                else:
                    session.commit()
            except Exception:  # noqa: BLE001 - the block itself must still stand
                pass
        raise
    return None
