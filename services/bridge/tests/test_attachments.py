import io
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from priyo_bridge.attachments import scan


@pytest.mark.parametrize(('verdict', 'status'), [
    (b'stream: OK\0', None),
    (b'stream: Eicar-Test-Signature FOUND\0', 422),
    (b'INSTREAM size limit exceeded. ERROR\0', 424),
    (b'stream: OK', 424),
])
def test_clamd_requires_a_framed_clean_verdict(monkeypatch, verdict, status):
    calls = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def sendall(self, data):
            calls.append(data)

        def makefile(self, mode):
            assert mode == 'rb'
            return io.BytesIO(verdict)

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
    assert calls == [b'zINSTREAM\0', b'\0\0\0\5hello', b'\0' * 4]
