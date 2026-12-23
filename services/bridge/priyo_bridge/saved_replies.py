"""Permission-scoped native text modules, rendered only as plain draft text."""
import re
from fastapi import APIRouter, Depends, HTTPException, Query
from .inbox import body_text, checked, person_name, result
from .native import identity

router = APIRouter(prefix='/cx/desk/tickets')
PAGE_SIZE = 20


def available(row, group_id):
    if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] <= 0:
        raise HTTPException(503, 'The support service returned an invalid saved reply.')
    groups = row.get('group_ids')
    if not isinstance(groups, list) or any(type(id) is not int or id <= 0 for id in groups):
        raise HTTPException(503, 'Saved reply department access could not be verified.')
    return row.get('active') is True and (not groups or group_id in groups)


@router.get('/{id}/saved-replies')
def saved_replies(id: int, q: str = Query(default='', max_length=200), page: int = Query(default=1, ge=1, le=10000), user=Depends(identity)):
    ticket = checked(user, id, True)
    items = []
    needle = q.strip().casefold()
    # Native /search requires admin.text_module in 7.3. Ordinary agents use
    # policy-scoped index pages, with bounded forward search and continuation.
    # Never grant admin permission or silently stop at an arbitrary row limit.
    for native_page in range(page, min(page + (5 if needle else 1), 10001)):
        rows = result(user.client.get('/api/v1/text_modules', params={
            'per_page': PAGE_SIZE, 'page': native_page,
            'sort_by': 'id', 'order_by': 'asc',
        }))
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise HTTPException(503, 'Saved replies could not be read. Try again.')
        for row in rows:
            if available(row, ticket['group_id']):
                if not isinstance(row.get('name'), str):
                    raise HTTPException(503, 'The saved reply has no readable name.')
                if not needle or needle in (row['name'] + ' ' + str(row.get('keywords') or '')).casefold():
                    items.append({'id': row['id'], 'name': row['name']})
        next_page = native_page + 1 if len(rows) == PAGE_SIZE else None
        if next_page and next_page > 10000:
            raise HTTPException(503, 'The native reply catalogue exceeded the search limit. Ask an administrator to review it.')
        if items or next_page is None:
            break
    return {'items': items, 'next_page': next_page}


@router.get('/{id}/saved-replies/{reply_id}')
def saved_reply(id: int, reply_id: int, user=Depends(identity)):
    ticket = checked(user, id, True)
    row = result(user.client.get(f'/api/v1/text_modules/{reply_id}'))
    if not available(row, ticket['group_id']):
        raise HTTPException(404, 'This saved reply is unavailable for the current department.')
    content = row.get('content')
    if not isinstance(content, str) or len(content) > 200000 or not isinstance(row.get('name'), str):
        raise HTTPException(503, 'This saved reply could not be read.')
    customer = result(user.client.get('/api/v1/users/' + str(ticket['customer_id'])))
    values = {
        'ticket.number': str(ticket.get('number') or ''),
        'ticket.title': str(ticket.get('title') or ''),
        'ticket.customer.firstname': str(customer.get('firstname') or ''),
        'ticket.customer.lastname': str(customer.get('lastname') or ''),
        'ticket.customer.fullname': person_name(customer),
        'ticket.customer.email': str(customer.get('email') or ''),
        'user.fullname': user.name,
    }
    plain = body_text({'body': content, 'content_type': 'text/html'})
    broken = '#{' in re.sub(r'#\{[^{}]*\}', '', plain)  # an unclosed placeholder in the saved reply itself
    # Explicit scalar substitution only; no arbitrary template evaluation.
    unresolved = set()
    def replace(match):
        name = match.group(1)
        if name in values:
            return values[name]
        if name in simple:  # "ticket #{number}": the # is text before a simple placeholder
            return '#' + simple[name]
        unresolved.add(name)
        return match.group(0)
    # The simple placeholders macros use, shown in Setup next to the saved-reply form.
    simple = {'customer_name': values['ticket.customer.fullname'], 'customer_first_name': values['ticket.customer.firstname'],
              'agent_name': values['user.fullname'], 'number': values['ticket.number'], 'title': values['ticket.title']}
    # One pass for both forms, so text a placeholder brings in (a ticket title, a name) is never read again.
    plain = re.sub(r'#\{([^{}]*)\}|\{(customer_name|customer_first_name|agent_name|number|title)\}',
                   lambda m: replace(m) if m.group(1) is not None else simple[m.group(2)], plain)
    insertable = bool(plain.strip()) and len(plain) <= 40000 and not unresolved and not broken
    return {'id': row['id'], 'name': row['name'], 'body': plain, 'insertable': insertable,
            'unresolved': sorted(unresolved), 'format': 'plain_text'}
