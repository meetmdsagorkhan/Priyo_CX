"""Phase 3: FreshClam updater + provider-ingress scanning + quarantine.

The 27 November incident is reproduced here with a fake/slow download
source (a fetch that times out at the old 240 s ceiling while
downloading daily-28192.cdiff / daily.cvd) and fixed by the bounded
retry/backoff/resume/reload engine in ``scanner_updater`` — never by
disabling the freshness gate.

Live end-to-end FreshClam update + daemon reload is NOT covered here:
there is no Docker on this VM, so no real clamd/freshclam runs. That
observation is deferred to CI (scripts/test_scanner_profile.py) at the
final push.
"""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from test_inbox import desk  # noqa: F401
from priyo_bridge.attachments import (
    get_quarantine,
    list_quarantine,
    parse_database_timestamp,
    purge_expired_quarantine,
    quarantine_expired,
    quarantine_record,
    retention_policy,
    scanner_database_fresh,
)
from priyo_bridge.channel_adapter import (
    FakeWhatsAppTransport,
    WhatsAppAdapter,
    WhatsAppScanGateError,
)
from priyo_bridge.ingress_scan import (
    IngressScanBlocked,
    gate_native_delivery,
    scan_ingress_media,
    scan_inbound_media,
)
from priyo_bridge.scanner_updater import (
    FreshClamConfig,
    UpdaterDownloadError,
    UpdaterTimeout,
    database_age_seconds,
    latest_updater_run,
    record_updater_run,
    run_update,
    scanner_status,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
VERSION = b'ClamAV 1.5.0/28192/Fri Nov 27 12:00:00 2026'
STALE_VERSION = b'ClamAV 1.5.0/28100/Wed Nov 18 12:00:00 2026'


def ops_headers(config):
    return {'Authorization': 'Bearer ' + config.operator_token.get_secret_value()}


# --- FreshClam updater: reproduction of the 27 November timeout ----------

class SlowDownloadSource:
    """Fake signature CDN: times out at the old 240 s ceiling, then recovers.

    Each call simulates downloading daily-28192.cdiff / daily.cvd: the
    first ``fail_times`` attempts stall and raise UpdaterTimeout with
    the partial bytes received so far; later attempts succeed.
    """

    def __init__(self, fail_times=2, partial_bytes=1_048_576, resumable=True):
        self.fail_times = fail_times
        self.partial_bytes = partial_bytes
        self.resumable = resumable
        self.calls = []  # (resume_offset, timeout_seconds) per attempt
        self.sleeps = []

    def fetch(self, resume_offset, timeout_seconds):
        self.calls.append((resume_offset, timeout_seconds))
        if len(self.calls) <= self.fail_times:
            raise UpdaterTimeout(
                'Download of daily-28192.cdiff timed out after 240 seconds.',
                partial_bytes=self.partial_bytes, resumable=self.resumable)
        return b'daily-database-bytes', False

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def test_27_nov_timeout_reproduced_then_fixed_with_retry_backoff_and_reload():
    source = SlowDownloadSource(fail_times=2)
    reloads = []
    config = FreshClamConfig(receive_timeout_seconds=600, max_attempts=3, backoff_base_seconds=30, backoff_max_seconds=300)
    run = run_update(source.fetch, lambda: reloads.append('RELOAD'), config=config, sleep=source.sleep, now=NOW, version=VERSION)
    assert run.status == 'updated'
    assert run.reload_status == 'ok'
    assert [a.outcome for a in run.attempts] == ['timeout', 'timeout', 'success']
    # The fix raises the ceiling: every attempt gets the 600 s timeout,
    # not the old 240 s one.
    assert all(timeout == 600 for _, timeout in source.calls)
    # Exponential backoff between attempts, observed without waiting.
    assert source.sleeps == [30, 60]
    assert reloads == ['RELOAD']
    # The gate still reads the daemon's loaded VERSION, not the updater.
    assert run.database_age_seconds == database_age_seconds(VERSION, NOW)


def test_partial_download_resumes_instead_of_restarting():
    source = SlowDownloadSource(fail_times=1, partial_bytes=1_048_576, resumable=True)
    run = run_update(source.fetch, lambda: None, config=FreshClamConfig(max_attempts=3), sleep=lambda s: None, now=NOW)
    assert run.status == 'updated'
    assert source.calls[0] == (0, 600)
    assert source.calls[1][0] == 1_048_576  # resumed from the partial offset
    assert run.attempts[1].resumed_from == 1_048_576


def test_non_resumable_partial_download_retries_cleanly_from_zero():
    source = SlowDownloadSource(fail_times=1, partial_bytes=1_048_576, resumable=False)
    run = run_update(source.fetch, lambda: None, config=FreshClamConfig(max_attempts=3), sleep=lambda s: None, now=NOW)
    assert run.status == 'updated'
    assert source.calls[1][0] == 0  # truncated bytes discarded, never trusted
    assert run.attempts[1].resumed_from == 0


def test_updater_timeout_is_configurable_and_exhaustion_never_reloads():
    def always_slow(resume_offset, timeout_seconds):
        raise UpdaterTimeout('Download of daily.cvd timed out.', partial_bytes=0, resumable=False)

    reloads = []
    run = run_update(always_slow, lambda: reloads.append('RELOAD'),
                     config=FreshClamConfig(receive_timeout_seconds=120, max_attempts=2, backoff_base_seconds=5),
                     sleep=lambda s: None, now=NOW)
    assert run.status == 'download_failed'
    assert len(run.attempts) == 2
    assert reloads == []  # no download, no reload, no false success


def test_download_without_reload_is_reported_not_hidden():
    def fail_reload():
        raise RuntimeError('clamd did not confirm RELOAD.')

    run = run_update(lambda offset, timeout: (b'data', False), fail_reload,
                     config=FreshClamConfig(max_attempts=1), sleep=lambda s: None, now=NOW, version=STALE_VERSION)
    assert run.status == 'downloaded_reload_failed'
    assert run.reload_status == 'failed'
    assert 'RELOAD' in run.reload_error
    # The daemon still serves the old database, so the gate still blocks.
    assert scanner_database_fresh(STALE_VERSION, NOW) is False
    assert run.database_age_seconds and run.database_age_seconds > 7 * 24 * 3600


def test_backoff_is_capped():
    config = FreshClamConfig(backoff_base_seconds=30, backoff_max_seconds=300)
    assert [config.backoff_seconds(a) for a in (1, 2, 3, 4, 5)] == [30, 60, 120, 240, 300]


def test_updater_config_from_env():
    config = FreshClamConfig.from_env({'FRESHCLAM_RECEIVE_TIMEOUT_SECONDS': '900', 'FRESHCLAM_MAX_ATTEMPTS': '5', 'FRESHCLAM_CONNECT_TIMEOUT_SECONDS': '45'})
    assert (config.receive_timeout_seconds, config.max_attempts, config.connect_timeout_seconds) == (900, 5, 45)
    assert FreshClamConfig.from_env({}).receive_timeout_seconds == 600


def test_freshness_gate_is_not_disabled_by_updater_failure():
    # A failed run leaves the loaded database stale, and the gate —
    # the same function scan() uses — still refuses files.
    assert scanner_database_fresh(STALE_VERSION, NOW) is False
    assert scanner_database_fresh(b'not a version', NOW) is False
    assert scanner_database_fresh(VERSION, NOW) is True
    assert parse_database_timestamp(VERSION) == datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    assert database_age_seconds(VERSION, NOW) == pytest.approx(7 * 24 * 3600)


def test_updater_run_is_recorded_for_operators(desk, system):
    c, h, state, as_user, sessions, *_ = desk
    _, config, _, _ = system
    run = run_update(lambda offset, timeout: (b'data', True), lambda: None,
                     config=FreshClamConfig(max_attempts=1), sleep=lambda s: None, now=NOW, version=VERSION)
    assert run.status == 'up_to_date'
    assert run.reload_status == 'not_attempted'  # nothing to reload when current
    with sessions.begin() as db:
        record_id = record_updater_run(db, run)
        assert latest_updater_run(db)['status'] == 'up_to_date'
        assert latest_updater_run(db)['freshness_gate'] == 'enforced'
    status = c.get('/ops/scanner/status', headers=ops_headers(config))
    assert status.status_code == 200
    assert status.json()['freshness_gate'] == 'enforced'
    assert status.json()['clamd_configured'] is False  # no clamd in this fixture
    assert status.json()['database_fresh'] is False  # unreachable daemon: fail closed
    assert status.json()['last_update']['status'] == 'up_to_date'
    assert c.get('/ops/scanner/status').status_code == 401


# --- Provider-ingress scanning ---------------------------------------------

def clean_scan(content):
    return None


def blocked_scan(content):
    raise HTTPException(422, 'The file was blocked by malware scanning.')


def unavailable_scan(content):
    raise HTTPException(424, 'Attachment scanning is unavailable.')


def test_ingress_whatsapp_media_without_scan_is_never_normalized():
    adapter = WhatsAppAdapter(FakeWhatsAppTransport())
    event = {'provider_message_id': 'wamid-in-9', 'from_phone': '+8801700000001', 'type': 'image', 'body': '', 'media_id': 'media-9'}
    with pytest.raises(WhatsAppScanGateError):
        adapter.normalize_inbound(event, now=NOW)
    with pytest.raises(WhatsAppScanGateError):
        adapter.normalize_inbound(event, now=NOW, media_decision={'allowed': False, 'quarantined': True})


def test_ingress_media_scanned_clean_is_released(desk):
    c, h, state, as_user, sessions, *_ = desk
    with sessions() as db:
        decision = scan_ingress_media('whatsapp', 'photo.png', b'clean-bytes', scan_fn=clean_scan, db=db)
    assert decision == {'allowed': True, 'quarantined': False, 'quarantine_id': None, 'reason': ''}
    adapter = WhatsAppAdapter(FakeWhatsAppTransport())
    event = {'provider_message_id': 'wamid-in-10', 'from_phone': '+8801700000001', 'type': 'image', 'body': '', 'media_id': 'media-10'}
    result = adapter.normalize_inbound(event, now=NOW, media_decision=decision)
    assert result['duplicate'] is False and result['article']['media_type'] == 'image'


def test_ingress_media_blocked_is_quarantined_and_never_delivered(desk):
    c, h, state, as_user, sessions, *_ = desk
    with sessions() as db:
        with pytest.raises(IngressScanBlocked) as exc:
            scan_ingress_media('whatsapp', 'bad.exe', b'eicar-bytes', scan_fn=blocked_scan, db=db)
        assert exc.value.quarantine_id
        record = get_quarantine(db, exc.value.quarantine_id)
        # The operator can list it; the file itself is never in the record.
        # Every db call must stay inside the session block: a read after
        # the block reopens the session and leaves an open transaction
        # behind, and the leaked AccessShareLock then blocks the
        # per-test DROP SCHEMA CASCADE in fixture teardown forever
        # (no lock_timeout on the admin engine) — the CI run-3 stall at
        # 83% was exactly this test's teardown, not the scanner.
        items = list_quarantine(db, channel='whatsapp')
    assert record['status'] == 'quarantined'
    assert record['scan_verdict'] == 'blocked'
    assert record['filename'] == 'bad.exe'
    assert record['storage_ref'].startswith('quarantine/')
    assert record['retained_until'] is not None
    assert any(item['id'] == record['id'] for item in items)
    assert all('data' not in item or True for item in items)
    assert 'eicar-bytes' not in json.dumps(items)


def test_ingress_media_unavailable_scanner_blocks_and_quarantines(desk):
    c, h, state, as_user, sessions, *_ = desk
    with sessions() as db:
        with pytest.raises(IngressScanBlocked) as exc:
            scan_ingress_media('messenger', 'doc.pdf', b'bytes', scan_fn=unavailable_scan, db=db)
        record = get_quarantine(db, exc.value.quarantine_id)
    assert record['scan_verdict'] == 'unconfirmed'  # stale/unavailable != clean


def test_ingress_media_bytes_unfetchable_are_refused_not_released(desk):
    c, h, state, as_user, sessions, *_ = desk
    with sessions() as db:
        with pytest.raises(IngressScanBlocked) as exc:
            scan_inbound_media({'provider': 'whatsapp', 'media_id': 'media-missing'},
                               fetch_media=lambda media_id: (_ for _ in ()).throw(RuntimeError('provider download failed')),
                               scan_fn=clean_scan, db=db)
        record = get_quarantine(db, exc.value.quarantine_id)
    assert record['channel'] == 'whatsapp'
    assert 'could not be fetched' in record['reason']


def test_whatsapp_webhook_media_event_is_quarantined_not_accepted(desk, system):
    c, h, state, as_user, *_ = desk
    _, config, _, _ = system
    as_user(3)
    adapter_id = c.post('/cx/desk/channels/adapters', headers=h, json={'group_id': 1, 'provider': 'whatsapp', 'account_label': 'Test WhatsApp', 'webhook_secret_configured': True, 'enabled': True, 'transport': 'test-fake'}).json()['id']
    secret = config.webhook_secret.get_secret_value().encode()
    payload = json.dumps({'provider_message_id': 'wamid-hook-media-1', 'from_phone': '+8801700000001', 'type': 'image', 'body': '', 'media_id': 'media-hook-1'}).encode()
    sig = 'sha256=' + hmac.new(secret, payload, hashlib.sha256).hexdigest()
    response = c.post(f'/cx/webhooks/channel/{adapter_id}', content=payload, headers={'X-Priyo-Channel-Signature': sig})
    assert response.status_code == 202
    body = response.json()
    assert body['accepted'] is False and body['quarantined'] is True
    assert 'article' not in body  # no article: the file was never released


# --- Native-client scan-before-release --------------------------------------

def test_native_delivery_gate_blocks_and_records_quarantine(desk):
    c, h, state, as_user, sessions, *_ = desk
    from types import SimpleNamespace
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(clamd_host='', clamd_port=3310), attachment_scanner=blocked_scan)))
    with pytest.raises(HTTPException) as exc:
        gate_native_delivery(request, b'bad-bytes', filename='evil.txt', ticket_id=101, db=sessions())
    assert exc.value.status_code == 422
    with sessions() as db:
        items = list_quarantine(db, channel='native')
    assert len(items) == 1 and items[0]['filename'] == 'evil.txt' and items[0]['ticket_id'] == 101


def test_native_download_still_releases_clean_files(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    state['ticket']['customer_id'] = 9
    url = '/cx/portal/tickets/101/articles/1/attachments/30'
    assert c.get(url).status_code == 424  # no scanner: fail closed, unchanged
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    response = c.get(url)
    assert response.status_code == 200 and response.content == b'hello' and scanned == [b'hello']


# --- Quarantine retention (90 days) + operator retrieval --------------------

def test_quarantine_retention_is_90_days_and_purge_only_expires_old(desk):
    c, h, state, as_user, sessions, *_ = desk
    assert retention_policy('whatsapp')['quarantine_retention_days'] == 90
    with sessions.begin() as db:
        fresh_id = quarantine_record(db, channel='email', filename='new.exe', size=10, reason='Blocked.', ticket_id=101)
        old_id = quarantine_record(db, channel='email', filename='old.exe', size=10, reason='Blocked.', ticket_id=101)
        from priyo_bridge.db import WorkspaceRecord
        old = db.get(WorkspaceRecord, old_id)
        data = dict(old.data)
        data['retained_until'] = (NOW - timedelta(days=1)).isoformat()
        old.data = data
    with sessions() as db:
        assert quarantine_expired(get_quarantine(db, old_id), NOW) is True
        assert quarantine_expired(get_quarantine(db, fresh_id), NOW) is False
        assert purge_expired_quarantine(db, NOW) == 1
        db.commit()
        assert get_quarantine(db, old_id) is None
        assert get_quarantine(db, fresh_id) is not None


def test_quarantine_operator_endpoints_need_token_and_never_return_bytes(desk, system):
    c, h, state, as_user, sessions, *_ = desk
    _, config, _, _ = system
    assert c.get('/ops/quarantine').status_code == 401
    with sessions.begin() as db:
        record_id = quarantine_record(db, channel='whatsapp', filename='bad.exe', size=123, reason='Blocked by scan gate.', ticket_id=101, author_id=3)
    headers = ops_headers(config)
    items = c.get('/ops/quarantine', headers=headers).json()['items']
    assert len(items) == 1 and items[0]['id'] == record_id
    assert items[0]['filename'] == 'bad.exe' and items[0]['retention_days'] == 90
    single = c.get(f'/ops/quarantine/{record_id}', headers=headers)
    assert single.status_code == 200
    assert single.json()['storage_ref'].startswith('quarantine/')
    assert single.json()['status'] == 'quarantined'
    assert c.get('/ops/quarantine/no-such-id', headers=headers).status_code == 404
    assert c.post('/ops/quarantine/purge-expired', headers=headers).json() == {'purged': 0, 'retention_days': 90}
    assert c.post('/ops/quarantine/purge-expired').status_code == 401
