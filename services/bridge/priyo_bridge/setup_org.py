"""Setup — Organization (Increment 26, GAP-MAP §16a).

Company profile, rebranding, named business-hours calendars, shared
holiday lists, product catalogue, customer-happiness settings and the
Gamescope surface (quality leaderboard ONLY, per audit scope decision
D-trim — no badges, challenges or full gamification).

Native-owned notes: departments are native Zammad groups (read-only
here — see setup_people.teams for the Priyo team layer); the trial /
licence row is not built — Priyo is self-hosted, there is no trial.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import (
    HEX_COLOUR_RE, TIME_RE, business_preview, create_named, get_named,
    get_singleton, is_business_time, list_kind, parse_iso_date,
    put_singleton, soft_delete, update_named, valid_iana_timezone,
)
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/setup/org')

WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']


class CompanyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    employee_count: int = Field(default=1, ge=1, le=100000, strict=True)
    primary_contact_email: str = Field(min_length=3, max_length=200)
    phone: str = Field(default='', max_length=40)
    currency: str = Field(default='BDT', min_length=3, max_length=3)
    locale: str = Field(default='bn-BD', max_length=20)
    website: str = Field(default='', max_length=200)
    address: str = Field(default='', max_length=500)


class RebrandingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    portal_name: str = Field(min_length=2, max_length=120)
    primary_colour: str = Field(default='#196e4b', max_length=7)
    accent_colour: str = Field(default='#16865b', max_length=7)
    help_centre_title: str = Field(default='', max_length=120)
    logo_url: str = Field(default='', max_length=500)
    footer_text: str = Field(default='', max_length=300)


class BusinessHoursPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    timezone: str = Field(default='Asia/Dhaka', max_length=60)
    windows: dict = Field(default_factory=dict)
    holiday_list_id: str = Field(default='', max_length=32)
    active: bool = True


class HolidayListPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default='', max_length=300)
    dates: list[str] = Field(default_factory=list, max_length=200)


class ProductPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=120)
    sku: str = Field(default='', max_length=60)
    category: str = Field(default='', max_length=80)
    description: str = Field(default='', max_length=1000)
    active: bool = True


class HappinessPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    enabled: bool = True
    rating_question: str = Field(default='How would you rate our customer service?', max_length=200)
    scale: str = Field(default='three', pattern='^(three|five)$')
    rating_link_placement: str = Field(default='every_reply', pattern='^(every_reply|on_close)$')
    reopen_on_bad_rating: bool = False
    notify_owner_on_bad_rating: bool = True
    template_id: str = Field(default='', max_length=32)


class GamescopePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    show_leaderboard: bool = True
    period: str = Field(default='month', pattern='^(week|month|quarter)$')


HAPPINESS_TEMPLATES = [
    {'id': 'happy-standard', 'name': 'Standard service rating', 'question': 'How would you rate our customer service?'},
    {'id': 'happy-resolution', 'name': 'Resolution check', 'question': 'Was your issue resolved to your satisfaction?'},
    {'id': 'happy-speed', 'name': 'Speed of response', 'question': 'How happy are you with how quickly we replied?'},
    {'id': 'happy-agent', 'name': 'Agent helpfulness', 'question': 'How helpful was the agent who helped you?'},
    {'id': 'happy-effort', 'name': 'Effort to get help', 'question': 'How easy was it to get help from us?'},
    {'id': 'happy-product', 'name': 'Product experience', 'question': 'How would you rate your experience with our product?'},
    {'id': 'happy-followup', 'name': 'Follow-up care', 'question': 'How well did we follow up with you?'},
    {'id': 'happy-overall', 'name': 'Overall experience', 'question': 'Overall, how satisfied are you with Priyo support?'},
    {'id': 'happy-recommend', 'name': 'Would you recommend us', 'question': 'Would you recommend Priyo to a friend?'},
]


def _default_windows():
    return {day: (['09:00', '18:00'] if day in ('sun', 'mon', 'tue', 'wed', 'thu') else None) for day in WEEKDAYS}


def _check_windows(windows):
    if set(windows) - set(WEEKDAYS):
        raise HTTPException(422, 'Business hours use mon–sun weekday keys.')
    for day, window in windows.items():
        if window is None:
            continue
        if not isinstance(window, list) or len(window) != 2 or not all(TIME_RE.fullmatch(v or '') for v in window):
            raise HTTPException(422, f'{day} needs an [HH:MM, HH:MM] window or null.')
        if window[0] >= window[1]:
            raise HTTPException(422, f'{day} closing time must be after opening time.')
    return windows


def _holiday_dates(db, group_id, holiday_list_id):
    if not holiday_list_id:
        return []
    row = db.get(WorkspaceRecord, holiday_list_id)
    if row is None or row.kind != 'setup_holiday_lists' or row.group_id != group_id:
        raise HTTPException(422, 'The chosen holiday list does not exist in this group.')
    return list((row.data or {}).get('dates') or [])


# --- Company + rebranding (singletons) -----------------------------------

@router.get('/company')
def get_company(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_company', group_id)
    return saved['data'] if saved else {
        'name': 'Priyo', 'employee_count': 1, 'primary_contact_email': '',
        'phone': '', 'currency': 'BDT', 'locale': 'bn-BD', 'website': '', 'address': ''}


@router.put('/company', dependencies=[Depends(mutation)])
def put_company(payload: CompanyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if '@' not in payload.primary_contact_email:
        raise HTTPException(422, 'Primary contact must be an email address.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_company', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.company_updated')
    return saved['data']


@router.get('/rebranding')
def get_rebranding(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_rebranding', group_id)
    return saved['data'] if saved else {
        'portal_name': 'Priyo Support', 'primary_colour': '#196e4b', 'accent_colour': '#16865b',
        'help_centre_title': '', 'logo_url': '', 'footer_text': ''}


@router.put('/rebranding', dependencies=[Depends(mutation)])
def put_rebranding(payload: RebrandingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    for field in ('primary_colour', 'accent_colour'):
        if not HEX_COLOUR_RE.fullmatch(getattr(payload, field)):
            raise HTTPException(422, f'{field} must be a #RRGGBB colour.')
    if payload.logo_url and not payload.logo_url.startswith(('https://', '/')):
        raise HTTPException(422, 'Logo must be an https:// URL or a site-relative path.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_rebranding', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.rebranding_updated')
    return saved['data']


# --- Business hours -------------------------------------------------------

@router.get('/business-hours')
def list_business_hours(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_business_hours', group_id)}


@router.post('/business-hours', status_code=201, dependencies=[Depends(mutation)])
def create_business_hours(payload: BusinessHoursPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    valid_iana_timezone(payload.timezone)
    windows = _check_windows({**_default_windows(), **(payload.windows or {})})
    with request.app.state.sessions.begin() as db:
        _holiday_dates(db, payload.group_id, payload.holiday_list_id)
        data = payload.model_dump(exclude={'group_id'})
        data['windows'] = windows
        return create_named(db, 'setup_business_hours', payload.group_id, user,
                            payload.name, data, 'setup.business_hours_created')


@router.get('/business-hours/{calendar_id}')
def get_business_hours(calendar_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        row = get_named(db, 'setup_business_hours', calendar_id, group_id, user)
        data = dict(row.data or {})
        data['holiday_dates'] = _holiday_dates(db, group_id, data.get('holiday_list_id') or '')
        today = date.today()
        data['today'] = business_preview({**data, 'holiday_dates': data['holiday_dates']}, today)
        return {'id': row.id, 'kind': row.kind, 'group_id': row.group_id,
                'data': data, 'version': row.version,
                'created_at': timestamp(row.created_at),
                'updated_at': timestamp(row.updated_at)}


@router.get('/business-hours/{calendar_id}/check')
def check_business_hours(calendar_id: str, request: Request, group_id: int = Query(gt=0),
                         at: str = Query(default=''), user=Depends(identity)):
    """Is the calendar open at an ISO instant? Pure read — no writes."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        row = get_named(db, 'setup_business_hours', calendar_id, group_id, user)
        data = dict(row.data or {})
        data['holiday_dates'] = _holiday_dates(db, group_id, data.get('holiday_list_id') or '')
    from datetime import datetime
    try:
        moment = datetime.fromisoformat(at.replace('Z', '+00:00')) if at else utcnow()
    except ValueError:
        raise HTTPException(422, 'at must be an ISO-8601 instant.')
    return {'calendar_id': calendar_id, 'at': timestamp(moment).isoformat(),
            'is_business_time': is_business_time(data, moment)}


@router.put('/business-hours/{calendar_id}', dependencies=[Depends(mutation)])
def update_business_hours(calendar_id: str, payload: BusinessHoursPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    valid_iana_timezone(payload.timezone)
    windows = _check_windows({**_default_windows(), **(payload.windows or {})})
    with request.app.state.sessions.begin() as db:
        _holiday_dates(db, payload.group_id, payload.holiday_list_id)
        data = payload.model_dump(exclude={'group_id'})
        data['windows'] = windows
        return update_named(db, 'setup_business_hours', calendar_id, payload.group_id, user,
                            data, 'setup.business_hours_updated')


@router.post('/business-hours/{calendar_id}/delete', dependencies=[Depends(mutation)])
def delete_business_hours(calendar_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_business_hours', calendar_id, group_id, user, 'setup.business_hours_deleted')


# --- Holiday lists --------------------------------------------------------

@router.get('/holiday-lists')
def list_holiday_lists(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_holiday_lists', group_id)}


@router.post('/holiday-lists', status_code=201, dependencies=[Depends(mutation)])
def create_holiday_list(payload: HolidayListPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    dates = sorted({parse_iso_date(d).isoformat() for d in payload.dates})
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['dates'] = dates
        return create_named(db, 'setup_holiday_lists', payload.group_id, user,
                            payload.name, data, 'setup.holiday_list_created')


@router.put('/holiday-lists/{list_id}', dependencies=[Depends(mutation)])
def update_holiday_list(list_id: str, payload: HolidayListPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    dates = sorted({parse_iso_date(d).isoformat() for d in payload.dates})
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['dates'] = dates
        return update_named(db, 'setup_holiday_lists', list_id, payload.group_id, user,
                            data, 'setup.holiday_list_updated')


@router.post('/holiday-lists/{list_id}/delete', dependencies=[Depends(mutation)])
def delete_holiday_list(list_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        calendars = [c for c in list_kind(db, 'setup_business_hours', group_id)
                     if (c['data'] or {}).get('holiday_list_id') == list_id]
        if calendars:
            raise HTTPException(409, 'This holiday list is used by a business-hours calendar. Remove it there first.')
        return soft_delete(db, 'setup_holiday_lists', list_id, group_id, user, 'setup.holiday_list_deleted')


# --- Products -------------------------------------------------------------

@router.get('/products')
def list_products(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_products', group_id)}


@router.post('/products', status_code=201, dependencies=[Depends(mutation)])
def create_product(payload: ProductPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_products', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.product_created')


@router.put('/products/{product_id}', dependencies=[Depends(mutation)])
def update_product(product_id: str, payload: ProductPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_products', product_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.product_updated')


@router.post('/products/{product_id}/delete', dependencies=[Depends(mutation)])
def delete_product(product_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_products', product_id, group_id, user, 'setup.product_deleted')


# --- Customer happiness ---------------------------------------------------

@router.get('/happiness')
def get_happiness(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_happiness', group_id)
    return saved['data'] if saved else {
        'enabled': True, 'rating_question': 'How would you rate our customer service?',
        'scale': 'three', 'rating_link_placement': 'every_reply',
        'reopen_on_bad_rating': False, 'notify_owner_on_bad_rating': True, 'template_id': ''}


@router.put('/happiness', dependencies=[Depends(mutation)])
def put_happiness(payload: HappinessPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.template_id and payload.template_id not in {t['id'] for t in HAPPINESS_TEMPLATES}:
        raise HTTPException(422, 'Unknown happiness template.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_happiness', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.happiness_updated')
    return saved['data']


@router.get('/happiness/templates')
def happiness_templates(user=Depends(identity)):
    return {'items': HAPPINESS_TEMPLATES}


# --- Gamescope: quality leaderboard ONLY (D-trim) -------------------------

@router.get('/gamescope')
def get_gamescope(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Gamescope is deliberately NOT built. This endpoint exposes only the
    quality leaderboard (which already exists at /cx/desk/gamification/
    leaderboard) plus a display toggle — no badges, challenges, goals or
    points shop. See audit scope decision D-trim."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_gamescope', group_id)
    settings = saved['data'] if saved else {'show_leaderboard': True, 'period': 'month'}
    return {**settings, 'scope': 'quality_leaderboard_only',
            'leaderboard': '/cx/desk/gamification/leaderboard',
            'not_built': ['badges', 'challenges', 'goals', 'points_shop']}


@router.put('/gamescope', dependencies=[Depends(mutation)])
def put_gamescope(payload: GamescopePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_gamescope', payload.group_id, user,
                              {'show_leaderboard': payload.show_leaderboard, 'period': payload.period},
                              'setup.gamescope_updated')
    return saved['data']
