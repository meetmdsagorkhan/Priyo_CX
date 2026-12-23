#!/usr/bin/env python3
"""Resolve public release image tags to immutable registry digests without pulling layers."""
import concurrent.futures
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGES = {'postgresql': 'postgres:17.12-alpine', 'caddy': 'caddy:2.10.2-alpine', 'python': 'python:3.13-slim', 'node': 'node:22-slim'}
ACCEPT = ', '.join(['application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json', 'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'])


def resolve(item):
    name, image = item
    repository, tag = image.rsplit(':', 1)
    if repository.startswith('ghcr.io/'):
        host, repository = repository.split('/', 1)
    else:
        host = 'registry-1.docker.io'
        repository = 'library/' + repository if '/' not in repository else repository
    url = f'https://{host}/v2/{repository}/manifests/{tag}'
    headers = {'Accept': ACCEPT}
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers, method='HEAD'), timeout=30)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
        auth = dict(re.findall(r'(\w+)="([^"]+)"', error.headers.get('WWW-Authenticate', '')))
        realm = urllib.parse.urlsplit(auth['realm'])
        allowed = {'registry-1.docker.io': 'auth.docker.io', 'ghcr.io': 'ghcr.io'}
        if realm.scheme != 'https' or realm.hostname != allowed[host]:
            raise RuntimeError('Unexpected registry authentication realm.')
        query = urllib.parse.urlencode({key: auth[key] for key in ('service', 'scope') if key in auth})
        with urllib.request.urlopen(auth['realm'] + '?' + query, timeout=30) as token_response:
            token = json.load(token_response)['token']
        headers['Authorization'] = 'Bearer ' + token
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers, method='HEAD'), timeout=30)
    with response:
        digest = response.headers['Docker-Content-Digest']
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
            raise RuntimeError('Registry did not return a valid digest.')
        return name, {'tag': image, 'digest': digest, 'locked': image + '@' + digest}


if __name__ == '__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        images = dict(pool.map(resolve, IMAGES.items()))
    # Only the images above are re-resolved; other entries (e.g. clamav, pinned in compose.priyo.yml) are kept.
    lock = ROOT / 'deploy/images.lock.json'
    previous = json.loads(lock.read_text()).get('images', {}) if lock.exists() else {}
    result = {'resolved_at': datetime.now(timezone.utc).isoformat(), 'images': {**previous, **images}}
    lock.write_text(json.dumps(result, indent=2) + '\n')
    print(f'Resolved {len(images)} public release manifests. No layers pulled; no services started.')
