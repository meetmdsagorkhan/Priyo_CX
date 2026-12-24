#!/usr/bin/env python3
"""Run the bridge on the lightweight core locally, with no Zammad (development only).

    .venv/bin/python scripts/run_local_core.py [--data /path/to/folder] [--admin you@priyo.com]
    then open http://127.0.0.1:8200/priyo/workspace/  (serves apps/workspace/dist; run `npm --prefix apps/workspace run build` first)

Uses a SQLite database in --data (default: a new temporary folder, gone
after the process stops), migrates it, creates the administrator and
prints a one-time link to choose its password. The bridge listens on
127.0.0.1:8200 and serves both the API (/priyo/cx) and the built workspace (/priyo/workspace).
Synthetic local data only; never point this at a production database.
"""
import argparse
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/bridge'))

import uvicorn  # noqa: E402

from priyo_bridge.api import create_app  # noqa: E402
from priyo_bridge.core.admin import create_admin  # noqa: E402
from priyo_bridge.db import connect  # noqa: E402
from priyo_bridge.migrate import migrate  # noqa: E402
from priyo_bridge.settings import Settings  # noqa: E402



def _sample(app, sessions, admin_id):
    """Synthetic data through the same calls the bridge makes, signed in as the administrator."""
    import httpx
    from priyo_bridge.core.sessions import COOKIE, create_session
    from priyo_bridge.core.transport import local_transport
    app.state.sessions = sessions
    with sessions() as db:
        token = create_session(db, admin_id, mfa_verified=False)
        db.commit()
    with httpx.Client(base_url='http://core.invalid', transport=local_transport(app), headers={'Cookie': f'{COOKIE}={token}'}) as native:
        people = [('Amina', 'Begum', 'amina@example.invalid'), ('Nabil', 'Hassan', 'nabil@example.invalid')]
        ids = [native.post('/api/v1/users', json={'firstname': f, 'lastname': l, 'email': e}).json()['id'] for f, l, e in people]
        samples = [(ids[0], 'Payment not received', 'customer', 'I sent 5,000 BDT yesterday and it has not arrived.', 3),
                   (ids[1], 'Cannot sign in to the app', 'customer', 'The app says my code is wrong.', 2),
                   (ids[0], 'Card delivery address change', 'note', 'Customer called; wants the card sent to the Dhanmondi branch.', 1)]
        for customer, title, kind, body, priority in samples:
            article = {'type': 'web', 'sender': 'Customer', 'internal': False, 'body': body} if kind == 'customer' else {'type': 'note', 'internal': True, 'body': body}
            native.post('/api/v1/tickets', json={'title': title, 'group_id': 1, 'customer_id': customer, 'priority_id': priority, 'article': article})
    print('Sample data: 2 customers, 3 tickets (synthetic).')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', help='folder for core.db (kept between runs)')
    parser.add_argument('--admin', default='admin@priyo.example', help='administrator email to create')
    parser.add_argument('--port', type=int, default=8200)
    parser.add_argument('--sample', action='store_true', help='add a synthetic customer and tickets (example.invalid addresses)')
    parser.add_argument('--clamd-host', default=os.environ.get('BRIDGE_CLAMD_HOST', ''),
                        help='ClamAV scanner host for attachments (default: BRIDGE_CLAMD_HOST; empty = uploads unavailable, fail-closed)')
    parser.add_argument('--clamd-port', type=int, default=int(os.environ.get('BRIDGE_CLAMD_PORT', '3310')),
                        help='ClamAV scanner port (default 3310)')
    args = parser.parse_args()
    origin = f'http://127.0.0.1:{args.port}'
    folder = Path(args.data) if args.data else Path(tempfile.mkdtemp(prefix='priyo-core-'))
    folder.mkdir(parents=True, exist_ok=True)
    key_file = folder / 'core-secret.key'
    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(48))
        key_file.chmod(0o600)
    config = Settings(database_url=f'sqlite:///{folder}/core.db', webhook_secret=secrets.token_hex(32),
                      operator_token=secrets.token_hex(32), public_origin=origin, core_backend='local',
                      clamd_host=args.clamd_host, clamd_port=args.clamd_port,
                      core_secret_key=key_file.read_text().strip())
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    with sessions() as db:
        user, token = create_admin(db, args.admin, 'Priyo Admin', agent=True, public_origin=origin)
        db.commit()
    print(f'Local core data: {folder}')
    print('Attachments: malware scanner at %s:%d.' % (args.clamd_host, args.clamd_port) if args.clamd_host
          else 'Attachments: unavailable locally (no scanner). Start clamd and pass --clamd-host to enable uploads; files are never accepted unscanned.')
    print(f'Choose the password for {user.email}: {origin}/priyo/workspace/#reset={token}', flush=True)
    app = create_app(config, engine, sessions)
    if args.sample:
        _sample(app, sessions, user.id)
    dist = ROOT / 'apps/workspace/dist'
    if dist.is_dir():
        from fastapi.staticfiles import StaticFiles
        app.mount('/workspace', StaticFiles(directory=dist, html=True), name='built-workspace')
    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='warning')


if __name__ == '__main__':
    main()
