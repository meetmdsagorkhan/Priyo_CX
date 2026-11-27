import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from priyo_bridge.attachments import scan, scanner_database_fresh


@pytest.mark.parametrize(('verdict', 'status'), [
    (b'stream: OK\0', None),
    (b'stream: Eicar-Test-Signature FOUND\0', 422),
    (b'INSTREAM size limit exceeded. ERROR\0', 424),
    (b'stream: OK', 424),
])
def test_clamd_requires_a_framed_clean_verdict(monkeypatch, verdict, status):
    calls = []
    date = datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S %Y")
    version = ("ClamAV 1.5.5/28194/" + date).encode()

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def sendall(self, data):
            calls.append(data)

        def makefile(self, mode):
            assert mode == 'rb'
            return io.BytesIO(version + b"\0" if calls[-1] == b"zVERSION\0" else verdict)

    def connect(address, timeout):
        assert address == ('scanner', 3310) and timeout == 5
        return Connection()

    monkeypatch.setattr('priyo_bridge.attachments.socket.create_connection', connect)
    config = SimpleNamespace(clamd_host='scanner', clamd_port=3310)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(config=config)))
    if status is None:
        scan(request, b'hello')
    else:
        with pytest.raises(HTTPException) as error:
            scan(request, b'hello')
        assert error.value.status_code == status
    assert calls == [b'zVERSION\0', b'zINSTREAM\0', b'\0\0\0\5hello', b'\0' * 4]


@pytest.mark.parametrize('offset,expected', [(0, True), (7 * 86400, True), (7 * 86400 + 1, False), (-301, False)])
def test_loaded_signature_age_is_bounded(offset, expected):
    now = datetime(2026, 11, 27, 15, tzinfo=timezone.utc)
    stamp = (now - timedelta(seconds=offset)).strftime('%a %b %d %H:%M:%S %Y')
    assert scanner_database_fresh(('ClamAV 1.5.5/28194/' + stamp).encode(), now) is expected


@pytest.mark.parametrize('version', [b'', b'ClamAV 1.5.5', b'ClamAV 1.5.5/28194/not a date', b'Unrecognized/1/Sun Nov 22 06:27:13 2026', b'ClamAV 1.5.5/28194/Sun Foo 22 06:27:13 2026', b'ClamAV 1.5.5/28194/Sun Nov 32 06:27:13 2026', b'\xff'])
def test_missing_or_malformed_signature_dates_fail_closed(version):
    assert scanner_database_fresh(version) is False


def test_stale_scanner_never_receives_file_bytes(monkeypatch):
    sent = []
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def sendall(self, data): sent.append(data)
        def makefile(self, mode): return io.BytesIO(b'ClamAV 1.5.5/1/Sun Nov 22 06:27:13 2020\0')
    monkeypatch.setattr('priyo_bridge.attachments.socket.create_connection', lambda *a, **kw: Connection())
    config = SimpleNamespace(clamd_host='scanner', clamd_port=3310)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(config=config)))
    with pytest.raises(HTTPException) as error:
        scan(request, b'private file bytes')
    assert error.value.status_code == 424
    assert sent == [b'zVERSION\0']
