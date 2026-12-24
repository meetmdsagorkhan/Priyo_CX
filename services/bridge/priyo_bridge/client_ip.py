"""Who is calling, for rate limits (D-T4).

``X-Real-IP`` / ``X-Forwarded-For`` are just request headers: anyone
can send them. They are only believed when the operator explicitly
configures a trusted proxy in front of the bridge
(``BRIDGE_TRUSTED_PROXY=true``) — a proxy that overwrites
``X-Real-IP`` with the address it saw (the shipped Caddyfile does
exactly that, and the compose file sets the flag). By default the
socket peer is the identity, so rotating forged headers cannot mint
fresh rate-limit buckets.
"""
import ipaddress
import os


def _valid_ip(value):
    value = (value or '').strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return ''


def trusted_proxy_configured(request):
    config = getattr(getattr(request, 'app', None), 'state', None)
    config = getattr(config, 'config', None)
    if config is not None:
        return bool(getattr(config, 'trusted_proxy', False))
    return os.environ.get('BRIDGE_TRUSTED_PROXY', '').strip().lower() in ('1', 'true', 'yes')


def client_ip(request):
    """Rate-limit identity: trusted-proxy header, else the socket peer."""
    if trusted_proxy_configured(request):
        real = _valid_ip(request.headers.get('x-real-ip', ''))
        if real:
            return real
        forwarded = request.headers.get('x-forwarded-for', '')
        if forwarded:
            # The trusted proxy appends the address it saw last.
            last = _valid_ip(forwarded.split(',')[-1])
            if last:
                return last
    return request.client.host if request.client else ''
