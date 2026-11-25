#!/usr/bin/env python3
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description='Verify backup checksums. This is not a restore rehearsal.')
parser.add_argument('folder', type=Path)
args = parser.parse_args()
root = args.folder.resolve()
if (root / 'INCOMPLETE').exists():
    raise SystemExit('Backup did not complete.')
manifest = json.loads((root / 'manifest.json').read_text())
for name, expected in manifest['files'].items():
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise SystemExit(f'Invalid or missing file: {name}')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if path.stat().st_size != expected['bytes'] or digest.hexdigest() != expected['sha256']:
        raise SystemExit(f'Checksum mismatch: {name}')
print(f"Verified {len(manifest['files'])} file checksums. Recovery still requires a restore rehearsal.")
