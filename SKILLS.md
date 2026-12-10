# Skills for the Priyo_CX Zoho-following redesign

Skills are playbooks, not apps — they are already on this system, and the team uses one by reading its SKILL.md and following it. Every subagent on this redesign must read the SKILL.md of each skill listed for its phase BEFORE doing that phase's work.

## Skills that help this redesign (use all of these)

### 1. UI/UX Audit — `~/workspace/custom-skills/ui-ux-audit/SKILL.md`
**Who:** the Designer (before designing, to judge the current UI as a user) and the Tester (for the final audit).
**What it says:** open the live product in a real browser, never judge from code alone; follow the main task end to end; for every control ask what a first-time user would expect vs what actually happens; apply Nielsen's heuristics in plain terms and name the failed heuristic per defect; check the same screen at 1440, 1280, 768 and 390px; record screen, width, steps, what overlaps what, and a screenshot for every defect; check contrast, focus visibility, touch target size, and icon-only button labels; report defects in order of impact, keep the fix separate from the finding; say plainly what was checked and what was not.

### 2. Visual Walkthrough — `~/workspace/custom-skills/visual-walkthrough/SKILL.md`
**Who:** the Tester (live-browser click-through of the redesigned preview).
**What it says:** walk one screen at a time in the order a user meets them (landing, sign-in, main workspace, each section, each dialog, every empty/error state); click every visible control once and record what happens; screenshot or full readout per screen, before and after each state-changing click; check every toggle in both states; if a screen cannot be reached, say which screen, what blocked it, and what was checked instead — never present an unvisited screen as checked; record each step (screen, action, expected, actual, evidence) in order; end with a step list the user can follow himself.

### 3. Responsive Layout Check — `~/workspace/custom-skills/responsive-layout-check/SKILL.md`
**Who:** the Tester (pixel sweep at every width).
**What it says:** check the live page at 1440, 1280, 1024, 768 and 390px in a real browser; at each width scroll the full page top to bottom; look for overlapping/clipped text and controls, labels cut off with no way to see the full text, buttons pushed off screen, horizontal scrollbars, fixed headers/sidebars covering content, grids collapsing into each other; test every toggle, collapse and menu at each width; prove each defect with URL, width, steps, the two overlapping/clipping elements, and a screenshot; group the same defect by width and name the narrowest width where it first appears.

### 4. Documents — `/opt/muse/skills/documents/SKILL.md`
**Who:** the Manager/coordinator (final REPORT.md and the DESIGN-SPEC update).
**What it says:** how to read, write and revise documents, PDFs, spreadsheets and presentations, with findings tied to the source and an editable source kept for later changes. Use it for the final report and the design-spec update.

## Connectors the skills reference (already connected)

- **GitHub** — `/opt/hatch/connectors/github/CONNECTOR.md` — reading code behind a defect; PRs. Note: this redesign does NOT push and does NOT open a PR (user rule), so use GitHub read-only here.
- **Vercel** — `/opt/hatch/connectors/vercel/CONNECTOR.md` — inspecting the dev preview deployment (cxdev.cxtally.site) when the live site fails.

## Skills that do NOT apply to this task

Everything else in the catalogue (flight/hotel booking, groceries, food ordering, restaurant reservations, shopping, music, fitness, finance, messaging, etc.) is for other kinds of work. Do not load them for this redesign — they add nothing and waste the team's attention.
