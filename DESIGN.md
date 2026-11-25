---
name: Priyo CX
description: An integrated internal support desk for conversations and their next actions.
colors:
  primary: "#2465d1"
  action-fill: "#2e6ed5"
  action-hover: "#245ab0"
  navigation: "#253650"
  navigation-active: "#3d577d"
  navigation-text: "#bcc9dd"
  surface: "#ffffff"
  navigation-surface: "#f5f7fa"
  ink: "#273449"
  metadata: "#53667f"
  divider: "#e4e8ee"
  selected-row: "#edf4ff"
  selected-view: "#e8effc"
  focus: "#3978e2"
  private-surface: "#fffbeb"
  private-label: "#71571d"
  error-surface: "#fff3f0"
  error-text: "#a5463a"
typography:
  headline:
    fontFamily: '"Manrope Variable", sans-serif'
    fontSize: "23px"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  conversation-title:
    fontFamily: '"Manrope Variable", sans-serif'
    fontSize: "18px"
    fontWeight: 650
    lineHeight: 1.5
    letterSpacing: "-0.025em"
  section-title:
    fontFamily: '"Manrope Variable", sans-serif'
    fontSize: "14px"
    fontWeight: 650
    letterSpacing: "-0.025em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "13px"
  article:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "14px"
    lineHeight: 1.9
rounded:
  compact: "4px"
  control: "5px"
  container: "6px"
spacing:
  compact: "8px"
  control: "12px"
  section: "20px"
components:
  button-primary:
    backgroundColor: "{colors.action-fill}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "9px 13px"
  button-primary-hover:
    backgroundColor: "{colors.action-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "#365d93"
    rounded: "{rounded.control}"
    padding: "9px 12px"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "#283d57"
    rounded: "{rounded.control}"
    padding: "11px 12px"
  navigation-active:
    backgroundColor: "{colors.selected-view}"
    textColor: "#255cb3"
    rounded: "{rounded.control}"
    padding: "10px"
  customer-container:
    backgroundColor: "{colors.navigation-surface}"
    rounded: "{rounded.container}"
    padding: "22px"
---

# Design System: Priyo CX

## Overview

**Creative North Star: "The Connected Support Desk"**

A support desk that keeps repeated work calm and connected. Navy navigation anchors light views and white reading surfaces; blue identifies actions and selection. Ruled queues, conversation text, and explicit status labels carry the information. The user chose Zoho Desk as the workflow reference and rejected the former operations-first direction.

Self-hosted Manrope gives headings and the Priyo CX wordmark a distinct voice, while platform text keeps records and controls familiar. Most surfaces stay flat. Overlapping panels and transient feedback receive shadows. Operations remain supporting workflows inside the shared application; their inherited green styles are not the visual authority for new screens.

**Key Characteristics:**

- Navy utility navigation with blue actions and light working surfaces.
- Compact ruled queues alongside readable conversation and customer context.
- Textual statuses and explicit private-note visibility.
- Manrope headings paired with platform working text.

## Colors

Cool blue actions sit against navy navigation and light reading surfaces. Frontmatter values are the shared extracted palette, not a complete inventory of every local color.

### Primary

- **Desk Blue** (`primary`): selected product navigation, radio accents, and action identity.
- **Action Blue** (`action-fill`, `action-hover`): filled primary controls and their darker hover state.

### Secondary

- **Private Paper / Private Ink** (`private-surface`, `private-label`): internal message surfaces and explicit visibility labels.
- **Error Paper / Error Ink** (`error-surface`, `error-text`): contextual failures near the affected action.

### Neutral

- **Utility Navy** (`navigation`, `navigation-active`, `navigation-text`): rail, selected shortcut, and resting icons.
- **Reading White / Navigation Mist** (`surface`, `navigation-surface`): content and ticket-view navigation.
- **Desk Ink / Metadata Slate** (`ink`, `metadata`): primary working text and shared secondary context.
- **Cool Divider** (`divider`): pane boundaries and ruled rows.
- **Queue Selection / View Selection** (`selected-row`, `selected-view`): selected ticket and active saved view.
- **Focus Blue** (`focus`): keyboard focus outlines.

**The Reading Surface Rule.** Keep long-form reading surfaces white or lightly tinted; reserve navy for navigation.

## Typography

**Display Font:** self-hosted Manrope Variable, with sans-serif fallback. No hero display scale governs the working application.

**Body Font:** platform stack: Apple system, BlinkMacSystemFont, Segoe UI, sans-serif.

**Character:** compact headings and familiar working text suit repeated use in a bright office. The shared type roles in frontmatter capture durable reading styles; smaller local metadata sizes are not a prescribed ramp for future screens.

### Hierarchy

- **Headline:** section-page headings for Knowledge, Reports, and New ticket; customer-directory heading varies slightly.
- **Conversation title:** selected case subject; it grows on wide screens and reduces on phones.
- **Section title:** compact customer and supporting section headings.
- **Body:** queue subjects and conversation prose. Conversation prose uses generous leading (1.85) and a reading limit (74ch).
- **Article:** knowledge reading text with a reading limit (72ch).

**The Reading Roles Rule.** Use Manrope for headings and brand, and the platform stack for records, controls, and body text.

## Layout

The application fills the dynamic viewport. The desktop shell has a compact header (56px) and utility rail (52px). The ticket surface arranges views (205px), queue (295px), flexible conversation, and customer details (255px) across the remaining width. Panels scroll independently, with the composer below the scrolling timeline. These are the ticket surface's measurements, not mandatory composition for other modules.

At wide widths (1600px and up), queue and customer context gain space. At 1250px and below, panes and gutters compress. At 1100px and below, customer details become an overlapping modal panel; the rail narrows. At 900px and below, the view column compresses again and the layout toggle hides. At 760px and below, the header and rail become smaller (52px and 42px), queue and conversation replace each other, and views become a dismissible overlay. The phone customer panel fills the space to the right of the rail.

Knowledge uses list-and-reader panes that replace each other on phones. Reports use ruled measurements and relative-volume meters, hiding the meters on phones. New ticket uses a bounded form (880px), customer selection container, paired fields, and explicit first-entry visibility. Paired fields stack and inputs use phone reading sizes (16px) at the phone breakpoint. Gutters vary by surface; compact gaps and padding recur throughout the interface.

## Elevation & Depth

The system uses flat reading surfaces separated by borders and tonal selection. Shadows describe overlap rather than decorating each record.

### Shadow Vocabulary

- **Customer overlay:** `-10px 0 35px #25365025`.
- **Ticket-view overlay:** `8px 0 25px #21365315`.
- **Transient feedback:** `0 5px 20px #18304e20`.

**The Overlap Rule.** Keep queues flat; use shadows for overlapping panels and transient feedback.

## Shapes

Controls use gently rounded corners; larger bounded containers are only slightly rounder. Borders are thin and cool. Queue rows remain square and contiguous. Circular initial avatars identify people; small textual states can carry a dot without depending on the dot alone. Outline SVG icons support labels and shortcuts.

## Components

### Buttons

Compact, direct actions. Filled primary buttons use Action Blue, white text, a thin blue border, and the control radius. Hover darkens the fill. Secondary controls stay white with a cool border and blue text; icon controls use a quiet tinted hover. Keyboard focus uses a visible blue outline (2px, offset 2px). Disabled buttons reduce opacity and show an unavailable cursor. The inherited state transition is short (120ms ease) and disabled under reduced motion.

### Chips

Small contextual markers rather than a decorative badge system. Customer filters use a pale blue fill and border; sample-workspace labels use warm paper. Reports keep their synthetic-workload badge and explicit sample scope visible on phones as well as desktop. Ticket statuses retain their name alongside a colored dot. Avoid treating the smallest incumbent status text as a reusable type token.

### Cards / Containers

Bounded reading and form regions use white or Navigation Mist with a thin cool border and container radius. The new-ticket customer container has generous internal padding. Knowledge list/reader and report measurement containers remain flat; ordinary queue rows use dividers rather than card shadows.

### Inputs / Fields

New-ticket fields use white fill, a cool stroke, control radius, and explicit labels. Search fields pair a restrained outline with an inline SVG search icon. Phone input sizing prevents the form from inheriting tiny desktop controls. Keyboard focus follows the shared outline. Disabled new-ticket fields use a muted background; errors and uncertain-result recovery remain near the form.

### Navigation

White product navigation uses a blue text-and-underline selection. The navy utility rail uses pale icons and a lighter navy selected square. Ticket views sit on Navigation Mist and use a pale blue selected row. Product links that disappear from the phone header remain reachable in the rail. The views toggle hides the column on desktop and opens a focus-managed dialog on phones.

### Conversation and composer

White message text is grouped by sender, role, and time. Private messages receive warm paper, an explicit Private note label, and a lock icon. The composer exposes Reply and Private note as distinct modes, preserves a warm note treatment, and places dispatch feedback at the action. Unknown-result recovery blocks ordinary resubmission until checked or explicitly restarted.

### Modal panels

Compact customer details and phone ticket navigation protect focus. Opening a panel focuses it and makes background branches inert. Tab stays inside, Escape dismisses, and closing restores the prior focus when it still exists. Do not treat the desktop inspector as modal.

## Do's and Don'ts

### Do:

- **Do** pair status color with a textual label.
- **Do** keep synthetic-data labels visible beside the affected content at every viewport size.
- **Do** keep private notes visibly labeled and distinguish their warm surface from public conversation.
- **Do** preserve keyboard focus, Escape dismissal, inert backgrounds, and focus restoration for modal panels.
- **Do** keep the reduced-motion override and readable phone input sizes.
- **Do** wrap long conversation and article content within the reading column.

### Don't:

- **Don't** restore the rejected green operations-first shell as the application identity.
- **Don't** use display typography for table data or form controls.
- **Don't** give ordinary queue rows floating-card shadows.
- **Don't** imply delivery when a send is only queued or its outcome is unknown.
