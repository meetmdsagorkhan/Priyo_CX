---
name: Priyo CX
description: An evergreen support workspace for conversations, customer context and connected work.
colors:
  rail: "#063e2d"
  rail-text: "#bfd9c9"
  primary: "#196e4b"
  primary-hover: "#125b3c"
  primary-active: "#0d472f"
  surface: "#ffffff"
  canvas: "#f7faf7"
  field-surface: "#fafcf9"
  subtle-surface: "#f0f5ef"
  selected: "#eaf4ed"
  selected-border: "#cfe4d6"
  ink: "#263d2d"
  body: "#3d5545"
  muted: "#617668"
  border: "#dce5df"
  divider: "#e4ebe4"
  control-border: "#7a8d80"
  focus: "#16865b"
  agent-surface: "#e7f1ea"
  agent-text: "#315b40"
  private-surface: "#fffae9"
  private-border: "#eee4c4"
  private-text: "#7f6638"
  cover: "#e9f0e8"
  success-surface: "#e5f3e9"
  success-text: "#226947"
  warning-surface: "#fcf0e6"
  warning-text: "#98612c"
  error-surface: "#fff0ee"
  error-text: "#ad4036"
  info-surface: "#edf3fb"
  info-text: "#315c89"
  email-surface: "#f1edf8"
  email-text: "#785e9c"
  avatar-surface: "#e6e6f1"
  avatar-text: "#675782"
  scrim: "rgba(9,28,20,.32)"
colors_dark:
  rail: "#04160e"
  rail-text: "#b7d3c0"
  primary: "#5cc394"
  primary-hover: "#6fd0a2"
  primary-active: "#46ab7e"
  surface: "#132a1e"
  canvas: "#0c1d14"
  field-surface: "#0f241a"
  subtle-surface: "#1b3a29"
  selected: "#1e4030"
  selected-border: "#2f5c44"
  ink: "#e9f4ec"
  body: "#c8dccd"
  muted: "#9ab3a0"
  border: "#2b4a39"
  divider: "#213b2d"
  control-border: "#63876f"
  focus: "#7bd7a5"
  agent-surface: "#1d3a2b"
  agent-text: "#d3e8d8"
  private-surface: "#33291a"
  private-border: "#5d4a22"
  private-text: "#ecd28a"
  cover: "#1b3527"
  success-surface: "#14301f"
  success-text: "#7ed3a2"
  warning-surface: "#382a13"
  warning-text: "#eec27a"
  error-surface: "#3d1f1b"
  error-text: "#f6ada3"
  info-surface: "#17293e"
  info-text: "#a5c8ec"
  email-surface: "#2b2342"
  email-text: "#cdbcf2"
  avatar-surface: "#262c40"
  avatar-text: "#c6cbe8"
  scrim: "rgba(0,0,0,.55)"
typography:
  display:
    fontFamily: '"Manrope Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "32px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.02em"
    fontFeatureSettings: '"tnum"'
  headline:
    fontFamily: '"Manrope Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "24px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.025em"
  title:
    fontFamily: '"Manrope Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "18px"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "-0.02em"
  section:
    fontFamily: '"Manrope Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.5
    letterSpacing: "0em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "0em"
  reading:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.7
    letterSpacing: "0em"
  label:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.5
    letterSpacing: "0em"
  metadata:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0em"
rounded:
  compact: "4px"
  control: "7px"
  navigation: "10px"
  container: "12px"
  bubble: "13px"
  full: "999px"
spacing:
  hair: "2px"
  xs: "4px"
  sm: "8px"
  control: "12px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  section: "48px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-primary-active:
    backgroundColor: "{colors.primary-active}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.primary}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
    height: "36px"
  button-danger:
    backgroundColor: "{colors.error-text}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
    height: "36px"
  field:
    backgroundColor: "{colors.field-surface}"
    textColor: "{colors.body}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
    height: "40px"
  folder-selected:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.primary}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
    height: "36px"
  rail-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.primary}"
    rounded: "{rounded.navigation}"
    size: "40px"
  customer-bubble:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.body}"
    typography: "{typography.reading}"
    padding: "12px 16px"
  agent-bubble:
    backgroundColor: "{colors.agent-surface}"
    textColor: "{colors.agent-text}"
    typography: "{typography.reading}"
    padding: "12px 16px"
  private-note:
    backgroundColor: "{colors.private-surface}"
    textColor: "{colors.private-text}"
    rounded: "{rounded.navigation}"
    padding: "12px 16px"
  composer:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.body}"
    rounded: "{rounded.container}"
    padding: "12px"
---

# Design System: Priyo CX

## Overview

**Creative North Star: “The Evergreen Inbox”**

One integrated internal support application: Tickets, Customers, Knowledge, Operations and Reports. The full-height evergreen rail anchors white working panes, pale green selection and an open conversation canvas. Restrained rounded controls, human identity and readable messages make dense service work calm and direct. Zoho Desk remains the workflow benchmark; all 34 modules and 568 original requirements remain targets.

**Approved authority:** the user approved `.impeccable/mocks/decision/reference-inbox.html` on 27 November 2026 and requested the full design system. This replaces the former navy/blue DESIGN.md and the rejected slate/teal/graphite studies. The HTML is a static visual reference with synthetic data, not application or feature acceptance. This document is the normative implementation target; it does not claim application source already matches it. Sizes, accessible contrast, responsive behavior and unpictured shared components below are system extensions of the approved reference, pending implementation and browser qualification. The mock’s forced 980px width and review-page frame are not production requirements. Current application styling is being brought into alignment; its remaining compact-size exceptions and other unreviewed restyles are not production approval.

**Key Characteristics:**

- Evergreen product rail; white local navigation and flat, ruled work surfaces.
- Search and view controls belong to their working pane.
- White customer messages, pale green agent messages, amber private notes.
- One shared control, typography and state vocabulary across every module.
- Truthful permissions, delivery evidence and recovery feedback.

## Colors

The palette is green with a quiet botanical cast. Tokens above are normative. Use `ink` for headings, `body` for primary content and `muted` for supporting text; avoid copying the mock’s faint metadata colors. `border` and `divider` organize surfaces. Use `control-border` where an input or control boundary is necessary to identify it; decorative dividers need not have control contrast.

`rail` spans the product navigation height. Its selected destination is a white rounded square with a green icon. `primary` is the shared action, link and focus color; green does not imply that a send succeeded. `selected` identifies the current item, paired with a persistent border/marker or explicit selected semantics. Hover uses `subtle-surface` and never replaces keyboard focus.

`agent-surface` and `agent-text` belong to outgoing message content. `private-surface`, `private-border` and `private-text` are reserved for internal notes and their editing state. The lock icon and “Private note · only your team can see this” supply meaning in addition to amber. `error`, `warning`, `success` and `info` pairs describe outcomes with text and icons. Do not infer state from green alone.

Email may use the lavender pair; WhatsApp may use the success pair with its authentic mark; generic chat and phone use Lucide icons with text. Channel identity is separate from delivery state and does not indicate that a provider is connected. Require WCAG AA contrast (4.5:1 normal text, 3:1 large text and necessary control/focus boundaries) for actual rendered combinations, including disabled-adjacent help, charts and overlays.

## Typography

Use the installed, self-hosted Manrope for headings and the platform sans-serif stack for working text as recorded in the tokens. The static reference names Inter without supplying a font; this system retains the available licensed heading asset and uses dependable platform text. Do not introduce another display face. Body and reading sizes intentionally exceed the compact static mock.

| Role | Use |
| --- | --- |
| Headline | Major module heading; 24px, 650. No giant dashboard marketing text. |
| Title | Conversation/customer title, dialog title; 18px, 650. |
| Section | Pane heading, table group, field section; 14px, 600. |
| Body | Forms, table values, queue names and previews; 14px. |
| Reading | Conversation bubbles and knowledge content; 14px, 1.7. |
| Label | Buttons, tabs, folders and compact property values; 13px. |
| Metadata | Timestamps, counts and helper text; minimum 12px. |

Workflow-critical metadata, names, timestamps, state labels and queue subjects use at least 12px. Current runtime compact exceptions of 10–11px exist for incidental avatar initials, small nonessential chips and sample annotations at constrained widths; these are not a size to copy for essential content. Never shrink required text to fit panels. Inputs on touch screens use at least 16px to avoid browser zoom. Preserve browser zoom and text resizing. Use sentence case except short navigation group labels. Numbers use tabular figures in metrics and tables; identifiers remain selectable. Long names may truncate in queues with an accessible full name, while conversation text, addresses, errors and form values wrap. Test Bengali and mixed scripts with natural line height; do not force uppercase or tightly track body text. Knowledge reading width is 65–75ch.

## Layout

The production app occupies the viewport using `100dvh` with a `100vh` fallback and safe-area insets. The current implementation uses an 8px evergreen edge around the white stage on desktop and no outer inset on phones; this is an application edge, not the mock’s review frame. The mock’s review banner, outer margin, rounded presentation frame and shadow belong to the concept viewer. Do not nest the conversation inside a centered card. Use `min-width: 0` and `min-height: 0` on flexible panes and give each long pane one deliberate scroll region.

Wide inbox composition starts with a 60px evergreen product rail, 190–210px white folder navigation, 280–310px queue, flexible conversation (minimum 360px) and 260–280px customer profile. Align pane headers around 60px; folder brand area may be 76px. These are starting dimensions, not a reason to force horizontal document scrolling. Use the spacing scale, 16px pane padding, 24px conversation gaps and 12–16px control gaps. White panes meet at 1px dividers. The thread occupies the full center pane; only bubbles and composer have their own rounded boundary.

Responsive disclosure is normative and supersedes the mock’s desktop-only media rule:

| Available width | Composition |
| --- | --- |
| 1440px and above | Rail, folders, queue, conversation and profile when minimum reading widths fit. |
| 1101–1439px | Rail, folders, queue and conversation. Profile opens from its labelled toggle as a drawer. |
| 761–1100px | Rail, queue and conversation. Folders open from the queue header. Profile is a drawer. |
| 760px and below | One working view: queue or detail, with explicit Back to inbox. Product destinations and folders use disclosed navigation. |
| Below 600px | Full-width detail/forms; 44px touch controls; wrap toolbars. Profile/dialogs become full-width sheets. |

Choose disclosure earlier if text zoom, translations or content require it. Preserve selected case, query, filter, draft and scroll state when changing panes. A drawer/dialog has an accessible name, visible close button, Escape dismissal, focus containment, inert background and return focus to its trigger. Ordinary in-flow panels do not trap focus. Hidden panes cannot receive keyboard focus. Keep keyboard order consistent with visible reading order. On case selection focus the detail heading when replacing the single-view queue; on desktop avoid stealing focus during refresh. Maintain a visible skip link to main content. Tables may scroll within a labelled region; the entire page must not overflow horizontally at 320px.

Shared application patterns beyond Tickets:

- **Customers:** rail plus local segments/search; ruled directory or responsive list; profile detail uses the same pale cover, circular identity, contact properties and related history. Create/edit forms use the shared field system. The cover is decorative, never a fabricated customer photo or presence signal.
- **Knowledge:** rail plus category/visibility navigation; article list and readable article pane or editor. Keep public/internal/draft labels explicit. Authoring, permissions and publication are separate actions; preserve history and case return context where supported.
- **Operations:** rail plus workflow list and local filters; full-width tables or reading/form detail with linked case context. Approvals, incidents, forms, guided sessions, quality and coverage use the same green controls, headings, property rows and errors. Avoid inherited standalone dashboard styling.
- **Reports:** rail plus report navigation; local date/filter header, restrained metric strip and aligned chart/table regions. Show scope, time range, timezone, last refresh and unavailable data. Use green for the primary series and labelled secondary series with patterns/markers; never use green-only distinctions. Provide an accessible table/summary. A chart must not imply a live metric if only static or partial counts exist.
- **Future modules:** select the closest directory/detail, reading/editor, workflow/form or report pattern. Reuse these tokens and controls before inventing a new visual language. Navigation alone does not establish feature completion.

## Elevation & Depth

Resting panes, tables, cards and conversation surfaces are flat. Borders, spacing and tonal fills communicate hierarchy. The profile cover is a muted flat block. A subtle selected-tab shadow may be `0 1px 3px rgba(32,56,41,.07)`. Floating menus/tooltips use `0 4px 16px rgba(6,62,45,.12)`; dialogs/drawers use `0 16px 44px rgba(6,62,45,.16)` over a `rgba(9,28,20,.32)` scrim. Do not copy the concept viewer’s large outer shadow into the application. In dark (`html[data-theme="dark"]`, `colors_dark:`) the shadows are black, not green-tinted: selected-tab `0 1px 3px rgba(0,0,0,.35)`, menus/tooltips `0 4px 16px rgba(0,0,0,.45)`, dialogs/drawers `0 16px 44px rgba(0,0,0,.55)` over the dark scrim `rgba(0,0,0,.55)`.

Use a 2px `primary` outline with 2px offset (the brighter `focus` token may be used only where its rendered contrast qualifies) on light surfaces; use a white outline on the rail in light, and the `focus` token on the rail in dark (one focus colour everywhere; `focus` on the dark rail is ~10:1). Focus must remain visible over selection, amber and errors. Color/border transitions may last 120ms ease-out; drawer opacity/transform may last 180ms `cubic-bezier(.2,.8,.2,1)`. Do not animate keyboard navigation, data values or every message arrival. Respect reduced motion, disable shimmer, and never move focus to announce background updates.

## Shapes

7px shared controls and 6px folder selections, 10px rail destinations and notes, 12px composer/dialog/container corners, 13px message corners, circular avatars. Customer bubbles use `4px 13px 13px 13px`; agent bubbles mirror this as `13px 4px 13px 13px`. Cards are available for grouped tasks and report regions; do not turn every row or property into a card. Use a 1px boundary by default. A 4px compact radius fits tags and segmented options. Pills are for counts/statuses, not every button.

## Components

### Navigation, search and icons

The rail contains labelled links to Tickets, Customers, Knowledge, Operations and Reports. Use actual links/buttons, `aria-current` for the active page, and accessible names/tooltips for icon-only controls. Do not implement the mock’s span-only controls. Local folder rows are at least 36px high, with selected fill/border, icon, name and optional real scoped count. Use 44px touch hit areas without enlarging every icon. Product navigation remains available as a disclosed menu on narrow screens.

Search is local by default: “Search conversations”, “Search customers”, or the relevant scope. It is a labelled input, not placeholder-only copy. Pair search with clear/reset and a meaningful no-results state. Do not advertise a shortcut until implemented; use platform-appropriate Ctrl/⌘ labels. Tabs are real tabs only when switching in-place tab panels, with arrow/Home/End keys; route destinations are links. Filter chips expose selection/removal; sort buttons announce direction.

Use authentic Lucide SVG utility icons, normally 18px with consistent 1.65–2px strokes and round caps/joins. Compact badges may use 14px icons; standalone controls use 18–20px. Brand channels use recognizable supplied brand SVGs, including the approved Simple Icons WhatsApp mark, with original path proportions and fill. Never substitute emoji, arbitrary letter badges or a generic chat bubble for a brand. Decorative icons are hidden from assistive technology; meaningful icons have names. Preserve Lucide ISC, Simple Icons CC0 and any other source notices, and verify each new asset’s license. The reference’s adjacent `reference-inbox-icons.txt` records the approved samples.

### Buttons and menus

Use one primary green action per action group. Primary/secondary controls are at least 36px high; icon buttons at least 36×36px, increasing to 44px for touch. Secondary controls are white with `control-border` and green text; ghost controls use transparent background and subtle hover fill. Destructive actions use the error pair, a concrete verb and a confirmation only where the loss requires it. Icons accompany concise labels where they clarify meaning. Filled-button text is `surface`, never a literal white: in light `surface` is white, and in dark it is the dark surface, so a bright dark-theme fill gets dark text and keeps contrast (white text on the dark primary fails). Toasts are the one exception: toast text is `ink`, not `surface`.

Hover changes fill, active darkens the primary, focus uses the shared ring. Disabled controls use `aria-disabled`/native disabled as appropriate, subdued fill and a nearby reason; do not rely on opacity alone. Loading preserves button width and its action label (“Saving…”), prevents duplicate submission and marks the relevant region busy. Menus use real menu keyboard semantics only when implemented, open toward available space, and return focus. Tooltips explain an icon; they never contain required instructions.

### Inputs and forms

Use persistent visible labels, 40px fields, 7px corners, field-surface background and a visible control border. Focus changes border and adds the ring. Help text follows the field; errors add an error border, icon and specific corrective text linked with `aria-describedby`, plus `aria-invalid`. Required state is explicit in label/help. Read-only data remains readable/selectable and is visually distinct from unavailable inputs. Native select/checkbox/radio semantics are preferred; custom controls must supply equivalent keyboard behavior.

Group long forms with short section headings, 16–24px gaps and a reading-width column. Two columns are allowed only when labels/values fit; stack on narrow screens. Validation preserves entered data and focuses the error summary or first invalid field after submit. Cross-field/server errors live above the relevant group. Pending writes retain their request identity; uncertain results offer receipt/status recovery without an automatic duplicate write. Use explicit save/cancel actions and preserve drafts according to authenticated user and record scope. Never silently change a private-note draft into a public reply.

### Queues, tables and property rows

Queue rows use a white background, divider, 32px avatar, name, timestamp, one-line preview and small labelled channel/state tags. Selected rows use `selected` with a persistent marker; unread uses a real count plus accessible wording. Set row height by content (about 100px in the reference), not clipping critical labels. Use genuine unread/assignment data; synthetic counts stay confined to labelled previews.

Tables have restrained headers, 44px minimum normal rows, readable 14px values, aligned numbers and row separators. Provide caption/scope and proper header associations. Sortable headings are buttons with `aria-sort` on their headers. Keep selection controls independent from row links; no nested interactive rows. Bulk actions appear when selected and disclose the selected scope. Sticky headers must not hide focused cells. Long property labels and values wrap; property editing uses labelled controls rather than a clickable value with no affordance.

### Conversation and composer

An edge-to-edge center pane has a white identity/action header and short case subject line above the pale canvas. Customer messages align left on white, agent messages right on pale green, with author, absolute time available and semantic article order. Bubbles occupy at most 88% of the pane and about 72ch. Keep whitespace, links and safe attachments usable; long URLs wrap. A day separator is quiet but readable. Do not use an avatar presence dot unless presence is real.

Private notes are amber, full-width within the message column, with lock, author, timestamp and explicit internal visibility. A rounded white composer is inset 12–16px from the thread edges; it has labelled public/private modes, recipient/channel context, real textarea/editor and a footer with attachments and a concrete submit label. The private mode changes the boundary/banner to amber and uses “Add private note”. Only configured, authorized and verified capabilities appear as available. Disabled channel/attachment tools explain their actual prerequisite. Preserve message mode and draft on errors, navigation and responsive disclosure; keep the footer reachable with an on-screen keyboard. Sending is explicit, not triggered by plain Enter in a multiline field; show Ctrl/⌘+Enter only if supported.

Receipt copy comes from evidence: “Saving”, “Saved”, “Queued”, “Delivery unconfirmed”, “Delivered”, “Failed”, or “Outcome unknown”. Accepted/queued is not delivered. A check icon may accompany saved state only with its literal label; double checks/read status require real provider evidence. Ambiguous sends must not automatically retry. Keep the body/attachments and a recovery action visible without suggesting a safe resend when it is unknown. Never add decorative AI suggestions, confidence, summaries or typing indicators that imply working features.

### Customer profile and content containers

The right profile shares the white pane, header/dividers and 16px sections. A 63px pale cover sits behind a 60–64px circular avatar; names and account labels follow. A small set of labelled actions precedes conversation properties, contact data and recent history. Only display available actions and live/authorized history; decorative contact buttons are restricted to the static mock. Open linked cases within the application and retain return context. Directory profiles reuse this identity pattern at a suitable width. Use initials when no authorized image exists; initials and colors do not imply gender, status or customer tier.

### Status, feedback and incomplete states

Statuses always combine a text label with a shape/icon where useful. Meaningful status tags use 12px and must wrap rather than hide meaning. Incidental compact chip exceptions must not carry required state alone. Status, priority, channel, visibility and dispatch state are separate fields; never merge them into one green badge. SLA/overdue indicators must reflect configured clocks and scoped data.

- **Loading:** use a local text status or static skeleton with the same layout; set `aria-busy`, avoid flashing blank panes and preserve valid content during refresh. No fabricated counts or fake progress percentages.
- **Empty:** state what is empty and the useful next action. Distinguish “No conversations in this view” from “No search results”; offer reset only for active filters. Do not invent activity or completion.
- **Error:** keep useful cached content with a stale label where safe; show the failed operation, effect and actionable recovery. Permission denied, not configured, offline, timeout and empty are distinct states. For unknown writes, recover the receipt before enabling a new attempt.
- **Conflict:** when a ticket changed in Zammad while an agent was working on it, say so plainly, show the current values beside the attempted change, and offer Refresh (take theirs) or Retry with current values (re-apply mine on top of theirs). Never silently overwrite, never retry automatically, and never present a conflict as a success. A conflict is recorded as evidence, not hidden.
- **Success:** use inline confirmation for durable writes; transient toast only supplements it. Background announcements use polite live regions; urgent failures use appropriate alert semantics without repeated announcements.
- **Unavailable/partial:** say “Not configured”, “Unavailable” or “Partial data” and explain scope. Planned requirements remain in the catalogue and roadmap; no enabled-looking placeholder controls in production.

## Do's and Don'ts

- **Do** use this shared rail, type, palette and component vocabulary for every new module and dialog.
- **Do** match the approved spatial structure while increasing small text and disclosing panes as necessary for access.
- **Do** test keyboard/focus, 320px width, touch keyboard, 200% text zoom, long names, Bengali, loading, errors and permission boundaries in actual application surfaces.
- **Do** preserve native Zammad authority, per-user access, customer/private boundaries, source notices and exact extension-source availability.
- **Do** record implementation and verification evidence separately from this approved target. Refresh this system when an intentional, accepted change alters shared rules.
- **Don't** revive the rejected navy/blue or slate/teal/graphite design worlds or create standalone visual themes for Operations and Reports.
- **Don't** shrink metadata to the prototype’s 9–11px sizes or force all desktop columns onto phones.
- **Don't** add a top global banner that displaces queue-local tools, nested conversation cards, pervasive shadows or decorative gradients.
- **Don't** fabricate provider connectivity, delivery, unread counts, presence, metrics, AI assistance or customer history to fill a design.
- **Don't** treat the static mock, a navigation item, an accepted write or an image of a feature as proof of implemented behavior.

<!-- Implementation note, 28 November 2026: DESIGN.md colors generate apps/workspace/src/design-tokens.css through scripts/design-tokens.mjs; build checks drift. InboxNavigation.tsx shares Ticket views / Channels / Departments across the unified ticket inbox and its live-chat channel filter. Layout and state contracts beyond the current source remain implementation targets, not acceptance evidence. -->
