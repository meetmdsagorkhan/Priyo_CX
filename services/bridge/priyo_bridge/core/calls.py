"""Every Zammad API call the bridge makes, and whether the local core answers it.

The local core is a drop-in for Zammad: it answers the same HTTP calls
in-process (see transport.py), so the 33 modules that talk to Zammad do
not need rewriting before cut-over. This catalogue is the contract.
``tests/test_core_contract.py`` scans the bridge source and fails if a
module starts making a call that is not listed here, so a new Zammad
dependency can never slip in unnoticed.

`phase` is the plan phase (docs/LIGHTWEIGHT_CORE_PLAN.md section 11)
that implements the call. A call is answered locally once its handler
is registered in transport.py; until then the local core answers
501 Not Implemented and says so.
"""

# (method, path pattern, phase). Patterns use {id} / {name} for path segments.
CALLS = [
    # Phase 1: accounts, roles, groups, organisations
    ('GET', '/api/v1/users/me', 1),
    ('GET', '/api/v1/signshow', 1),
    ('GET', '/api/v1/roles', 1),
    ('GET', '/api/v1/roles/{id}', 1),
    ('GET', '/api/v1/groups', 1),
    ('GET', '/api/v1/groups/{id}', 1),  # inbox.group_email builds '/api/v1/groups/' + id
    ('GET', '/api/v1/users', 1),
    ('GET', '/api/v1/users/{id}', 1),
    ('GET', '/api/v1/users/search', 1),
    ('POST', '/api/v1/users', 1),
    ('PUT', '/api/v1/users/{id}', 1),
    ('DELETE', '/api/v1/users/{id}', 1),
    ('POST', '/api/v1/users/password_reset', 1),
    ('GET', '/api/v1/organizations/{id}', 1),
    ('GET', '/api/v1/organizations/search', 1),
    ('POST', '/api/v1/organizations', 1),
    # Phase 2: tickets, messages, attachments, search
    ('GET', '/api/v1/tickets/search', 2),
    ('GET', '/api/v1/tickets/{id}', 2),
    ('POST', '/api/v1/tickets', 2),
    ('PUT', '/api/v1/tickets/{id}', 2),
    ('DELETE', '/api/v1/tickets/{id}', 2),
    ('GET', '/api/v1/ticket_history/{id}', 2),  # inbox.ticket_history (Zammad has the same call)
    ('GET', '/api/v1/ticket_articles/by_ticket/{id}', 2),
    ('POST', '/api/v1/ticket_articles', 2),
    ('GET', '/api/v1/ticket_attachment/{id}/{id}/{id}', 2),
    ('GET', '/api/v1/ticket_overview', 2),
    ('GET', '/api/v1/ticket_states', 2),
    ('GET', '/api/v1/ticket_priorities', 2),  # inbox.options builds '/api/v1/' + path
    ('GET', '/api/v1/tickets', 2),  # workspace.tickets without a query
    ('GET', '/api/v1/search', 4),  # only the chat report's fallback; answers tagged chat sessions
    ('GET', '/api/v1/search/chat_session', 4),  # chat report; answered from the bridge's own chat records
    ('GET', '/api/v1/text_modules', 2),
    ('GET', '/api/v1/text_modules/{id}', 2),
    # Phase 3: email
    ('GET', '/api/v1/email_addresses/{id}', 3),  # built as '/api/v1/email_addresses/' + id
    # Phase 4: knowledge base and the rest
    ('POST', '/api/v1/knowledge_bases/init', 4),
    ('POST', '/api/v1/knowledge_bases/search', 4),
    ('POST', '/api/v1/knowledge_bases/{id}/answers', 4),
    ('PATCH', '/api/v1/knowledge_bases/{id}/answers/{id}', 4),
    ('POST', '/api/v1/knowledge_bases/{id}/answers/{id}/has_publishing_update', 4),
    ('GET', '/help', 4),
    ('GET', '/help/{rest}', 4),  # widget.article streams public help-centre pages
]


def pattern_regex(pattern):
    """'/api/v1/users/{id}' -> regex matching '/api/v1/users/42'."""
    import re
    escaped = re.escape(pattern).replace(r'\{id\}', r'[0-9]+').replace(r'\{name\}', r'[^/]+').replace(r'\{rest\}', r'.+')
    return re.compile('^' + escaped + '$')
