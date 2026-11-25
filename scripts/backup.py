#!/usr/bin/env python3
"""Create an offline-verifiable backup bundle; copy it to encrypted off-host storage."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

loader = importlib.machinery.SourceFileLoader('priyo_ops', str(Path(__file__).with_name('priyo')))
spec = importlib.util.spec_from_loader(loader.name, loader)
ops = importlib.util.module_from_spec(spec)
loader.exec_module(ops)


def main():
    ops.read_env()
    os.umask(0o077)
    folder = ops.ROOT / 'backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder.mkdir(parents=True, mode=0o700)
    try:
        ops.compose(['run', '--rm', '--env', 'BACKUP_ONCE=true', 'zammad-backup'])
        destination = folder / 'zammad'
        destination.mkdir()
        ops.compose(['cp', 'zammad-backup:/var/tmp/zammad/.', str(destination)])
        with (folder / 'priyo-bridge.sql').open('wb') as target:
            ops.compose(['exec', '-T', 'priyo-db', 'sh', '-c', 'PGPASSWORD="$ZAMMAD_DB_PASS" pg_dump --host=127.0.0.1 --username="$ZAMMAD_DB_USER" --dbname="$ZAMMAD_DB" --no-owner --no-acl'], stdout=target)
        # Configuration includes credentials; the enclosing directory is owner-only.
        shutil.copyfile(ops.ENV, folder / '.env')
        manifest = {}
        for path in folder.rglob('*'):
            if path.is_file():
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(chunk)
                manifest[str(path.relative_to(folder))] = {'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}
        (folder / 'manifest.json').write_text(json.dumps({'created_at': datetime.now(timezone.utc).isoformat(), 'files': manifest, 'restore_verified': False}, indent=2) + '\n')
        print(f'Backup bundle created: {folder}. Encrypt and copy off-host. Restore is not yet verified.')
    except Exception:
        (folder / 'INCOMPLETE').touch()
        raise


if __name__ == '__main__':
    main()
