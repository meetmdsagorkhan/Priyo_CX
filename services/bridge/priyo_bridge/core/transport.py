"""The local core answers the bridge's Zammad calls in-process.

Every module reaches Zammad through an ``httpx.Client`` built with
``transport=app.state.native_transport`` (native.py, portal.py,
widget.py, portal_account.py, service_identity.py, sla_scheduler.py).
With ``BRIDGE_CORE_BACKEND=local`` that transport is this one, so a
call such as ``GET /api/v1/users/me`` is answered from Priyo's own
tables with no network hop and no Zammad running.

Handlers are added phase by phase (calls.py says which phase owns which
call). A call that is listed but not built yet gets 501 with a clear
message; a call that is not listed at all gets 404 and is logged, so a
missing piece is loud, never silently empty.
"""
import json
import logging

import httpx

from .calls import CALLS, pattern_regex

log = logging.getLogger('priyo.core')

# (method, compiled pattern) -> handler(request, match_groups, app) -> httpx.Response
HANDLERS = {}
_KNOWN = [(method, pattern_regex(pattern), pattern) for method, pattern, _ in CALLS]


def handles(method, pattern):
    """Register a handler for one catalogued call."""
    if (method, pattern) not in {(m, p) for m, p, _ in CALLS}:
        raise ValueError(f'{method} {pattern} is not in core.calls.CALLS')

    def register(fn):
        HANDLERS[method, pattern] = fn
        return fn
    return register


def _json_default(value):
    from datetime import date, datetime, timezone
    if isinstance(value, datetime):
        # Zammad's format: UTC with milliseconds and Z. SQLite returns naive values; they are UTC.
        value = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return value.strftime('%Y-%m-%dT%H:%M:%S.') + f'{value.microsecond // 1000:03d}Z'
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def json_response(status, body):
    return httpx.Response(status, content=json.dumps(body, default=_json_default).encode(), headers={'content-type': 'application/json'})


def resolve(method, path):
    """The catalogued pattern for a request path, or None."""
    for known_method, regex, pattern in _KNOWN:
        if known_method == method and regex.match(path):
            return pattern
    return None


def _register_handlers():
    from . import accounts  # noqa: F401  (phase 1)
    from . import tickets  # noqa: F401  (phase 2)
    from . import knowledge  # noqa: F401  (phase 4)


def local_transport(app):
    _register_handlers()
    def handle(request: httpx.Request):
        path = request.url.path
        pattern = resolve(request.method, path)
        if pattern is None:
            log.warning('core_unknown_call method=%s path=%s', request.method, path)
            return json_response(404, {'error': 'Not available in the Priyo core.'})
        handler = HANDLERS.get((request.method, pattern))
        if handler is None:
            return json_response(501, {'error': 'Not built yet in the Priyo core.', 'call': f'{request.method} {pattern}'})
        return handler(request, app)
    return httpx.MockTransport(handle)


def coverage():
    """How many catalogued calls the local core answers, for /health/ready and the plan."""
    _register_handlers()
    built = sum(1 for method, pattern, _ in CALLS if (method, pattern) in HANDLERS)
    return {'built': built, 'total': len(CALLS)}
