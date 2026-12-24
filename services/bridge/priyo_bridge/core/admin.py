"""Server-side account commands for the local core.

There is no public page that creates the first administrator. On the
server, an operator runs:

    python -m priyo_bridge.core.admin create-admin --email admin@example.com --name "Ada Admin" [--agent]
    python -m priyo_bridge.core.admin invite --email someone@priyo.com      # new set-password link
    python -m priyo_bridge.core.admin service-token --email sla-bot@priyo.com --name "SLA sweep"
    python -m priyo_bridge.core.admin unlock --email someone@priyo.com

No password is ever typed on the command line or printed. create-admin
and invite print a one-time link (valid 48 hours) to choose the password;
the same link is also queued as an email for when mail is set up.
service-token prints the token once; only its hash is stored.
"""
import argparse
import sys

from sqlalchemy import select

from ..db import connect
from ..migrate import REVISION
from ..settings import settings
from .auth import issue_reset
from .models import CoreApiToken, CoreCredential, CoreGroup, CoreGroupMember, CoreUser, CoreUserRole
from .reference import ROLE_ADMIN, ROLE_AGENT
from .security import new_token, token_hash


def _user(db, email):
    return db.scalar(select(CoreUser).where(CoreUser.email == email.strip().casefold()))


def create_admin(db, email, name, *, agent, public_origin):
    email = email.strip().casefold()
    if '@' not in email:
        raise SystemExit('Give a valid email address.')
    user = _user(db, email)
    if user is None:
        first, _, last = name.strip().partition(' ')
        user = CoreUser(email=email, firstname=first, lastname=last, extra={})
        db.add(user)
        db.flush()
    roles = {ROLE_ADMIN} | ({ROLE_AGENT} if agent else set())
    have = set(db.scalars(select(CoreUserRole.role_id).where(CoreUserRole.user_id == user.id)))
    for role_id in roles - have:
        db.add(CoreUserRole(user_id=user.id, role_id=role_id))
    if agent:
        for group_id in db.scalars(select(CoreGroup.id)):
            if db.get(CoreGroupMember, (group_id, user.id)) is None:
                db.add(CoreGroupMember(group_id=group_id, user_id=user.id, access='full'))
    user.active = True
    return user, issue_reset(db, user, public_origin, purpose='invite')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m priyo_bridge.core.admin')
    commands = parser.add_subparsers(dest='command', required=True)
    admin = commands.add_parser('create-admin', help='create or promote an administrator and print a set-password link')
    admin.add_argument('--email', required=True)
    admin.add_argument('--name', default='')
    admin.add_argument('--agent', action='store_true', help='also make them an agent in every department')
    invite = commands.add_parser('invite', help='print a new one-time set-password link for an existing account')
    invite.add_argument('--email', required=True)
    service = commands.add_parser('service-token', help='print a new API token for a service account')
    service.add_argument('--email', required=True)
    service.add_argument('--name', required=True)
    unlock = commands.add_parser('unlock', help='clear a sign-in lock after too many wrong passwords')
    unlock.add_argument('--email', required=True)
    args = parser.parse_args(argv)

    config = settings()
    engine, sessions = connect(config.database_url.get_secret_value())
    from ..db import SchemaRevision
    with sessions() as db:
        if list(db.scalars(select(SchemaRevision.version))) != [REVISION]:
            raise SystemExit('Run the database migration first (python -m priyo_bridge.migrate).')
        if args.command == 'create-admin':
            user, token = create_admin(db, args.email, args.name, agent=args.agent, public_origin=config.public_origin)
            db.commit()
            print(f'Administrator {user.email} (id {user.id}) is ready.')
            print(f'Open this link within 48 hours to choose the password (works once):\n{config.public_origin}/priyo/workspace/#reset={token}')
            return 0
        user = _user(db, args.email)
        if user is None:
            raise SystemExit('No account with that email address.')
        if args.command == 'invite':
            token = issue_reset(db, user, config.public_origin, purpose='invite')
            db.commit()
            print(f'Set-password link for {user.email} (48 hours, once):\n{config.public_origin}/priyo/workspace/#reset={token}')
        elif args.command == 'service-token':
            token = new_token()
            db.add(CoreApiToken(token_hash=token_hash(token), user_id=user.id, name=args.name[:100], scopes=['read', 'write', 'admin']))
            db.commit()
            print('Store this token now as BRIDGE_SERVICE_API_TOKEN; it is not shown again:')
            print(token)
        elif args.command == 'unlock':
            credential = db.get(CoreCredential, user.id)
            if credential is not None:
                credential.failed_logins, credential.locked_until = 0, None
                db.commit()
            print(f'{user.email} can sign in again.')
    engine.dispose()
    return 0


if __name__ == '__main__':
    sys.exit(main())
