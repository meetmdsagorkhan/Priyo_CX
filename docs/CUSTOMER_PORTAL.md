# Customer self-service boundary

The custom customer portal is being implemented separately from the staff workspace. The personal-request read API is qualified locally and against disposable native Zammad. Public reply APIs are qualified against disposable native Zammad; this is not a complete customer-facing website or a production portal release.

## Identity and scope

`/cx/portal/*` uses the authenticated customer's native Zammad cookie session and current `ticket.customer` permission. `/cx/desk/*`, `/cx/me` and operations retain their fixed staff permission gates. No browser parameter can select the required permission. Customer-scoped native role responses use permission IDs; these are resolved only against the matching authenticated session’s current Permission assets, with active-state and metadata validation. No seed permission ID or privileged service token is used. The bridge stores no customer passwords, shared privileged token or duplicate ticket history.

Personal request access requires current native ticket access **and** `ticket.customer_id == signed-in customer ID`. Native shared-organization access does not expand this personal API. Organization-wide customer views require separate explicit implementation and acceptance. Native user/account, organization and case controls remain authoritative.

## Implemented API source

- `GET /cx/portal/me`: current customer's ID, display name, timezone and personal scope.
- `GET /cx/portal/tickets`: paginated native search with a structured customer-ID constraint, bounded text query and explicit own-record filtering; no staff assignment/group fields.
- `GET /cx/portal/tickets/{id}`: own request summary and explicitly public native articles only. Private or missing-visibility articles are omitted. HTML is converted to plain text; raw preference diagnostics are not exposed.
- `GET /cx/portal/tickets/{id}/articles/{article_id}/attachments/{attachment_id}`: rechecks ownership, public article and file membership, then streams bounded native bytes through the same scanner and safe download headers used by the staff workspace.

## Public reply API source

- `POST /cx/portal/tickets/{id}/messages`: body, request UUID and optional scanned files only. Sender Customer, type web and public visibility are fixed by the server; extra envelope/private-mode fields are rejected. A native article and its files share one duplicate-protected write.
- `GET /cx/portal/tickets/{id}/messages/{request_id}`: actor-private saved-result lookup, with current own-case authorization and public article/author checks. Unknown outcomes return no article ID and block automatic resend.

Receipt keys use a deterministic customer-operation UUID namespace over the client UUID. Staff request keys do not alias customer receipts; no new table, password or message content is stored. Native ticket/group follow-up policy remains authoritative, including closed requests. The own-customer check precedes the native write; it is not an atomic compare-and-swap with a concurrent native ownership update. That race remains an open foundation limitation.

A paired staff API accepts explicit mode web only for a writable web conversation and records a public native article. The existing private-note and email modes remain distinct. Recorded confirms native storage; it does not establish notifications, email or provider delivery. The custom agent composer now exposes Web reply with private-content/file locks, public-only knowledge, draft persistence and synthetic interrupted-response/receipt recovery evidence. The customer reply website is still unfinished.

Customer request creation is still unfinished. Existing native registration/sign-in is not replaced or independently production-qualified by these APIs. The customer website, request creation, reply UI, issue forms, status milestones, public knowledge/search, chat installation, identity verification, preferences, notifications and satisfaction remain in scope.

## Acceptance

Local mocked tests exercise customer-to-staff denial, ownership filtering, public/private article isolation, file scanning and ownership/access changes. Disposable native tests additionally establish shared-organization access in native Zammad, then prove that the personal portal remains narrower. Scanner fixtures prove integration mechanics only. Consult VERIFICATION.md for completed native runs and current counts; source existence or a synthetic response is not production acceptance.


Public reply validation:190 local passed/8 skipped and181 pinned PostgreSQL passed, including simultaneous customer submissions producing one native write. The complete disposable native run passed customer reply/file/duplicate/receipt, ordinary-agent public web response and ownership revocation, followed by scoped cleanup. Scanner fixtures only. Browser composer/recovery, customer website, native notifications and production/provider acceptance remain unfinished.
