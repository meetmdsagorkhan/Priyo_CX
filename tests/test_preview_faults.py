"""Preview fault injection must lose a committed response once, without replay."""
import asyncio
import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize('path', ['/cx/desk/tickets', '/cx/desk/customers', '/cx/desk/tickets/105/messages'])
def test_ticket_response_fault_is_once_and_only_after_success(path):
    spec = importlib.util.spec_from_file_location('preview_fault_fixture', Path(__file__).resolve().parents[1] / 'scripts/preview_workspace.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    writes = []
    status = 422

    async def app(scope, receive, send):
        if status == 200 and scope['method'] == 'POST':
            writes.append('committed')
        await send({'type': 'http.response.start', 'status': status, 'headers': []})
        await send({'type': 'http.response.body', 'body': b'{"ticket":{"id":107}}'})

    fault = module.InterruptFirstTicketResponse(app, path='/cx/desk/tickets/{id}/messages' if path.endswith('/messages') else path)
    messages = []

    async def send(message):
        messages.append(message)

    async def receive():
        return {'type': 'http.request', 'body': b''}

    scope = {'type': 'http', 'method': 'POST', 'path': path}
    asyncio.run(fault(scope, receive, send))
    assert fault.armed and not writes  # Validation rejection must not consume the fault.
    status = 200
    # A different successful write must not consume the selected fault.
    asyncio.run(fault({'type': 'http', 'method': 'POST', 'path': '/cx/other'}, receive, send))
    assert fault.armed
    writes.clear()
    messages.clear()
    with pytest.raises(ConnectionResetError):
        asyncio.run(fault(scope, receive, send))
    assert writes == ['committed'] and [m['type'] for m in messages] == ['http.response.start']
    messages.clear()
    asyncio.run(fault({'type': 'http', 'method': 'GET', 'path': '/cx/desk/ticket-requests/example'}, receive, send))
    assert messages[-1]['body'] == b'{"ticket":{"id":107}}'
    # The preview fault is disarmed, and did not itself retry its underlying call.
    assert not fault.armed and writes == ['committed']
