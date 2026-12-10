# Priyo_CX redesign — per-screen implementation notes (engineer)

Clone: `~/workspace/priyo-cx-team/.zoho-redesign/`, dev @ `bd201c3e`.
All commits local, never pushed. Baseline: pytest 769/13, npm 332.
Final: pytest 769 passed / 13 skipped / 15 warnings; npm 335 passed;
tsc clean; build clean; check:design 37 tokens.

Design boundary (user, 2026-12-10): borrow Zoho's structure and feel;
visual expression is Priyo's own (evergreen tokens, Manrope, Lucide).
Preserved throughout: PR #12 top bar + collapse rules, PR #11 green
dot, all 22 PR #7 fixes, SLA delete fix, PR #9 placement removals.

## S0 Tokens
- `DESIGN.md`, `scripts/design-tokens.mjs`, `design-tokens.css`,
  `design-system.css`: `typography.display` (Manrope Variable 32px/700,
  tnum) and `colors.scrim` rgba(9,28,20,.32); 36 → 37 tokens.
  `.cx-display` utility; `.stat-value` uses it. Backdrops in
  `zoho-inc17.css` / `zoho-inc23.css` use `var(--cx-color-scrim)`.
  The legacy `styles.css` editor-dialog backdrop (`#132c254c`) was
  left alone: legacy minified surface, not in the spec file map.
- `tests/e2e/ui_contracts.py`: regex now accepts rgba() values and
  expects 37 tokens (Batch 1 latent failure found by the full suite).

## S1/S2 Tickets
- `TicketActions.tsx`: More menu gains Merge tickets / Split ticket /
  Link a ticket (GitMerge/Scissors/Link2); they open the inspector at
  the new `#linked-cases` anchor (`CaseLinks.tsx`, focusable h3).
  Backend already existed (`/desk/tickets/:id/merge`, `/links`).
- `ticketCore.ts`: `stateLabel` / `priorityLabel` (open→Open,
  "2 normal"→Normal); used by inspector selects and `NewTicket.tsx`.
- `TicketDesk.tsx`: unconfigured SLA reads "No SLA policy for this
  ticket" + "View SLA policies" link (`#operations/sla`); empty
  read-only fields read "Not set" (was "—").
- Deviations: the `handshake` work-mode key is unchanged — its UI
  label is already Priyo's "Awaiting pick-up"; renaming the key would
  break the backend API contract and stored custom views. No
  "Suggested from Knowledge" panel exists anywhere — nothing to
  restyle. "Mark as unread", "Apply macro", "Save and add article"
  are the spec's own kept wordings.

## S4/S5 Dashboards & reports
- `HqDashboard.tsx`: H1 is the dashboard's own name (was
  "Headquarters"); KPI "Happiness" (was "Happiness rate").
- `hqTypes.ts` / `charts.tsx`: delta "No change since you opened
  this page", shown only when the session recorded a comparison;
  all-zero sparkline renders "No activity yet"; `.stat-spark-empty`.
- `analyticsHelpers.ts`, `Dashboards.tsx`, `StaticReports.tsx`:
  report titles in sentence case; donut "Customer satisfaction";
  reports list is a ruled table (Report / Description / Last run /
  Updated) with session-local "Last run" ("Never run" initially) and
  per-row Run now + Schedule… (preselects the form); "Create new
  report" is primary.
- Tests updated: the D22 delta wording test and 1 new StatCard case.

## S6 Knowledge
- `Knowledge.tsx`: rail "Manage knowledge" (was "Manage KB").
- Visibility is a dot+text badge via `visibilityLabel`
  (Published/Internal/Not set; green dot for Published) in reader
  meta and list rows; `.cx-visibility-badge` / `.cx-visibility-dot`
  in `design-system.css`.
- `KbGallery.tsx`: empty "No files yet". `KbModeration.tsx`: empty
  "No comments waiting for review". `KbInsights.tsx`: "Articles to
  revisit" / "Article helpfulness". The Insights sync note already
  read "Updated live on every read. There is no 12-hour sync."

## S7 Customers
- `Customers.tsx`, `CustomerProfileTabs.tsx`: tab "Conversations"
  (was "Ticket interaction" — the per-ticket message view, distinct
  from the Tickets list).
- `CustomerStats.tsx`: "How customers reach us" (was "Where they
  reach us"), "Response" (was "Reply between messages"); Status uses
  `stateLabel`. Tab empties render only after a successful load, so a
  loaded stat can never contradict a loading tab.

## S8 Community
- `communityTypes.ts`: sort "Recent topics" (was "Recently active"),
  shared by Staff + Portal.
- `StaffCommunity.tsx`, `PortalCommunity.tsx`: "Notify by email (up
  to 5, comma-separated)", "Follow", "Pin this topic (pinned
  first)"; every category display falls back to "Not set".
- Linked ticket is a Priyo link chip (`.cx-link-chip` in
  `zoho-inc18.css` — the class-ownership test requires `cx-` classes
  for these components to live there). List rows keep plain
  "Ticket #N" text: a link inside the row `<button>` would be
  invalid HTML.
- Deviation: the link chip has no state dot — no ticket state exists
  in the topic payload.

## S9 Activities
- `Activities.tsx`: tab "All" (was "All activities"); empty All is a
  designed state ("No activities yet" + "Add your first task",
  opens the task form); reminder submit "Set a reminder".
- `ScheduledReplies.tsx`: empty gains "Set up scheduled replies"
  (links to #tickets — scheduling happens from a ticket) + "Learn
  how scheduled replies work" (links to #knowledge; no dedicated
  help article exists — flagged). "Scheduled sending is off" was
  already honest in both views.

## S10 Contracts
- `Contracts.tsx`: empty state is Priyo's own geometric document
  mark (inline SVG, token colours) + "Contracts link an account to
  a support plan with dates and an SLA." + primary "New contract";
  header count is always real ("0 contracts", never null); form
  label "Notify before expiry — choose agents".
- New searchable `PlanPicker` (filters loaded plans by name).
  Account lookup and typed dates were already correct.

## S11 Setup
- `SetupHome.tsx`, `setupValidation.ts`: groups are Priyo's
  ("People & access", "Data", "Developer", "Personal");
  "Assistant" (was "Zia / AI"); Automation notes say "Process"
  (not "Blueprint"); quality-board blurb no longer names Gamescope
  and setup search no longer surfaces it (the entry id and endpoint
  stay — internals).
- New plain "What's new in Priyo CX" card (dated, verifiable lines:
  10 Dec 2026 top nav / green dot / SLA deletes) + Documentation
  link to #knowledge. No dark promo card.
- Deviations: no Videos link (no video library exists — flagged);
  Setup home stays a searchable index, not a rebuilt grouped card
  grid + sidebar (spec framing is deltas only).
- `Automation.tsx`: user-facing "Process" everywhere (type name,
  validator, `/desk/blueprints` endpoint and tab key unchanged).
- `ChatOpsAdmin.tsx`: "Help centre" tab (was "Answer Hub";
  `/chat/answer-hub/*` endpoints unchanged).

## S12 Marketplace
- `ecosystemHelpers.ts`, `Marketplace.tsx`: Featured badges and
  featured-first ordering removed — `installedFirst()` (installed
  first, then alphabetical); category counts are registry counts
  only; "Buy" / "Visit site"; "Assistant" tab (was "Zia");
  installs ask first via a confirmation banner (registry-only,
  nothing live connected, payment on the provider's site);
  installed cards show Configure + Remove ("Uninstall" renamed
  "Remove"). `.eco-featured` CSS removed; `.eco-confirm` added.
- Deviation: Buy/Visit buttons in the detail dialog are disabled
  for non-installable actions — no provider URL exists in the
  registry data, so no external link can be rendered (flagged).

## S13 Social / IM
- `Social.tsx`: unconfigured state is "Connect your social
  accounts" + "Reply to Facebook, X and Instagram comments from the
  ticket queue." + a "How it works" 3-step explainer + "Connect an
  account" (opens brand creation); test-transport honesty kept as a
  hint. Brand status reads "Connected" (dot+text), not raw "active".
- `IMHub.tsx`: no change. The hub always lists its 7 channels with
  real connection states ("Test connected" / "Live requested — not
  connected"); there is no unconfigured card to restyle. Heading
  "All Conversations" has no fake count. Empty state already honest.

## S14 Live chat
- `LiveChatPanel.tsx`: not-enabled "Live chat is not enabled" +
  "Enable live chat" (managers; opens the Chat settings `<details>`
  via `settingsOpen`, with the note that enabling records the
  enabler as owner); empty "No chats right now" + "Chats appear
  here when visitors write in." + "Open the widget settings"
  (managers). "Create ticket" (`ChatConvertButton`) is now in the
  conversation header actions. Closed chats get a neutral
  subtle-surface strip ("Chat completed · This conversation has
  ended." + "Show details" opens the visitor inspector);
  `.live-chat-completed` in `design-system.css`. No "Ended by …"
  text is invented — no ended-by data exists in the session.
  Bubbles already reuse `.desk-message`; timestamps sit in the
  message header, not overlaid.
- `ChatOperatorConsole.tsx`: queue "Active over 5 minutes";
  header comment reworded to Priyo wording. Operator status is
  already one source of truth (shared presence record).
- `chat_ops.py`: canned replies are Priyo's own 6 (Acknowledge,
  Apology, Issue fixed, Pricing question, Transfer, Greeting),
  replacing Zoho's 9 defaults. The "/" picker reads from
  `/chat/canned-replies`, so the new set flows through.
- `SelfServiceWidget.tsx`: "Powered by" footer line removed
  (coordinator decision 4 — do not invent wording); "Submit a
  request in the help center"; "That did not help — submit a
  request".
- `VisitorChat.tsx`: offline "We're not available right now." /
  "Leave a message and we'll get back to you." (buttons "Submit a
  request" / "Browse help articles"); "Submit a request instead" /
  "Submit a request while you wait".
- `widget.css`: launcher is round (`border-radius:50%`, icon-only).
  Greeting renders in full (wrapping span) — no truncation fix
  needed. `.widget-primary` already uses `--widget-accent`.
- Deviation: "Enable live chat" only opens Chat settings — no
  separate enable control exists in this UI (enabling is native
  config). Flagged in the final report.

## S15 Portal
- `CustomerPortal.tsx`: request rows carry the PR #11 green unread
  dot (joined from `notifs.items` on `ticket_id` + `unread`).
  New-request flow already said "New support request" / "Submit
  request". Detail already uses the same bubbles and "Public reply".
- Deviation: there is no public portal hero / tiles / escalation
  band / footer component in this codebase — `CustomerPortal.tsx`
  is the signed-in requests view; the public help centre is the
  native Zammad portal (`/help`) or the widget. Nothing to change;
  flagged as not-applicable / native surface. The widget's
  knowledge search is the in-codebase KB surface.

## S17 Feeds
- `TeamFeeds.tsx`: composer "Share an update with your team…",
  filter "All posts". Publish feedback already worked (saving
  state, "Posted to your team.", error surfacing).

## S19 Shared
- `PreferencesPanel.tsx`: "Dashboard scope" (was "Headquarters
  scope"). No theme colour picker exists — already compliant.
- `hqTypes.ts`: quick-add hint "Build a dashboard"; centre tab
  "Email failures" (was "Delivery failures") with the note
  reworded to match.
- `NotificationsCentre.tsx`: note reworded to "email-failure".
  Top-bar nav label "Headquarters" stays (coordinator decision 2).

## Seed enrichment (decision 3)
- `preview.py` `seed()`: community topics 2→4, approvals 3→5,
  forms 3→4, submissions 1→2, reviews 2→3, shifts 4→6, routing
  rules 2→3, macros 2→3, consents 2→3, time entries 3→5.
- Deliberately NOT enlarged (pinned by tests): tickets stay
  101–106 (`test_preview_vercel.py` asserts the exact id set),
  incidents stay 5, guides stay 1, KB answers stay 3; no seeded
  social brands (the onboarding state is a designed screen) and no
  seeded chat sessions ("No chats right now" is a designed empty
  state). Full pytest after the change: 769 passed, identical to
  baseline.

## Screenshots
- `screenshots/before/`: 75 shots, 15 screens × 5 widths
  (1920/1440/1280/768/390). No 1024px before shots: the baseline
  code is no longer checked out, so a 1024 "before" taken now
  would show the redesigned UI — flagged as a coverage gap, not
  faked.
- `screenshots/after/`: 96 shots, 16 screens × 6 widths
  (1920/1440/1280/1024/768/390). `screenshots.py` WIDTHS updated
  to include 1024 per the skills briefing.
- Note: at 390px the `ticket-detail-inspector` click is skipped
  (the ticket list is hidden once a ticket is open at mobile
  width), so that shot duplicates the detail view; the inspector
  at 390px is a drawer, not a visible column.
- The 390px ticket-detail before/after files are byte-identical:
  the visible parts at that width (title, state, SLA chip,
  Resolve, conversation, collapsed composer) were not changed by
  the redesign; the changed copy lives in the inspector.
- "Conversation details" heading: the source has a normal space;
  the 1440px before-shot rendering looked joined — a rendering
  artifact, not a code defect.

## Honest gaps for the final report
- Premium tier discriminator: Premium is a group-2 default with
  `priority_id: None`; group scoping is the discriminator — no
  separate tier field exists.
- No Videos link (Setup), no provider URL for Buy/Visit-site
  buttons (Marketplace), no "Ended by" data for the closed-chat
  strip, no public portal hero component in this codebase, no IM
  unconfigured card, "Enable live chat" only opens settings, the
  community link chip has no state dot (no ticket state in the
  topic payload), no dedicated help article for scheduled replies
  (link goes to #knowledge), no 1024px before-screenshots.
- "Powered by" footer: removed per coordinator decision 4;
  attribution wording is a user decision — nothing invented.
