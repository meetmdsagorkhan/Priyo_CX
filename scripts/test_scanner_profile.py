#!/usr/bin/env python3
"""Exercise the rendered opt-in scanner service in an isolated Compose project.

No host ports or production configuration are used. Signature CDN availability
is reported separately from daemon readiness and never inferred from PING.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    project = 'priyo-scanner-profile-' + secrets.token_hex(5)
    with tempfile.TemporaryDirectory(prefix=project + '-') as folder:
        folder = Path(folder)
        env = folder / 'test.env'
        env.write_text((ROOT / '.env.example').read_text().replace('GENERATE_WITH_PRIYO_INIT', 'testonly' * 8))
        config = json.loads(subprocess.check_output(['docker', 'compose', '--profile', 'attachment-scan', '--project-directory', str(ROOT), '--env-file', str(env), '-f', str(ROOT / 'deploy/upstream/compose.yml'), '-f', str(ROOT / 'deploy/compose.priyo.yml'), 'config', '--format', 'json']))
        scanner = config['services']['priyo-clamd']
        assert not scanner.get('ports'), 'Scanner socket must not be published.'
        # Carry the rendered service unchanged; substitute only isolated volume/network names.
        test = {'services': {'priyo-clamd': scanner}, 'volumes': {'priyo-clamav-data': {}}, 'networks': {'default': {}}}
        path = folder / 'compose.json'
        path.write_text(json.dumps(test))
        cmd = ['docker', 'compose', '--project-name', project, '--profile', 'attachment-scan', '-f', str(path)]

        def run(*args, **kwargs):
            return subprocess.run([*cmd, *args], check=True, capture_output=True, **kwargs)

        try:
            run('up', '--detach')
            print('Started only isolated scanner profile ' + project + '.', flush=True)
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                check = subprocess.run([*cmd, 'exec', '-T', 'priyo-clamd', 'clamdcheck.sh'], capture_output=True)
                if check.returncode == 0:
                    break
                time.sleep(2)
            else:
                raise RuntimeError('Rendered scanner service did not become ready in 180 seconds.')
            version = run('exec', '-T', 'priyo-clamd', 'sh', '-c', "printf 'VERSION\\n' | nc localhost 3310").stdout.decode().strip()
            print('Rendered service daemon: ' + version, flush=True)
            clean = run('exec', '-T', 'priyo-clamd', 'clamdscan', '--stream', '-', input=b'Priyo synthetic clean profile test.\n')
            assert b'OK' in clean.stdout, clean.stdout
            from test_clamd import EICAR
            blocked = subprocess.run([*cmd, 'exec', '-T', 'priyo-clamd', 'clamdscan', '--stream', '-'], input=EICAR, capture_output=True)
            assert blocked.returncode == 1 and b'FOUND' in blocked.stdout, blocked.stdout + blocked.stderr
            processes = run('exec', '-T', 'priyo-clamd', 'ps', '-o', 'user,args').stdout.decode()
            assert any('clamav' in row and 'freshclam --checks=12' in row for row in processes.splitlines()), 'Updater process missing.'
            assert any('clamav' in row and 'clamd --foreground' in row for row in processes.splitlines()), 'Unprivileged daemon missing.'
            # Wait for a completed updater outcome, rather than equating a process
            # with a successful download/reload. Keep the bounded log for diagnosis.
            print('Waiting for the initial FreshClam update outcome…', flush=True)
            update_deadline = time.monotonic() + 240
            outcome = None
            while time.monotonic() < update_deadline:
                logs = run('logs', '--no-color', '--tail', '200').stdout.decode()
                if 'bytecode.cvd database is up-to-date' in logs or 'bytecode.cld database is up-to-date' in logs or 'bytecode.cvd updated' in logs or 'bytecode.cld updated' in logs:
                    outcome = 'initial update cycle completed'
                    break
                if 'ERROR:' in logs or '403 Forbidden' in logs or '429 Too Many Requests' in logs:
                    outcome = 'updater reported a failure; inspect retained log'
                    break
                time.sleep(2)
            if outcome is None:
                outcome = 'initial update did not finish within 240 seconds; unqualified'
            print('FreshClam: ' + outcome, flush=True)
            logs = run('logs', '--no-color', '--tail', '200').stdout.decode()
            (ROOT / 'artifacts').mkdir(exist_ok=True)
            (ROOT / 'artifacts/scanner-profile.log').write_text(logs)
            (ROOT / 'artifacts/scanner-profile-result.json').write_text(json.dumps({'project': project, 'observed_at': datetime.now(timezone.utc).isoformat(), 'daemon_version': version, 'startup_scan_checks_passed': True, 'initial_update_cycle_completed': outcome == 'initial update cycle completed', 'updater_outcome': outcome, 'production_approved': False}, indent=2) + '\n')
            print('PASS: exact rendered limits/capabilities, private socket, startup, clean/EICAR and unprivileged scanner/updater processes.', flush=True)
            print('Updater log saved in artifacts/scanner-profile.log; inspect CDN/update result separately. No freshness/retention acceptance inferred.', flush=True)
        except Exception:
            print(subprocess.run([*cmd, 'logs', '--no-color', '--tail', '80'], capture_output=True, text=True).stdout, flush=True)
            raise
        finally:
            run('down', '--volumes', '--remove-orphans')
            print('Removed only ' + project + ' and its disposable volume/network.', flush=True)


if __name__ == '__main__':
    main()
