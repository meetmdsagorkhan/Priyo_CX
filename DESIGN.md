---
name: Priyo CX
description: A clear internal support operations workspace.
colors:
  primary: "#24634b"
  primary-hover: "#194f3a"
  navigation: "#143d33"
  navigation-active: "#e9f0df"
  navigation-active-text: "#204f36"
  canvas: "#f7f9f8"
  surface: "#fff"
  inspector: "#fcfdfb"
  ink: "#23332d"
  muted: "#68766f"
  line: "#e5ebe7"
  field-border: "#cbd7ce"
  focus: "#41815f"
  selected-row: "#f0f6ed"
  amber-bg: "#fff3da"
  amber-text: "#8d641f"
  blue-bg: "#eaf0fb"
  blue-text: "#4c6d9f"
  success-bg: "#eaf3e9"
  success-text: "#467140"
  danger-bg: "#fcecec"
  danger-text: "#ab4b49"
  neutral-badge-bg: "#f0f2ef"
  neutral-badge-text: "#667267"
  error-bg: "#fff0ec"
  error-text: "#a54239"
typography:
  headline:
    fontFamily: "\"Manrope Variable\", sans-serif"
    fontSize: "28px"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "-0.035em"
  title:
    fontFamily: "\"Manrope Variable\", sans-serif"
    fontSize: "19px"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "-0.025em"
  detail-title:
    fontFamily: "\"Manrope Variable\", sans-serif"
    fontSize: "21px"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "-0.02em"
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "14px"
  record-title:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "14px"
    fontWeight: 550
    lineHeight: 1.5
  prose:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "14px"
    lineHeight: 1.8
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "13px"
    fontWeight: 600
  metadata:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif"
    fontSize: "12px"
rounded:
  badge: "4px"
  compact: "6px"
  control: "7px"
  surface: "8px"
  panel: "12px"
spacing:
  xs: "7px"
  sm: "10px"
  md: "14px"
  lg: "18px"
  xl: "24px"
  section: "30px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "10px 14px"
    typography: "{typography.label}"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "10px 14px"
    typography: "{typography.label}"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 11px"
  status-amber:
    backgroundColor: "{colors.amber-bg}"
    textColor: "{colors.amber-text}"
    rounded: "{rounded.badge}"
    padding: "5px 7px"
  navigation-active:
    backgroundColor: "{colors.navigation-active}"
    textColor: "{colors.navigation-active-text}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
---

# Design System: Priyo CX

## Overview

**Creative North Star: "The Working Operations Desk"**

A calm operations desk for sustained reading and repeated decisions. Forest navigation anchors the application while white queues and a lightly tinted record inspector keep the work legible. Ruled rows, compact controls, and explicit status labels carry the information.

Self-hosted Manrope gives headings and the Priyo CX wordmark a distinct voice; platform typography keeps working text familiar. Depth is reserved for overlapping panels and feedback. The current implementation covers six operations areas; this visual system does not assert completion of the wider feature catalogue.

**Key Characteristics:**

- Forest navigation with light working surfaces.
- Queue-first rows and a persistent record inspector.
- Named statuses with restrained semantic color.
- Manrope headings paired with platform reading text.

## Colors

Forest anchors the workspace; cool neutrals make long working sessions readable. The frontmatter records the actual source values.

### Primary

- **Working Green:** primary actions, checkbox accents, and positive interaction cues.
- **Deep Forest:** navigation background, with a pale active item and dark active text.

### Secondary

- **Amber:** pending decisions, investigation, and major impact.
- **Blue:** identified incidents, in-progress guide sessions, and active shifts.
- **Success Green:** resolved, published, approved, monitoring, and submitted states.
- **Muted Red:** critical impact, rejection, escalation, and error messages. Error surfaces use their own background/text pair.

### Neutral

- **Cool Canvas / White Surface / Inspector Tint:** application background, queue/editor, and record context respectively.
- **Working Ink / Muted Ink:** primary working text and supporting text.
- **Fine Rule / Field Border:** row/panel separation and control boundaries.
- **Selected Row:** the lightly green selected record; neutral badges cover draft, archived, minor, and completed states.

**The Work Surface Rule.** Use forest for navigation and primary actions; keep queues and record reading surfaces light.

## Typography

**Display Font:** Manrope Variable, sans-serif, self-hosted through the application's font package.

**Body Font:** the platform stack recorded in frontmatter.

**Character:** compact and readable, with a restrained distinction between navigation/working data and headings. Numerals in dates and ticket references are tabular.

### Hierarchy

- **Headline:** page heading; on small screens it reduces to 25px. The login headline is a separate 38px treatment, reducing to 32px on small screens.
- **Title:** section/editor heading; record inspector titles use the detail-title role.
- **Body:** record names, form fields, and inspector prose. Prose uses generous leading and preserves line breaks; record names wrap and normally cap at 36ch.
- **Label:** primary and secondary action text. Supporting labels, statuses, table headings, and metadata use the compact 12–13px range.

**The Reading Roles Rule.** Use Manrope for headings and brand; retain the platform stack for records, controls, and body text.

## Layout

The full-height shell uses `100dvh`. Navigation, workspace, queue, and inspector have their own overflow boundaries. The desktop rail is 224px, the top bar 69px, and the persistent inspector 380px. The direction contract's proposed 390px inspector resolved to 380px in the shipped stylesheet.

At 1500px and wider, the rail becomes 240px and inspector 410px. At 1200px and below, the rail becomes 205px and inspector 340px; the toolbar wraps and date columns disappear. At 900px and below, the rail becomes 185px and the inspector becomes a fixed 400px right overlay capped at viewport width minus 50px. At 640px and below, navigation becomes a 235px drawer with a scrim, the inspector fills the viewport, and the editor uses the available width. Optional table columns hide when space is constrained, including below 1300px with an inspector open.

Queue rows use ruled horizontal separation, 15px vertical padding, and 28px outer cell gutters; wider layouts increase row padding. Page headings use 32px horizontal gutters, reducing to 24px and then 18px. Form pairs use two equal columns with 15px gaps. The editor is a 640px right-side modal with fixed header/footer and a scrolling body. Reading surfaces use modest recurring gaps rather than spacious dashboard cards.

## Elevation & Depth

Tonal separation and thin rules define the resting workspace. Shadows communicate overlap, not a hierarchy of ordinary cards.

### Shadow Vocabulary

- **Editor:** `-10px 0 40px #153a2522`, over a translucent backdrop (`#132c254c`).
- **Compact inspector overlay:** `-8px 0 36px #1534261f`, removed when the inspector fills the small screen.
- **Person picker:** `0 5px 15px #193c2520`.
- **Notification:** `0 5px 20px #14362422`.

**The Overlap Rule.** Keep the queue flat. Use shadows where panels, pickers, or notifications overlap another surface.

## Shapes

Controls have gently curved corners; badges are tighter and action/builder containers are softer. Use the frontmatter's role-based radius values. The inspector and modal editor retain straight outer panel edges. Circular avatars and numbered approval markers support identity and sequence. Stroke icons are inline SVG, typically 16–20px, and remain paired with accessible names.

## Components

### Buttons

Compact, clear actions with a minimum desktop height of 38px. Primary buttons use Working Green and white text; secondary buttons use a white fill, restrained green text, and a fine border. Text actions underline on hover; icon actions gain a light tinted surface. Hover and color transitions run for 120ms. Keyboard focus has a visible green outline with offset. Disabled actions reduce opacity and use the unavailable cursor. The small-screen page creation action becomes icon-only while retaining its accessible text.

### Chips

Textual status badges have a small radius, tight padding, and semantic background/text pairs. The same status vocabulary appears in tables and inspector headers. Selected library/session tabs use a pale green fill and `aria-pressed` state.

### Cards / Containers

The queue is a continuous white table rather than a card grid. Inspector facts use top and bottom rules. Action forms use a pale green surface, a fine green border, softer corners, and 17px padding; builder fieldsets use 18px padding and the same softer corner family.

### Inputs / Fields

White controls with a fine border and the control radius. Labels remain visible above fields; hints sit below. Focus uses a two-pixel green outline offset one pixel. Search places its outline on the whole compound control. Mobile search and inspector/editor fields use 16px input text. Errors remain adjacent to their form action or queue and wrap long text.

### Navigation

Forest rail with stroke icons, visible labels, and a pale selected item. Items have a 43px minimum height. Hover brightens both surface and text. At small widths a menu button opens the rail and a scrim dismisses it; short desktop viewports compact vertical spacing and hide the supporting team note.

### Record Queue and Inspector

Sticky table headings, ruled rows, pale selected state, wrapping record titles, and compact secondary context. Opening a row retains its record in the inspector. Narrow screens move the inspector over the workspace; its own close action restores queue access.

### Approval Chain

Numbered circular markers connect with a thin vertical rule. The current marker has a pale green fill and an offset outline; approved and rejected steps use distinct semantic treatments. Actor, timestamp, decision, and comments stay beside their step. The action form belongs to the current decision context.

### Feedback and Motion

Success notifications sit near the bottom center and remain dismissible; they expire after eight seconds. Their arrival uses a 150ms fade and four-pixel movement. Loading icons rotate for one second per revolution. The reduced-motion media query disables animations and transitions globally.

## Do's and Don'ts

### Do:
- **Do** keep textual status labels alongside semantic color.
- **Do** preserve the visible current step and recorded decisions in approval chains.
- **Do** place errors with the queue or action that failed and expose a retry where available.
- **Do** retain visible keyboard focus and the reduced-motion override.
- **Do** let long record titles and prose wrap instead of concealing the record context.

### Don't:
- **Don't** use forest backgrounds for long-form queue or inspector reading.
- **Don't** apply display typography to table data or form controls.
- **Don't** give ordinary table rows floating-card shadows.
- **Don't** remove status text in favor of color alone.
