from functools import lru_cache
from typing import Literal
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Modules the desk cannot run without; they can never be frozen.
ALWAYS_ON = frozenset({'api', 'native', 'workspace', 'inbox', 'ticket_actions', 'ticket_queues', 'customers', 'settings', 'db', 'core'})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='BRIDGE_')
    database_url: SecretStr
    webhook_secret: SecretStr
    operator_token: SecretStr
    zammad_url: str = 'http://zammad-nginx:8080'
    public_origin: str = 'http://127.0.0.1:5173'
    organization_timezone: str = 'Asia/Dhaka'
    manager_role_ids: list[int] = Field(default_factory=list)
    preview: bool = False
    clamd_host: str = ''
    clamd_port: int = Field(default=3310, ge=1, le=65535)
    max_body_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    max_attempts: int = Field(default=5, ge=1, le=20)
    lease_seconds: int = Field(default=60, ge=10, le=3600)
    # M1/M2: dedicated Zammad service user for background automation.
    # A personal API token of a dedicated Zammad agent account (with
    # manager rights for the departments it sweeps/routes). Server-side
    # only — never sent to the browser. When unset, the SLA sweep
    # loop and service-identity routing stay off and the manual
    # endpoints are the only way to run them. There is deliberately
    # no default: a shared privileged credential must be supplied
    # explicitly by the operator, never invented by the bridge.
    service_api_token: SecretStr | None = None
    # Phase 6: AI provider choice. Only 'deterministic' (default,
    # grounded matching, zero cost) and 'fake' (tests only) exist.
    # No live provider is configured until the user chooses one and
    # supplies credentials handling + a data-handling policy.
    ai_provider: str = 'deterministic'
    # Lightweight core (docs/LIGHTWEIGHT_CORE_PLAN.md). 'zammad' (default)
    # keeps today's behaviour: every native call goes to Zammad over HTTP.
    # 'local' answers the same calls in-process from Priyo's own tables
    # (priyo_bridge.core). There is no mixed mode.
    core_backend: Literal['zammad', 'local'] = 'zammad'
    # D-T4: only believe X-Real-IP / X-Forwarded-For for rate limits
    # when a trusted proxy that overwrites them sits in front of the
    # bridge (BRIDGE_TRUSTED_PROXY=true; the shipped Caddy + compose
    # set it). Default off: the socket peer is the rate-limit identity.
    trusted_proxy: bool = False
    # Local core: run background work (routing, rules, SLA, snooze, notifications) in the bridge.
    # Always on in deployments; the test suite turns it off and runs ticks itself.
    background_work: bool = True
    # Modules switched off (plan section 4): their routes are not served.
    # Names are bridge module names, e.g. ['gamification', 'campaigns'].
    frozen_modules: list[str] = Field(default_factory=list)
    # Lightweight core: key for secrets kept in the database (two-step
    # sign-in secrets, later mail passwords). At least 32 random
    # characters; losing it means everyone sets up two-step sign-in again.
    core_secret_key: SecretStr | None = None
    # Channel platform email OAuth (core/email_oauth.py): Priyo's own
    # Google/Microsoft OAuth apps. Client credentials come from the
    # environment only; empty = that Connect button states plainly that
    # sign-in is not set up on this server yet.
    google_oauth_client_id: str = ''
    google_oauth_client_secret: SecretStr | None = None
    google_pubsub_topic: str = ''  # projects/<project>/topics/<topic> for Gmail push
    google_pubsub_audience: str = ''  # defaults to <public_origin>/cx/channel-platform/hooks/google-pubsub
    google_pubsub_service_account: str = ''  # optional: pin the push JWT email claim
    microsoft_oauth_client_id: str = ''
    microsoft_oauth_client_secret: SecretStr | None = None
    microsoft_oauth_tenant: str = 'common'
    channel_forwarding_domain: str = ''  # helpdesk+<token>@<domain>; empty = forwarding not set up (stated plainly, no fake address)
    channel_fake_transports: bool = False  # local demo/tests only: fake Google/Microsoft/forwarding
    # WhatsApp Embedded Signup (core/whatsapp.py): Priyo's own Meta app.
    # App id + Embedded Signup configuration id are shown to the browser
    # to open Meta's popup; the app secret and webhook verify token stay
    # server-side. Empty = WhatsApp sign-up not set up (stated plainly
    # in Setup); no value is ever invented here.
    meta_app_id: str = ''
    meta_app_secret: SecretStr | None = None
    meta_embedded_signup_config_id: str = ''
    meta_login_config_id: str = ''  # Login for Business config (Messenger/Instagram Page picker)
    meta_webhook_verify_token: SecretStr | None = None

    @field_validator('organization_timezone')
    @classmethod
    def timezone_exists(cls, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
        return value

    @field_validator('frozen_modules')
    @classmethod
    def known_modules(cls, value):
        from pathlib import Path
        here = Path(__file__).parent
        unknown = [name for name in value if not name.isidentifier() or not (here / f'{name}.py').is_file()]
        if unknown:
            raise ValueError(f'Unknown bridge modules: {", ".join(unknown)}')
        if set(value) & ALWAYS_ON:
            raise ValueError('The core modules cannot be frozen.')
        return value

    @field_validator('core_secret_key')
    @classmethod
    def strong_core_key(cls, value):
        if value is not None and value.get_secret_value() and (len(value.get_secret_value()) < 32 or 'GENERATE_' in value.get_secret_value()):
            raise ValueError('Provide a unique generated core secret key of at least 32 characters.')
        return value

    @field_validator('ai_provider')
    @classmethod
    def known_provider(cls, value):
        if value.strip().lower() not in ('deterministic', 'fake'):
            raise ValueError("AI provider must be 'deterministic' (default) or 'fake' (tests only); "
                             'no live provider is configured until the user chooses one.')
        return value.strip().lower()

    @field_validator('zammad_url', 'public_origin')
    @classmethod
    def valid_origin(cls, value):
        from urllib.parse import urlsplit
        parsed = urlsplit(value)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment:
            raise ValueError('Use an HTTP(S) origin without credentials or path.')
        return value.rstrip('/')

    @field_validator('webhook_secret', 'operator_token')
    @classmethod
    def require_secret(cls, value):
        if len(value.get_secret_value()) < 32 or 'GENERATE_' in value.get_secret_value():
            raise ValueError('Provide a unique generated secret of at least 32 characters.')
        return value


@lru_cache
def settings():
    return Settings()
