"""E2E Test Harness: isolated DB, real Bridge ASGI app, personas, scanner & telemetry."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import socket
import struct
import threading
from typing import Any, Iterator

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from priyo_bridge.api import create_app
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings

from .fake_zammad import FakeZammadServer
from .ui_contracts import UIContractChecker

EICAR_TEST_SIGNATURE = b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'


def _clam_utc_stamp(now: datetime | None = None) -> str:
    dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    days = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
    months = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
    return f'{days[dt.weekday()]} {months[dt.month - 1]} {dt.day:2d} {dt.hour:02d}:{dt.minute:02d}:{dt.second:02d} {dt.year}'


class FakeAttachmentScanner:
    """Toggleable in-process scanner matching attachments.py hook contract."""

    def __init__(self, app: Any, config: Settings) -> None:
        self._app = app
        self._config = config
        self.mode: str = 'clean'
        self.signature: str = 'Eicar-Test-Signature'
        self.calls: int = 0

    def scan(self, content: bytes | bytearray) -> None:
        self.calls += 1
        raw = bytes(content)
        if self.mode == 'unavailable':
            raise HTTPException(424, 'Attachment scanning is unavailable. Try again once scanning is restored.')
        if self.mode == 'stale':
            raise HTTPException(424, 'Attachment scanner signatures are stale or unconfirmed. Contact your administrator.')
        if self.mode == 'infected':
            raise HTTPException(422, 'The file was blocked by malware scanning.')
        if EICAR_TEST_SIGNATURE in raw:
            raise HTTPException(422, 'The file was blocked by malware scanning.')

    def set_clean(self) -> None:
        self.mode = 'clean'
        self._config.clamd_host = ''
        self._app.state.attachment_scanner = self.scan

    def set_infected(self, signature: str = 'Eicar-Test-Signature') -> None:
        self.mode = 'infected'
        self.signature = signature
        self._app.state.attachment_scanner = self.scan

    def set_unavailable(self) -> None:
        self.mode = 'unavailable'
        self._app.state.attachment_scanner = self.scan

    def set_stale(self) -> None:
        self.mode = 'stale'
        self._app.state.attachment_scanner = self.scan

    def set_disabled(self) -> None:
        self.mode = 'disabled'
        self._config.clamd_host = ''
        self._app.state.attachment_scanner = None

    def reset(self) -> None:
        self.calls = 0
        self.set_clean()


class FakeClamdSocketServer:
    """Minimal TCP clamd daemon speaking zVERSION and zINSTREAM for real socket tests."""

    def __init__(self, mode: str = 'clean') -> None:
        self.mode = mode
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(('127.0.0.1', 0))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.port: int = int(self._sock.getsockname()[1])
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> 'FakeClamdSocketServer':
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                self._handle_conn(conn)

    def _handle_conn(self, conn: socket.socket) -> None:
        conn.settimeout(2.0)
        buf = bytearray()
        while b'\0' not in buf:
            chunk = conn.recv(1024)
            if not chunk:
                return
            buf.extend(chunk)
        cmd, rest = bytes(buf).split(b'\0', 1)

        if cmd == b'zVERSION':
            if self.mode == 'error':
                return
            if self.mode == 'stale':
                conn.sendall(b'ClamAV 1.4.0/1/Mon Jan  1 00:00:00 2020\0')
                return
            stamp = _clam_utc_stamp()
            conn.sendall(f'ClamAV 1.4.0/1/{stamp}\0'.encode('ascii'))
            return

        if cmd == b'zINSTREAM':
            if self.mode == 'error':
                return
            stream_buf = bytearray(rest)
            payload = bytearray()
            while True:
                while len(stream_buf) < 4:
                    more = conn.recv(4096)
                    if not more:
                        return
                    stream_buf.extend(more)
                (size,) = struct.unpack('!I', stream_buf[:4])
                del stream_buf[:4]
                if size == 0:
                    break
                while len(stream_buf) < size:
                    more = conn.recv(65536)
                    if not more:
                        return
                    stream_buf.extend(more)
                payload.extend(stream_buf[:size])
                del stream_buf[:size]

            if self.mode == 'infected' or EICAR_TEST_SIGNATURE in bytes(payload):
                conn.sendall(b'stream: Eicar-Test-Signature FOUND\0')
            else:
                conn.sendall(b'stream: OK\0')


def _serialize_webhook_body(payload: bytes | str | dict[str, Any]) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode('utf-8')
    return json.dumps(payload).encode('utf-8')


class RawClient:
    """Unauthenticated/raw HTTP client without automatic cookies or CSRF headers."""

    def __init__(self, harness: 'E2EHarness') -> None:
        self._harness = harness

    def request(self, method: str, path: str, **kwargs: Any):
        return self._harness._perform_request(method, path, **kwargs)

    def get(self, path: str, **kwargs: Any):
        return self.request('GET', path, **kwargs)

    def post(self, path: str, **kwargs: Any):
        return self.request('POST', path, **kwargs)

    def put(self, path: str, **kwargs: Any):
        return self.request('PUT', path, **kwargs)

    def patch(self, path: str, **kwargs: Any):
        return self.request('PATCH', path, **kwargs)

    def delete(self, path: str, **kwargs: Any):
        return self.request('DELETE', path, **kwargs)


class ActorClient:
    """Per-actor request client with isolated cookie/auth/CSRF headers."""

    MUTATING_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})

    def __init__(
        self,
        harness: 'E2EHarness',
        *,
        cookie_header: str | None = None,
        bearer_token: str | None = None,
        origin: str | None = None,
        send_csrf: bool = True,
        default_headers: dict[str, str] | None = None,
        user_info: dict[str, Any] | None = None,
    ) -> None:
        self._harness = harness
        self._cookie_header = cookie_header
        self._bearer_token = bearer_token
        self._origin = origin if origin is not None else harness.config.public_origin
        self._send_csrf = send_csrf
        self._default_headers = dict(default_headers or {})
        self.user_info = dict(user_info) if user_info else None

    @property
    def user_id(self) -> int | None:
        return self.user_info['id'] if self.user_info else None

    @property
    def csrf_headers(self) -> dict[str, str]:
        return {
            'Origin': self._origin,
            'X-Priyo-Request': '1',
            'Content-Type': 'application/json',
        }

    def without_csrf(self) -> 'ActorClient':
        return ActorClient(
            self._harness,
            cookie_header=self._cookie_header,
            bearer_token=self._bearer_token,
            origin=self._origin,
            send_csrf=False,
            default_headers=self._default_headers,
            user_info=self.user_info,
        )

    def with_origin(self, origin: str) -> 'ActorClient':
        return ActorClient(
            self._harness,
            cookie_header=self._cookie_header,
            bearer_token=self._bearer_token,
            origin=origin,
            send_csrf=self._send_csrf,
            default_headers=self._default_headers,
            user_info=self.user_info,
        )

    def with_headers(self, extra: dict[str, str]) -> 'ActorClient':
        merged = {**self._default_headers, **extra}
        return ActorClient(
            self._harness,
            cookie_header=self._cookie_header,
            bearer_token=self._bearer_token,
            origin=self._origin,
            send_csrf=self._send_csrf,
            default_headers=merged,
            user_info=self.user_info,
        )

    def request(self, method: str, path: str, **kwargs: Any):
        upper = method.upper()
        headers: dict[str, str] = {}
        if self._cookie_header:
            headers['Cookie'] = self._cookie_header
        if self._bearer_token:
            headers['Authorization'] = f'Bearer {self._bearer_token}'
        if upper in self.MUTATING_METHODS and self._send_csrf:
            headers['Origin'] = self._origin
            headers['X-Priyo-Request'] = '1'
            if (
                'content' not in kwargs
                and 'data' not in kwargs
                and 'files' not in kwargs
            ):
                headers['Content-Type'] = 'application/json'
        headers.update(self._default_headers)
        caller_headers = kwargs.pop('headers', None)
        if caller_headers:
            headers.update(caller_headers)
        return self._harness._perform_request(upper, path, headers=headers, **kwargs)

    def get(self, path: str, **kwargs: Any):
        return self.request('GET', path, **kwargs)

    def post(self, path: str, **kwargs: Any):
        return self.request('POST', path, **kwargs)

    def put(self, path: str, **kwargs: Any):
        return self.request('PUT', path, **kwargs)

    def patch(self, path: str, **kwargs: Any):
        return self.request('PATCH', path, **kwargs)

    def delete(self, path: str, **kwargs: Any):
        return self.request('DELETE', path, **kwargs)


class E2EHarness:
    """Opaque-box E2E execution environment wrapping Bridge ASGI + DB + FakeZammad."""

    def __init__(
        self,
        *,
        tmp_path: Path,
        database_url: str | None = None,
        repo_root: Path | None = None,
    ) -> None:
        self.tmp_path = Path(tmp_path)
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[2]
        self._pg_admin_engine = None
        self._pg_schema: str | None = None

        if database_url and database_url.startswith('postgresql'):
            schema = f'priyo_e2e_{secrets.token_hex(8)}'
            self._pg_schema = schema
            admin_engine, _ = connect(database_url)
            self._pg_admin_engine = admin_engine
            with admin_engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            db_url = str(make_url(database_url).update_query_dict({'options': f'-csearch_path={schema}'}))
        else:
            db_file = self.tmp_path / 'e2e_bridge.db'
            db_url = f'sqlite:///{db_file}'

        self.config = Settings(
            database_url=db_url,
            webhook_secret='w' * 48,
            operator_token='o' * 48,
            zammad_url='http://zammad.e2e.local',
            public_origin='http://127.0.0.1:5173',
            manager_role_ids=[1],
            clamd_host='',
            preview=False,
        )
        self.engine, self.sessions = connect(db_url)
        migrate(self.engine)

        self.zammad = FakeZammadServer()
        self.app = create_app(self.config, self.engine, self.sessions)
        self.app.state.native_transport = self.zammad.transport()
        self.scanner = FakeAttachmentScanner(self.app, self.config)
        self.app.state.attachment_scanner = self.scanner.scan
        self.ui_contracts = UIContractChecker(self.repo_root)

        self._client_cm = TestClient(self.app)
        self.client: TestClient | None = None
        self.observed_responses: list[dict[str, Any]] = []

    def open(self) -> 'E2EHarness':
        self.client = self._client_cm.__enter__()
        return self

    def close(self) -> None:
        try:
            if self.client is not None:
                self._client_cm.__exit__(None, None, None)
                self.client = None
        finally:
            self.engine.dispose()
            if self._pg_admin_engine is not None and self._pg_schema:
                try:
                    with self._pg_admin_engine.begin() as conn:
                        conn.execute(text(f'DROP SCHEMA IF EXISTS "{self._pg_schema}" CASCADE'))
                finally:
                    self._pg_admin_engine.dispose()

    def __enter__(self) -> 'E2EHarness':
        return self.open()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _perform_request(self, method: str, path: str, **kwargs: Any):
        assert self.client is not None, 'E2EHarness must be entered/opened before sending requests.'
        self.client.cookies.clear()
        response = self.client.request(method, path, **kwargs)
        self.client.cookies.clear()

        detail: Any = None
        ctype = response.headers.get('content-type', '')
        if 'application/json' in ctype:
            try:
                parsed = response.json()
                if isinstance(parsed, dict) and 'detail' in parsed:
                    detail = parsed['detail']
            except Exception:
                pass

        clean_path = path.split('?', 1)[0]
        self.observed_responses.append({
            'method': method.upper(),
            'path': clean_path,
            'status_code': response.status_code,
            'detail': detail,
        })
        return response

    def as_agent(self, key: str = 'agent_a') -> ActorClient:
        cookie = self.zammad.cookie_header(key)
        user_info = self.zammad.resolve_user_for_persona(key)
        return ActorClient(self, cookie_header=cookie, user_info=user_info)

    def as_manager(self, key: str = 'manager1') -> ActorClient:
        return self.as_agent(key)

    def as_customer(self, key: str = 'customer_1') -> ActorClient:
        cookie = self.zammad.cookie_header(key)
        user_info = self.zammad.resolve_user_for_persona(key)
        return ActorClient(self, cookie_header=cookie, user_info=user_info)

    def as_operator(self) -> ActorClient:
        return ActorClient(
            self,
            bearer_token=self.config.operator_token.get_secret_value(),
            send_csrf=False,
        )

    def as_anonymous(self) -> ActorClient:
        return ActorClient(self, cookie_header=None, send_csrf=True)

    def raw_client(self) -> RawClient:
        return RawClient(self)

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str] | None = None,
        **kwargs: Any,
    ):
        req_headers = dict(headers or {})
        if cookies:
            cookie_str = '; '.join(f'{k}={v}' for k, v in cookies.items())
            req_headers['Cookie'] = (req_headers['Cookie'] + '; ' + cookie_str) if 'Cookie' in req_headers else cookie_str
        return self._perform_request(method, path, headers=req_headers, **kwargs)

    def signed_webhook_headers(
        self,
        body: bytes | str | dict[str, Any],
        header_name: str = 'X-Hub-Signature-256',
    ) -> dict[str, str]:
        raw = _serialize_webhook_body(body)
        secret = self.config.webhook_secret.get_secret_value().encode('utf-8')
        digest = hmac.new(secret, raw, hashlib.sha256).hexdigest()
        return {header_name: f'sha256={digest}'}

    def sign_zammad_webhook(self, payload: bytes | str | dict[str, Any]) -> dict[str, str]:
        return self.signed_webhook_headers(payload, header_name='X-Hub-Signature-256')

    def sign_channel_webhook(self, payload: bytes | str | dict[str, Any]) -> dict[str, str]:
        return self.signed_webhook_headers(payload, header_name='X-Priyo-Channel-Signature')

    @contextmanager
    def clamd_socket_server(self, mode: str = 'clean') -> Iterator[FakeClamdSocketServer]:
        prev_host = self.config.clamd_host
        prev_port = self.config.clamd_port
        prev_scanner = self.app.state.attachment_scanner
        server = FakeClamdSocketServer(mode=mode).start()
        try:
            self.config.clamd_host = '127.0.0.1'
            self.config.clamd_port = server.port
            self.app.state.attachment_scanner = None
            yield server
        finally:
            server.stop()
            self.config.clamd_host = prev_host
            self.config.clamd_port = prev_port
            self.app.state.attachment_scanner = prev_scanner
