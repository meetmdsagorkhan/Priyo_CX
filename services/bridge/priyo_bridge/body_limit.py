from fastapi import HTTPException
from starlette.responses import JSONResponse

from .attachments import ATTACHMENT_BODY_LIMIT, ATTACHMENT_WRITE_PATH


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope.get('path', '').startswith('/cx/'):
            return await self.app(scope, receive, send)
        accepts_attachments = scope['method'] == 'POST' and ATTACHMENT_WRITE_PATH.fullmatch(scope['path'])
        maximum = ATTACHMENT_BODY_LIMIT if accepts_attachments else 1_048_576
        too_large = f'This workspace request exceeds {maximum // (1024 * 1024)} MiB.'
        headers = dict(scope.get('headers', []))
        try:
            length = int(headers.get(b'content-length', b'0'))
            if length < 0: raise ValueError()
        except ValueError:
            return await JSONResponse({'detail': 'Invalid request length.'}, status_code=400)(scope, receive, send)
        if length > maximum:
            return await JSONResponse({'detail': too_large}, status_code=413)(scope, receive, send)
        received = 0
        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get('body', b''))
            if received > maximum:
                raise HTTPException(413, too_large)
            return message
        await self.app(scope, bounded_receive, send)
