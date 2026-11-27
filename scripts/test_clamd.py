#!/usr/bin/env python3
"""Qualify the actual scanner protocol using an isolated, pinned ClamAV daemon.

Uses baked official signatures, no updater and no production accounts. This is
not freshness/update, production quarantine, or provider-ingress acceptance.
"""
import argparse
import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/bridge'))
from fastapi import HTTPException
from priyo_bridge.attachments import MAX_DOWNLOAD_BYTES, scan

IMAGE = 'clamav/clamav@sha256:64e30c0bf976198024deb3dc6d5cfe2485fb969c0f73549ba0fdb364b9469614'
# Standard harmless antivirus test pattern, held only in memory.
EICAR = b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'
CONFIG = '''DatabaseDirectory /var/lib/clamav
TemporaryDirectory /tmp
TCPSocket 3310
TCPAddr 0.0.0.0
Foreground yes
MaxThreads 2
MaxQueue 8
ReadTimeout 30
CommandReadTimeout 5
StreamMaxLength 25M
MaxFileSize 25M
MaxScanSize 100M
MaxRecursion 16
MaxFiles 1000
AlertExceedsMax yes
ConcurrentDatabaseReload no
'''


def probe(port, command=b'zPING\0'):
    with socket.create_connection(('127.0.0.1', port), timeout=2) as client:
        client.sendall(command)
        reply = bytearray()
        while len(reply) < 1024:
            part = client.recv(1)
            if not part or part == b'\0':
                break
            reply.extend(part)
        return reply.decode()


def expect_block(request, data, codes):
    try:
        scan(request, data)
    except HTTPException as error:
        assert error.status_code in codes, error.status_code
    else:
        raise AssertionError('Scanner released a blocked or unconfirmed sample.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-native', action='store_true', help='Also run disposable Zammad attachment qualification against this real daemon.')
    args = parser.parse_args()
    name = 'priyo-clamd-test-' + secrets.token_hex(5)
    started = False
    try:
        with tempfile.TemporaryDirectory(prefix=name + '-') as temp:
            conf = Path(temp) / 'clamd.conf'
            Path(temp).chmod(0o755)
            conf.write_text(CONFIG)
            conf.chmod(0o444)
            subprocess.run(['docker', 'run', '--detach', '--name', name, '--user', 'clamav', '--env', 'TZ=UTC', '--memory', '3g', '--memory-swap', '4g', '--read-only', '--tmpfs', '/tmp:rw,noexec,nosuid,size=128m,mode=1777', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true', '--publish', '127.0.0.1::3310', '--volume', str(conf) + ':/qualify.conf:ro', '--entrypoint', 'clamd', IMAGE, '--foreground=true', '--config-file=/qualify.conf'], check=True, capture_output=True)
            started = True
            info = json.loads(subprocess.check_output(['docker', 'inspect', name]))[0]
            port = int(info['NetworkSettings']['Ports']['3310/tcp'][0]['HostPort'])
            print('Started isolated scanner ' + name + '; loading baked official signatures…', flush=True)
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                try:
                    if probe(port) == 'PONG':
                        break
                except OSError:
                    pass
                state = json.loads(subprocess.check_output(['docker', 'inspect', name]))[0]['State']
                if not state['Running']:
                    raise RuntimeError('Scanner exited during initialization; OOM=' + str(state['OOMKilled']))
                time.sleep(1)
            else:
                raise RuntimeError('Scanner did not become ready within 180 seconds.')
            print('Actual daemon: ' + probe(port, b'zVERSION\0'), flush=True)
            request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(clamd_host='127.0.0.1', clamd_port=port))))
            scan(request, b'Priyo CX clean synthetic attachment.\n')
            expect_block(request, EICAR, {422})
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
                bundle.writestr('harmless-antivirus-test.txt', EICAR)
            expect_block(request, archive.getvalue(), {422})
            expect_block(request, b'a' * (MAX_DOWNLOAD_BYTES + 1), {422, 424})
            print('PASS: actual clamd clean bytes, EICAR detection, nested ZIP detection and stream-limit fail-closed.', flush=True)
            if args.with_native:
                env = {**os.environ, 'PRIYO_TEST_CLAMD_HOST': '127.0.0.1', 'PRIYO_TEST_CLAMD_PORT': str(port)}
                subprocess.run([sys.executable, str(ROOT / 'scripts/test_native.py')], cwd=ROOT, env=env, check=True, timeout=900)
            subprocess.run(['docker', 'stop', '--time', '5', name], check=True, capture_output=True)
            expect_block(request, b'clean but scanner unavailable', {424})
            print('PASS: stopped real daemon blocks release. No production scanner/update/quarantine acceptance implied.', flush=True)
    finally:
        if started:
            result = subprocess.run(['docker', 'rm', '--force', '--volumes', name], capture_output=True)
            if result.returncode:
                raise RuntimeError('Scanner cleanup failed for ' + name)
            print('Removed only ' + name + '.', flush=True)


if __name__ == '__main__':
    main()
