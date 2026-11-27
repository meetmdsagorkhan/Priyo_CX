# Priyo CX

<!-- impeccable:product-schema 1 -->

## Platform
web

## Stack
Delegated by the user. Zammad is the selected helpdesk foundation, subject to the evidence in docs/RESEARCH.md. Keep upstream case management and identity; implement missing CX capabilities as versioned extensions. PostgreSQL and Docker Compose are the initial operating platform. A multi-service deployment must still feel like a single application to agents.

## Users
Priyo internal use only; selling the software and operating unrelated customer workspaces are outside the current scope. Support agents handle customer conversations, specialists investigate linked cases, managers supervise service quality and staffing, administrators govern access and integrations, and customers use secure self-service.

## Product Purpose
Bring all 34 modules from docs/FEATURE_CATALOGUE.md into one internal Priyo CX application. All channels listed in the catalogue remain in scope. As of 27 November 2026, the user also requires all software capabilities of Zoho Desk’s highest published subscription tier as a feature-parity benchmark; reconcile these separately against the original catalogue without deleting its 568 IDs. Success is verified customer-facing behavior and reliable operations from internal go-live, not the appearance of feature coverage.

## Operating Context
The user has a domain and will obtain appropriate production infrastructure. Do not reduce product scope to fit the development laptop. The domain itself, credentials, provider accounts, data residency requirements, support volumes, business hours, and actual team structure are not yet supplied.

## Capabilities and Constraints
Native Zammad features require configuration and acceptance testing. Third-party channels require official account permissions and live delivery verification. Newly written extensions are not production approved until authorization, failure recovery, migration, and operational tests pass. No promise that any selected upstream implements every catalogue bullet. Zammad's AGPL notices and corresponding-source obligations must be preserved. SaaS billing, reseller features and multi-company tenant administration are not required.

## Brand Commitments
Name: Priyo CX. Direct, clear support language. No invented customers, compliance certifications, usage metrics, or availability guarantees. The user rejected the current dated-looking palette and interface on 27 November 2026 and requested a modern redesign informed by current competing products. The user subsequently approved the refined reference-led evergreen inbox: one full-height product rail, inbox navigation, queue-local search, central conversation and customer inspector. DESIGN.md and design-system.css govern all new frontend work.

## Evidence on Hand
Complete user feature catalogue, copied verbatim into docs/FEATURE_CATALOGUE.md. Research and pinned upstream source references are in docs/RESEARCH.md and deploy/upstream/PROVENANCE.json. No production customer data or channel credentials have been supplied.

## Product Principles
- One authoritative case history, with no second competing ticket database.
- Public replies and private collaboration have distinct authorization boundaries.
- Configuration, code completion, and live verification are distinct states.
- Preserve upgradeability and favor supported upstream APIs.
- Quality and successful resolution drive recognition; raw ticket volume does not.
