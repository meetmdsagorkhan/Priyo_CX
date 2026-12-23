#!/usr/bin/env python3
"""Verify a Priyo Helpdesk backup written by scripts/backup_local_core.sh: the .dump file matches its .sha256 file.

    scripts/verify_backup.py ~/backups/priyo_cx-nightly/priyo_bridge-<UTC time>.dump

A matching checksum proves the file is intact, not that it restores: rehearse a restore as described in
docs/UPGRADE-RESTORE-REHEARSAL.md.
"""
import argparse
import hashlib
from pathlib import Path

parser = argparse.ArgumentParser(description='Verify a backup file against its .sha256 file. This is not a restore rehearsal.')
parser.add_argument('dump', type=Path)
args = parser.parse_args()
dump = args.dump.resolve()
checksum_file = dump.with_name(dump.name + '.sha256')
if not dump.is_file():
    raise SystemExit(f'{dump} does not exist.')
if not checksum_file.is_file():
    raise SystemExit(f'{checksum_file} is missing.')
expected = checksum_file.read_text().split()[0]
digest = hashlib.sha256()
with dump.open('rb') as handle:
    for block in iter(lambda: handle.read(1 << 20), b''):
        digest.update(block)
if digest.hexdigest() != expected:
    raise SystemExit(f'Checksum mismatch for {dump.name}: the file is damaged.')
print(f'{dump.name}: checksum matches ({dump.stat().st_size} bytes). A restore still needs a rehearsal.')
