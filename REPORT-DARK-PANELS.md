# Priyo_CX — Dark Mode + Draggable Panels: Final Report

**Status: DONE — independently verified, signed off by the tester.**
**Date:** 2026-12-10
**Base:** redesign HEAD `5a880bc` (14 commits on dev @ `bd201c3e`, verified and signed off)
**Head:** `9178cc9` (6 dark-round commits on `5a880bc`)
**Working clone:** `~/workspace/priyo-cx-team/.zoho-redesign/` (source)
**Verify clone:** `~/workspace/priyo-cx-team/.zoho-redesign-verify/` (identical HEAD `9178cc9`, independent tester)
**Nothing pushed, no PR opened, no merge, `verify.yml` untouched.** Remote dev is still `bd201c3e`; main is still `d67df1c1`. The push to dev — covering both the redesign and this round — awaits the user's approval.

## 1. What was asked

Two questions from the user (2026-12-10 ~16:57 Dhaka): rework dark mode, and why the panels are not adjustable by dragging.

Verified in code by the main agent before this round started:
- **Dark mode was half-built.** Only a scoped "Night" treatment existed (PreferencesPanel: "Night darkens the top bar and the Headquarters and Team Feeds screens. The rest of the workspace stays light"; hqTypes set `dataset.hqAppearance` from `prefers-color-scheme`). SetupPersonal had a Theme preference (System/Light/Dark) that was only RECORDED ("Recorded here; the appearance page applies it"). `design-system.css` had NO dark tokens, NO `prefers-color-scheme`, NO `data-theme` — the main design system was light-only. So: no app-wide dark theme, and the preference did not drive the app.
- **Panels were not draggable because they were never built to be.** The ticket workspace is a fixed grid (queue ~285px, inspector ~285px). The ONLY drag-resize in the workspace was the composer dock (TicketDesk `startComposerResize`, 160px min, 55% max, keyboard-resizable, persisted). The only other "drag" in the app is dragging fields into layout sections in Setup — unrelated.

## 2. What was built

6 commits on `5a880bc` (chain: `bd201c3e` → … → `5a880bc` → `86a0507` → `668a0e0` → `fc182cc` → `6a46d66` → `93ecd5f` → `9178cc9`):

| Commit | Description |
|---|---|
| `86a0507` | Dark round checkpoint 1: theme plumbing + reusable panel splitter |
| `668a0e0` | Dark round: 37 dark token values in DESIGN.md `colors_dark` |
| `fc182cc` | Dark round: theme plumbing (server-source appearance, Night deleted) + panel splitters to spec |
| `6a46d66` | Dark round: dark sheet + leak sweep + Operations dark overrides |
| `93ecd5f` | Dark round: widget theme config + launcher contrast validation |
| `9178cc9` | Dark round: light/dark screenshot passes + work log |

Design artefact (untracked in the source clone — reference material, not committed):
- `DARK-SPEC.md` (1,270 lines): dark variants for all 37 tokens, Priyo's own evergreen dark palette, Night unification, per-screen dark treatment for S0–S19 + widget + portal + sign-in, splitter decisions, leak sweep, tester checklist.

### Dark mode (spec §3)

- **Palette — Priyo's own evergreen dark, not Zoho navy:** canvas `#0c1d14`, surface `#132a1e`, rail `#04160e`, brighter evergreen accent primary `#5cc394` (the light primary is too dark to hold text in dark). All 37 tokens get dark values, every contrast ratio computed, not estimated: body text 10.58:1, muted 6.77:1, focus ring 8.79:1 on surface, links 7.03:1. Key rule the numbers forced: **filled buttons flip text, not fill logic** — white text on dark primary fails (2.17:1), so button text becomes the `surface` token (dark text on bright fill; identical rendering in light). One designer error caught and fixed during verification: toast text must be `ink`, not `surface` (surface-on-toast-fill would have been 1.51:1). Charts/donuts/sparklines flip automatically via `CHART_COLORS` → tokens, with explicit rules for gridlines, donut tracks/centre numerals, and zero-data states. Surface hierarchy is lift, not outline; dark shadows are black-based.
- **Theme mechanics:** server `/hq/preferences` `appearance` (`light`/`dark`/`auto`) is the source of truth; `localStorage` key `priyo:appearance` caches only the resolved mode for pre-paint application (no white flash); server wins on reconciliation; one `matchMedia` listener live-updates Auto mode on OS change. The System/Light/Dark preference now actually drives the app.
- **Night is deleted, not kept alongside.** PreferencesPanel: Night → Dark, hint copy rewritten ("Dark applies to the whole workspace…"), the entire "Light side panels" section deleted. `hqTypes.ts`: `appearance: 'light' | 'dark' | 'auto'`, `left_panel_light` removed from type/defaults/payload, `applyPreferences()` sets `documentElement.dataset.theme` (not `hqAppearance`/`hqLightPanel`). All seven `html[data-hq-appearance="night"]` rules in `zoho-inc17.css` deleted. SetupPersonal's Theme field reads/writes the SAME `/hq/preferences` value through one shared getter/setter (System renamed Auto, applies immediately — its "recorded here" copy is gone). Stored `'night'` reads as `'dark'`. Font size stays scoped to top bar/HQ/Feeds (explicitly not unified). Portal / sign-in gate / widget resolve theme from the visitor's OS or widget config — never the agent's preference.
- **Dark rendering:** 37 dark tokens; `design-system.css` swept to tokens; `dark-theme.css` (imported last in both entries) holds the dark overrides; Operations' literal-hex `styles.css` is covered by 150 generated overrides + 2 media-query rules from the spec §9.3 mapping table. Widget maps to dark tokens in `widgetTypes.ts` (its vars are inline styles, so CSS can't override them), with a new config theme (Light / Dark / Follow visitor's system, default system) and launcher-contrast validation at save (refuses < 4.5:1 with the reason shown).

### Draggable panels (spec §6–§7)

One shared `PanelSplitter` component copying the composer dock's proven pattern: pointer capture drag, arrow keys ±20px / Shift ±100px / Home / End, double-click reset, `localStorage` persistence, `role="separator"` + `aria-valuenow/min/max`, three-dot grip. Handle: 1px divider at rest, 9px hit area, 3px primary band + 3-dot grip on hover/active, 2px focus ring. Conversation floor 360px is a hard clamp (makes the maxima safe at 1280px). Splitters render only where panels are docked side-by-side (≥1101px; ≥901px Operations) — below that, drawers, no splitter in the DOM.

- **YES:** ticket queue (285 / 230–420, `priyo:panel-queue`) and inspector (270 / 230–420, `priyo:panel-inspector`); Knowledge list|reader (340 / 260–520); chat console + IM hub inherit S2's splitters and keys; Operations inspector (380 / 300–560); portal request list (300 / 240–480).
- **NO, with reasons (spec):** views column (breakpoint-defined nav), Customers (detail stacks vertically), S3 form sidebar, S9 kanban (flex columns), S11 Setup grid, S4/S5 dashboards, S8/S10/S12/S17, S16 gate, S19 overlays, composer dock (already resizable — the pattern source).
- Composer dock untouched.

Preserves honoured: the redesign (HEAD `5a880bc`), PR #12 top bar, PR #11 green-dot, all 22 PR #7 UI fixes, SLA delete fix. House rules followed (AGENTS.md: CONTINUE.md first, DESIGN.md before frontend work, tokens via `design-system.css`, WORK_LOG.md current); the user's no-push rule overrode the AGENTS.md push line. Legal-safe boundary held: Priyo's own visual expression throughout — no Zoho assets, colours, type, or labels.

## 3. Verification — final numbers (tester's own runs, not the engineer's claims)

Independent tester, verify clone at identical HEAD `9178cc9` (fetched from the source clone only; chain confirmed, `5a880bc` and `bd201c3e` both ancestors). Full report: `TEST-REPORT-DARK-PANELS.md` in the verify clone (261 lines, 360 screenshots in `qa-shots/`).

| Check | Engineer claim | Tester result |
|---|---|---|
| Root pytest | 770 passed / 13 skipped | **770 passed / 13 skipped** (167 s) ✓ |
| Frontend `npm test` | 381 pass / 0 fail | **381 pass / 0 fail** ✓ |
| `tsc` | clean | **clean** ✓ |
| `npm run build` | clean | **clean** (5.74 s) ✓ |
| `check:design` | 37 tokens + 37 dark | **"Approved design colors synchronized (37 tokens, 37 dark)"** ✓ |

(Note: the engineer's WORK_LOG says "769 passed" in one place; the tester's own run is 770 passed / 13 skipped — the brief's figure is correct.)

**Pixel sweep (both themes × 1440/1280/1024/768/390, 18 screens):** 180 automated entries — 0 load errors, 0 horizontal overflow, **0 near-white backgrounds in dark on all 90 dark entries**. Visually inspected dark gate/queue/detail/Operations/Setup/portal/HQ/widget and light counterparts; top bar is `surface`, never rail-green; Operations fully dark.

**Walkthrough (both themes):** Preferences Dark/Auto apply workspace-wide with no reload; Auto live-updates on OS change both ways; Dark persists across reload (server wins); draft + selection survive theme flips; Setup ↔ Preferences show the same value; Night fully gone from UI/DOM (remaining hits are deletion/migration comments + historical notes); portal/widget follow visitor OS (widget dark measured: bg `#132a1e`, text `#c8dccd`); green dot 8px, dark `rgb(123,215,165)` = `#7bd7a5`, with label; sign-in gate renders dark from first paint.

**Drag tests (all live):** queue/inspector drag, keyboard ±20/±100/Home/End, aria-valuenow, double-click reset clearing the key, persistence across reload and narrow excursion, conversation floor 408px (≥360), Knowledge reader 857px (≥480), portal detail 883px at list max 480, Operations inspector 300 min. No splitters in DOM at 1100px (tickets/knowledge) / 900px (Operations); they return at 1440. Composer dock untouched and working (drag ±exact, ArrowUp/Down ±20, min clamp 160, persists).

**Contrast:** tester independently recomputed all 26 spec pairs — all pass. The §2.3 "7.91:1 on primary" is actually **7.03:1**; 7.91:1 is the widget `#062015`-on-`#5cc394` pair. The engineer already caught and corrected this (WORK_LOG + widget test assert the right pair). Engineer's other stated deviations verified as accurate (`hq.py` Literal change required by StrictModel; Operations hover → subtle-surface).

**Defect list: none.**

Screenshots: `screenshots.py` extended (`python3 screenshots.py light|dark <light|dark>`), **38 light + 38 dark shots** at 1440 and 390 (16 screens + sign-in gate + widget collapsed/open) in the source clone, plus the tester's 360 `qa-shots/` in the verify clone. Engineer inspected every dark shot at both widths: no white cards/menus/flash, no unreadable text; Operations, Setup, portal, widget, and gate all render dark. Light pass confirms light rendering is unchanged by the sweep.

**Not checked:** Postgres/native/Docker steps (no Docker on this VM) — CI is the gate. 200% zoom / Bengali / reduced-motion live; literal dark-Priyo-vs-dark-Zoho side-by-side (no Zoho access in the verify run — though the token/hex audit confirms no Zoho colour/asset/wording was introduced); exhaustive per-control click-through of every screen.

## 4. Observations (not defects) and honest gaps

Tester observations (not defects):
- **O1** — pre-existing preview limitation: one `priyo_preview` cookie flips agent↔customer personas with no in-app way back in the same context (fresh context recovers; the sweep proves it).
- **O2** — two 401s on `/cx/me` at initial load, pre-existing noise.
- **O3** — one transient stale Preferences read at 900ms, not reproduced in two targeted re-runs — settled state correct.

Engineer deviations (all verified accurate by the tester):
- **Bridge change the spec said wasn't needed:** `hq.py`'s Literal would 422 a `'dark'` PUT and `StrictModel(extra='forbid')` rejects unknown fields, so the Literal was updated and `left_panel_light` removed; the client strips legacy keys via `normalizePreferences()`.
- **§9.3 deviations:** Operations `.nav-section a:hover` bg → `subtle-surface`, not `rail` (rail would erase the hover state); inputs → `field-surface`, not `surface`. Desk-rail brand is a bare glyph, so it takes `primary` with no square.
- **Spec figure correction:** the spec's 7.91:1 is `#062015` on `#5cc394`; primary `#5cc394` on surface `#132a1e` is 7.03:1 (still passes 4.5:1). A test initially asserted the wrong pair; the implementation was right.
- **E2E checker updates (not product changes):** token-sync checker now parses the dark block; hex allowlist gains the four dark widget token values (they must live in `widgetTypes.ts`).
- `DARK-SPEC.md` and the other untracked spec docs were left uncommitted (designer's/other agents' files, not the engineer's to commit); `screenshots/before` and `screenshots/after` are pre-existing and untouched. The widget's "Checking live chat availability…" state in the collapsed shot is the preview chat websocket, not a dark issue.

## 5. What remains

1. **Push to dev — needs the user's approval** (standing rule). Suggested: one branch, one PR into `dev`, covering both the redesign (HEAD `5a880bc`) and this round (HEAD `9178cc9`); CI is the gate for Postgres/native steps.
2. S15 follow-up (from the redesign): Priyo public help-centre page (new build later).
3. "Powered by" attribution wording — left as a user decision (footer removed in the redesign).
4. `dev` → `main` merge: only once, at project completion, with explicit user approval. Not done.
