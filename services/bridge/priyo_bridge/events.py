import hashlib
import json
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, field_validator


class TicketMetadata(BaseModel):
    model_config = ConfigDict(extra='ignore', strict=True)
    id: int = Field(gt=0)
    updated_at: str = Field(max_length=40)
    state_id: int | None = Field(default=None, gt=0)
    group_id: int | None = Field(default=None, gt=0)
    owner_id: int | None = Field(default=None, gt=0)

    @field_validator('updated_at')
    @classmethod
    def normalize_timestamp(cls, value):
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('updated_at must include a timezone.')
        return stamp.astimezone(timezone.utc).isoformat(timespec='microseconds')


class ZammadWebhook(BaseModel):
    model_config = ConfigDict(extra='ignore')
    ticket: TicketMetadata


def normalize(payload):
    ticket = ZammadWebhook.model_validate(payload).ticket.model_dump()
    canonical = json.dumps(ticket, sort_keys=True, separators=(',', ':'))
    event_id = hashlib.sha256(('zammad.ticket:' + canonical).encode()).hexdigest()
    return event_id, ticket
