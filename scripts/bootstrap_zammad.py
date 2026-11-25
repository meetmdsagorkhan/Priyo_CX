#!/usr/bin/env python3
"""Idempotent initial configuration through Zammad's API; dry-run by default."""
import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ApiError(RuntimeError):
    pass


class Client:
    def __init__(self, base_url, token):
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
            raise ValueError('Use a hostname URL without credentials, path, query or fragment.')
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost')):
            raise ValueError('HTTPS is required except for loopback development.')
        self.base_url = base_url.rstrip('/')
        self.token = token
        # A redirect must never send a privileged Authorization header to a new origin.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *_args, **_kwargs):
                return None
        self.opener = urllib.request.build_opener(NoRedirect)

    def request(self, method, path, data=None):
        if not path.startswith('/api/v1/') or '..' in path:
            raise ValueError('Only native API paths are allowed.')
        raw = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(self.base_url + path, data=raw, method=method, headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json', 'Accept': 'application/json'})
        try:
            with self.opener.open(req, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Provider errors can contain configuration data. Do not echo the response.
            raise ApiError(f'Zammad returned HTTP {error.code} for {method} {path.split("?")[0]}. Verify token scopes and server version.') from None
        except urllib.error.URLError:
            raise ApiError('Could not reach Zammad securely. Verify DNS, certificate and service health.') from None

    def all(self, resource):
        result = []
        for page in range(1, 10001):
            rows = self.request('GET', f'/api/v1/{resource}?page={page}&per_page=100')
            if not isinstance(rows, list):
                raise ApiError(f'Unexpected {resource} API response.')
            result.extend(rows)
            if len(rows) < 100:
                return result
        raise ApiError('Pagination exceeded its safety bound.')


def configure(client, config, secret, apply=False, organization=None):
    changes = []
    native_settings = client.request('GET', '/api/v1/settings')
    by_name = {row['name']: row for row in native_settings}
    desired = {'product_name': config['product_name']}
    if organization:
        desired['organization'] = organization
    for name, value in desired.items():
        if name not in by_name:
            raise ApiError(f'Required setting {name} is not visible. Check the version and admin scopes.')
        item = by_name[name]
        current = item.get('state_current', {}).get('value', item.get('state'))
        if current != value:
            changes.append({'action': 'update_setting', 'name': name})
            if apply:
                client.request('PUT', f'/api/v1/settings/{item["id"]}', {'state_current': {'value': value}})
    groups = {group['name']: group for group in client.all('groups')}
    for group in config['groups']:
        if group['name'] not in groups:
            changes.append({'action': 'create_group', 'name': group['name']})
            if apply:
                client.request('POST', '/api/v1/groups', {**group, 'active': True})
    webhooks = {row['name']: row for row in client.all('webhooks')}
    existing = webhooks.get(config['webhook_name'])
    changes.append({'action': 'configure_signed_metadata_webhook', 'name': config['webhook_name']})
    # Zammad requires valid JSON before interpolation. Quoted integer placeholders
    # are emitted as JSON numbers by its native parser; as_json preserves UTC precision.
    custom_payload = json.dumps({"ticket": {"id": "#{ticket.id}", "updated_at": "#{ticket.updated_at.as_json}", "state_id": "#{ticket.state_id}", "group_id": "#{ticket.group_id}", "owner_id": "#{ticket.owner_id}"}})
    data = {'name': config['webhook_name'], 'endpoint': config['webhook_endpoint'], 'http_method': 'post', 'signature_token': secret, 'customized_payload': True, 'custom_payload': custom_payload, 'active': True, 'note': 'Priyo CX metadata ingress. No message bodies or customer contact data.'}
    webhook_id = existing['id'] if existing else None
    if apply:
        saved = client.request('PUT' if existing else 'POST', f'/api/v1/webhooks/{webhook_id}' if existing else '/api/v1/webhooks', data)
        webhook_id = saved['id']
    triggers = {row['name']: row for row in client.all('triggers')}
    for event in ('create', 'update'):
        name = f'Priyo CX - ticket {event} metadata'
        changes.append({'action': 'configure_trigger', 'name': name})
        if apply:
            existing = triggers.get(name)
            data = {'name': name, 'condition': {'ticket.action': {'operator': 'is', 'value': event}}, 'perform': {'notification.webhook': {'webhook_id': [webhook_id]}}, 'activator': 'action', 'execution_condition_mode': 'always', 'active': True, 'note': 'Send minimal case metadata to the durable Priyo CX event inbox.'}
            client.request('PUT' if existing else 'POST', f'/api/v1/triggers/{existing["id"]}' if existing else '/api/v1/triggers', data)
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--organization')
    parser.add_argument('--apply', action='store_true', help='Apply changes; otherwise perform read-only discovery and print the plan.')
    args = parser.parse_args()
    token = os.environ.get('ZAMMAD_API_TOKEN') or getpass.getpass('Zammad administrator API token: ')
    env_file = ROOT / '.env'
    if not env_file.exists():
        raise ApiError('Initialize deployment configuration first with scripts/priyo init.')
    values = dict(line.split('=', 1) for line in env_file.read_text().splitlines() if '=' in line and not line.startswith('#'))
    secret = values.get('BRIDGE_WEBHOOK_SECRET', '')
    if len(secret) < 32 or 'GENERATE_' in secret:
        raise ApiError('A generated webhook secret is required.')
    changes = configure(Client(args.url, token), json.loads((ROOT / 'config/bootstrap.json').read_text()), secret, args.apply, args.organization)
    print(json.dumps({'applied': args.apply, 'changes': changes, 'note': 'Verify group permissions, webhook delivery and worker processing before commercial use.'}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ApiError, ValueError) as error:
        raise SystemExit(str(error))
