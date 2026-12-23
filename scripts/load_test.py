#!/usr/bin/env python3
"""Concurrent-agent load test for the bridge, against the synthetic preview helpdesk. Local only.

Runs the real bridge app (real FastAPI threadpool, real database pool, real request path) on 127.0.0.1 and drives it
with N simulated agents. Each agent repeatedly opens the ticket desk and then a ticket, with the same requests the
workspace sends, plus the background polling (presence, notifications). The helpdesk behind it is the preview's
in-process fake, slowed to behave like a small Zammad: every call takes --native-ms and only --native-slots run at
once (two Rails workers). Every native call is counted, so the output shows how much work each agent action costs
the helpdesk, not only how long it takes.

    .venv/bin/python scripts/load_test.py --agents 15 --seconds 60

Synthetic data only. It never talks to a real helpdesk.
"""
import argparse
import asyncio
import collections
import random
import secrets
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/bridge'))

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from priyo_bridge.api import create_app  # noqa: E402
from priyo_bridge.db import connect  # noqa: E402
from priyo_bridge.migrate import migrate  # noqa: E402
from priyo_bridge.preview import PREVIEW_AGENT_COOKIE, PREVIEW_COOKIE_NAME, dispatch_preview_native, scan_sample, seed  # noqa: E402
from priyo_bridge.settings import Settings  # noqa: E402

PORT = 8190
ORIGIN = 'http://127.0.0.1:5173'
DESK = ['/cx/status', '/cx/me', '/cx/groups', '/cx/hq/preferences', '/cx/hq/notifications/centre',
        '/cx/desk/notifications', '/cx/desk/views', '/cx/desk/saved-filters', '/cx/desk/options',
        '/cx/desk/tickets?view=open&q=&page=1&sort=updated&sort_dir=desc']
TICKET_IDS = [101, 102, 103, 104]


class SlowHelpdesk(httpx.BaseTransport):
    """The preview fake behind a fixed number of slots, each call taking a fixed time; counts calls by path."""

    def __init__(self, slots, seconds):
        self.slots = threading.BoundedSemaphore(slots)
        self.seconds = seconds
        self.calls = collections.Counter()
        self.lock = threading.Lock()

    def handle_request(self, request):
        path = request.url.path.lstrip('/')
        kind = 'roles' if path.startswith('api/v1/roles/') else path.split('?')[0]
        with self.lock:
            self.calls[kind] += 1
        # Every simulated agent has its own session cookie; the fake knows one sample agent.
        cookies = {PREVIEW_COOKIE_NAME: PREVIEW_AGENT_COOKIE}
        body = None
        if request.content:
            import json
            try:
                body = json.loads(request.content)
            except ValueError:
                body = None
        with self.slots:
            time.sleep(self.seconds)
            result = dispatch_preview_native(request.method, path, dict(request.url.params), cookies, body)
        if result.raw_body is not None:
            return httpx.Response(result.status, content=result.raw_body, headers=result.headers or {})
        return httpx.Response(result.status, json=result.json_body, headers=result.headers or {})

    def close(self):
        pass


def start_bridge(native):
    folder = tempfile.mkdtemp(prefix='priyo-load-')
    config = Settings(database_url='sqlite:///' + folder + '/load.db', webhook_secret=secrets.token_hex(32),
                      operator_token=secrets.token_hex(32), zammad_url='http://helpdesk.invalid',
                      public_origin=ORIGIN, preview=True)
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    seed(sessions)
    app = create_app(config, engine, sessions)
    app.state.attachment_scanner = scan_sample
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=PORT, log_level='warning', access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            # Startup installs the preview's own fake helpdesk; replace it with the slowed, counting one.
            app.state.native_transport = native
            return server
        time.sleep(0.05)
    raise RuntimeError('bridge did not start')


async def agent(number, deadline, think, timings, errors):
    cookie = f'{PREVIEW_COOKIE_NAME}={PREVIEW_AGENT_COOKIE}; agent_session=load-{number}-{secrets.token_hex(8)}'
    headers = {'Cookie': cookie, 'Origin': ORIGIN}
    write = {**headers, 'X-Priyo-Request': '1', 'Content-Type': 'application/json'}
    async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{PORT}', timeout=60) as client:
        async def call(method, path, label):
            started = time.perf_counter()
            try:
                if method == 'GET':
                    response = await client.get(path, headers=headers)
                else:
                    response = await client.request(method, path, headers=write, json={})
                if response.status_code >= 500 or response.status_code == 429:
                    errors[f'{label} {response.status_code}'] += 1
            except httpx.HTTPError as exc:
                errors[f'{label} {type(exc).__name__}'] += 1
            timings[label].append(time.perf_counter() - started)

        last_beat = 0.0
        while time.monotonic() < deadline:
            started = time.perf_counter()
            await asyncio.gather(*(call('GET', path, 'desk request') for path in DESK))
            timings['open desk'].append(time.perf_counter() - started)
            ticket = random.choice(TICKET_IDS)
            started = time.perf_counter()
            await asyncio.gather(
                call('GET', f'/cx/desk/tickets/{ticket}', 'ticket request'),
                call('GET', f'/cx/desk/tickets/{ticket}/sla', 'ticket request'),
                call('POST', f'/cx/desk/tickets/{ticket}/read', 'ticket request'),
                call('GET', f'/cx/desk/tickets/{ticket}/followers', 'ticket request'),
                call('GET', f'/cx/desk/tickets/{ticket}/resolutions', 'ticket request'),
                call('GET', f'/cx/desk/tickets/{ticket}/presence', 'ticket request'))
            timings['open ticket'].append(time.perf_counter() - started)
            if time.monotonic() - last_beat > 30:
                await call('POST', f'/cx/desk/tickets/{ticket}/presence', 'presence beat')
                await call('GET', '/cx/hq/notifications/centre', 'notification poll')
                last_beat = time.monotonic()
            await asyncio.sleep(random.uniform(*think))


def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


async def run(args, native):
    timings, errors = collections.defaultdict(list), collections.Counter()
    deadline = time.monotonic() + args.seconds
    await asyncio.gather(*(agent(n, deadline, (args.think_min, args.think_max), timings, errors)
                           for n in range(args.agents)))
    return timings, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--agents', type=int, default=15)
    parser.add_argument('--seconds', type=int, default=60)
    parser.add_argument('--think-min', type=float, default=1.0, help='Shortest pause between agent actions (s).')
    parser.add_argument('--think-max', type=float, default=4.0, help='Longest pause between agent actions (s).')
    parser.add_argument('--native-slots', type=int, default=4, help='Helpdesk calls served at once.')
    parser.add_argument('--native-ms', type=float, default=40, help='Time each helpdesk call takes.')
    args = parser.parse_args()
    native = SlowHelpdesk(args.native_slots, args.native_ms / 1000)
    server = start_bridge(native)
    started = time.monotonic()
    timings, errors = asyncio.run(run(args, native))
    elapsed = time.monotonic() - started
    server.should_exit = True
    requests = sum(len(timings[k]) for k in ('desk request', 'ticket request', 'presence beat', 'notification poll'))
    native_total = sum(native.calls.values())
    print(f'{args.agents} agents, {elapsed:.0f}s, helpdesk {args.native_slots} slots x {args.native_ms:.0f}ms')
    print(f'bridge requests: {requests} ({requests / elapsed:.1f}/s)   helpdesk calls: {native_total} '
          f'({native_total / max(requests, 1):.2f} per bridge request)')
    for label in ('open desk', 'open ticket', 'desk request', 'ticket request'):
        values = timings[label]
        if values:
            print(f'  {label:15} n={len(values):5}  p50={statistics.median(values) * 1000:7.0f}ms  '
                  f'p95={percentile(values, .95) * 1000:7.0f}ms  max={max(values) * 1000:7.0f}ms')
    print('  helpdesk calls by path: ' + ', '.join(f'{k}={v}' for k, v in native.calls.most_common(6)))
    print('  errors: ' + (', '.join(f'{k}={v}' for k, v in errors.most_common()) or 'none'))


if __name__ == '__main__':
    main()
