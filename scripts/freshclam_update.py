#!/usr/bin/env python3
"""Run a bounded FreshClam update + clamd reload, with operator-visible status.

This is the executable half of the Phase 3 updater fix for the
27 November timeout (daily-28192.cdiff / daily.cvd timed out at
240 s). The retry/backoff/resume/reload policy lives in
``priyo_bridge.scanner_updater``; this script wires it to the real
``freshclam`` binary and the real clamd TCP socket:

* ``freshclam`` is invoked per attempt with the configured connect /
  receive timeouts. FreshClam keeps partial ``.cdiff``/``.cvd``
  downloads in the database directory and resumes them on the next
  invocation, so a retry after a timeout resumes rather than
  restarting from byte 0; when a partial download cannot be resumed
  the engine retries cleanly instead of trusting truncated bytes.
* After a successful download the script sends ``RELOAD`` to clamd
  and records whether the daemon actually reloaded. A download
  without a reload does not make the freshness gate pass, because the
  gate reads the daemon's loaded VERSION timestamp.
* Every run writes a JSON status file (default
  ``artifacts/scanner-update-status.json``) and prints it, so an
  operator can see attempts, outcome, database age and reload status
  without grepping daemon logs.

``--status`` only probes the daemon's VERSION and reports database
age/freshness; it downloads nothing and reloads nothing. It is the
check the scanner-profile script runs against the live service.

This script never disables the freshness gate and never claims an
update succeeded when only the updater process was running. Live
end-to-end observation needs the Docker scanner profile (CI at the
final push); it cannot be observed on a VM without Docker.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/bridge'))

from priyo_bridge.attachments import scanner_database_fresh, scanner_reply  # noqa: E402
from priyo_bridge.scanner_updater import (  # noqa: E402
    FreshClamConfig,
    UpdaterDownloadError,
    UpdaterTimeout,
    database_age_seconds,
    run_update,
)


def _version(host, port, timeout=5):
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.sendall(b'zVERSION\0')
            return scanner_reply(connection)
    except OSError:
        return None


def _reload(host, port, timeout=10):
    with socket.create_connection((host, port), timeout=timeout) as connection:
        connection.sendall(b'zRELOAD\0')
        reply = scanner_reply(connection)
    if reply != b'RELOADING':
        raise RuntimeError('clamd RELOAD was not confirmed (reply: %r).' % (reply,))


def _freshclam_fetch(binary, database_dir, config):
    """Build the fetch callable: one freshclam invocation per attempt.

    ``resume_offset`` is informational here — freshclam itself resumes
    a partial download from its database directory on re-invocation,
    which is what makes the retry a resume rather than a restart.
    """
    def fetch(resume_offset, timeout_seconds):
        cmd = [binary, '--stdout', '--datadir', database_dir,
               '--connect-timeout=%d' % config.connect_timeout_seconds,
               '--receive-timeout=%d' % int(timeout_seconds)]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout_seconds)
        except subprocess.TimeoutExpired as error:
            raise UpdaterTimeout(
                'FreshClam download timed out after %d seconds.' % int(timeout_seconds),
                partial_bytes=len(error.stdout or b''),
                resumable=True) from error
        output = (proc.stdout or b'') + (proc.stderr or b'')
        if proc.returncode != 0:
            tail = output.decode('utf-8', 'replace')[-500:]
            raise UpdaterDownloadError('FreshClam exited %d: %s' % (proc.returncode, tail))
        text = output.decode('utf-8', 'replace')
        # freshclam prints "<file> is up-to-date" per file and
        # "<file> updated (...)" when it downloads. Any update line
        # means the run downloaded, even if other files were current.
        updated = any(' updated ' in line or line.strip().endswith(' updated') for line in text.splitlines())
        return output, ('up-to-date' in text and not updated)
    return fetch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--status', action='store_true', help='Probe daemon VERSION and report database age/freshness only.')
    parser.add_argument('--freshclam-bin', default='freshclam')
    parser.add_argument('--database-dir', default=None)
    parser.add_argument('--clamd-host', default=os.environ.get('BRIDGE_CLAMD_HOST', '127.0.0.1'))
    parser.add_argument('--clamd-port', type=int, default=int(os.environ.get('BRIDGE_CLAMD_PORT', '3310')))
    parser.add_argument('--status-file', default=None, help='Where to write the JSON status (default artifacts/scanner-update-status.json).')
    parser.add_argument('--connect-timeout', type=int, default=None)
    parser.add_argument('--receive-timeout', type=int, default=None)
    parser.add_argument('--max-attempts', type=int, default=None)
    args = parser.parse_args()

    config = FreshClamConfig.from_env()
    if args.connect_timeout is not None:
        config.connect_timeout_seconds = args.connect_timeout
    if args.receive_timeout is not None:
        config.receive_timeout_seconds = args.receive_timeout
    if args.max_attempts is not None:
        config.max_attempts = args.max_attempts
    database_dir = args.database_dir or config.database_dir
    now = datetime.now(timezone.utc)
    version = _version(args.clamd_host, args.clamd_port)

    if args.status:
        status = {
            'database_fresh': bool(version) and scanner_database_fresh(version, now),
            'database_age_seconds': database_age_seconds(version, now),
            'freshness_gate': 'enforced',
            'clamd_reachable': version is not None,
            'checked_at': now.isoformat(),
        }
        print(json.dumps(status, indent=2))
        return 0 if status['database_fresh'] else 1

    fetch = _freshclam_fetch(args.freshclam_bin, database_dir, config)
    run = run_update(
        fetch, lambda: _reload(args.clamd_host, args.clamd_port),
        config=config, version=_version(args.clamd_host, args.clamd_port))
    version_after = _version(args.clamd_host, args.clamd_port)
    status = {**run.as_dict(), 'database_fresh_after': bool(version_after) and scanner_database_fresh(version_after, datetime.now(timezone.utc))}
    status_file = Path(args.status_file) if args.status_file else ROOT / 'artifacts' / 'scanner-update-status.json'
    status_file.parent.mkdir(parents=True, exist_ok=True)
    status_file.write_text(json.dumps(status, indent=2) + '\n')
    print(json.dumps(status, indent=2))
    print('Status written to ' + str(status_file), flush=True)
    return 0 if run.status in ('updated', 'up_to_date') else 1


if __name__ == '__main__':
    raise SystemExit(main())
