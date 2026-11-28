# Customer self-service boundary

The custom customer portal is being implemented separately from the staff workspace. This checkpoint supplies a personal-request read API; it is not a complete customer-facing website or a production portal release.

## Identity and scope

`/cx/portal/*` uses the authenticated customer's native Zammad cookie session and current `ticket.customer` permission. `/cx/desk/*`, `/cx/me` and operations retain their fixed staff permission gates. No browser parameter can select the required permission. Customer-scoped native role responses use permission IDs; these are resolved only against the matching authenticated session’s current Permission assets, with active-state and metadata validation. No seed permission ID or privileged service token is used. The bridge stores no customer passwords, shared privileged token or duplicate ticket history.

Personal request access requires current native ticket access **and** `ticket.customer_id == signed-in customer ID`. Native shared-organization access does not expand this personal API. Organization-wide customer views require separate explicit implementation and acceptance. Native user/account, organization and case controls remain authoritative.

## Implemented API source

- `GET /cx/portal/me`: current customer's ID, display name, timezone and personal scope.
- `GET /cx/portal/tickets`: paginated native search with a structured customer-ID constraint, bounded text query and explicit own-record filtering; no staff assignment/group fields.
- `GET /cx/portal/tickets/{id}`: own request summary and explicitly public native articles only. Private or missing-visibility articles are omitted. HTML is converted to plain text; raw preference diagnostics are not exposed.
- `GET /cx/portal/tickets/{id}/articles/{article_id}/attachments/{attachment_id}`: rechecks ownership, public article and file membership, then streams bounded native bytes through the same scanner and safe download headers used by the staff workspace.

There are no custom portal mutation routes in this read checkpoint. Existing native registration/sign-in is not replaced or independently production-qualified by these APIs. The customer website, ticket creation/reply, issue forms, status milestones, public knowledge/search, chat installation, identity verification, preferences, notifications and satisfaction remain in scope.

## Acceptance

Local mocked tests exercise customer-to-staff denial, ownership filtering, public/private article isolation, file scanning and ownership/access changes. Disposable native tests additionally establish shared-organization access in native Zammad, then prove that the personal portal remains narrower. Scanner fixtures prove integration mechanics only. Consult VERIFICATION.md for completed native runs and current counts; source existence or a synthetic response is not production acceptance.
