from functools import lru_cache
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @field_validator('organization_timezone')
    @classmethod
    def timezone_exists(cls, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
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
