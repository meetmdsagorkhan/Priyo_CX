"""Validated extension records and deterministic business rules."""
from datetime import datetime, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from fastapi import HTTPException


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Incident(StrictModel):
    title: str = Field(min_length=3, max_length=240)
    summary: str = Field(default='', max_length=12000)
    severity: Literal['critical', 'major', 'minor'] = 'major'
    status: Literal['investigating', 'identified', 'monitoring', 'resolved'] = 'investigating'
    coordinator_id: int = Field(gt=0, strict=True)
    resolution: str = Field(default='', max_length=8000)
    customer_visible: bool = False
    public_note: str = Field(default='', max_length=2000)
    @model_validator(mode='after')
    def resolved_has_evidence(self):
        if self.status == 'resolved' and not self.resolution:
            raise ValueError('Add a resolution summary before resolving the incident.')
        if self.customer_visible and not self.public_note:
            raise ValueError('Add a public advisory note before publishing this incident to customers.')
        return self


class Approval(StrictModel):
    title: str = Field(min_length=3, max_length=240)
    reason: str = Field(min_length=3, max_length=8000)
    approver_ids: list[int] = Field(min_length=1, max_length=8)
    # Phase 5: when set, this approval *gates* a native ticket
    # transition — the ticket may only move to gated_state_id while
    # an approved, unconsumed approval with this value exists.
    # Enforced server-side by approval_gates.py, not by the UI.
    gated_state_id: int | None = Field(default=None, gt=0, strict=True)
    gated_state_name: str | None = Field(default=None, min_length=1, max_length=60)
    @field_validator('approver_ids')
    @classmethod
    def unique_approvers(cls, value):
        if any(type(id) is not int or id <= 0 for id in value) or len(value) != len(set(value)):
            raise ValueError('Approvers must be distinct positive user IDs.')
        return value


class FormField(StrictModel):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    label: str = Field(min_length=1, max_length=160)
    type: Literal['text', 'textarea', 'email', 'number', 'select', 'checkbox', 'date'] = 'text'
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=30)
    visible_if: dict[str, str | bool | int | float] | None = None
    @model_validator(mode='after')
    def valid_options(self):
        if self.type == 'select' and (not self.options or any(not option or len(option)>200 for option in self.options) or len(set(self.options)) != len(self.options)):
            raise ValueError('Select questions need distinct nonempty choices.')
        if self.visible_if is not None and (set(self.visible_if) != {'field', 'equals'} or not isinstance(self.visible_if['field'], str)):
            raise ValueError('Conditional visibility needs field and equals.')
        return self


class DynamicForm(StrictModel):
    audience: Literal['staff', 'customer'] = 'staff'
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(default='', max_length=2000)
    status: Literal['draft', 'published', 'archived'] = 'draft'
    fields: list[FormField] = Field(min_length=1, max_length=40)
    @model_validator(mode='after')
    def references_are_prior_fields(self):
        previous = set()
        for field in self.fields:
            if field.key in previous:
                raise ValueError('Question keys must be unique.')
            if field.visible_if and field.visible_if['field'] not in previous:
                raise ValueError('A conditional question must reference an earlier question.')
            previous.add(field.key)
        return self


def validate_submission(form, values):
    fields = form['fields']
    if set(values) - {field['key'] for field in fields}:
        raise HTTPException(422, 'The response contains unknown questions.')
    accepted = {}
    for field in fields:
        key, type_ = field['key'], field['type']
        visible = not field.get('visible_if') or accepted.get(field['visible_if']['field']) == field['visible_if']['equals']
        value = values.get(key)
        if isinstance(value, str):
            value = value.strip()
        if not visible:
            if key in values:
                raise HTTPException(422, f"{field['label']} is not visible for these answers.")
            continue
        missing = value is None or value == ''
        if field['required'] and (missing or (type_ == 'checkbox' and value is not True)):
            raise HTTPException(422, f"{field['label']} is required.")
        if missing:
            continue
        valid = True
        if type_ in ('text','textarea','email','select','date'):
            valid = isinstance(value, str) and len(value) <= 10000
        if type_ == 'number':
            import math
            valid = type(value) in (int, float) and math.isfinite(value) and abs(value) <= 10**15
        elif type_ == 'checkbox':
            valid = type(value) is bool
        elif type_ == 'select':
            valid = value in field['options']
        elif type_ == 'email':
            import re
            valid = isinstance(value, str) and len(value) <= 254 and bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value))
        elif type_ == 'date':
            from datetime import date
            try:
                valid = isinstance(value, str) and date.fromisoformat(value).isoformat() == value
            except ValueError:
                valid = False
        if not valid:
            raise HTTPException(422, f"Check the value for {field['label']}.")
        accepted[key] = value.strip() if isinstance(value, str) else value
    return accepted


class GuideOption(StrictModel):
    label: str = Field(min_length=1, max_length=160)
    next: str | None = Field(default=None, max_length=40)


class GuideStep(StrictModel):
    id: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    title: str = Field(min_length=1, max_length=240)
    instruction: str = Field(min_length=1, max_length=8000)
    outcome: Literal['continue', 'resolved', 'escalate'] = 'continue'
    options: list[GuideOption] = Field(default_factory=list, max_length=8)


class Guide(StrictModel):
    title: str = Field(min_length=3, max_length=240)
    status: Literal['draft','published','archived'] = 'draft'
    steps: list[GuideStep] = Field(min_length=1, max_length=80)
    @model_validator(mode='after')
    def valid_graph(self):
        ids = {step.id for step in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError('Step IDs must be unique.')
        edges = {}
        for step in self.steps:
            if step.outcome == 'continue' and not step.options:
                raise ValueError('A continuing step needs at least one choice.')
            if step.outcome != 'continue' and step.options:
                raise ValueError('Final steps cannot have outgoing choices.')
            if len({option.label for option in step.options}) != len(step.options):
                raise ValueError('Choice labels must be unique within each step.')
            if any(option.next not in ids for option in step.options):
                raise ValueError('Every choice must point to a known step.')
            edges[step.id] = [option.next for option in step.options]
        seen, active = set(), set()
        def walk(id):
            if id in active:
                raise ValueError('Guide steps cannot form a loop.')
            if id in seen:
                return
            active.add(id)
            for next in edges[id]: walk(next)
            active.remove(id); seen.add(id)
        walk(self.steps[0].id)
        if seen != ids:
            raise ValueError('Every step must be reachable from the first step.')
        return self


class Criterion(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    score: int = Field(ge=1, le=5)
    weight: int = Field(default=1, ge=1, le=100)
    comment: str = Field(default='', max_length=2000)


class Review(StrictModel):
    title: str = Field(min_length=3, max_length=240)
    agent_id: int = Field(gt=0, strict=True)
    status: Literal['draft','published'] = 'draft'
    criteria: list[Criterion] = Field(min_length=1, max_length=20)
    feedback: str = Field(min_length=3, max_length=8000)
    @model_validator(mode='after')
    def unique_names(self):
        if len({c.name.casefold() for c in self.criteria}) != len(self.criteria):
            raise ValueError('Criteria must have distinct names.')
        return self


class Shift(StrictModel):
    title: str = Field(min_length=3, max_length=240)
    agent_id: int = Field(gt=0, strict=True)
    starts_at: datetime
    ends_at: datetime
    timezone: str = 'Asia/Dhaka'
    note: str = Field(default='', max_length=2000)
    @model_validator(mode='after')
    def valid_interval(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError('Shift dates must include their timezone.')
        seconds = (self.ends_at-self.starts_at).total_seconds()
        if not 0 < seconds <= 24*3600:
            raise ValueError('A shift must last more than zero and at most 24 hours.')
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError:
            raise ValueError('Use a valid IANA timezone.')
        self.starts_at = self.starts_at.astimezone(timezone.utc)
        self.ends_at = self.ends_at.astimezone(timezone.utc)
        return self


MODELS = {'incidents': Incident, 'approvals': Approval, 'forms': DynamicForm, 'guides': Guide, 'reviews': Review, 'shifts': Shift}


class CreateRecord(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    data: dict[str, Any]


class UpdateRecord(StrictModel):
    version: int = Field(gt=0, strict=True)
    data: dict[str, Any]


class Decision(StrictModel):
    version: int = Field(gt=0, strict=True)
    decision: Literal['approved','rejected']
    comment: str = Field(min_length=3, max_length=4000)


class Submission(StrictModel):
    form_version: int = Field(gt=0, strict=True)
    ticket_id: int = Field(gt=0, strict=True)
    values: dict[str, Any]


class GuideStart(StrictModel):
    guide_version: int = Field(gt=0, strict=True)
    ticket_id: int = Field(gt=0, strict=True)


class GuideAdvance(StrictModel):
    version: int = Field(gt=0, strict=True)
    choice: int = Field(ge=0, le=7)


class CaseLink(StrictModel):
    ticket_id: int = Field(gt=0, strict=True)
