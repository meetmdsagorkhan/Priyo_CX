# Priyo_CX — Redesign Spec (Zoho-structure, Priyo-expression)

**Owner:** Senior UI/UX Designer (Apple-level)
**Status:** Spec complete, ready for the engineer. No implementation code in this file.
**Base:** `dev @ bd201c3e` (PR #12 top bar merged, PR #11 green-dot merged, PR #7 UI fixes merged, SLA delete fix merged).
**Sources:**
- `ZOHO-VISUAL-REFERENCE.md` (auditor cross-check, 19 sections, built from both audits) — primary visual reference.
- `ZOHO-VISUAL-AUDIT.md` (fresh visual audit, 10 Dec 2026, 14:27–14:32 Dhaka, 1920px, 14 screens).
- `ZOHO-AUDIT.md` (feature inventory, two runs, 5 Dec 2026).
- `DESIGN.md` (approved token system — normative for colour, type, spacing, components).
- `docs/UI-REDESIGN-PLACEMENT.md` (PR #9 placement inventory — what stays, what moved, what was removed).
- Current source in `apps/workspace/src/` and a live local preview (bridge :8100 + Vite :5173, sample data), screenshots captured 10 Dec 2026 at 1440px for tickets, HQ, Reports, Knowledge, Customers, Activities, Contracts, Setup, Marketplace, live chat, and the portal sign-in gate. Where the current build already matches this spec, the spec says so — the engineer changes only what differs.

## The hard boundary (user, 10 Dec 2026 — overrides everything else)

Borrow Zoho's **structure and feel**. Never copy Zoho's **visual expression**: not its assets,
exact colour scheme, exact type choices, exact wording/labels, distinctive component styling,
or a pixel-for-pixel replica of any screen.

**The test, applied to every screen in this spec:** a user should feel *"this works like Zoho"* —
but a side-by-side screenshot comparison must look clearly like a different product. If a screen
could be mistaken for Zoho Desk at a glance, it is too close: change the visual treatment (colour,
type, spacing, component style, arrangement) until it is unmistakably Priyo.

"Every pixel" is the **quality bar**, not a copying instruction: pixel-perfect, every element placed
intentionally, nothing extra or unwanted, consistent spacing and typography, at 1920/1440/1280/768/390.

## What "feels like Zoho" means (structure to borrow)

- Top-bar module navigation, org context in the centre, create/search/alerts/settings/identity on the right.
- A ticket workspace built as queue → inspector → conversation, conversation widest.
- Lists that triage at a glance: status, priority, channel, recency, right-aligned counts.
- KPI cards → charts → work lists on dashboards.
- Lifecycle tabs (Published / Draft / Review / Expired) on content lists.
- A setup surface organised as a searchable grouped grid, opened as an overlay.
- One coherent Priyo visual system expressing all of it.

## What is never Zoho's (Priyo's expression, everywhere)

- **Colour:** evergreen tokens only (`DESIGN.md`): deep green rail `#063e2d`, primary `#196e4b`,
  canvas `#f7faf7`, pale-green selection `#eaf4ed`, white surfaces, amber private notes, lavender
  email pair. Never Zoho navy, never Zoho blue `#2f7de1`-ish, never the orange/green portal palette,
  never pastel strip-card colours (blue/orange/green/grey) as a dashboard signature.
- **Type:** Manrope Variable for headings, platform sans for working text. Never Zoho Puvi, never
  Zoho's ~13px body / 11px uppercase-label scale as a look. Priyo body is 14px; workflow-critical
  metadata is never below 12px; uppercase micro-labels are 11px only for non-essential group labels.
- **Icons:** Lucide utility icons (18px, 1.65–2px strokes, round caps/joins) + attributed brand SVGs
  for channels. Never Zoho's icon set, never emoji, never letter badges for brands.
- **Components:** 7px controls, 12px containers, 13px bubbles, flat ruled surfaces, 1px dividers,
  subtle `0 1px 3px` selected-tab shadow at most. No soft-shadow card grid as the default surface,
  no underline-only inputs, no outline-pill status badges as the status language.
- **Wording:** Priyo's own labels throughout. Every screen below lists the Zoho words that must
  NOT appear (see each "Deliberately avoided" list).

## Preserves — do not redesign away (engineer: these are constraints, not suggestions)

1. **PR #12 top horizontal bar with labels** (`TopBar.tsx`, `ui-topnav.css`): brand mark + labelled
   module links, compact 168px search trigger (`/` opens the palette), Add, bell with real unread
   count, module grid, avatar as the single account/preferences entry, "More" menu with admin
   shortcuts. Collapse rules stay: secondary modules icon-only ≤1440px, all icon-only ≤1100px in a
   scrollable nav, search icon-only ≤1100px. The bar is never hidden and never navy.
2. **PR #11 green-dot unread indicators** (`.inc16-unread-dot`, 8px, `--cx-color-focus`): an 8px
   solid green dot before the customer name on unread queue rows, with `role="img"` + "Unread ticket"
   label, plus bold row text. Never a count badge alone, never Zoho's green-outline status pill.
3. **PR #7 UI-fix defects (22):** conversation-first layout, collapsible composer, live-chat reply
   from the ticket, visible Resolve button, queue-local search, central conversation, contextual
   inspector, no duplicate controls (see `docs/UI-REDESIGN-PLACEMENT.md`). Where a Zoho pattern
   conflicts with a fix, the fix wins and the pattern adapts.
4. **SLA delete fix:** `_tombstone` defined; SLA/routing deletes return 200. No visual change, but
   the delete confirmations in Setup must keep working.
5. **PR #9 placement inventory:** the removed/moved list in `docs/UI-REDESIGN-PLACEMENT.md` stands —
   no resurrected Hide gear, no decorative team-note, no second toggle, no duplicate sort selects.

## One system, not three (the single biggest structural lesson)

Zoho ships three visual systems with no shared accent: navy/grey Desk console, flat light SalesIQ,
orange/green portal — and even inside Desk the ticket inspector sits LEFT while the chat inspector
sits RIGHT. Priyo has **one system**: the same tokens, type scale, component styles, status language
and inspector side (RIGHT, contextual drawer ≤1100px) across the agent console, the live-chat console
and the customer portal. The portal keeps its own rail (per the Dec 9 decision) but wears Priyo
tokens, Priyo type and Priyo components — it is recognisably the same product, not a third brand.

## Global rules that apply to every screen (do not repeat per screen)

- **Density:** design for realistic data, not empty states. The seeded preview must show the design
  at realistic density. Empty states are designed, not blank: a short bold line, one grey sub-line,
  one useful next action — Priyo's own restrained illustration style (simple geometric/line mark in
  token colours), never Zoho's line-art contract+gear, never >60% dead white space with no action.
- **Never render a raw null.** Missing values show "—", "0", or "Not set" (labelled, e.g. "Category:
  Not set"). Any `null`/`undefined`/`NaN` reaching the DOM is a defect. Counts must agree with the
  list on the same screen (Zoho showed "No Tickets available" while counts said 1).
- **One source of truth per status.** Agent availability, chat status, ticket counts, KB counts are
  each read from one place and shown identically everywhere. No "Available" here / "Offline" there.
- **Timestamps never overlap content.** Timestamps have reserved space outside bubbles and rows
  (metadata line, right-aligned column). Never overlaid, never absolutely positioned over text.
- **Tooltips and titles never truncate mid-word without a full value on hover.** Widget/launcher
  titles respect their character limit in the editor and ellipsize gracefully with full text on hover.
- **Loading is honest and fast.** Skeleton with the same layout as the loaded screen, brief, no
  shimmer animation, no blank white flash, no "New: undefined / Updated: NaN" first paint. Counts
  update immediately on the action that changes them (Zoho's KB counts lagged ~50 min).
- **Forms accept what they show.** Typed dates are accepted in the displayed format; lookups match
  existing records before offering creation; clicking a field type adds it (drag is optional, never
  the only way); search that finds nothing says so and offers the next step.
- **Status language:** Priyo's dot + text (`.desk-state`: coloured dot + capitalised word), status and
  SLA as separate wrapping pills, priority as its own indicator — never merged into one badge, never
  Zoho's green-outline pill / red-bold-text priority / grey pill trio. Green alone never means success.
- **Chat → ticket is one click.** Zoho has no manual convert-to-ticket path; Priyo has one
  (`ChatConvertButton.tsx` already exists — surface it prominently in the chat console and the
  ticket composer, see S14). Likewise ticket Merge / Split / Link exist in Priyo's ticket actions
  (Zoho had none visible) — keep them visible in the ticket "More" menu.
- **Motion:** 120ms ease-out for colour/border, 180ms for drawers; no animation on keyboard nav,
  data values or message arrival; reduced motion respected; no shimmer.
- **Accessibility (carried from DESIGN.md, unchanged):** visible 2px `primary` focus ring (+2px
  offset), 44px touch targets ≤760px, real tabs/links/buttons with `aria-current`/`aria-sort`,
  skip link, drawers with name/close/Escape/focus containment/return focus, 200% text zoom, Bengali
  and mixed scripts, 320px no horizontal overflow. Loading/empty/error/disabled/uncertain-write
  states on every new screen.

---

# Per-screen spec

Each screen follows the same five parts: **(1) Structure borrowed from Zoho** — what layout/pattern
and why; **(2) Priyo's own visual treatment** — tokens, type scale, spacing rhythm, component styles,
wording; **(3) Borrowed vs original** — one-line verdict; **(4) Side-by-side test verdict**; **(5)
Deliberately avoided** — Zoho expressions NOT reproduced. Current-state notes cite what the live
preview already shows, so the engineer changes only the delta.

## S0 — Global shell / top bar

**(1) Structure borrowed.** Top-bar module navigation with the org/workspace identity at the left,
create/search/alerts/settings/identity on the right; a module-internal left column for views, queues
and tags (not module switching); a persistent utility surface for notifications and availability.
Zoho's bottom utility bar (pins, chats, contacts, live chat, help, search, clock, accessibility,
dark mode) is borrowed only as an idea — see (2) for where it lives in Priyo.

**(2) Priyo's treatment.** Already implemented (PR #12) and **kept as-is**: white 52px bar on the
pale canvas, brand mark (30px evergreen square, white "P") + "Priyo **CX**" in Manrope 15px/650,
labelled module links (13px, 7px radius, `selected` fill + `primary` text when active, `muted` rest),
compact search trigger (168px, icon + "Search" + `/` kbd), green filled Add, bell with real count,
module grid, avatar as the single account entry. No bottom bar: Priyo's utility surface is the
top-bar bell + avatar menu + the "More" menu — the viewport bottom belongs to content (queue health
strip, composer), not a second chrome strip. Availability ("Agent Online" + green dot) lives in the
avatar menu, one source of truth, not duplicated in a bottom tab. Org/workspace identity is the
brand at the left; there is no centre org dropdown (Zoho's centre "Testbusiness" dropdown is a
Zoho-ism — Priyo is a single internal workspace, not a multi-org switcher).

**(3) Borrowed vs original.** Borrowed: top-bar nav + right utility cluster + module-internal left
column. Original: white evergreen bar (not navy), Manrope labels, no bottom bar, no org switcher,
no 9-dot Zoho launcher (Priyo's module grid lists Priyo modules only).

**(4) Side-by-side verdict.** PASS as built: white bar, green brand mark, green Add, pale-green
active state — nothing in the frame reads as Zoho. Keep.

**(5) Deliberately avoided.** Dark navy top bar + navy rail pairing; Zoho blue `#2f7de1`; red "3"
badge style (Priyo's badge is `error-text` on the bell, 17px, tabular); centre org-name dropdown;
"My Pins", "Need Help", "Feature Home", "Refer and Earn", "Rate Your Experience", "Switch Trial
edition", "Email Online", "Make left panel light"; the 9-dot Zoho app launcher and its SERVICE /
SALES & MARKETING / … groupings; the bottom bar's exact icon set (megaphone, keyboard, moon) and
the floating blue "Live Chat" tab.

## S1 — Tickets list (queue)

**(1) Structure borrowed.** View dropdown with built-in + custom views; status-count filter ribbon;
card-strip rows with right-aligned status/priority; Classic/Compact/Table density switch; work-mode
switch (Status / Countdown / Priority — see avoided list for the renamed mode); saved filters; the
left rail's Views / Queue / Tags grouping; bulk selection with a bulk-action bar. Zoho's row carries
identity, state, origin and recency — Priyo's row carries the same four facts.

**(2) Priyo's treatment.** Current build already close; deltas below.
- **Left column (Ticket views):** docked white column 190–210px inside the desk at ≥1101px, drawer
  ≤1100px opened from the queue-header "Views" button. Groups: "Ticket views" (All open, Pending,
  My open, Unassigned, High priority, Closed, All tickets), "Agent queue", "Team queue", "Tags",
  "Scheduled replies" — then "Channels" (All ticket sources, Email, WhatsApp, Facebook, Messenger,
  Instagram, Telegram, LINE, WeChat, WeCom, Live chat). Group labels 11px uppercase `muted`,
  rows 36px, selected row `selected` fill + `primary` text + persistent left marker. This grouping
  is Priyo's own (Zoho splits HQ/Team Feeds/Views/Queue/Tags across the rail and buries channels).
- **Queue header:** view name as Title 18px/650 (e.g. "All tickets"), New-ticket `+` icon button.
  Status tabs Open / Pending / Closed as a segmented control (not Zoho's ALL/OPEN/ON HOLD/OVERDUE/
  MY TICKETS ribbon with counts — Priyo's counts live in the queue health strip at the foot, see
  below). "All views" + "Recently updated" sort + direction + "More" on one compact row; queue-local
  search as an icon that expands to a 200px field at the row end (searches only the current view).
- **Rows:** white, 1px `divider`, 32px avatar (initials, Priyo's 5-tint rotation — never Zoho's
  red/blue/pink trio), customer name 14px, one-line preview, `#number`, dot+text state, channel
  brand icon + label, relative time, due chip (overdue = `error-text`) and up to 2 tag chips.
  Selected row: `selected` fill + persistent marker. **Unread: PR #11 green dot (8px, focus green)
  before the name + bold text — keep exactly.** Row height by content (~100px in Classic), never
  clipping the name or number (the known 320px sub-line truncation from Increment 11 stays as-is
  per the recorded decision: the name reads fully, the number is in the queue and inspector).
- **Density switch:** Classic / Compact / Table — same control, Priyo labels. Table mode is a real
  `<table>` with sortable headers (`aria-sort`), 44px rows, tabular numerals, right-aligned numeric
  columns.
- **Bulk:** checkboxes on rows (never nested inside the row link); bulk bar appears when selected
  with scope ("3 selected"), state/priority/owner/tag/spam actions, per-row failure reporting.
  (Zoho bulk behaviour was unverified in the audit — Priyo's is specified, not copied.)
- **Queue health strip (PR #12, keep):** slim sticky strip at the queue foot — "N on this page ·
  N unassigned · N high priority · Oldest waiting 1h 9m", a 4px state bar, "Needs attention — longest
  wait over 45 minutes" in `error-text` when true, "Sample workspace · synthetic data" label in
  preview. This replaces Zoho's "Total Count: 3" header line and its "Total Count null" bug: the
  count is always rendered from the same data as the list.
- **Work modes:** Status / Countdown / Priority. "Countdown" shows due-band groups (Overdue /
  Due in 1 hour / Due in 6 hours and more / No due date) — Zoho's "Handshake" mode is not borrowed
  (no equivalent concept in Priyo; the name is Zoho's).

**(3) Borrowed vs original.** Borrowed: view dropdown + status tabs + card rows + density switch +
left views column + bulk bar. Original: white evergreen system, green-dot unread, dot+text states,
queue health strip at the foot, channel grouping under "Channels", Manrope titles, 7px controls.

**(4) Side-by-side verdict.** PASS with the deltas above (mostly already built). The live preview at
1920px reads as Priyo: white top bar, pale-green selected rows, green Resolve. The remaining Zoho
echo is the row's red channel tag idea — Priyo already uses brand icons + muted labels instead.
Keep that.

**(5) Deliberately avoided.** Red ticket-type icons and red uppercase channel tags (FORUMS etc.);
"All Cases" as a view name; "Classic View" naming; work mode "Handshake"; "My saved filters"
wording (Priyo: "Saved filters"); the exact view-list wording/order ("Escalated SLA", "First
Response Due"); "Total Count: 3" / any literal null; Zoho's green-outline status pill and red-bold
priority text.

## S2 — Ticket workspace (detail: conversation, composer, inspector)

**(1) Structure borrowed.** Four-part workspace: queue + inspector + conversation, conversation
widest; inspector as label/value rows with its own scroll; reply composer with templates, Cc/Bcc,
private-comment toggle, save-draft; timeline/activity log; suggested-KB panel; side chats; followers;
skills; time-entry and resolution sub-tabs; SLA due display in the header. Zoho's most distinctive
structural choice — inspector LEFT of the conversation with a 30px icon strip between queue and
inspector — is **not** borrowed: Priyo keeps the approved composition (queue left, conversation
centre, inspector right), which is also where Zoho's own chat console puts its inspector. One
inspector side everywhere.

**(2) Priyo's treatment.** Current build already close; deltas below.
- **Columns at 1920px:** views 190–210px | queue 280–310px | conversation flexible (min 360px) |
  inspector 260–280px. All white panes meeting at 1px `divider`s on the pale canvas; pane headers
  ~60px. No 30px icon strip: the inspector's sections (Properties, Timeline, Side chats, Suggested
  articles, Followers, Skills) are a vertical section list inside the inspector with 16px section
  gaps and 14px/600 section headings — one scroll region, no strip.
- **Detail header:** Back (≤760px), customer identity + channel + `#number`, "Open native ticket"
  (desktop), Refresh conversation, Case tools (More), inspector toggle (⌘I), **Resolve / Reopen as
  the visible primary green button** (PR #7 — never demoted to a menu). Status + SLA as separate
  wrapping pills (never overlapping — the PR #9 fix stands). SLA rows show elapsed/target
  ("First response: On track · 0 / 30m") with `success`/`warning`/`error` text, never Zoho's
  "First Response Due — Not Set" as a bare header line: unconfigured SLA says "No SLA policy for
  this ticket" with a link to SLA policies.
- **Conversation:** edge-to-edge centre pane, white identity/action header, short subject line,
  pale canvas. Customer messages left on white, agent messages right on pale green
  (`agent-surface`/`agent-text`), bubbles max 88% / ~72ch, customer bubble `4px 13px 13px 13px`,
  agent mirrored. Author + absolute time available, semantic article order, quiet day separator.
  Private notes are amber, full-width, lock icon + "Private note · only your team can see this".
  Delivery evidence is literal ("Saving", "Saved", "Queued", "Delivery unconfirmed", "Delivered",
  "Failed", "Outcome unknown") — accepted/queued is never shown as delivered; a check icon only
  with its literal label. **Timestamps sit on their own metadata line under the bubble, never
  overlaid on bubble text** (Zoho's overlap defect).
- **Composer (the biggest deliberate divergence):** Zoho's composer is a ~650px rich-text editor
  that dominates the screen for a one-line reply. Priyo's is a rounded white composer inset 12–16px
  from the thread edges, collapsed by default to a single-line field ("Add context for your team…"
  in Private-note mode; "Reply to …" in reply modes) that expands on focus, with a resize grip
  (160px min, 55% of pane max, height persisted per user). Mode buttons: Email reply / Web reply /
  Live chat / Private note / Forward — labelled, 36px, mode change locked while a draft exists
  (never silently converts a private draft to a public reply). Cc/Bcc disclosure inline on desktop,
  stacked full-width ≤760px. Footer: Saved replies, Knowledge, Rich text, Attach files, concrete
  "Send" label (never a bare icon), collapse/expand. "Suggest draft" stays — it is a real
  KB-grounded API call, labelled "Model output — review before sending" with its sources; no
  decorative AI. Detail dock below the composer: Resolution / Time entry / Attachments as
  collapsible sections (not Zoho's bottom sub-tabs with disabled Clear).
- **Inspector sections (right):** Note; View support history; Change assignee with real buttons
  (Assign to me / Unassign / Auto-route — 13px labels, never bare 10px text); SLA rows with gaps;
  Ticket fields (editable form, labelled controls); Linked cases; Linked contracts strip; Linked
  activities strip; Quick macros; Time logged; Reminders; Side chats; Followers; Contact details.
  Property rows: 13px `muted` label left, 14px `body` value right, wrapping — never Zoho's
  grey-label/bold-value rows with "—" for half the fields; empty values read "Not set".
  Suggested articles show as article cards with "Useful articles" replaced by Priyo wording
  ("Suggested from Knowledge") and an "Insert" action, never Zoho's "+ Add Article" link style.
- **Ticket actions (More menu):** Edit, Follow, Create side chat, Mark as unread, Mark as spam,
  Delete, Clone, **Merge, Split, Link** (Priyo additions — Zoho had none visible), Close/Reopen as
  the secondary path (header Resolve stays primary; the deliberate near-duplicate from the placement
  inventory stands).

**(3) Borrowed vs original.** Borrowed: queue → inspector → conversation, conversation widest;
label/value inspector; template/Cc/Bcc/private composer; timeline; suggested KB; side chats;
time-entry/resolution sub-areas; SLA due display. Original: inspector RIGHT (not left), no icon
strip, collapsible compact composer (not 650px), evergreen tokens, Manrope, dot+text states, amber
private notes, literal delivery wording, Resolve as visible primary.

**(4) Side-by-side verdict.** PASS with the composer and inspector-side deltas (both already Priyo
in the current build — the live preview shows the compact composer and right inspector). The
remaining work is polish, not restructuring: inspector section headings, "Not set" wording,
SLA unconfigured copy, suggested-article card styling.

**(5) Deliberately avoided.** Inspector left of conversation; the ~30px icon strip; exact column
widths (~285/30/285/870px); grey-label/bold-value row styling; the yellow "Comment Added" chip;
the red ticket icon in queue cards; the ~650px composer and its toolbar set/order; labels "Post
Reply", "Set Forum Status", "Post To Forum", "Reply Actions", "Apply Macro", "Create a Contract",
"Remote Assist", "Mark as Unread", "Send Feedback", "Add a Tag", "Suggested KB", "Useful articles",
"No Side Chats", "No Skills available", "Save And Add Article", "First Response Due — Not Set",
"MoreTabs" (ACTIVITY, APPROVAL, HISTORY); the "How was your experience? Good/Bad" survey block
inside the reply composer (satisfaction belongs on the ticket, not inside the reply box — see S5).

## S3 — New-ticket form

**(1) Structure borrowed.** Centred single-card create form; two-column field grid; required-field
marking; bottom pinned Submit/Cancel bar; lookup fields that offer inline creation ("Create New
Contact"); a related-details sidebar that fills in once a contact is chosen; unsaved-changes guard
on Cancel. (Zoho's rail disappears on this screen; Priyo's top bar stays — the module nav never
vanishes mid-task.)

**(2) Priyo's treatment.** Centred white card, max ~1050px, 12px radius, 24px padding, on the pale
canvas; the top bar stays. Header: "New ticket" (Title 18px/650 — not "Add a New Ticket"). Fields
are Priyo's shared field system: 40px fields, 7px corners, `field-surface` background, visible
`control-border`, persistent visible labels, required marked in the label with `error-text` asterisk
+ "Required" in help text — never Zoho's underline-only inputs (borderless except a bottom rule)
and never red labels as the only required signal. Two-column grid at ≥1101px, stacked below.
Field order: Contact (lookup, inline create) → Account (lookup) → Subject* → Description*
(rich text) → Status* → Priority → Channel → Department → Ticket owner → Due date → Classification
→ Product → Tags → Attachment. "Additional information" is a real `<details>`-style collapsible
section (Product, Email, Phone, Ticket created by, Ticket created) — collapsed by default, not a
second wall of fields. Right sidebar (~300px) at ≥1280px: "Contact details" — when no contact is
chosen it shows a compact, honest empty state ("Choose a contact to see their details here." with
a "New contact" button), never a large flat illustration and never ~300px of dead space; once a
contact is chosen it shows their properties and recent tickets. Submit is disabled until required
fields are valid, shows a spinner while submitting, and preserves entered data on error; Cancel
prompts with Priyo wording ("Leave without saving this ticket? Your entries will be lost." —
Leave / Keep editing). First-entry mode (private note / outgoing email / incoming call) is the
existing three-choice radio set with explicit native-envelope and queued-not-delivered language.

**(3) Borrowed vs original.** Borrowed: centred card, two-column grid, required marking, pinned
action bar, inline-create lookups, contact sidebar, unsaved guard. Original: Priyo fields (boxed,
labelled), Priyo wording, top bar kept, compact honest sidebar, collapsible additional section.

**(4) Side-by-side verdict.** PASS. Zoho's form reads "minimal underline form, empty sidebar";
Priyo's reads "boxed form, useful sidebar". Different at a glance.

**(5) Deliberately avoided.** Underline-style inputs; the flat illustration + "No Contact chosen /
Choose a contact to get contact details." empty state; labels "Add a New Ticket", "RELATED DETAILS",
"Additional Information", "Add More...", channel wording "Feedback Widget" / "Forums"; the
unsaved-changes prompt wording ("Are you sure you want to leave this page? You have unsaved
changes.").

## S4 — HQ dashboard

**(1) Structure borrowed.** KPI card row → trend charts → work lists; a component gallery for adding
prebuilt widgets/KPIs; a personal-vs-org scope switch; per-card Export/Compare actions; dashboard
picker + scope + department selects in a control bar. Zoho's "Tickets Summary" card (counts + 4-week
bar chart) is the shape; Priyo's prebuilt dashboards (Overview, Knowledge Base, Agents Performance,
All Tickets, Ticket Insights, Ticket Categories, Ticket Response Time, Agent Load, SLA Metrics,
Open Tickets) are the same idea with Priyo names.

**(2) Priyo's treatment.** Current build already close; deltas below.
- **Control bar:** Dashboard select + Scope select ("Whole workspace" / "Only me" — not Zoho's
  "Headquarters" scope naming) + Department select (Agent Load only) + Refresh + Pause/Resume live
  updates + "Customise dashboard" toggle + "New dashboard" + "Use this dashboard" (copy a
  read-only prebuilt). "Add a component" opens the gallery (KPI cards / Widgets sections, each card
  with name, hint, "Add to dashboard" / "Added" / "Not available yet — reason"). The live preview
  already shows this; keep.
- **KPI cards:** white, 12px radius, 1px `border`, 16px padding. Numeral in the new `display` type
  (see §Token changes): Manrope 32px/700, tabular figures, `ink` — **not** Zoho's large light-weight
  numerals. Label 13px `muted` below the numeral (not above — Priyo's StatCard order is numeral-first
  in the current build; keep it, it reads differently from Zoho's label-first cards). Delta line is
  literal session text ("Same as when you opened this page" is awkward — reword to "No change since
  you opened this page" and only show a delta when the session actually recorded one; never invent
  a comparison). Sparklines are session-only and labelled as such in the footnote; a flat grey
  sparkline with no data shows "—" and "No activity yet", never a fake trend. Each KPI links to its
  queue (`#tickets?view=…`). Happiness card: donut only when ratings exist; unrated shows "No
  ratings yet" in text — never Zoho's red unhappy-face icon.
- **Charts:** hand-rolled SVG on tokens only (`CHART_COLORS` maps to tokens — keep). Primary series
  `primary`, secondary series labelled with pattern/marker, never green-only distinctions. Every
  chart has a text equivalent (table/summary) and a scope/time-range/timezone/last-refresh line.
  Zero-data charts show an honest empty state ("No tickets in the last 30 days") instead of a flat
  dotted zero line (Zoho's hollow-chart look). Volume chart: Created (primary) vs Closed (muted)
  area chart, 30 days, from the real analytics endpoint.
- **Work lists:** "Unresolved tickets" and "Recently added tickets" as ruled lists (not cards),
  each row a link to the ticket with number, subject, state, channel, recency. Per-section Retry on
  failure; a failed section never blanks the dashboard.
- **Density:** at realistic data the grid is 2–3 columns of widgets (KPI strip full-width on top);
  an empty dashboard shows the gallery prompt ("Add a component to this dashboard") rather than
  Zoho's "Reports are still loading..." spinner with nothing beneath it.

**(3) Borrowed vs original.** Borrowed: KPI row → charts → work lists; component gallery; scope
switch; per-card actions. Original: evergreen tokens, Manrope 32px/700 numerals (not light), honest
zero-data states, literal delta wording, ruled work lists, "Whole workspace / Only me" scope.

**(4) Side-by-side verdict.** PASS with the numeral/delta/empty-state deltas. The live preview at
1440px already reads as Priyo (green numerals would be wrong — they are `ink`; the donut uses token
colours). The remaining Zoho echo is the pastel strip cards idea — Priyo does not have them; do not
add them.

**(5) Deliberately avoided.** The label "Headquarters" (the module keeps the name "Headquarters" as
a nav item per PR #12 — but the scope control and dashboard chrome must not use it as Zoho does;
the page heading is the dashboard's own name, e.g. "Overview"); "Customize Dashboard" pencil
treatment; the exact KPI set/wording ("Total Tickets / New tickets created", "Happiness Rate" donut
at 0%); the red unhappy-face icon; flat pastel bars and the dotted zero line chart style; "Tickets
Stats" panel composition; the six-KPI set including "Unassigned Due in 1h" (Priyo's KPI set is
Total / Open / Unassigned / High-priority / Closed / Happiness — keep).

## S5 — Reports / analytics

**(1) Structure borrowed.** Dashboards (visual, KPI-first) vs Reports (tabular, named, exportable)
as two doors in the same module; a static-reports table with export; a date-range filter on the
dashboard; KPI row + traffic donut + handling-time bars + happiness donut as a standard bottom row.
Priyo's Reports page already implements this split (dashboard data + static report list + analytics).

**(2) Priyo's treatment.**
- **Reports list:** ruled table (not Zoho's 4-column table with dash-filled date cells): REPORT /
  DESCRIPTION / LAST RUN / UPDATED, with real dates or "Never run" (never "—" as a shrug — "Never
  run" is a fact, and the row offers "Run now"). Report names are Priyo's own (Agent availability,
  Agent performance, Incoming threads, Ticket lifecycle, Reopened tickets, Resolution time,
  Response time, SLA tickets, Ticket stages — these are generic descriptive names shared with Zoho's
  list; keep the names, change the presentation: 14px `body` links in `primary`, not Zoho blue).
  "Create new report" (primary) + "Export as CSV" (secondary) in the header. Scheduling is a
  per-report action ("Schedule…") — Zoho only showed list-level export; Priyo specifies per-report
  scheduling in the row menu.
- **Dashboard (analytics):** same KPI/chart language as S4, same tokens, same honest zero-data
  states. "Tickets stats" panel: Created / Resolved / Replied / Response time as four KPI cells in
  the standard card (not Zoho's pastel strip cards — same numbers, Priyo styling). Traffic donut
  (by channel, token colours, text table beside it), handling-time horizontal bars (First response /
  Response / Resolution, `00:00` when none, labelled "No timed replies yet" rather than seven short
  bars to nowhere), happiness donut (Good/Okay/Bad, 0% shows "No ratings yet").
- **Advanced analytics:** Priyo does not sell an add-on. If the advanced view is unavailable it
  says so plainly ("Advanced analytics is not set up for this workspace. Ask an administrator.") —
  never Zoho's "Integrate Now" marketing promo with CSAT 2,840 / 94% / 4.7 stars as fake proof.
  No "Radar" rail item that leaves the app.
- **CSAT:** the satisfaction question and Good/Okay/Bad ratings live on the ticket (post-resolution)
  and aggregate here; the report shows distribution bars (5→1 stars) + recent comments with ticket
  links, as in the current build.

**(3) Borrowed vs original.** Borrowed: KPI row + charts + reports table + export + date range.
Original: Priyo tokens/type, "Never run" instead of dashes, per-report scheduling, no add-on promo,
no external Radar link, ruled tables with real dates.

**(4) Side-by-side verdict.** PASS. The live preview's Reports page (KPI strip, volume chart, queue
table, CSAT bars) already reads as Priyo; the deltas are copy ("Never run", "No ratings yet") and
the per-report schedule action.

**(5) Deliberately avoided.** The exact KPI set/wording ("Unassigned Due in 1h", "Tickets Stats",
"Traffic Analysis", "Average Handling Time", "Happiness Rate" as Zoho labels — Priyo uses its own
headings "Queue right now", "Ticket volume — last 30 days", "Customer satisfaction (CSAT)");
pastel strip-card colours and the dotted zero line; "Static Reports", "Advanced Analytics",
"Radar", "Ask Zia", "Zia Insights", "Integrate Now"; Zoho-blue button treatment on Export.

## S6 — Knowledge

**(1) Structure borrowed.** Lifecycle status tabs as the primary filter (Published / Draft / Review /
Expired / All); right-aligned engagement metric columns (Views / Comments / Likes / Dislikes);
article view with content/comment/insights/feedback/history tabs; category tree in the rail;
templates gallery; moderation queue; recycle bin with restore/permanent-delete; SEO fields on the
editor; visibility scoping (Agents vs public). KB dashboard with article stats, keyword search
stats, views chart, trending articles.

**(2) Priyo's treatment.** Current build already close; deltas below.
- **Layout:** module-internal rail (Dashboard, Articles, Templates, Manage KB, Gallery, Moderation,
  Recycle Bin) as a labelled left column inside Knowledge — **not** Zoho's navy 215px rail; same
  white column + 11px group labels as the ticket views column (one rail behaviour everywhere).
  Category tree ("Priyo System > General") under Articles with counts. Recycle Bin pinned at the
  rail bottom, as in Zoho — the placement is good, keep it, in Priyo styling.
- **List:** status tabs as a segmented control (Published / All drafts / Review / All expired /
  All outdated / All unpublished), Filter button, "Display preferences" becomes Priyo wording
  ("List options"), "Search articles" box (labelled, not placeholder-only), "New article" primary
  button. Columns: Views / Comments / Likes / Dislikes / Last modified — right-aligned numerals,
  tabular figures. Rows: avatar + bold 14px title + author/date in `muted`. Footer: "Total records
  1–3 of 3" — always real counts, never null. Onboarding empty state: "No articles yet" + "Write
  your first article" + "Learn how articles work" (Priyo wording, no "Start adding Articles" /
  play-video marketing).
- **Article view:** tabs Article / Comments / Attachments / Insights / Feedback / History (same
  set, Priyo labels — "Comments" plural, "Attachments" plural). "Was this article helpful?" with
  thumbs up/down stays (generic pattern). "Published" badge: Priyo's dot+text state (green dot +
  "Published"), never Zoho's "PUBLISHED" badge. Version, author, counts shown. "Mark as draft",
  "Unpublish", Edit, "Change language", "More actions" in the header.
- **Editor:** Title, "Language" (not "Change Language"), "Category" (not "Choose Category"), same
  rich-text toolbar family, "Add attachment (max 20 MB)", "Add tags", SEO section (Title tag,
  Meta keywords, Meta description — generic, keep), "Visible to: Agents" (not "Article is visible
  to: Agents"), "Add as feedback" toggle, Publish dropdown / Cancel. Visibility is explicit and
  re-checked before insert into a public reply (existing composer safeguard stands).
- **Manage KB:** Manage access (department/role dropdowns), Organise categories (Active/Inactive
  tabs, "Create category", search, Disable switch), Sort articles — same structure, Priyo labels
  and controls.
- **Templates:** onboarding "Create an article from a template" (not "Create Beautiful Articles
  with Templates"); tabs Published templates / Draft templates.
- **Gallery:** Recent / Favourites / Folders; All / Images / PDF / Audio / Videos tabs; New menu
  (Folder / Upload files / Upload folder); List/Grid view; search. Empty state "No files yet" with
  upload action — never a bare "No Item(s)".
- **Moderation:** Waiting approval / Moderated tabs, "Comments" filter, category dropdown; empty
  "No comments waiting for review".
- **Recycle Bin:** Articles / Categories tabs; per-row "Restore" / "Delete permanently"; "Empty
  recycle bin"; "View all categories".
- **KB dashboard:** cards Articles, Likes, Dislikes, Feedback, Article usage; Keyword search stats
  (Popular / Failed, "No keywords to display" when none); Article views chart with source filter
  (All sources / All users / Registered / Anonymous); Likes/Dislikes of registered users; Article
  usage metrics (with a real sync note — "Updated when articles change", never "synced every 12
  hours" as a Zoho-ism, and counts update immediately, never ~50 min late); "Articles to revisit"
  (Priyo wording for Zoho's "Time to re-visit your Articles"); Most referenced articles; Trending
  articles (Views/Likes/Dislikes tabs); Article effectiveness (renamed "Article helpfulness").
  Date range Last 24 hours / 7 days / 30 days / 365 days / Custom + Refresh.
- **No ASAP overlay.** Zoho's right-side "ASAP Help" widget (six cards, "Powered by Zoho Desk") is
  not reproduced. Priyo's self-service widget is S14/S15's widget — one widget, Priyo-styled,
  shared between portal and agent console.

**(3) Borrowed vs original.** Borrowed: lifecycle tabs, engagement columns, article tab set,
category tree, templates, moderation, recycle bin, SEO fields, visibility scoping, KB dashboard
card set. Original: Priyo rail (not navy), Priyo tab/badge wording and styling, honest counts,
immediate updates, no ASAP overlay.

**(4) Side-by-side verdict.** PASS with copy deltas. The live preview's Knowledge page (status tabs,
article list, dashboard cards) already reads as Priyo; the work is label/copy polish and the
"Not set"/"No files yet" empty states.

**(5) Deliberately avoided.** Labels "Manage KB", "View KB", "Article Metrics", "Display
preferences", "Start adding Articles", "Create Beautiful Articles with Templates", "Mark as Draft",
"Add as Feedback", "Choose Category", "Change Language", "Time to re-visit your Articles",
"Article Effectiveness", "synced every 12 hours"; the "ASAP Help" widget (greeting, six-card
layout, "Powered by Zoho Desk"); the PUBLISHED underlined-tab styling and "PUBLISHED" badge; the
KB Dashboard card names as Zoho words them.

## S7 — Customers / Contacts (and Accounts)

**(1) Structure borrowed.** Contact/Account toggle on one list; A–Z jump list; avatar + name + email
card rows with account + recency on the right; contact detail with stats strip + tabbed
history/tickets + side panel of contact fields with per-field add/edit; list views (All contacts,
My contacts, My favourites, Recently modified/added, custom views); import/export living in Setup >
Data Administration, not on the list.

**(2) Priyo's treatment.** Current build already close; deltas below.
- **List:** header "Customers" (the module is "Customers", not "All Contacts" — the list heading is
  the view name, e.g. "All customers"). Contact/Account toggle as a segmented control at the top of
  the list. "New customer" primary button (not "Add Contact"). Search box labelled "Search
  customers". A–Z jump list down the right edge — keep, it is the only dense element and it is
  generic; style it Priyo: 12px `muted` letters, `primary` when active, 28px hit targets.
- **Rows:** white, 1px `divider`, 32px circular initial avatar using Priyo's 5-tint rotation
  (never Zoho's red "M" / blue "A" / pink "S" trio), bold 14px name, email below in `muted`,
  right side Account column + relative time ("4 days ago"). Sub-line shows ticket count when >0.
  Header count line is always real ("3 customers") — never "Total Count null".
- **Detail:** header with Follow, "Mark as spam", More menu (Edit, Follow, Delete, Mark as spam).
  Tabs: Overview / History / Activities / Tickets (Priyo wording — not "Ticket Interaction").
  Stats strip: All tickets, Open tickets, Overdue tickets, Happiness, Traffic by channel, Average
  handling time (First response / Response / Resolution) — same facts, Priyo labels ("How customers
  reach us" for the traffic stat, not "Traffic Analysis 1 Phone (100%)"). Side panel: Contact owner,
  Email / Mobile / Phone / Language / social fields each with an "Add" or "Edit" link, Created time.
  Followers tab. **Counts and list must agree**: if the stats say 1 ticket, the Tickets tab shows 1
  ticket (Zoho showed "No Tickets available" while counts showed 1 — a loading-inconsistency defect;
  Priyo loads the tickets with the stats or shows a loading state, never a contradictory empty).
- **Accounts:** same list pattern, account rows show domain + contact count + recency; account
  detail reuses the contact-detail pattern (stats + tabs + side panel).
- **Forms:** New/Edit customer uses the shared field system (40px, labelled, 7px corners); the
  cover is the flat `cover` token block behind the circular avatar (decorative, never a fabricated
  photo or presence signal); initials only, no presence dot unless presence is real.

**(3) Borrowed vs original.** Borrowed: contact/account toggle, A–Z jump, card rows, stats strip +
tabbed detail + field side panel. Original: Priyo tokens/type, 5-tint avatars, "Customers" naming,
"Tickets" tab wording, counts that agree with lists.

**(4) Side-by-side verdict.** PASS with copy deltas. The live preview's Customers page (directory
list, profile with cover + avatar + stats) already reads as Priyo; the remaining Zoho echo is the
stats-strip wording, fixed by the relabelling above.

**(5) Deliberately avoided.** Circular coloured initial avatars in Zoho's exact palette; labels
"All Contacts", "My Favorite Contacts", "Import Contacts", "Ticket Interaction", "Mark as Spam" as
a header action is generic — keep the action, not Zoho's exact menu wording/order; the stats-strip
wording ("Traffic Analysis 1 Phone (100%)", "Average Handling Time — First Response / Response /
Resolution" as Zoho phrases it); "Total Count null".

## S8 — Community

**(1) Structure borrowed.** Community list with type/status filters and engagement columns
(Views/Comments/Likes); topic detail with question/reply/insights tabs; auto-created ticket link
on a topic; new-topic form with type, SEO section, sticky/follow options, featured image. Same list
grammar as Tickets/KB (header → filters → rows with right-aligned counts).

**(2) Priyo's treatment.**
- **List:** header "Community" + view dropdown ("Recent topics" — not "Recents"), Type filter
  ("All types"), Status filter ("All statuses"), search "Search topics", "New topic" primary button.
  Rows: bold 14px title in `primary` (link), author/date line, right-aligned Views/Comments/Likes
  (tabular numerals). Loading uses the same-layout skeleton (Zoho's grey shimmer rows are the
  honest pattern — keep the skeleton, Priyo styling, brief). Topic data never shows "Category:
  null" — uncategorised topics show "Category: Not set".
- **Topic detail:** status dropdown ("No status" becomes "Status: Not set"), "Add reply" button,
  Menu button, tabs Question / Replies / Insights (Priyo plural "Replies", not Zoho's REPLY).
  Share (Facebook/X/LinkedIn brand icons), linked ticket shown as a Priyo link chip ("Ticket
  #104" with the ticket state dot — the link itself is a good idea, styled Priyo's way), "Add an
  attachment (max 20 MB)".
- **New topic:** Type dropdown (Question), Publish dropdown, Preview, Cancel; Title; rich-text
  toolbar (same editor family); Attachment (max 20 MB); SEO section (same fields as KB);
  Properties/Content tabs; Category, Tags, "Email this post to" (max 5), "Follow this topic"
  checkbox, "Make this topic sticky" checkbox, Featured image (JPEG/PNG/GIF, max 1 MB, 1350×1080).
  Wording stays functional; "sticky" and "follow" are generic concepts, keep the words, use Priyo
  control styling.
- **Moderation / Members / Dashboard:** rail items Dashboard, Topics, Community, Members,
  Moderation — same labelled left column as Knowledge (one rail behaviour). Moderation queue reuses
  the KB moderation pattern.

**(3) Borrowed vs original.** Borrowed: list grammar, engagement columns, tabbed topic detail,
auto-ticket link, new-topic form shape. Original: Priyo tokens/type, "Recent topics" wording,
"Replies" tab, "Not set" instead of null, Priyo link-chip styling.

**(4) Side-by-side verdict.** PASS. Community is a thin module in both products; Priyo's version
is distinguished by the top bar, the evergreen tokens and the wording. No restructuring needed.

**(5) Deliberately avoided.** Labels "All Topics", "Recents", "Type: All", "Status: All status",
"List View Widget", "Add Reply", "Make this topic sticky", "Follow this topic", "Email this post
to" as Zoho phrases (the concepts stay, the exact strings go — Priyo: "New topic", "Add reply",
"Pin this topic", "Follow", "Notify by email"); the QUESTION / REPLY / INSIGHTS tab styling;
the "Ticket ID: #104" link treatment as a Zoho visual; "Category: null".

## S9 — Activities (Tasks / Calls / Events) + Agent/Team Queue, Tags, Scheduled Replies

**(1) Structure borrowed.** Unified activities list with type switching in the rail (Activities /
Calls / Tasks / Events); inline status control (change state without opening); task peek panel with
timer, properties side panel, and Comments/History/Attachments tabs; reminder switch on the task
form; due-date bucket columns for the agent queue (Overdue / Due in 1 hour / Due in 6 hours and
more / No due date); a countdown display mode; team queue with "Add New Team"; tag view with
star/filter/edit; scheduled replies as an opt-in utility with an enable step.

**(2) Priyo's treatment.** This is the sparsest module in both products — the spec's job here is
density and honesty, not new chrome.
- **List:** header "Activities" + "Search activities", list/grid toggle, "Add activity" primary
  button with a menu (Add call, Add task, Add event). Filters: view dropdown, Filter, Sort, same
  compact toolbar as the ticket queue (one toolbar language everywhere). Rows: 18px Lucide icon in
  a `subtle-surface` square (not Zoho's blue circle), bold 14px title, sub-line "Contact — 5 days
  ago", priority as Priyo's priority indicator (never red-bold text), status as a real dropdown
  control (dot+text, "Not started" — sentence case, not "Not Started"), comment count icon, owner
  avatar. **Empty state is designed:** "No activities yet" + "Add your first task" + a line
  explaining what activities are for ("Tasks, calls and events linked to tickets and customers.") —
  never a bare "No Activities available" in 800px of white. At realistic density the list is a
  ruled list, not one row in a void.
- **Add task form:** Subject*, Ticket (lookup), Due date, Task owner, Contact (lookup), Status
  (default Not started), Priority (default High), "Set a reminder" switch, Description, Related
  details — Contact information ("Choose a contact"). Shared field system, 40px fields, labelled.
- **Task detail (peek panel):** "Mark as complete" button (sentence case), timer `00:00:00` with
  a literal label ("Time logged"), More menu, "Task details" side panel (Owner, Status, Priority,
  Due date, Modified by — Priyo's property-row style), Save/Cancel, tabs Comments / History /
  Attachments.
- **Agent queue:** kanban-by-due-date board. Columns: Overdue / Due in 1 hour / Due in 6 hours or
  more / No due date (Priyo wording — "or more", not Zoho's "and more"). Cards: ticket number,
  subject, state dot+text, channel icon, thread count — Priyo card styling (white, 1px border,
  12px radius). A "Due in" display toggle (countdown vs absolute date) replaces Zoho's "Countdown
  Mode" dropdown. Header shows the agent + open count ("Nabil Hassan (2)") — real counts only.
- **Team queue:** same board grouped by team, "Add new team" button, empty state "No teams yet"
  + "Create a team" (not "No Teams available yet").
- **Tags:** tag rows with ticket counts (0 shows "0 tickets", never a bare 0), Star, Filter, Edit,
  Sort — same toolbar language. Tag detail is a filtered ticket list.
- **Scheduled replies:** empty state "No scheduled replies yet" is a fact, not a dead end: + "Set
  up scheduled replies" primary action + "Learn how scheduled replies work" link. Sending is OFF
  by default and the toggle says so ("Scheduled sending is off").

**(3) Borrowed vs original.** Borrowed: unified list + type rail, inline status, peek panel,
due-date board, tag view, scheduled-replies utility. Original: Priyo tokens/type, sentence-case
labels, designed empty states, "Due in 6 hours or more" wording, no blue-circle icons.

**(4) Side-by-side verdict.** PASS. The live preview's Activities page is currently the emptiest
screen (one row, vast white) — the spec's density/empty-state rules are the fix, not a redesign.

**(5) Deliberately avoided.** Labels "All Activities", "Add Activity", "Set Reminder", "Mark As
Complete", "Task Properties", "Key Information", "Agent Queue", "Team Queue", "Countdown Mode",
"Due in 6 hours and more", "No Teams available yet", "No scheduled replies yet", "Enable Now";
the grey "Not Started" dropdown pill and red-bold "High" priority text; the blue circle activity
icon; the "0" badge on task titles.

## S10 — Contracts

**(1) Structure borrowed.** The shared list pattern (view dropdown → filter → sort → search → add);
the centred illustrated empty state (bold line + grey sub-line) — Zoho's best empty state, as a
pattern; contract form with account/product/plan lookups and an expiry-notification agent picker.

**(2) Priyo's treatment.**
- **List:** header "Contracts" + view dropdown ("All contracts"), Filter, Sort, search, "New
  contract" primary button. Same toolbar language as Tickets/Customers. Header count always real
  ("0 contracts" — never "Total Count null"). Columns/rows: contract name (bold 14px link), account,
  number, plan, start/end dates, expiry status (dot+text: Active / Expiring soon / Expired).
- **Empty state:** Priyo's own restrained illustration (simple geometric document mark in token
  colours — never Zoho's thin line-art contract+gear), bold "No contracts yet", grey "Contracts
  link an account to a support plan with dates and an SLA.", primary action "New contract". This is
  the empty-state pattern for the whole product: illustration + bold line + grey sub-line + one
  action.
- **New contract form:** Contract owner, Contract name*, Contract number, Account* (lookup —
  **matches existing accounts first**; only offers "Create new account" when there is genuinely no
  match — Zoho offered creation for an existing name), Product (lookup), Start date* / End date
  (date pickers that **accept typed dates** in the displayed format, `dd MMM yyyy`), Support plan*
  (lookup with real search — "Standard" must find the Standard plan when it exists), Description,
  "Notify before expiry — choose agents" (Priyo wording for Zoho's "Contract Expiry Notification —
  Whom to notify"), Submit/Cancel with the same unsaved-changes guard wording as S3.
- **Detail:** contract header (name, number, account, plan, dates, expiry status), tabs Overview /
  Tickets / Activity; renewal action; expiry notification settings inline.

**(3) Borrowed vs original.** Borrowed: shared list pattern, illustrated empty-state pattern,
lookup-based form, expiry notifications. Original: Priyo tokens/type, Priyo illustration, working
lookups and typed dates, "No contracts yet" wording.

**(4) Side-by-side verdict.** PASS. The live preview's Contracts page already shows the Priyo list
pattern with a clean empty state; the deltas are the illustration style and the form fixes.

**(5) Deliberately avoided.** The contract+gear line illustration; labels "All Contracts", "You
don't have any Contracts", "You don't have any contracts added yet.", "Contract Expiry
Notification — Whom to notify", "Search Support Plan"; the "dd MMM yyyy" picker as a visual that
rejects typed input; the "Views"-only collapsed rail (Priyo's rail is consistent everywhere).

## S11 — Setup / admin

**(1) Structure borrowed.** Full-screen setup overlay with centred search; grouped card grid
(Organization / Users / Channels / Self Service / Customization / Automation / Data / Integrations /
Developer / AI / Privacy / Personalization); per-group item lists; a "what's new" sidebar;
Active/Inactive tabs on list settings; toggle-first settings (happiness ON, team assignment ON,
email fetching ON); SLA plan tiers with response/resolution targets; layout editor with draggable
field types; field-permission grid per profile; validation rules listed by field. Zoho's Setup is
the most visually designed screen in Desk — the grid + search + sidebar is the structure to borrow.

**(2) Priyo's treatment.** Current build already close (Setup home is a card grid — see the live
preview); deltas below.
- **Overlay, not a page:** Setup opens as a full-screen overlay over the current module (white
  panel, pale canvas — **no** faint line-doodle wallpaper), with "Setup" title (Headline 24px/650),
  centred search box ("Search setup"), "View all" link, close X that returns to the module
  underneath. Search is the primary way in; the grouped grid is the browse way in. The top bar
  stays visible behind the overlay's close path (the overlay is a route, `#setup`, with a Back
  control — Priyo's current implementation; keep).
- **Grid:** 3 columns at 1440px (4 at 1920px, 2 at 1280px, 1 at 768px), groups as cards with a
  14px/600 group heading in sentence case (never Zoho's mixed casing — one lowercase
  "personalization" heading in Zoho is a defect), small Lucide icons in `subtle-surface` squares
  (never Zoho's small coloured line icons), item links as 14px `body` rows with 13px `muted` hints
  (the admin-shortcut pattern from PR #12's "More" menu — same component, reused). Groups (Priyo
  names): Organisation; People & access (Agents, Teams, Roles, Profiles, Departments, Data
  sharing); Channels (Email, Phone, Chat, Help centre, Instant messaging, Social, Web forms,
  Community); Self service (Guided conversations, Help widget); Customisation (Layouts & fields,
  Modules & tabs, General settings, Notifications, Languages, Skills, Email templates, Ticket
  templates, Time tracking); Automation (Assignment rules, Workflows, Macros, SLA, Supervisor
  rules, Support plans, Schedules); Data (Import, Export, Data backup, Bulk action log, Recycle
  bin); Integrations (Marketplace, Priyo products, Microsoft, Others); Developer (APIs,
  Connections, Functions, Webhooks, Mobile, Extensions); Assistant (Intelligence, Anomaly, Field
  predictions, Answer bot, Generative AI); Privacy & security (Data subject requests, Read receipts,
  Audit log, Attachments control, Masking & redaction, Trusted domains, Email recipients, PII
  anonymisation, Allowlist & blocklist); Personal (My profile, My information, Preferences,
  Workstation). **Names are descriptive, not Zoho's product names**: "Guided conversations" (not
  "Guided Conversations" as a product), "Help widget" (not "ASAP"), "Assistant" (not "Zia").
- **What's new sidebar:** right column (~340px at ≥1440px, below the grid at narrower widths):
  "What's new in Priyo CX" — a plain white card with dated update lines (no dark promo card, no
  "A decade of customer happiness / 5,000+ / 95%" marketing), plus Documentation and Videos links.
  The sidebar is product news, not settings — it sits beside settings, never inside them.
- **Key pages (patterns, not full redesigns — each reuses the shared list/form/table language):**
  Company (Employee count, Primary contact, Currency/locale, Phone, Edit); Business hours
  (Active/Inactive tabs, "New business hour", columns Name / Time zone / Operational hours /
  Holiday list / Active); Departments (Active/Inactive tabs, "New department", row: name, Default,
  Public, Active, created by/date); Customer happiness (toggle ON; Rating question; ratings
  Good/Okay/Bad with response sub-links; "Add a rating link: To every outgoing ticket response /
  When a ticket is closed"; "Customise template"; "Reopen ticket" and "Notify owner" options;
  9 built-in survey templates in the library); Agents (Active/All tabs, "New agent", row with name,
  PRIMARY, email, role, state switch); Teams ("Team assignment" toggle ON, "New team", columns
  Team name / Description / Sources); Roles (tree, "Expand all / Collapse all", "New role"); Email
  (support address, Friendly name, "Email fetching" ON, Last modified, "New support email
  address"; subpages Support email address / From address / DKIM authentication / Advanced
  configuration); Help centre (Manage portals — 1 portal, Default, URL); Web forms ("You haven't
  configured a feedback widget yet. Create a feedback widget."); Guided conversations (promo only
  when not enabled — "Create a flow", template gallery Account/Order/Subscription, 10 templates,
  Priyo wording); Help widget (same pattern); Layouts & fields (subpages Layouts / Layout rules /
  Validation rules / Fields list / Field dependencies / Field permissions / Search fields / Ticket
  status; "Add layout"; field types Single line, Multi-line, Integer, Percent, Decimal, Currency,
  Date, Date/Time, Email, Phone, Pick list, Multi-select, URL, Checkbox, Lookup, Coloured pick
  list, Coloured multi-select, Formula; **click adds a field to the layout, drag is optional** —
  Zoho's click-does-nothing is a defect; custom-field limits shown as real counts); Email templates
  (groups Agent notification / Contact notification / Secondary contact / Team notification;
  columns Template name / Type / Last modified); Ticket templates ("New ticket template", columns
  Name / Show to contact in help centre); Assignment rules (Direct assignment / Round robin;
  enable toggle; empty state "No direct assignment rules yet" + "New direct assignment rule");
  Workflows (Rules / Alerts / Tasks / Field updates, Custom functions; empty state "No rules yet"
  + "Create rule" — no exclamation-mark tone); Macros (same sub-item pattern); SLA
  (Active/Inactive tabs, "New SLA", "Run on ticket create / field update", "Disable escalations"
  toggle; tiers renamed Priyo: **Standard / Priority / Premium** — not Gold/Silver/Bronze — with
  first-response/resolution targets; deletes work per the SLA delete fix); Support plans (empty
  state, Ticket-based / Unlimited, each plan linked to an SLA, "New support plan"); Schedules
  (Schedules / Logs tabs, "New schedule", columns Schedule name / Last run / Next run / Frequency /
  Last modified / Status); Import (wizard: tickets, contacts, accounts, KB articles, products,
  calls, events, tasks; upload, auto field mapping); Export ("New export", CSV, filter by
  views/criteria/time period); APIs (OAuth 2.0; daily API credit usage chart; base credits/day;
  concurrency; subpages API details / Dashboard / Usage matrix / Usage alerts); Assistant
  ("Assistant — AI help for agents", "Enable assistant services" button when off; demo cards for
  auto-tags, sentiment, reply drafting — labelled as examples, never as live features); Audit log
  (filter "All modules" / date, columns Module / Activity / Performed by / Date & time).
- **Phone and Chat settings are real settings pages in Priyo** (Zoho's rendered the Telephony
  Marketplace instead — a routing quirk, not a pattern). Telephony providers live under
  Integrations > Telephony as a provider directory, separate from phone settings.

**(3) Borrowed vs original.** Borrowed: overlay + centred search + grouped card grid + what's-new
sidebar + the per-page patterns (tabs, toggles, trees, permission grids, tier tables). Original:
Priyo tokens/type/icons, sentence-case group headings, no wallpaper, no dark promo card,
descriptive names (not Zia/ASAP/Blueprint/Zwitch/Gamescope), Standard/Priority/Premium SLA tiers,
click-to-add layout fields, honest empty states.

**(4) Side-by-side verdict.** PASS with the naming/copy deltas. The live preview's Setup home
(card grid, search, admin shortcuts) already reads as Priyo; the remaining work is the group
renames, the sidebar content, and per-page copy.

**(5) Deliberately avoided.** The faint line-doodle wallpaper and small coloured line icons in
Zoho's style; the dark "A decade of customer happiness" promo card; labels "Feature Home",
"Switch to Classic Setup", "View All", "Gamescope", "Zwitch", "Zia", "Zia Agents", "Zia Skills",
"Zia Insights", "Ask Zia", "Deluge", "ZDK", "Automation Studio", "Guided Conversations", "ASAP",
"Blueprint", "Ticket Priority Matrix", "Workspaces", "Portal Users", "My Profile / My Information /
Workstation" as Zoho words them; SLA tier names Gold / Silver / Bronze and their exact hour
targets; "There are no rules created yet!" empty-state wording; setup group names as Zoho words
them ("Data Subject Requests", "Masking & Redaction", "PII Anonymization", "Allowlist and
Blocklist" — concepts stay, exact labels go).

## S12 — Marketplace & integrations

**(1) Structure borrowed.** Category-browsed extension directory with per-category counts; card
actions that distinguish free install / paid / native activation / external site; a native-vs-
third-party split; a provider directory for telephony (the ~150-provider list is a directory, not
settings).

**(2) Priyo's treatment.**
- **Layout:** same module pattern as the rest of Priyo: header "Marketplace" + search box +
  category filter (chips with counts, Priyo styling — 13px labels, `selected` fill when active),
  then sections. **Featured / Editor's pick merchandising is dropped** (Zoho's merchandising is
  Zoho's store, not Priyo's internal tool — Priyo lists integrations by category, alphabetical,
  with "Installed" state first). Each card: name (14px/600), one-line description (13px `muted`),
  category tag, action button — Install (primary, free), Buy (secondary, paid, price shown),
  Activate (secondary, Priyo product), Visit site (ghost, external). Installed cards show
  "Installed" + "Configure" + "Remove" (never a second Install).
- **Categories (Priyo names):** Agent productivity, Telephony, Customer service, Sales &
  marketing, Help desk, SMS, Collaboration, Productivity, Project management, Customer support,
  Ticket management, Finance, Marketing, Automation, E-commerce, IT & admin, WhatsApp, CRM. Counts
  are real (from the catalogue), never Zoho's counts.
- **Sections:** the same category order throughout; no "Channels" section that duplicates the
  Channels setup area — channel integrations (WhatsApp, SMS, telephony) link to their Setup >
  Channels page for configuration and back to the Marketplace card for the listing (one source of
  truth, no duplicate settings).
- **Native integrations:** Priyo's own products/services only, labelled as such ("Built by Priyo"
  tag, not an "ENABLED" badge treatment). Third-party cards show the vendor name and a "Third
  party" tag. **No extension is installed from a card without confirmation** (what it will access,
  who pays if paid) — Zoho's one-click Install is not copied for paid or permissioned extensions.
- **Telephony directory:** provider cards with Install, search + category filters — a directory
  under Integrations > Telephony, explicitly not the Phone settings page (see S11).

**(3) Borrowed vs original.** Borrowed: category directory + counts + card actions + native/third-
party split. Original: Priyo tokens/type, alphabetical (not merchandised), "Installed/Configure"
states, confirmation before install, no Zoho category names/counts.

**(4) Side-by-side verdict.** PASS. The live preview's Marketplace (featured section, category
filters, extension cards) is the closest screen to Zoho's structure — the deltas (drop
Featured/Editor's pick, alphabetical order, Priyo card styling, install confirmation) are what make
it unmistakably Priyo. The current build's "Featured" heading is the one Zoho echo to remove.

**(5) Deliberately avoided.** The Marketplace card design and the Install / Buy Now / Activate /
Visit Website action labels as a set (Priyo: Install / Buy / Activate / Visit site / Configure /
Remove); category names ("Agent Productivity", "Zoho Desk" as a category) and their counts;
"Editor's pick" / "Featured" merchandising; any Zoho product name, logo, or "ENABLED" badge
treatment (Assist, Lens, Cliq, Flow, FSM, Qntrl, Zia Agents…).

## S13 — Social / IM hub

**(1) Structure borrowed.** A full-page unconfigured-module splash with one heading, one explanation,
one primary action; "brand" as the organising unit for social accounts; a unified messaging module
concept (one inbox for WhatsApp/Telegram/LINE/WeChat/Messenger/Instagram); the Getting Started →
Create Brand → Import Brand flow; a promo page with a conversation-count mockup for an unconfigured
channel module. Priyo's IM hub already renders in place of the ticket queue for IM channels
(`TicketDesk.tsx`: IM channels → `IMHub`), like LiveChatPanel for live chat — that placement is
kept.

**(2) Priyo's treatment.**
- **Not configured:** centred white card on the pale canvas (not a full-page marketing splash):
  Headline "Connect your social accounts" (Social) / "Set up messaging" (IM), one explanatory line
  in `body` ("Reply to Facebook, X and Instagram comments from the ticket queue." / "WhatsApp,
  Telegram, LINE, WeChat, Messenger and Instagram in one inbox."), one primary action ("Connect
  an account" / "Get started"), and a secondary "How it works" link that opens a short in-app
  explanation (3 steps, Priyo wording). No channel-logo wall as the content, no mockup with a fake
  conversation count ("All Conversations (36)" is Zoho marketing — Priyo shows a real count or no
  count). The left views column stays (the module nav never disappears).
- **Configured:** brands list (a brand = a connected set of social accounts) with per-brand status
  (Connected / Needs attention / Disconnected — dot+text, one source of truth); brand detail:
  linked accounts, keyword capture rules, posts to reply to, "Convert to ticket" on any post/reply
  (one click, same as chat — see S14). Social posts render as ticket-queue rows with the brand icon
  (authentic brand SVG) + channel label; replying opens the ticket composer in the right channel
  mode. **No social account is ever connected from a screenshot or a mock** — connection is an
  explicit admin action in Setup > Channels > Social.
- **IM hub (configured):** the same four-part shape as the ticket workspace (queues / conversation
  list / conversation / contact inspector, inspector RIGHT), same tokens, same composer — an IM
  conversation is a ticket conversation in another channel, not a second product. Channel switching
  is the Channels group in the views column (already implemented).

**(3) Borrowed vs original.** Borrowed: one-heading/one-action splash, brand as organising unit,
unified messaging inbox, 3-step setup flow. Original: Priyo tokens/type, card (not marketing
splash), real counts only, IM as the ticket workspace in another channel, Priyo wording.

**(4) Side-by-side verdict.** PASS. Zoho's Social/IM screens are marketing pages; Priyo's are
working screens with a clear next step. Different at a glance.

**(5) Deliberately avoided.** Headlines "Streamline Social Media Support" and "The NEW way to
reach Customers!"; the blue-outlined "Get Started" button style; the "Brands" lone rail icon at
the bottom; "Get Started / Product Demo" button pairing; the "All Conversations (36)" mockup and
its exact numbers; the channel list presented as Zoho presents it (order, logos, naming).

## S14 — Live-chat operator console + visitor widget

**(1) Structure borrowed.** Four-part chat console (queues / chat list / conversation / visitor
inspector); canned replies via "/" picker; routing rules with audience conditions and routing types
(first available / least loaded / one-by-one / simultaneous); proactive triggers with delay +
greeting; emoji rating + feedback after close; visitor inspector with location, local time, source,
lead score; chat-completed banner with "Show details". **Plus two Priyo improvements over Zoho:**
one-click chat → ticket (Zoho has none), and the chat console wearing Priyo's one system (Zoho's
SalesIQ is a visibly different app).

**(2) Priyo's treatment.** Current build already close (`LiveChatPanel.tsx`, `ChatOperatorConsole.tsx`,
`ChatConvertButton.tsx`); deltas below.
- **Console layout:** same four-part shape as the ticket workspace, same column widths
  (views 190–210 | chat list 280–310 | conversation flexible | inspector 260–280, inspector
  RIGHT — matching S2, not Zoho's SalesIQ which also puts it right but in a different visual
  system). The console is reached as a Channels filter ("Live chat") inside the ticket desk, not a
  separate module with separate chrome — the top bar, views column and tokens are identical to S1/S2.
  Queues: My chats (My active / My missed / My closed) / Department chats (Active / Missed /
  Reopened / Closed / Monitored / Active over 5 minutes — Priyo wording, "over" not ">") /
  Feedback / Operators (department dropdown, operator list with real availability — never "No
  Operators Available" while an operator is Available; the list is the source of truth).
- **Chat list:** "Closed chats (1)"-style headings with real counts, sort/filter/export icons,
  rows with visitor name, chat number, date, state. Unread chats carry the PR #11 green dot — the
  same unread language as tickets.
- **Conversation:** header with chat number, brand/department, visitor, operator. Bubbles: visitor
  white left, agent pale green right — **the same bubbles as the ticket conversation** (Zoho's
  SalesIQ uses pale blue agent bubbles with checkmarks — Priyo does not). **Timestamps on their own
  metadata line under each bubble, never overlaid** (Zoho's overlap defect is the explicit fix).
  Delivery/read state is literal ("Sent", "Delivered" only with provider evidence, "Read" only with
  provider evidence) — checkmarks never imply read without evidence. Centre divider for session
  events ("You ended this chat at 04 Dec 2026, 12:54 PM"). Bottom bar when closed: a neutral
  `subtle-surface` strip — "Chat completed · Ended by Nadia Rahman when the visitor was online ·
  Show details" (not Zoho's green-outlined "CHAT COMPLETED" banner).
- **Reply from the ticket (PR #7, keep):** a chat ticket's composer has a Live-chat mode that sends
  into the live session; the chat session panel and the ticket conversation are the same thread
  (merged timeline, already implemented in `TicketDesk.tsx`).
- **Chat → ticket, one click (Priyo improvement):** a visible "Create ticket" button in the chat
  header and in the closed-chat view, carrying the transcript, visitor, department and channel into
  the new-ticket form. This is a headline Priyo-over-Zoho difference — surface it, do not bury it
  in a menu.
- **Operator status:** one menu (Available / Busy / Break) in the avatar menu — the **same**
  availability shown in the console, the top bar and the profile. One source of truth; no
  "Available in SalesIQ / Chat Offline in Desk" split.
- **Canned replies:** "/" opens the picker (same interaction, Priyo styling); Priyo's own reply set
  (Acknowledge, Apology, Issue fixed, Pricing question, Transfer, Greeting — Priyo wording, not
  Zoho's "Repeated Visitor Greetings" / "Forward/Internal Transfer"). Replies insert and send
  explicitly; the picker shows Public/Internal scope.
- **Routing & triggers:** departments with operator + transcript/feedback/missed-notification
  toggles; routing rules (audience condition → route to; types First available / Least loaded /
  One by one / Simultaneous); visitor routing; triggers (audience, on landing, "Send a chat
  invite", operator, delay, greeting). **Triggers offer a ticket action in Priyo** (create a ticket
  from a missed invite) — Zoho's triggers offer only invite/JS API.
- **Widget settings (Setup > Channels > Chat):** Installation (embed code, restrict-to-websites /
  hide-on-mobile / visitor-tracking toggles); Launcher (Standard/Custom; style: round button or
  bar — Priyo names, not "Coin/Slider"; colour: Priyo `primary` by default, customisable within
  tokens; launcher message; hide when offline; no "Seasonal Theme"); Messenger/Home (size, theme
  Light/Dark following the workspace, Home page, widgets Chat/Articles/FAQs, Previous conversations);
  Chat/Forms (operator display, conversational form, online/offline fields Message*/Name/Email/
  Phone/Departments*, transcript emailing, message controls: voice notes/attachments/emojis/read
  receipts on, edit/delete off; audio/video/screen share only when configured, never as a paid-gate
  tease); Response message; Rating & feedback (emoji rating Bad/Okay/Good with per-emoji messages,
  feedback on); Help (Knowledge Base tab, Articles + FAQs widgets — **Priyo's KB articles ARE
  available in the widget when published to the portal**; Zoho's are not synced — a Priyo
  improvement, and the widget must never contradict the portal); Configurations (chat waiting time,
  idle closure, closing message, custom CSS up to 1 MB).
- **Visitor widget (public):** round launcher button in `primary` with a white chat glyph (Lucide
  MessageCircle — not Zoho's green circle); opens a Priyo-styled panel: header with workspace name
  + availability, greeting (editor-limited, ellipsised gracefully with full text on hover — never
  Zoho's truncated "Muse test - Hey ther…"), Home/Conversation tabs, message box ("Type your
  message…"), Send, minimise/close. Offline state: "We're not available right now. Leave a message
  and we'll get back to you." (Priyo wording). **No "Powered by" / "Driven by" footer naming another
  product** — the widget is Priyo's, and says so in Priyo's words or not at all. The widget shares
  the portal's tokens and type (one system).
- **Answer Hub / FAQs:** the widget's help tab draws from the same KB + FAQ store as the portal
  (one store, one publish action). FAQs require a category to publish (same validation as Zoho —
  the rule is good, the wording is Priyo's).
- **Not-enabled state:** "Live chat is not enabled" + "Enable live chat" + an honest note about
  whose credentials chat-to-ticket actions use (the enabler is recorded as the owner) — same facts
  as Zoho, Priyo wording, Priyo styling.

**(3) Borrowed vs original.** Borrowed: four-part console, "/" canned replies, routing types,
triggers, emoji rating, visitor inspector, completed banner. Original: Priyo's one system
(same bubbles/tokens as tickets), inspector right, timestamps outside bubbles, one-click chat →
ticket, triggers with ticket actions, KB synced into the widget, Priyo widget styling and wording.

**(4) Side-by-side verdict.** PASS with the deltas. The current build's chat panel (from the live
preview) is the weakest screen visually — a narrow queue column with a large empty conversation
area and a clipped "Live chat" label at the sidebar foot. The spec fixes that with the four-part
layout, real density, and the designed empty state ("No chats right now" + "Chats appear here when
visitors write in." + "Open the widget settings" for admins). Zoho's SalesIQ console is the most
modern-feeling Zoho module; Priyo's must match that modernity in Priyo's own visual language, not
by borrowing SalesIQ's flat light look.

**(5) Deliberately avoided.** SalesIQ's flat light visual system as a second style; the
green-outlined "CHAT COMPLETED" banner and its wording; launcher colour Solid #356B58; "Coin/Slider"
launcher styles; "Seasonal Theme"; labels "MY CHATS", "DEPARTMENT CHATS", "Monitored chats",
"Active chats > 5 mins", "No Operators Available", "Answer Hub", "Zobot", "Driven by Zoho SalesIQ",
"Chat is not enabled", "Enable Chat"; the canned-reply default set and names ("Repeated Visitor
Greetings", "Forward/Internal Transfer"); the visitor inspector's exact field set/order ("Lead
score", "Opportunity 0.01%", "Chat initiated page"); widget overlay wording ("We are not available
right now. Leave a message", "Welcome to Zoho Presales — How can I help you?", "Type your message
here" as Zoho phrases it — Priyo: "Type your message…" is generic; the greeting and offline copy
are Priyo's own); pale-blue agent bubbles with checkmarks.

## S15 — Customer portal (public site)

> **COORDINATOR AMENDMENT (2026-12-10, after the independent tester confirmed the page does not exist):** the public-site elements in this section — header search, hero, two-tile entry, escalation band, footer, public KB browsing, community-in-portal — describe a page that does not exist in this codebase. `CustomerPortal.tsx` is the signed-in requests view only; the public help centre is native Zammad, not Priyo_CX frontend. Those elements are **OUT OF SCOPE for this redesign** — not built, not verified, and the (4) PASS verdict below does not apply to them. What S15 covers in this delivery: the signed-in request list/detail (green unread dot, public reply composer), sign-in/register/recovery, and the S14 widget. If the user later wants a Priyo public help-centre page, that is a new build, not a redesign — the treatment below is the design to build it from. (Designer text preserved unchanged below.)

**(1) Structure borrowed.** Public portal with header search + hero search; two-tile entry
(Knowledge Base / Tickets); a "still can't find an answer" escalation band with a submit-ticket
action; a floating chat widget; request list/detail with public replies and file downloads;
community pages reusing the portal chrome. The portal is a public website, not Desk chrome — but
in Priyo it wears the **same** system (see the one-system rule), unlike Zoho's orange/green third
system.

**(2) Priyo's treatment.** Current build (`CustomerPortal.tsx`, `portal.css`) keeps its own rail per
the Dec 9 decision; deltas below.
- **Header:** white, Priyo brand mark + "Priyo" (not the workspace name as a logo), centred search
  ("Search articles" — 40px field, `primary` search button, **not** an orange button), hamburger
  menu at ≤760px, "Sign in" / account menu at the right. No green line-logo, no orange.
- **Hero:** **no stock photo of smiling people under a grey overlay.** Priyo's hero is a flat
  `cover`-token band (pale green) with a Headline in `ink`: "How can we help?" (Priyo wording —
  not "Welcome to … Portal"), one sub-line, and a white search box with a `primary` button. The
  headline is composed from separate strings with proper spacing — **never concatenated org names**
  (Zoho's "Welcome totestbusinessltdPortal" defect). No ~450px dead gap: the tiles follow the hero
  directly with 24px section spacing.
- **Tiles:** two centred tiles, 12px radius, 1px `border`, Lucide icons in `subtle-surface` squares
  (BookOpen for Knowledge, Inbox for Tickets — not Zoho's thin orange line icons): "Knowledge base
  — Browse articles, guides and FAQs." / "My tickets — See your requests, their status and replies."
  Active tile: `selected` fill + `primary` title (not an orange title).
- **Escalation band:** light `subtle-surface` band, "Still can't find an answer?" + "Send us a
  request and we'll get back to you." + a `primary` pill button "Submit a request" (Priyo wording —
  the portal's unit is a "request", matching the portal's existing language).
- **Footer:** white with a `divider` top rule, "Priyo" + a short line ("Support by Priyo") — **no**
  black footer, **no** "Powered by Zoho Desk", **no** orange back-to-top button (back-to-top, if
  kept, is a `primary` circular button with an ArrowUp icon).
- **Request list:** the customer's own requests, ruled rows: number, subject, state (dot+text),
  last update, unread indicator (green dot, same as the agent queue). **Only public articles and
  the customer's own tickets** (the existing personal-read boundary stands: staff metadata and
  private articles are never exposed).
- **Request detail:** subject, state, timeline (public messages only, same bubbles as the agent
  conversation — white customer / pale-green agent), public reply composer (explicit "Public reply"
  mode, scanned attachments, receipt recovery — the existing customer-reply API), file downloads
  (byte-identical, membership re-checked). No staff-only fields, no internal notes, no SLA internals.
- **Knowledge in the portal:** **published categories and articles are visible** — publishing a
  category/article must visibly publish it; the portal must never show "We have no content to
  display" while the agent console shows published articles (Zoho's contradiction defect). If a
  category has no public articles it is hidden, not shown empty. The page loads at the top, tiles
  never clipped under the header.
- **Community in the portal:** topics list + topic detail reusing the portal chrome and the S8
  patterns; "Ask the community" action links to the new-topic form (portal variant).
- **Widget:** the S14 widget floats bottom-right, Priyo-styled, same tokens. Its tooltip shows the
  full greeting on hover, never truncated.
- **Sign-in / register / recovery:** the portal's own sign-in gate (see S16) with Priyo styling;
  registration and recovery flows reuse the shared field system.

**(3) Borrowed vs original.** Borrowed: header + hero search, two-tile entry, escalation band,
floating widget, request list/detail, public KB. Original: flat `cover` hero (no stock photo),
Priyo tokens/type/icons, "How can we help?" headline, "request" wording, portal KB that actually
publishes, white footer.

**(4) Side-by-side verdict.** PASS. Zoho's portal is the warmest Zoho screen (photo hero, orange
accents); Priyo's is deliberately cooler and flatter — pale-green hero, green buttons, white
footer. A side-by-side is unmistakable.

**(5) Deliberately avoided.** The orange search button + green logo + black footer colour system;
thin orange line icons on the tiles; labels "Welcome to … Portal", "Browse through our collection
of articles, user guides and FAQs.", "View your previous tickets; know their statuses and
solutions.", "Still can't find an answer?", "Send us a ticket and we will get back to you.",
"Submit a ticket", "Powered by Zoho Desk"; the stock-photo hero treatment; the green circular chat
widget and its truncated tooltip; the ~450px dead gap; "We have no content to display" while
articles exist.

## S16 — Sign-in gate

**(1) Structure borrowed.** One centred card: product wordmark, one headline, one supporting line,
one primary action, error state inline. (Both products do this; the structure is generic.)

**(2) Priyo's treatment.** Already implemented (`App.tsx` sign-in): centred card, wordmark "P Priyo
**CX**" (evergreen square), Headline "Your team's support desk.", supporting line "Every
conversation, customer, and next step in one workspace.", primary button "Open sample workspace"
in preview ("Sign in to Priyo CX" in production), loading state "Checking your support session…"
with spinner, inline `desk-error` on failure. **Keep as-is.** Deltas: none, except the preview
label stays honest ("Local preview · synthetic customers and conversations"). The portal sign-in
uses the same card with portal wording ("Sign in to see your requests").

**(3) Borrowed vs original.** Borrowed: centred-card gate. Original: Priyo wordmark, evergreen,
Manrope headline, honest preview labelling.

**(4) Side-by-side verdict.** PASS as built.

**(5) Deliberately avoided.** Any Zoho branding, Zoho blue button, "Zoho Account" / org-switcher
language, trial-expiry marketing in the gate.

## S17 — Team Feeds

**(1) Structure borrowed.** Composer-on-top team feed with filters and search; a "Start a
conversation" empty state. (Zoho's feed is an internal team social surface; Priyo's is the same
idea, already a module in the top bar.)

**(2) Priyo's treatment.** Composer first ("Share an update with your team…" — Priyo wording, not
"Share with my team..."), rich text + emoji, "Share post" (primary) / "Cancel" (secondary). Below:
filter ("All posts" — not "All Feeds"), "Create filter", search box, "…" menu. Posts: author avatar
+ name, relative time, body (14px/1.7), reactions, comments, "Follow" per post. Empty state: "No
posts yet" + "Start a conversation" (the empty-state action keeps Zoho's good idea, Priyo's
wording). **Posting must work**: the audit's test post did not publish and the composer stayed
blank — Priyo's composer shows a saving state, a posted confirmation, and the post in the feed, or
an explicit error. Never a silent blank composer after Share.

**(3) Borrowed vs original.** Borrowed: composer-on-top feed, filters, empty-state action.
Original: Priyo tokens/type, "All posts" wording, working publish with feedback.

**(4) Side-by-side verdict.** PASS. A feed is a feed; Priyo's is distinguished by the top bar,
tokens and the working publish flow.

**(5) Deliberately avoided.** The name "Team Feeds" as a screen concept is kept as the nav label
per PR #12 (it is the module name) — but the composer placeholder "Share with my team..." and
the "All Feeds / Create Filter" filter wording go; no Zoho blue Share button.

## S18 — Operations (Incidents, Approvals, Forms, Guides, Reviews, Shifts) + Action items

**(1) Structure borrowed.** Operations as supporting tools inside the same shell: sidebar list +
local filters + full-width tables or reading/form detail with linked case context. (Zoho has no
direct equivalent module — Operations is Priyo's own Zammad-extension surface; the borrowed part
is the *pattern* from S1/S11: list + filters + detail, one system.)

**(2) Priyo's treatment.** Keep the current implementation (`Operations.tsx`, `App.tsx` operations
nav): module heading "Support operations" + sub-line "Tools for the work behind the conversation",
nav (Incidents, Approvals, Forms, Guides, Quality reviews, Coverage, SLA policies, Routing rules,
Macros, Automation, Community Q&A, Action items), shell + per-pane skeletons while loading (no
full-screen splash), tables with the shared table language (44px rows, sortable headers, tabular
numerals), detail with linked case context and return link. Action items show the real
notification count in the top bar (badge) and in the nav label ("Action items (3)"). The decorative
team-note is gone (PR #9) and stays gone. **No new visual language for Operations** — the same
tokens, type, tables and forms as everywhere else (DESIGN.md's "avoid inherited standalone
dashboard styling" rule).

**(3) Borrowed vs original.** Borrowed: list + filters + detail pattern only. Original: everything
else — Operations is Priyo-native.

**(4) Side-by-side verdict.** PASS (no Zoho equivalent to be mistaken for).

**(5) Deliberately avoided.** N/A — no Zoho screen to avoid; do not import Zoho's Setup-grid styling
into Operations (Operations is a working surface, Setup is an index).

## S19 — Shared surfaces (global search, quick add, notifications, preferences, app launcher)

**(1) Structure borrowed.** Global search palette (`/` opens, Esc closes, scoped results);
quick-add menu with its own search and keyboard shortcuts; notifications panel with tabs and
"Mark all as read"; preferences popup (appearance, font size, ticket defaults, accessibility);
app launcher listing the product's modules.

**(2) Priyo's treatment.** Already implemented; deltas are copy and behaviour only.
- **Global search:** compact trigger (168px) opens a palette: input with scope tabs (Tickets /
  Customers / Articles / Everything), results grouped by type with the same row language as the
  lists, keyboard navigation, Esc closes, `/` reopens. Recent searches are per-user. Never Zoho's
  "Search in Tickets" as the only scope.
- **Quick add:** Add button opens a menu with Priyo's actions and Priyo's shortcuts: New ticket
  (T), New article (K), New contract (Q), New account (A), New contact (C), New report (R), New
  dashboard (D), New topic (F), New call (L), New task (P), New event (E), New WhatsApp message
  (W). The shortcut letters are generic single keys — keep them (they are the same letters Zoho
  uses because they are the obvious initials; the menu's styling, grouping and wording are Priyo's).
  The menu has its own search box; each row shows label + hint + kbd.
- **Notifications:** bell opens a panel with tabs (All / Mentions / Email failures — Priyo's
  "Email failures" tab, not Zoho's "EMAIL FAILURE"), "Mark all as read", settings gear, Close, and
  an "All" scope dropdown. Rows: real text ("Ticket #103 was assigned to you"), relative time,
  unread dot (PR #11 language). No fabricated notifications.
- **Preferences (avatar menu → Preferences):** Appearance Light/Dark/Auto; font size (5 steps);
  ticket default preferences; detail view preferences; accessibility controls; employee
  self-service preferences. **No theme colour choices** (Zoho offers Red/Green/Blue/Yellow/Orange
  themes — Priyo has one theme: the token system. Offering a theme picker would break the
  one-system rule). "Make left panel light" does not exist (there is no navy panel to lighten).
- **App launcher (module grid):** lists Priyo modules only (Tickets, Customers, Knowledge,
  Reports, Headquarters, Team Feeds, Contracts, Social, Activities, Marketplace, Setup,
  Operations, Action items) with Lucide icons — never the Zoho catalogue with its SERVICE / SALES &
  MARKETING / … groupings.
- **Account menu (avatar):** name + role ("Supervisor"/"Agent"), availability toggle (one source
  of truth), Preferences, Setup, Administration (non-preview), Support widget (managers), Source
  and notices. No trial-expiry marketing, no "Refer and Earn", no "Rate Your Experience", no
  "Switch Trial edition".

**(3) Borrowed vs original.** Borrowed: palette, quick-add with shortcuts, notification tabs,
preferences popup, launcher. Original: Priyo tokens/type, one theme (no colour picker), Priyo
module list, Priyo wording.

**(4) Side-by-side verdict.** PASS. These surfaces are small; the top bar already distinguishes
them.

**(5) Deliberately avoided.** "Headquarters" as a preferences concept, "Make left panel light",
theme colour choices (Red/Green/Blue/Yellow/Orange), "Zoho Puvi" font choice, "Refer and Earn",
"Rate Your Experience", "Switch Trial edition", "Email Online", the 9-dot Zoho launcher and its
category groupings, "EMAIL FAILURE" tab casing, "My Pins" / "Need Help".

---

# Responsive behaviour (all screens, 1920 / 1440 / 1280 / 768 / 390)

The breakpoints are the system's, not per-screen inventions. The table below is normative; where a
screen needs an earlier disclosure (text zoom, long names, Bengali), disclose earlier.

| Width | Shell | Ticket workspace | Lists / dashboards / forms |
|---|---|---|---|
| **1920** | Full top bar, all 13 labels | Views 190–210 + queue 280–310 + conversation flex + inspector 260–280 | KPI strip full-width; dashboard grid 3 cols; forms 2-col with 300px sidebar (S3) |
| **1440** | Secondary modules icon-only inline; labelled in "More" | Same as 1920 (min widths still fit) | Dashboard grid 3 cols; Setup grid 3 cols; portal tiles 2-col |
| **1280** | Same as 1440 | Inspector becomes a drawer (⌘I / toggle) when the conversation needs the width; queue stays docked | Dashboard grid 2 cols; Setup grid 2 cols; forms 2-col, sidebar below the form |
| **1100** | All modules icon-only, scrollable nav; search icon-only; brand mark only | Views column becomes a drawer ("Views" button in queue header); inspector is a drawer; queue + conversation only | Single-column lists; tables scroll within a labelled region |
| **768** | Same as 1100; "More" menu holds admin shortcuts | One working view: queue OR detail, with explicit "Back to inbox"; composer full-width; detail dock stacks | KPI cards 2-col; Setup grid 1 col; portal tiles stack |
| **390** | Icon-only nav scrolls; Add icon-only; bell + avatar never hidden | Single view; 44px touch targets; toolbars wrap (never horizontal scroll); Cc/Bcc stacked full-width; composer footer reachable with on-screen keyboard | KPI cards 1-col; tables scroll in-region; forms single column; no horizontal page overflow at 320px |

Rules that hold at every width: the top bar never clips or overlaps (it scrolls instead); selected
view/channel/inspector state survives pane changes and width changes; drawers have a visible close,
Escape, focus containment and return focus; hidden panes cannot receive keyboard focus; the queue
health strip and composer footer are never clipped by the viewport bottom (the `.desk-stage` flex
fix from PR #12 stands); the customer panel closes on the breakpoint crossing into ≤1100px (PR #12
fix stands).

---

# Token changes proposed (DESIGN.md amendments — engineer applies via `node scripts/design-tokens.mjs --write`)

The build rejects token drift, so no new colours outside this list. Two additions, both justified
against the visual reference; everything else the spec needs already exists in DESIGN.md.

## 1. `typography.display` — KPI numerals (ADD)

```yaml
display:
  fontFamily: '"Manrope Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
  fontSize: "32px"
  fontWeight: 700
  lineHeight: 1.2
  letterSpacing: "-0.02em"
  fontFeatureSettings: '"tnum"'
```

**Justification.** Zoho's KPI numerals are large and *light-weight*; Priyo's must read differently
at a glance. The current build renders KPI numerals ad-hoc (StatCard has no display role). A
32px/700 Manrope numeral with tabular figures is Priyo's own numeral voice — bold, not light —
and gives HQ (S4), Reports (S5) and the KB dashboard (S6) one numeral style. Used only for KPI
numerals and the portal hero numeral (if any); never for body text. No colour change: numerals are
`ink`, deltas are `success-text`/`error-text`/`muted`.

## 2. `colors.scrim` — overlay scrim (ADD)

```yaml
scrim: "rgba(9,28,20,.32)"
```

**Justification.** DESIGN.md's Elevation section already specifies this exact value for
dialog/drawer scrims, but as a literal rgba in prose — every other surface colour is a token.
Tokenising it lets drawers, dialogs and the Setup overlay share one scrim through
`var(--cx-color-scrim)` with no visual change and no drift risk. No new colour: it is the existing
value, named.

## Explicitly NOT proposed

- **No Zoho blue, navy, orange or pastel tokens.** The chart series already map to tokens
  (`CHART_COLORS` → `primary/success-text/info-text/warning-text/error-text/email-text/avatar-text/
  muted`); no new series colours are needed.
- **No new status colours.** The dot+text state language uses existing semantic pairs.
- **No avatar-tint tokens.** The 5-tint initial-avatar rotation already exists; Zoho's red/blue/pink
  trio is avoided by not adding it, not by adding tokens.
- **No new radii or spacing steps.** The 8px scale, 7px controls, 12px containers and 13px bubbles
  already cover the spec (including the compact composer and the portal tiles).
- **No theme variants.** One theme (Light/Dark/Auto is an appearance preference on the same tokens,
  not a second palette).

---

# Cross-cutting checklist (tester: verify per screen)

- [ ] Side-by-side test: screenshot each screen next to the matching Zoho screen from
  `ZOHO-VISUAL-AUDIT.md` / `ZOHO-VISUAL-REFERENCE.md`. Verdict must be "different product" for
  every screen. Any screen that could be mistaken for Zoho at a glance goes back for a visual
  treatment change (colour, type, spacing, component style, arrangement).
- [ ] "Deliberately avoided" sweep: grep the UI strings for every label in the per-screen avoided
  lists. Zero hits (except where this spec explicitly keeps a generic word and says so).
- [ ] Never-null sweep: no `null` / `undefined` / `NaN` rendered in any list, count, header or
  detail at any state (empty, loading, error).
- [ ] Timestamp sweep: no timestamp overlaps bubble or row text at 1920/1440/1280/768/390.
- [ ] Counts agree: every count shown on a screen equals the list it describes, immediately after
  the action that changes it.
- [ ] One status: availability, chat status and unread state are identical in the top bar, the
  console, the avatar menu and the portal widget.
- [ ] Density: each screen judged with realistic seeded data, not empty states; empty states follow
  the S10 pattern (illustration + bold line + grey sub-line + one action).
- [ ] Widths: 1920/1440/1280/768/390 pixel sweep, no overlap/clipping/truncation, no horizontal
  page overflow at 320px, drawers open/close with focus return.
- [ ] Preserves: top bar labels + collapse rules; green-dot unread; all 22 PR #7 fixes; Resolve as
  visible primary; SLA/routing delete returns 200; placement-inventory removals stay removed.
- [ ] Tokens: `npm run build` passes (no drift); new code uses `var(--cx-*)` only, no literal hex.
- [ ] States: loading / empty / error / disabled / uncertain-write states on every changed screen;
  keyboard, focus ring, 200% zoom, Bengali, reduced motion.
- [ ] Chat → ticket one-click works from the console and from a closed chat; Merge / Split / Link
  present in the ticket More menu; portal KB shows what the console published.

---

# Engineer handoff

## File map (where the work lands — spec only; the engineer decides the diff)

| Area | Files (existing) | Spec change |
|---|---|---|
| Tokens | `DESIGN.md`, `scripts/design-tokens.mjs`, `apps/workspace/src/design-tokens.css` (generated) | Add `typography.display`, `colors.scrim` (§Token changes). Regenerate + build check. |
| Shell / top bar | `TopBar.tsx`, `ui-topnav.css` | No structural change. Copy only: notification tab "Email failures", no theme picker in Preferences (S19). |
| Tickets | `TicketDesk.tsx`, `TicketViews.tsx`, `InboxNavigation.tsx`, `TicketQueues.tsx`, `desk.css`, `zoho-inc16.css`, `ui-fix-desk.css` | Work-mode rename (no "Handshake"), queue health copy, "Not set" wording, SLA unconfigured copy, suggested-article cards, Merge/Split/Link in More menu, compact-composer polish (S1, S2). |
| Composer | `TicketDesk.tsx`, `RichEditor.tsx`, `SavedReplies.tsx` | Collapsed-by-default composer, resize grip + persisted height, mode-lock wording, "Suggest draft" labelling (S2). |
| Dashboards | `HqDashboard.tsx`, `Reports.tsx`, `charts.tsx`, `chartMath.ts` | `display` numerals, delta wording, honest zero-data states, "Never run", per-report Schedule (S4, S5). |
| Knowledge | `Knowledge.tsx`, `KbDashboard.tsx`, `KbGallery.tsx`, `KbManage.tsx`, `KbModeration.tsx`, `KbRecycleBin.tsx`, `KbTemplates.tsx`, `KbInsights.tsx` | Copy/wording, "Published" dot+text badge, "Not set", immediate counts, no ASAP overlay (S6). |
| Customers | `Customers.tsx`, `CustomerAccounts.tsx`, `CustomerProfileTabs.tsx`, `CustomerStats.tsx`, `NewCustomer.tsx` | "Tickets" tab, stats-strip relabelling, counts-agree loading, A–Z styling (S7). |
| Community | `PortalCommunity.tsx`, `Operations.tsx` (StaffCommunity) | "Recent topics", "Replies" tab, "Not set", Priyo link chip (S8). |
| Activities | `Activities.tsx` | Designed empty states, sentence-case labels, due-date board wording, peek-panel copy (S9). |
| Contracts | `Contracts.tsx` | Empty-state illustration, lookup/date fixes, "Notify before expiry" wording (S10). |
| Setup | `SetupHome.tsx`, `SlaPoliciesAdmin` / `RoutingRulesAdmin` / `MacrosAdmin` / `Automation.tsx` + setup admin components | Group renames, sidebar content, SLA tier renames, click-to-add layout fields, honest empty states (S11). |
| Marketplace | `Marketplace.tsx` | Drop Featured/Editor's pick, alphabetical order, Install confirmation, "Installed/Configure" states (S12). |
| Social / IM | `IMHub.tsx`, `Social` (in `App.tsx` routing) | Configured/unconfigured states, brand list, Priyo splash copy (S13). |
| Live chat | `LiveChatPanel.tsx`, `ChatOperatorConsole.tsx`, `ChatConvertButton.tsx`, `ChatCannedPicker.tsx`, `LiveChatClient.ts`, `SelfServiceWidget.tsx`, `widget.css` | Four-part console, same bubbles as tickets, timestamps outside bubbles, one-click chat → ticket, widget styling/copy, KB sync into widget (S14). |
| Portal | `CustomerPortal.tsx`, `PortalCommunity.tsx`, `PortalRegister.tsx`, `PortalRecovery.tsx`, `NewPortalRequest.tsx`, `portal.css`, `ui-fix-portal.css` | Flat `cover` hero, "How can we help?", tile styling, white footer, portal KB publishes visibly (S15). |
| Sign-in | `App.tsx` | No change (S16). |
| Feeds | `TeamFeeds` (in `App.tsx` routing) | Composer wording, working publish with feedback (S17). |
| Operations | `Operations.tsx`, `App.tsx` ops nav | No visual change (S18). |
| Shared | `GlobalSearch.tsx`, `NotificationsCentre.tsx`, `PreferencesPanel.tsx`, `AppLauncher.tsx`, `TopBar.tsx` | Copy deltas only (S19). |

## What NOT to touch

- `verify.yml` and any CI configuration. No push, no PR, no merge — the user approves the push.
- `deploy/upstream/` (checksum-tracked native Compose) — Priyo override only, per AGENTS.md.
- No new colours outside the token system; no Zoho assets, fonts or wording from the avoided lists.
- No change to the Zammad-native authority, per-user sessions, private/public boundaries, or the
  receipt/recovery behaviour. This is a visual redesign, not a behaviour change — except the two
  specified Priyo-over-Zoho improvements (one-click chat → ticket; Merge/Split/Link visible) and
  the defect fixes listed in the global rules (never-null, timestamps, counts, one status source,
  working lookups/dates, click-to-add fields, portal publishing, feed publish feedback).
- Do not reintroduce anything from `docs/UI-REDESIGN-PLACEMENT.md`'s Removed list.

## Open questions for the coordinator (not blockers — the engineer can start)

1. **SLA tier rename (S11):** Standard / Priority / Premium replaces Gold / Silver / Bronze. If
   any existing seeded data or docs reference the old tier names, the rename needs a data note —
   confirm whether seeded SLA policies should be renamed in place.
2. **"Headquarters" nav label:** PR #12's top bar labels the module "Headquarters". This spec keeps
   the nav label but removes "Headquarters" from dashboard chrome/copy. Confirm the nav label stays.
3. **Seeded density:** the spec requires realistic seeded data for judging density. Confirm the
   preview seed can be enriched (more tickets/contacts/articles/topics/chats) without changing
   fixture behaviour the tests rely on.
4. **Widget "Powered by" footer:** S14 removes any "Powered by" footer from the visitor widget. If
   Priyo wants attribution on the public widget, the wording is a user decision — flag it rather
   than inventing it.

## Cross-check note (auditor's reference)

`ZOHO-VISUAL-REFERENCE.md` (597 lines, 19 sections) was used as the cross-check for this spec:
every screen's "borrowable structure vs distinctive Zoho expression" and its "DELIBERATELY AVOID
REPRODUCING EXACTLY" list is reflected in the matching section above. Where the reference and the
fresh visual audit disagreed on a detail, the visual audit (10 Dec, 1920px, observed) wins for
appearance and the feature audit (5 Dec) wins for behaviour. Two reference points were adopted
verbatim as requirements: **one coherent Priyo system across console, chat and portal** (the
reference's single biggest structural lesson) and **fix Zoho's defects instead of copying them**
(nulls, overlapping timestamps, truncated tooltips, inconsistent rails, slow blank loads, status
splits, chat-to-ticket gap, missing Merge/Split/Link, portal KB contradiction). The reference's
"feels like Zoho" test is this spec's per-screen test (§Hard boundary).
