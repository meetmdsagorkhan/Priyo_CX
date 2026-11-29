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

A paired staff API accepts explicit mode web only for a writable web conversation and records a public native article. The existing private-note and email modes remain distinct. Recorded confirms native storage; it does not establish notifications, email or provider delivery. The custom agent composer now exposes Web reply with private-content/file locks, public-only knowledge, draft persistence and synthetic interrupted-response/receipt recovery evidence. The customer reply website now has a personal request queue/history and public follow-up composer; current qualification is recorded below.

Customer request creation is still unfinished. Existing native registration/sign-in is not replaced or independently production-qualified by these APIs. Customer request creation, issue forms, status milestones, public knowledge/search, chat installation, identity verification, preferences, notifications and satisfaction remain in scope.

## Acceptance

Local mocked tests exercise customer-to-staff denial, ownership filtering, public/private article isolation, file scanning and ownership/access changes. Disposable native tests additionally establish shared-organization access in native Zammad, then prove that the personal portal remains narrower. Scanner fixtures prove integration mechanics only. Consult VERIFICATION.md for completed native runs and current counts; source existence or a synthetic response is not production acceptance.


Public reply validation:190 local passed/8 skipped and181 pinned PostgreSQL passed, including simultaneous customer submissions producing one native write. The complete disposable native run passed customer reply/file/duplicate/receipt, ordinary-agent public web response and ownership revocation, followed by scoped cleanup. Scanner fixtures only. Customer browser composer/recovery is now synthetically qualified below; native notifications and production/provider acceptance remain unfinished.


### 28 November — customer request website in qualification

Continued from541ff6 with the approved shared evergreen layout: personal request queue/search, public conversation/status/files, native customer-session routing, public follow-up composer and per-customer/request drafts. Reload retains text but requires reattaching lost files or explicitly continuing without them. Pending UUID receipts persist and block automatic resend. Browser synthetic acceptance passed empty-search/clear, private-note exclusion, foreign-case unavailability, phone queue/back, staff-route customer redirect, interrupted committed customer reply/reload/recovery and matching49-byte file download; one new public article/file appeared. Seven desktop/phone/normal-window captures are under .impeccable/review/customer-portal/. DESIGN.md/shared tokens unchanged; static detector returned[].

191 local passed/8 skipped,182 pinned PostgreSQL passed,17 frontend tests and production build passed. Runtime9f1c4e2c1eea packaged smoke passed. The first native process exited143 before customer assertions; only exact disposable projectpriyo-native-test-47e2aff325 and its volumes were removed, confirmed. A fresh complete native run and independent scoped finish review are in progress. No provider delivery, production sign-in/registration, full portal or catalogue completion is claimed. Native request detail now requests expanded state names; scanner capability is shown without promising scanner readiness.

Next: follow native/review to a result, save a verified private checkpoint, then implement customer request creation over native customer policy with scanned files and duplicate/unknown-write protection. Registration/recovery, public knowledge, forms, notifications, milestones, chat installation and remaining catalogue remain unfinished.


Customer website UI review returned **ship** at personal list/history/public-reply scope. All seven captures valid; no material fixes. No palette or layout-system changes. Approved system files and generated tokens remain unchanged. This does not close customer creation, production registration/sign-in, notifications, knowledge, forms or the remaining catalogue.


### Customer website native qualification completed —28 November

The fresh full disposable Zammad7.3.0 run passed, including expanded customer request state/scanner-capability metadata, own-request history/search/public-file bytes, private exclusion, shared-organization isolation, ownership revocation, customer reply/file/duplicate/receipt and paired ordinary-agent public web response. All preceding staff/bootstrap/knowledge/report/event/worker checks passed. Exact projectpriyo-native-test-71b2b5f5d4 and its disposable volumes were removed; unrelated Immich services stayed running. Initial process143 was an interrupted validation run, not a completed pass; its47e2aff325 project cleanup was separately confirmed.

Final checks:191 local passed/8 skipped;182 pinned PostgreSQL passed;17 frontend passed/build passed. Browser synthetic creation of one public follow-up with file, interrupted-response recovery without resending and identical49-byte download passed. Independent scoped UI review:ship, seven valid captures, no material fixes, detector[]. Runtime4581ee8dee80 passed packaged smoke; the final documentation/source-package rebuild and smoke result are in the checkpoint commit message. No schema, token, native upstream Compose, production/customer-provider delivery or live malware-readiness claim.

Active next implementation: customer request creation over the current native customer policy, bounded scanned files and namespaced duplicate/uncertain-result receipts, then the matching approved-system UI. The personal history/reply website is available at /priyo/workspace/#portal. Native sign-in is reused; production registration/sign-in/recovery acceptance, request creation, public knowledge, forms, milestones, notifications and remaining catalogue/channel work remain unfinished. Keep implementing after this checkpoint.

### 29 November — customer request intake

The portal has a new-request form, per-account tab drafts and a saved-result check for interrupted submissions. Department choices come from the current native customer intake settings. The bridge uses the current customer account, stores the first message as a public web article and scans files before dispatch. Confirmation opens the new conversation. If confirmation is interrupted, check the saved result or review your requests before starting another submission.

### 29 November — public Help Center navigation

The portal exposes the public Help Center before sign-in and from the customer navigation rail when available. The rail opens it in a separate tab to preserve the current request and draft. The availability check sends a guest request to the native public help route. The local preview serves synthetic help articles. Live publication and access follow the native Help Center configuration.

### 29 November — registration and account recovery

The signed-out portal shows registration and password reset links when enabled in the native security settings. These open the same-origin native account screens. The Priyo bridge returns only availability flags. Synthetic preview continues to use sample sessions. The disposable acceptance test exercises email verification and a one-use reset through a project-local mailbox.

### 29 November — issue-specific request intake

In Operations → Forms, a supervisor can select Customer portal as the audience, choose the support department, and publish the form. The form must be department-scoped. Customers choose an eligible issue type in New request, or use General request. The portal preserves form drafts, validates conditional answers against the selected version, and adds the accepted answers to the first message with the selected attachments. When a form changes, customers choose a current form or continue with a general request.
