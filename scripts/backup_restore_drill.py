#!/usr/bin/env python3
"""Backup + restore drill for a local SQLite helpdesk database.

Proves the round trip locally: copy the database with SQLite's online
backup API, restore the copy into a throwaway file, and compare the
row count of every table. Prints one JSON line; exit 1 on mismatch.

Production PostgreSQL backups use scripts/backup_local_core.sh
(pg_dump + sha256, see docs/UPGRADE-RESTORE-REHEARSAL.md); this drill
is the same proof for local/dev databases and CI fixtures.

Usage: python3 scripts/backup_restore_drill.py path/to/db.sqlite3
"""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path


def table_counts(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as db:
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {name: db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in tables}


def drill(source_path):
    source = Path(source_path)
    if not source.is_file():
        raise SystemExit(f'No database file at {source}')
    before = table_counts(source)
    with tempfile.TemporaryDirectory(prefix='priyo-restore-drill-') as tmp:
        backup = Path(tmp) / 'backup.sqlite3'
        restored = Path(tmp) / 'restored.sqlite3'
        with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as src, sqlite3.connect(backup) as dst:
            src.backup(dst)
        with sqlite3.connect(f'file:{backup}?mode=ro', uri=True) as src, sqlite3.connect(restored) as dst:
            src.backup(dst)
        after = table_counts(restored)
        integrity = sqlite3.connect(f'file:{restored}?mode=ro', uri=True).execute(
            'PRAGMA integrity_check').fetchone()[0]
    return {'source': str(source), 'tables': len(before), 'rows': sum(before.values()),
            'counts_match': before == after, 'integrity': integrity,
            'per_table': before}


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    result = drill(sys.argv[1])
    print(json.dumps(result))
    raise SystemExit(0 if result['counts_match'] and result['integrity'] == 'ok' else 1)
