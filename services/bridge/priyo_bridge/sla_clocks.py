"""Business-hours SLA clocks for Priyo CX, Phase 5.

Pure functions: no database, no native calls, no I/O. Everything here
is unit-testable with fixed instants, which is what makes the
holiday / timezone / pause behaviour provable on a VM without Docker.

Calendar defaults (Priyo, Dhaka)
---------------------------------
* Timezone ``Asia/Dhaka`` (UTC+06:00, no daylight saving).
* Business days Sunday–Thursday (Bangladesh working week; Friday and
  Saturday are the weekend), 09:00–18:00 local.
* Holidays are explicit dates supplied per department (stored as
  ``sla_holidays`` records); a holiday is never a business day, even
  when it falls on a Sunday–Thursday.

Pause rules
-----------
A clock does not tick while the ticket is in a pausing state. Native
Zammad freezes SLA calculation by default for ``pending close``,
``pending reminder`` and ``closed``
(https://admin-docs.zammad.org/en/latest/manage/slas.html); the bridge
uses the same default pause set, configurable per policy.

Native SLA gap — RESOLVED, by evidence, not by a two-policy design
--------------------------------------------------------------------
The recorded gap said a native SLA cannot have both ``response_time``
and ``update_time`` on one policy. The current Zammad admin docs for
SLAs state the opposite: "It is up to you if you set one, two or all
three times" — First Response, Update Time and Solution Time — on one
SLA, and that Update Time counts from ticket creation (if no first
response is set) or after the last response. The bridge therefore
keeps ONE policy carrying all three clocks (first response, update,
resolution) and mirrors it to ONE native SLA with the same three
timers; no two-policy split is needed. Live confirmation that a
native 7.3.0 SLA accepts all three timers together is deferred to
the CI native probe in ``scripts/test_native.py`` (Phase 5 probe).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = 'Asia/Dhaka'
# Python weekday(): Monday=0 … Sunday=6. Bangladesh working week.
DEFAULT_BUSINESS_DAYS = (6, 0, 1, 2, 3)  # Sun, Mon, Tue, Wed, Thu
DEFAULT_START_HOUR = 9
DEFAULT_END_HOUR = 18
# Native Zammad default: these states freeze SLA calculation.
DEFAULT_PAUSE_STATES = ('pending', 'pending reminder', 'pending close', 'closed')

MAX_CALENDAR_DAYS = 3660  # ~10 years; guards add_business_minutes loops.


class BusinessCalendar:
    """Business days/hours/holidays in one timezone."""

    def __init__(self, *, timezone_name: str = DEFAULT_TIMEZONE,
                 business_days=DEFAULT_BUSINESS_DAYS,
                 start_hour: int = DEFAULT_START_HOUR,
                 end_hour: int = DEFAULT_END_HOUR,
                 holidays=()):
        try:
            self.tz = ZoneInfo(timezone_name)
        except Exception as exc:  # unknown timezone name
            raise ValueError(f'Unknown timezone: {timezone_name!r}') from exc
        days = tuple(int(d) for d in business_days)
        if not days or any(d < 0 or d > 6 for d in days):
            raise ValueError('business_days must be weekday numbers 0-6.')
        if not (0 <= start_hour < end_hour <= 24):
            raise ValueError('Business hours must satisfy 0 <= start < end <= 24.')
        self.timezone_name = timezone_name
        self.business_days = frozenset(days)
        self.start_hour = start_hour
        self.end_hour = end_hour
        self.holidays = frozenset(
            d if isinstance(d, date) else date.fromisoformat(str(d)) for d in holidays)

    def business_window(self, day: date):
        """(start, end) aware datetimes for a business day, else None."""
        if day.weekday() not in self.business_days or day in self.holidays:
            return None
        start = datetime.combine(day, time(self.start_hour), tzinfo=self.tz)
        # end_hour 24 is a valid end of day — the constructor allows
        # 0 <= start < end <= 24, and the SLA policy API allows an
        # end hour of 24 for an all-day calendar. time(24) raises, so
        # midnight is the start of the next day. (Increment 24: an
        # all-day policy used to crash business_minutes_between here,
        # and the error surfaced as a misleading identity 503 because
        # the value error was thrown into the yielded identity
        # dependency during cleanup.)
        if self.end_hour == 24:
            end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=self.tz)
        else:
            end = datetime.combine(day, time(self.end_hour), tzinfo=self.tz)
        return start, end

    def is_business_time(self, moment: datetime) -> bool:
        window = self.business_window(moment.astimezone(self.tz).date())
        if window is None:
            return False
        start, end = window
        local = moment.astimezone(self.tz)
        return start <= local < end


def _overlap_minutes(a_start, a_end, b_start, b_end) -> float:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    return max(0.0, (end - start).total_seconds() / 60.0)


def business_minutes_between(start, end, calendar: BusinessCalendar,
                             pauses=()) -> float:
    """Business minutes in [start, end), excluding pause windows.

    ``start``/``end`` may be naive (treated as UTC) or aware. Pauses
    are (start, end) datetime pairs, clipped to the interval.
    """
    if start is None or end is None:
        return 0.0
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    if end <= start:
        return 0.0
    pause_list = []
    for p_start, p_end in pauses or ():
        if p_start is None or p_end is None:
            continue
        if p_start.tzinfo is None:
            p_start = p_start.replace(tzinfo=timezone.utc)
        if p_end.tzinfo is None:
            p_end = p_end.replace(tzinfo=timezone.utc)
        if p_end > p_start:
            pause_list.append((p_start, p_end))
    total = 0.0
    day = start.astimezone(calendar.tz).date()
    last_day = end.astimezone(calendar.tz).date()
    guard = 0
    while day <= last_day and guard <= MAX_CALENDAR_DAYS:
        guard += 1
        window = calendar.business_window(day)
        if window is not None:
            w_start, w_end = window
            slice_start = max(start, w_start)
            slice_end = min(end, w_end)
            if slice_end > slice_start:
                minutes = (slice_end - slice_start).total_seconds() / 60.0
                for p_start, p_end in pause_list:
                    minutes -= _overlap_minutes(slice_start, slice_end, p_start, p_end)
                total += max(0.0, minutes)
        day += timedelta(days=1)
    return round(total, 1)


def add_business_minutes(start, minutes: float, calendar: BusinessCalendar,
                         pauses=()) -> datetime:
    """Earliest instant at which ``minutes`` business minutes have elapsed.

    Walks forward day by day from ``start``. Pause windows are skipped
    (time inside a pause does not count towards the target).
    """
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if minutes <= 0:
        return start
    pause_list = []
    for p_start, p_end in pauses or ():
        if p_start is None or p_end is None or p_end <= p_start:
            continue
        pause_list.append((
            p_start if p_start.tzinfo else p_start.replace(tzinfo=timezone.utc),
            p_end if p_end.tzinfo else p_end.replace(tzinfo=timezone.utc)))
    remaining = float(minutes)
    cursor = start
    guard = 0
    while remaining > 0 and guard <= MAX_CALENDAR_DAYS:
        guard += 1
        day = cursor.astimezone(calendar.tz).date()
        window = calendar.business_window(day)
        if window is None:
            cursor = datetime.combine(day + timedelta(days=1), time(0), tzinfo=calendar.tz)
            continue
        w_start, w_end = window
        # Next usable instant at or after cursor inside this window.
        segment_start = max(cursor, w_start)
        # Skip over any pause covering segment_start.
        for p_start, p_end in sorted(pause_list):
            if p_start <= segment_start < p_end:
                segment_start = p_end
        if segment_start >= w_end:
            cursor = datetime.combine(day + timedelta(days=1), time(0), tzinfo=calendar.tz)
            continue
        # Pause boundaries inside this window split it into segments.
        boundaries = sorted({w_start, w_end}
                            | {p for p_start, p_end in pause_list
                               for p in (p_start, p_end)
                               if w_start < p < w_end})
        segments = []
        for a, b in zip(boundaries, boundaries[1:]):
            if b <= segment_start:
                continue
            a = max(a, segment_start)
            if any(p_start <= a < p_end for p_start, p_end in pause_list):
                continue
            segments.append((a, b))
        advanced = False
        for a, b in segments:
            available = (b - a).total_seconds() / 60.0
            if available <= 0:
                continue
            if remaining <= available:
                return a + timedelta(minutes=remaining)
            remaining -= available
            advanced = True
        cursor = datetime.combine(day + timedelta(days=1), time(0), tzinfo=calendar.tz)
        if not advanced and not segments:
            continue
    return cursor


def clock_status(elapsed: float, target: int, warn_percent: int, met: bool) -> str:
    """'met' | 'breached' | 'near_breach' | 'on_track'."""
    if met:
        return 'met' if elapsed <= target else 'breached'
    if elapsed >= target:
        return 'breached'
    if elapsed >= target * (warn_percent / 100.0):
        return 'near_breach'
    return 'on_track'


def current_pause_window(state, updated_at, end, pause_states=DEFAULT_PAUSE_STATES):
    """Pause window for a ticket currently sitting in a pausing state.

    The clock froze when the ticket last changed (``updated_at``) into
    that state and stays frozen until ``end``. Returns [] otherwise.
    This is the only pause the bridge can derive from native ticket
    state alone — it has no per-transition history — so explicit
    stored pause windows (``sla_pause_windows`` records) are added
    on top of it by the caller.
    """
    if not isinstance(state, str) or updated_at is None or end is None:
        return []
    if state.strip().casefold() not in {s.casefold() for s in pause_states}:
        return []
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    if end <= updated_at:
        return []
    return [(updated_at, end)]


def evaluate_update_clock(*, created, now, last_agent, last_customer,
                          target_minutes, mode, warn_percent,
                          calendar: BusinessCalendar, pauses=()):
    """The update (next-response) clock.

    * ``between_agent_updates`` — agents must respond every interval,
      whether or not the customer replied; anchor is the last agent
      response, or ticket creation when there is none.
    * ``for_agent_to_respond`` — the clock only runs while a customer
      reply is outstanding (a customer article after the last agent
      response); otherwise status is ``waiting_customer`` and the
      clock is not ticking.
    """
    if mode == 'for_agent_to_respond':
        outstanding = last_customer is not None and (
            last_agent is None or last_customer > last_agent)
        if not outstanding:
            return {'target_minutes': target_minutes, 'elapsed_minutes': 0.0,
                    'status': 'waiting_customer', 'deadline': None}
        anchor = last_customer
    else:
        anchor = last_agent or created
    elapsed = business_minutes_between(anchor, now, calendar, pauses)
    deadline = add_business_minutes(anchor, target_minutes, calendar, pauses)
    return {'target_minutes': target_minutes, 'elapsed_minutes': elapsed,
            'status': clock_status(elapsed, target_minutes, warn_percent, False),
            'deadline': deadline.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')}
