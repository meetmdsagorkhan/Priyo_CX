# Priyo_CX — Dark Theme + Draggable Panels Spec (DARK-SPEC.md)

**Owner:** Senior UI/UX Designer (Apple-level)
**Status:** Spec complete, ready for the engineer. No implementation code in this file.
**Base:** `.zoho-redesign` clone, HEAD `5a880bc` (the redesign in `REDESIGN-SPEC.md`, 20 screens S0–S19).
**Sources:**
- `REDESIGN-SPEC.md` (the redesign this round extends — same screens, same preserves).
- `DESIGN.md` (approved token system — normative; this spec amends it, §2).
- `apps/workspace/src/design-system.css` (37 tokens, light-only today: no dark tokens,
  no `prefers-color-scheme`, no `data-theme`).
- `apps/workspace/src/design-tokens.css` (generated from `DESIGN.md` by
  `scripts/design-tokens.mjs` — the build rejects token drift).
- `apps/workspace/src/PreferencesPanel.tsx`, `hqTypes.ts`, `SetupPersonal.tsx`,
  `TicketDesk.tsx`, `zoho-inc17.css` (the half-built Night system this round absorbs, §3).
- `apps/workspace/src/charts.tsx` (`CHART_COLORS` — all series already map to tokens).
- `~/workspace/custom-skills/ui-ux-audit/SKILL.md` (judge as a user, at 1440/1280/768/390,
  contrast + focus + touch targets, defects with screen/width/steps/evidence).

## The hard boundary (user, 10 Dec 2026 — overrides everything else, unchanged)

Borrow Zoho's **structure and feel**. Never copy Zoho's **visual expression**: not its assets,
exact colour scheme, exact type choices, exact wording/labels, distinctive component styling,
or a pixel-for-pixel replica of any screen. That boundary applies to the dark theme exactly as
it applies to light: **Priyo's dark palette is Priyo's own evergreen dark** — deep green-black
surfaces, bright evergreen accent — never Zoho's navy/grey dark, never Zoho blue, never a
copied dark treatment. The side-by-side test from `REDESIGN-SPEC.md` applies in dark too: a
dark screenshot next to Zoho Desk dark must look clearly like a different product.

## Principles for this round

1. **One theme, two values.** Light and dark are two value sets for the *same 37 tokens*, not
   two design systems. No new tokens, no new colours, no new radii, no new spacing, no new
   type. Every component reads tokens; the theme switch changes token values only.
2. **No second dark system.** The scoped "Night" treatment is deleted, not kept alongside the
   real theme (§3). After this round there is exactly one appearance preference, one stored
   value, one attribute (`data-theme`), one code path.
3. **Tokens or it does not ship.** Any colour that does not come from a token is a dark-mode
   leak. §9 is the sweep that finds them.
4. **Splitters reuse the one proven pattern.** The composer dock's drag-resize (pointer
   events, keyboard resize, `localStorage` persistence) is the reference implementation for
   every new splitter (§6). One shared splitter component, not five bespoke drag handlers.
5. **Collapse and drawers are preserved.** Splitters only exist where two panels sit
   side-by-side at desktop widths. Where a panel is a drawer, there is no splitter (§6, §7).

---

# 1. Dark token values — all 37

Dark is Priyo's evergreen dark: surfaces are deep green-black, the accent is a *brighter*
evergreen (not the light primary — the light primary is too dark to hold white text, see
§2.3). Text levels stay warm-grey-green, never pure white on pure black (pure white
`#ffffff` on near-black causes halation at 14px; `ink` is `#e9f4ec`).

| Token | Light (unchanged) | **Dark** | Role in dark |
|---|---|---|---|
| `rail` | `#063e2d` | **`#04160e`** | Shell / outer edge. Deepest green-black; the 8px evergreen edge stays, darker. |
| `rail-text` | `#bfd9c9` | **`#b7d3c0`** | Text/icons on the rail. 11.62:1 on dark rail. |
| `primary` | `#196e4b` | **`#5cc394`** | Accent: links, primary fills, selected text, chart primary series. 7.03:1 on surface as link text. |
| `primary-hover` | `#125b3c` | **`#6fd0a2`** | Primary hover fill (lighter still — hover *brightens* in dark, the reverse of light). |
| `primary-active` | `#0d472f` | **`#46ab7e`** | Primary pressed fill. |
| `surface` | `#ffffff` | **`#132a1e`** | Panes, cards, menus, dialogs, composer, inputs. One step lighter than canvas. |
| `canvas` | `#f7faf7` | **`#0c1d14`** | App background behind panes; conversation canvas. Darkest content background. |
| `field-surface` | `#fafcf9` | **`#0f241a`** | Input fields. Slightly darker than surface so fields read as inset. |
| `subtle-surface` | `#f0f5ef` | **`#1b3a29`** | Hover fills, table header rows, closed-chat strip, tab wells. |
| `selected` | `#eaf4ed` | **`#1e4030`** | Selected row / selected tab fill. |
| `selected-border` | `#cfe4d6` | **`#2f5c44`** | Selected border. Decorative only — selection is carried by fill + marker + text colour, never by this border alone. |
| `ink` | `#263d2d` | **`#e9f4ec`** | Headings, numerals, primary text. 13.51:1 on surface. |
| `body` | `#3d5545` | **`#c8dccd`** | Body text. 10.58:1 on surface, 12.13:1 on canvas. |
| `muted` | `#617668` | **`#9ab3a0`** | Secondary text, timestamps, counts. 6.77:1 on surface, 7.77:1 on canvas, 5.54:1 on subtle-surface. |
| `border` | `#dce5df` | **`#2b4a39`** | Card/input borders. Decorative 1px rule (1.55:1 on surface — same as light, where it is ~1.2:1). |
| `divider` | `#e4ebe4` | **`#213b2d`** | Hairline dividers between rows/panes. |
| `control-border` | `#7a8d80` | **`#63876f`** | Boundaries that must be identifiable (inputs, buttons). 3.79:1 on surface — passes the 3:1 boundary bar. |
| `focus` | `#16865b` | **`#7bd7a5`** | Focus ring, PR #11 green dot, visibility dot. 8.79:1 on surface, 10.08:1 on canvas. |
| `agent-surface` | `#e7f1ea` | **`#1d3a2b`** | Agent message bubbles. |
| `agent-text` | `#315b40` | **`#d3e8d8`** | Agent bubble text. 9.63:1 on agent-surface. |
| `private-surface` | `#fffae9` | **`#33291a`** | Private-note background (amber, dark). |
| `private-border` | `#eee4c4` | **`#5d4a22`** | Private-note border. |
| `private-text` | `#7f6638` | **`#ecd28a`** | Private-note text. 9.61:1 on private-surface. |
| `cover` | `#e9f0e8` | **`#1b3527`** | Profile cover band, portal hero band (flat, no photo). |
| `success-surface` | `#e5f3e9` | **`#14301f`** | Success fills. |
| `success-text` | `#226947` | **`#7ed3a2`** | Success text. 7.96:1 on success-surface, 8.51:1 on surface. |
| `warning-surface` | `#fcf0e6` | **`#382a13`** | Warning fills. |
| `warning-text` | `#98612c` | **`#eec27a`** | Warning text. 8.37:1 on warning-surface, 9.17:1 on surface. |
| `error-surface` | `#fff0ee` | **`#3d1f1b`** | Error fills. |
| `error-text` | `#ad4036` | **`#f6ada3`** | Error text, danger fills. 8.10:1 on error-surface, 8.29:1 on surface. |
| `info-surface` | `#edf3fb` | **`#17293e`** | Info fills. |
| `info-text` | `#315c89` | **`#a5c8ec`** | Info text. 8.48:1 on info-surface, 8.76:1 on surface. |
| `email-surface` | `#f1edf8` | **`#2b2342`** | Email/lavender fills (also avatar tint 0). |
| `email-text` | `#785e9c` | **`#cdbcf2`** | Lavender text. 8.49:1 on email-surface, 8.76:1 on surface. |
| `avatar-surface` | `#e6e6f1` | **`#262c40`** | Avatar tint (also avatar tint base). |
| `avatar-text` | `#675782` | **`#c6cbe8`** | Avatar text. 8.64:1 on avatar-surface. |
| `scrim` | `rgba(9,28,20,.32)` | **`rgba(0,0,0,.55)`** | Drawer/dialog/Setup-overlay scrim. Deeper in dark — light scrim does not dim a dark UI. |

## Contrast rules (normative — the numbers above were computed, not estimated)

- **Body text (14px) and buttons:** ≥ 4.5:1 in dark, same bar as light (WCAG AA). Every
  text-on-surface pair in the table passes; the weakest is `muted` on `subtle-surface`
  (5.54:1). No text pair in this spec is below 4.5:1.
- **Large text / numerals (24px+, 32px display):** ≥ 3:1. All `ink`/`primary` numerals pass
  by a wide margin.
- **Control and focus boundaries:** ≥ 3:1. `control-border` on surface is 3.79:1; the focus
  ring (`focus` token) is 8.79:1 on surface and ~10:1 on canvas and rail — focus stays
  visible over selection, amber private notes, and errors in dark.
- **Non-text meaning (dots, state colours):** never the sole carrier. Status is always
  dot **+ text** (unchanged from light); the green dot is always paired with bold text
  and/or a count; charts always have a text equivalent.
- **Filled buttons flip text, not fill logic:** in light, a filled primary button is a dark
  fill with white text. In dark it is a *bright* fill with *dark* text — white text on the
  dark primary fails (2.17:1 on `#5cc394`). See §2.3 for the rule that makes this automatic.
- **Never use pure white `#ffffff` or pure black `#000000` for text or fills in dark.**
  The brightest text is `ink` `#e9f4ec`; the darkest fill is `rail` `#04160e`.

## Surface hierarchy in dark (read this before styling any screen)

Dark hierarchy is **lift, not outline**: the canvas is darkest, panes sit one step lighter,
floating surfaces sit lighter still. Borders are quieter than in light because the lift does
the work.

| Layer | Token | Use |
|---|---|---|
| 0 — app background | `canvas` `#0c1d14` | Behind panes; conversation canvas; sign-in page. |
| 1 — panes | `surface` `#132a1e` | Queue, conversation header, inspector, cards, dialogs, composer, menus. |
| 2 — inset / hover | `field-surface` `#0f241a` / `subtle-surface` `#1b3a29` | Inputs (inset, darker), hover fills and table headers (lifted, lighter). |
| 3 — selected | `selected` `#1e4030` | Selected rows/tabs. |
| Floating | `surface` + shadow (§2.4) | Menus, palettes, drawers, dialogs — same fill as panes, separated by shadow, not by a lighter fill. Do not invent a lighter "elevated" token. |

---

# 2. Token plumbing (engineer: how the dark values reach the app)

## 2.1 Single source of truth: `DESIGN.md` + the generator

- Add a `colors_dark:` block to `DESIGN.md` with exactly the 37 dark values from §1
  (same keys, same order as `colors:`). This is a **DESIGN.md amendment**, same as the
  redesign's `typography.display` / `colors.scrim` additions.
- Extend `scripts/design-tokens.mjs` to emit a second block in the generated
  `apps/workspace/src/design-tokens.css`:

```css
html[data-theme="dark"] {
  --cx-color-rail: #04160e;
  /* … all 37 dark values, same variable names … */
  --cx-color-scrim: rgba(0,0,0,.55);
}
```

- The build's drift check must cover the dark block too: a token present in light but
  missing in dark (or vice versa) is a build failure. No token may exist in only one theme.
- **No hand-written dark hex anywhere else.** Component CSS never writes a dark colour
  literal; it reads `var(--cx-color-*)` and the attribute flips the value. A dark value
  written as a literal in a component stylesheet is a defect, same as a light literal
  under the redesign's no-literal-hex rule.

## 2.2 The theme attribute

- The theme lives on the document element: `document.documentElement.dataset.theme`
  is `'dark'` or `'light'`. **Not** `data-hq-appearance`, **not** a class on `body`,
  **not** a per-screen attribute. One attribute, whole app.
- CSS hooks on `html[data-theme="dark"]` only. There is no `html[data-theme="light"]`
  block — light is the `:root` default, exactly as today.
- Set `color-scheme: dark` under `html[data-theme="dark"]` (on `:root`) so native
  controls render dark: scrollbars, form controls, date pickers, `select` dropdowns.
  This also overrides the `color-scheme: light` declared in `styles.css` `:root`
  (Operations shell) — see §9.3.
- The attribute is set **before first paint** where possible (§3.5): a cached value is
  applied synchronously on load, then reconciled with the server value. A white flash
  on load in dark mode is a defect.

## 2.3 Filled-button text must flip automatically

- **The defect this rule prevents:** white text on the dark primary fails contrast
  (2.17:1). Any button that hard-codes `color: white` breaks in dark.
- **The rule:** filled-button text is `var(--cx-color-surface)`, never a literal white.
  In light, `surface` is `#ffffff` — identical rendering. In dark, `surface` is
  `#132a1e` — dark text on the bright fill, 7.91:1 on `primary`, 8.10:1 for danger
  (`#3d1f1b` text on `error-text` fill). This is exactly what `DESIGN.md` already
  specifies (`button-primary.textColor: "{colors.surface}"`, `button-danger.textColor:
  "{colors.surface}"`); the current CSS literal `white` is a deviation to fix, not a
  design change.
- Applies to: `.desk-primary`, `.desk-operations .primary`, `button-danger` /
  `.desk-danger-action` equivalents, `.desk-toast` (see the toast exception below),
  `.hq-badge` (already tokenised:
  `error-text` fill + `surface` text — automatic, 8.29:1 in dark), and any other
  filled control with literal white text (find them in the §9 sweep).
  **Exception — toasts:** a toast is not a filled button; its text is `ink`
  (`#e9f4ec`), not `surface`. Toast fill in dark is `#1e4a32` with `ink` text (8.95:1).
  (`surface` in dark is `#132a1e` — dark text on the dark toast fill would be 1.51:1,
  unreadable. The engineer must use `ink` for toast text, never `surface`.)
- **Secondary buttons** in dark: `surface` fill, `control-border` border, `primary` text
  — automatic via tokens. **Ghost buttons:** transparent fill, `body` text, `subtle-surface`
  hover — automatic. **Disabled buttons:** `subtle-surface` fill + `muted` text (the
  existing rule, dark values) — opacity alone is still not enough, per DESIGN.md.

## 2.4 Shadows, selection, scrollbars, brand mark (theme-dependent literals)

These four have no token today and are literal in CSS. Give them a dark rule in the dark
sheet (or tokenise them — engineer's choice, same visual result):

| Element (light value) | Dark rule |
|---|---|
| Menu/tooltip shadow `0 4px 16px rgba(6,62,45,.12)` | `0 4px 16px rgba(0,0,0,.45)` — green-tinted shadows are invisible on dark. |
| Dialog/drawer shadow `0 16px 44px rgba(6,62,45,.16)` | `0 16px 44px rgba(0,0,0,.55)` |
| Selected-tab shadow `0 1px 3px rgba(32,56,41,.07)` | `0 1px 3px rgba(0,0,0,.35)` |
| Text selection `#cde7d5` bg / `#234d32` text | `#2a5240` bg / `#e9f4ec` text |
| Scrollbar `scrollbar-color: #b1c6b8 transparent` | `#3d5c48 transparent` |
| Top-bar / sign-in brand mark: rail square + white "P" | **Primary square + dark glyph**: background `var(--cx-color-primary)`, glyph `#062015`. A rail-coloured square (`#04160e`) on a dark bar is invisible; a white glyph on the bright primary fails contrast. Same rule for the sign-in wordmark square and the workspace square in the views column. |
| `.desk-views::after` bottom fade `linear-gradient(to bottom, rgba(255,255,255,0), var(--cx-color-surface))` | No change needed — the start stop is transparent and the end stop is already the surface token. Listed here so the engineer does not "fix" it. |

## 2.5 What does NOT change in dark

- Type scale, spacing, radii, layout, breakpoints, responsive disclosure, motion
  durations, reduced-motion behaviour. Dark is a colour change only.
- Icon set, icon sizes, stroke widths. Lucide icons take `currentColor` — automatic.
- Wording, labels, copy. No screen gets new dark-only copy.
- The 8px green dot, the dot+text status language, the queue health strip, the
  "Sample workspace · synthetic data" label — all unchanged in form, recoloured by tokens.

---

# 3. Unify "Night" — absorb the scoped treatment into the real theme

There must be **no second dark system** after this round. Every item below is a deletion
or a rewiring, not an addition. The word "Night" must not survive in any user-facing
string, type, dataset key, CSS selector, or comment that describes current behaviour.

## 3.1 What exists today (verified in code — do not re-litigate, absorb it)

- `PreferencesPanel.tsx`: Appearance choices Light / **Night** / Auto; hint copy "Night
  darkens the top bar and the Headquarters and Team Feeds screens. The rest of the
  workspace stays light."; a "Panels" section with a "Light side panels" checkbox.
- `hqTypes.ts`: `HqPreferences.appearance: 'light' | 'night' | 'auto'`;
  `left_panel_light: boolean`; `resolveAppearance()` returns `'light' | 'night'`;
  `applyPreferences()` sets `documentElement.dataset.hqAppearance`,
  `dataset.hqFont`, `dataset.hqLightPanel`.
- `zoho-inc17.css`: seven rules under `html[data-hq-appearance="night"]` that paint the
  top bar, HQ dashboard, Team Feeds, palette, menus and panel popovers in `rail` /
  `rail-text` (dark green surfaces, light green text).
- `SetupPersonal.tsx`: a "Theme preference" select (System / Light / Dark) stored in the
  workstation record (`/desk/setup/personal/workstation`), with hint "Recorded here;
  the appearance page applies it" — it records a value nothing reads.
- `TopBar.tsx`: on mount, fetches `/hq/preferences` and calls `applyPreferences()`.

## 3.2 The single preference (normative)

- **One preference, one value, one store.** The appearance preference is
  `'light' | 'dark' | 'auto'`, stored in **`/hq/preferences` `appearance`** — the store
  `PreferencesPanel` already uses. That endpoint is the source of truth.
- **SetupPersonal's Theme field reads and writes the same value.** It must not keep its
  own copy in the workstation record. The engineer adds one shared getter/setter pair
  in `hqTypes.ts` (e.g. `getAppearance()` / `setAppearance()` wrapping the
  `/hq/preferences` read/write + `applyPreferences()`), and both `PreferencesPanel` and
  `SetupPersonal` call it. Two UIs, one value, no divergence possible.
- **Labels:** Light / **Dark** / Auto in both places. "Night" is gone. "System" (Setup)
  is renamed **Auto** so both UIs use the same three words.
- **Behaviour:** Light forces light. Dark forces dark. Auto follows the operating system
  (`prefers-color-scheme: dark`) and **live-updates when the OS changes** — no reload,
  no re-login (§3.4).

## 3.3 Exact deletions and changes, file by file

| File | Change |
|---|---|
| `PreferencesPanel.tsx` | Appearance buttons become Light / Dark / Auto (Moon icon stays on Dark). Hint copy becomes: **"Dark applies to the whole workspace, including tickets, chat and the portal."** **Delete the entire "Panels" section** — the "Light side panels" checkbox and its hint go with it. No replacement control: there is no "keep some panels light" option in a real theme. |
| `hqTypes.ts` | `HqPreferences.appearance: 'light' \| 'dark' \| 'auto'`. **Delete `left_panel_light`** from the type, from `DEFAULT_PREFERENCES`, and from anything that sends it (the server ignores unknown fields, but the client must stop sending it). `resolveAppearance()` returns `'light' \| 'dark'` (`'dark'` when preference is `'dark'`, or `'auto'` + OS dark). `applyPreferences()` sets **`document.documentElement.dataset.theme`** to the resolved mode and **stops setting** `dataset.hqAppearance` and `dataset.hqLightPanel`. `dataset.hqFont` is **unchanged** — font size stays as it is (see §3.6). Update the `resolveAppearance` / `applyPreferences` comments: they currently describe the scoped Night treatment; the comments must describe the whole-workspace theme. |
| `zoho-inc17.css` | **Delete all seven `html[data-hq-appearance="night"]` rules** and the header comment's Night-scope paragraph. The rail-green top bar / HQ / Feeds treatment is replaced by the real dark theme (§1–§2): the top bar becomes `surface`, not `rail`. Do not keep any of these rules "just in case" — a surviving rule would paint the top bar rail-green in dark and contradict the theme. The `data-hq-font` rules in the same file stay. |
| `SetupPersonal.tsx` | Theme select options become System→**Auto** / Light / **Dark** (values `'auto' \| 'light' \| 'dark'`). The field reads the shared appearance value on load and writes it through the shared setter on change — it **applies immediately**, it does not record-and-wait. Hint copy becomes: **"Applies immediately across the workspace. You can also change it in Preferences."** Remove the file header comment's "the stored theme value is the record inc-17's appearance page reads" line and the "Recorded here; the appearance page applies it" hint. Stop writing `theme` into the workstation record (the field no longer belongs to workstation defaults; if the bridge still accepts it, the client simply stops sending it). |
| `TopBar.tsx` | The mount effect that fetches `/hq/preferences` and calls `applyPreferences()` stays, now applying the real theme. It additionally registers the OS-change listener (§3.4). No visual change. |
| `main.tsx` (or the app entry) | Apply the **cached** theme synchronously before first render (§3.5). |

## 3.4 Live update on OS change (Auto mode)

- Register **one** `matchMedia('(prefers-color-scheme: dark)')` `change` listener, owned
  by the same module that owns `applyPreferences()` (registered once at app start, not
  per component mount).
- On change: if the stored preference is `'auto'`, re-resolve and re-apply
  `dataset.theme` immediately. If the preference is `'light'` or `'dark'`, the OS change
  is ignored.
- No page reload, no data refetch, no loss of selection/draft/scroll state. The theme
  flip is a token change; the DOM does not re-render.

## 3.5 Persistence and first paint

- **Server is the source of truth:** `/hq/preferences` `appearance`, per agent, as today.
- **Local cache for first paint:** every save also writes the *resolved* mode
  (`'dark'` or `'light'`) to `localStorage` key **`priyo:appearance`**. The app entry
  reads this key synchronously before the first render and sets `dataset.theme` from it,
  so dark-mode users do not get a white flash. (Same pattern family as the existing
  `priyo:composer-height` / `priyo:composer-open` keys.)
- **Reconciliation:** when `TopBar` loads the server preferences, the server value wins.
  If it differs from the cache, apply the server value and overwrite the cache. A stale
  cache corrects itself on the first load after a change made elsewhere.
- **No flash rule:** if neither cache nor server has a value yet (first ever load), the
  default is light and `prefers-color-scheme` is *not* consulted until the user picks
  Auto — the default preference is `'light'`, as today. (Do not silently default new
  users to dark based on OS; Auto is an explicit choice.)

## 3.6 What stays scoped (explicitly NOT unified)

- **Font size** (`data-hq-font`, Compact/Comfortable/Large) stays scoped to the top bar,
  HQ dashboard and Team Feeds, exactly as today. It is a separate preference, not part
  of the theme, and this round does not extend it to the whole workspace. The
  PreferencesPanel "Text size" section and its hint are unchanged.
- **Dashboard scope** (Whole workspace / Only me) and notification-kind preferences are
  untouched.
- **Migration:** any stored `'night'` value (in `/hq/preferences` or the workstation
  record) is treated as `'dark'` on read. Workstation `theme: 'system'` reads as
  `'auto'`, `'dark'` as `'dark'`, `'light'` as `'light'`. The client maps on read; no
  server migration is required for this round. After the first save from either UI, the
  stored value is the new vocabulary.

## 3.7 Theme resolution for surfaces that are not the agent console

The agent console uses the stored preference (§3.2). Three other surfaces share the
*CSS* but resolve the theme differently — specify this now so the engineer does not wire
them to the agent's preference:

| Surface | Theme source | Rule |
|---|---|---|
| Agent console (all of S0–S14, S17–S19) | Stored preference (`/hq/preferences`) | §3.2–§3.5. |
| Customer portal, sign-in / register / recovery gates (S15, S16) | Visitor's OS (`prefers-color-scheme`), live-updating | The portal entry sets `dataset.theme` from `matchMedia` on load and listens for changes. No per-customer stored preference in this round; no theme toggle in the portal in this round. The portal must simply render correctly in dark when the visitor's OS is dark. |
| Public visitor widget (S14, embedded on third-party sites) | Widget config (Setup > Channels > Chat > Messenger/Home: Light / Dark / Follow visitor's system) | "Follow workspace" in the old copy is renamed — the widget never follows the *agent's* workspace theme; it follows the *visitor's* system or its own config. Default: follow visitor's system. The widget's `--widget-*` variables map to the dark tokens under `[data-theme="dark"]` (§5, widget). |

---

# 4. Global dark rules (apply to every screen; do not repeat per screen)

## 4.1 Surfaces, borders, text

- Panes are `surface` on `canvas`; the conversation canvas is `canvas`; the composer,
  cards, tables and dialogs are `surface`. Pane separators are 1px `divider` (unchanged
  geometry, dark value). Card/input borders are 1px `border`; control boundaries that
  must be identifiable are `control-border`.
- Headings `ink`, body text `body`, secondary text `muted` — all ≥ 4.5:1 (§1).
- **Links** are `primary` (`#5cc394`, 7.03:1 on surface). Do not use the light primary
  `#196e4b` as a link colour in dark — it is unreadable on dark surfaces.
- **Placeholder text** is `muted` on `field-surface` (7.25:1). **Disabled text** is
  `muted` on `subtle-surface`.
- **Hover** is `subtle-surface`; **selected** is `selected` + `primary` text (selected
  row text in dark is `#5cc394`-family — the existing selected-row rule already uses
  `primary` for text, which now resolves to the bright value; verify the selected row's
  *name* text, which is `ink` in light, stays `ink` in dark and the *state* text stays
  the semantic token).

## 4.2 Status, dots, avatars, pills

- **PR #11 green dot (8px, `--cx-color-focus`): unchanged size, shape, position,
  `role="img"` + "Unread ticket" label.** In dark the dot is `#7bd7a5` on dark rows —
  brighter and still unmistakably a dot, not a badge. Do **not** add a ring or outline
  to it; do not enlarge it; do not replace it with a count badge. The bold unread row
  text still accompanies it.
- **Dot+text states (`.desk-state`):** dot is `currentColor`; text uses the semantic
  `*-text` tokens on `surface` — Open/Active: `success-text`; Pending/On hold:
  `warning-text`; Closed/Resolved: `muted`; Urgent/Overdue: `error-text`. All 8.2:1 or
  better on surface. Priority keeps its own indicator (dot + label), never red-bold
  text alone.
- **Status pills** (SLA, state, visibility): `*-surface` fill + `*-text` text, same
  construction as light, dark values. The "Published" dot+text badge keeps its 8px dot
  (`focus` token).
- **Avatars (5-tint rotation `.color-0`–`.color-4`):** the rotation is unchanged; each
  tint is a `*-surface` + `*-text` token pair, so tints automatically become dark fills
  with light text (all ≥ 8:1). The tints stay distinguishable in dark (lavender, blue,
  green, amber, red families). **Do not** brighten avatar fills to light pastels in
  dark, and do not add a white ring — the cover/avatar edge is the `surface` token
  where a border is needed (profile avatar's 5px ring becomes `surface`, not white).
- **Channel brand icons** (WhatsApp, email, etc.): authentic brand SVGs keep their brand
  colours; they sit on `subtle-surface` squares as in light, so brand colours stay
  legible on dark. Never invert, recolour, or white-out a brand mark.
- **Tag chips, count pills, due chips:** `subtle-surface` fill + `body`/`muted` text;
  overdue uses `error-text`. The queue health strip's 4px state bar and its
  "Needs attention" `error-text` line are unchanged in form.

## 4.3 Messages, notes, composer

- **Customer bubbles:** `surface` fill, `border` edge, `body` text. **Agent bubbles:**
  `agent-surface` fill, `agent-text` text. Bubble geometry (radii, max 88% / ~72ch,
  mirrored corners) unchanged.
- **Private notes:** `private-surface` fill, `private-border` edge, `private-text` text,
  lock icon in `private-text`. The composer in Private-note mode uses the same amber
  treatment (`.composer-note` background `private-surface`, active mode button
  `private-text` on a darker amber — specify: active private-mode button fill
  `#4a3a1c`, text `#ecd28a`).
- **Timestamps** stay on their own metadata line under bubbles, in `muted`. Day
  separators stay quiet `muted` text with `divider` rules.
- **Delivery-evidence lines** (`message-delivery`): `body` text on transparent; failed
  state `error-text`. Unchanged wording.
- **Composer:** `surface` fill, `border` edge, 12px radius; textarea text `body`,
  placeholder `muted`; mode buttons `muted` text, active `selected` fill + `primary`
  text; footer `divider` top rule; the resize grip follows the composer pattern
  (unchanged) and the grip icon is `muted`.

## 4.4 Charts, sparklines, donuts, meters

`CHART_COLORS` already maps every series to a token, so series colours flip automatically.
What the engineer must still handle explicitly:

- **Chart chrome:** axis labels, gridlines and tick marks use `muted` text and `divider`
  lines. The chart's text equivalent (table/summary) is unchanged.
- **Primary series** is `primary` (`#5cc394` in dark — bright, reads on dark). **Secondary
  series** ("Closed") is `muted` (`#9ab3a0`) with a pattern/marker, never green-only
  distinction (unchanged rule). Other series keep their token mapping
  (`success-text`, `info-text`, `warning-text`, `error-text`, `email-text`,
  `avatar-text`) — all are light text tokens in dark and read on dark surfaces.
- **Donuts** (happiness, traffic): segments use the same series tokens; the track is
  `subtle-surface`; the centre numeral is `ink` (32px/700 display type, tabular figures);
  the centre label is `muted`. A 0% / no-data donut shows "No ratings yet" in text —
  never a hollow ring that implies data.
- **Sparklines** (KPI cards): stroke `primary`, area fill `primary` at 12% opacity via
  `color-mix(in srgb, var(--cx-color-primary) 12%, transparent)`. A flat/no-data
  sparkline shows "—" and "No activity yet", never a fake trend.
- **Bars** (handling time, CSAT distribution): track `subtle-surface`, fill the series
  token. `<meter>` optimum value is `primary`; the meter bar background is
  `subtle-surface`.
- **Zero-data charts:** honest empty state in `muted` text ("No tickets in the last
  30 days"), never a flat dotted zero line. The dotted-zero-line look is a Zoho echo
  and is not reproduced in either theme.
- **Never use pure white or pure black in any chart.** Gridlines, text and fills are all
  tokens.

## 4.5 Overlays, drawers, dialogs, skeletons, empty states

- **Scrim** is `rgba(0,0,0,.55)` in dark (§1). Drawers/dialogs are `surface` with the
  dark dialog shadow (§2.4). Drawer close buttons, Escape, focus containment and return
  focus are unchanged.
- **Setup overlay** is a `surface` panel on the dark scrim; its search field is
  `field-surface`; group cards are `surface` with `border`; the "What's new" sidebar
  card is `surface` (no dark promo card — the redesign's ban on the dark promo stands).
- **Global search palette, notifications panel, preferences popover, app launcher,
  quick-add menu:** `surface` + `border` + dark menu shadow. Selected rows `selected`
  fill. `kbd` chips are `subtle-surface` fill + `muted` text + `border` edge.
- **Skeleton blocks** are `subtle-surface` on `surface`, same layout as the loaded screen,
  no shimmer (unchanged rule). Loading text is `muted`.
- **Empty states** follow the S10 pattern (restrained geometric mark in token colours +
  bold line + grey sub-line + one action). The illustration mark uses token colours, so
  it recolours automatically; verify no illustration uses a hard-coded light fill.
- **Toasts:** background `#1e4a32`, text `ink` (§2.3 exception — never `surface` here). Inline confirmations use the
  semantic `*-surface` / `*-text` pairs.
- **Focus ring everywhere:** 2px `focus` (`#7bd7a5`) + 2px offset. On the rail the ring
  is the `focus` token (not white — white on the near-black rail would also pass, but
  one focus colour everywhere is the rule; `focus` on rail is ~10:1). Focus must remain
  visible over selection, amber notes and errors in dark — spot-check the composer,
  the inspector selects, and the error banner.

---

# 5. Per-screen dark treatment (S0–S19 + widget + portal + sign-in)

Each screen lists only what needs a **different treatment in dark** or an explicit
verification. Everything not listed follows §4 and the tokens automatically. Screens are
in `REDESIGN-SPEC.md` order; the (4) side-by-side verdict for each screen must be
re-run in dark (dark Priyo next to dark Zoho must still read as a different product).

## S0 — Global shell / top bar

- Top bar: `surface` fill, `divider` bottom rule (it is white in light). Module links:
  `muted` rest, active `selected` fill + `primary` text — automatic. Search trigger:
  `field-surface` fill, `control-border` edge, `muted` text + `/` kbd chip. Green filled
  Add: bright `primary` fill + dark `surface` text (§2.3). Bell badge: `error-text` fill
  + `surface` text (8.29:1). Avatar menu entry: avatar tint tokens.
- Brand mark: **primary square + dark glyph** (§2.4). "Priyo **CX**" wordmark: `ink`
  text, "CX" in `muted` (the light rule colours the second word `muted` — automatic).
- The evergreen shell edge (`desk-shell` background `rail` `#04160e`) becomes near-black
  green; the stage keeps its 12px radius on it. The 8px edge is still visibly green-black,
  not pure black.
- Availability "Agent Online" + green dot in the avatar menu: dot is `focus`, text `body`.
- **Verify:** the top bar must not go rail-green in dark. Any surviving Night rule that
  paints it `rail` is a defect (§3.3 deletes those rules).

## S1 — Tickets list (queue)

- Queue: `surface` pane, `divider` row separators. Row hover `subtle-surface`, selected
  `selected` + persistent marker. Customer name `ink` (13px/600), preview `muted`,
  `#number` + channel label + time `muted`.
- **Unread green dot: unchanged** (§4.2) — 8px `focus`, bold name. On a selected row
  (`selected` `#1e4030`) the dot is `#7bd7a5`: clearly visible, no ring needed.
- Status tabs (segmented control): well `subtle-surface`, active tab `surface` fill +
  `ink` text + selected-tab shadow (dark value, §2.4). Queue-local search: `field-surface`.
- Density switch, view dropdown, sort, "More": token controls, automatic.
- Queue health strip at the foot: `surface`, `divider` top rule, state bar in series
  tokens, "Needs attention" in `error-text`, "Sample workspace · synthetic data" in
  `muted`. The strip must not become a light band in dark.
- Table mode: header row `subtle-surface` + `muted` text; rows `divider` separators;
  selected row `selected`.
- Bulk bar: `surface` + `divider` bottom rule; bulk-failure box `error-surface` /
  `error-text`.

## S2 — Ticket workspace (detail)

- Columns: views `surface` | queue `surface` | conversation `canvas` | inspector
  `surface`, 1px `divider` between panes. Conversation canvas is the darkest layer —
  bubbles lift off it.
- Detail header: `surface`, identity `ink`, channel + `#number` `muted`, Resolve primary
  button (bright fill + dark text). Status + SLA pills: semantic pairs (§4.2). SLA rows:
  "On track" `success-text`, "At risk" `warning-text`, "Breached" `error-text`, with
  elapsed/target in `muted`. Unconfigured SLA copy unchanged.
- Conversation: customer bubbles `surface` + `border` edge; agent bubbles
  `agent-surface` / `agent-text`; private notes amber dark (§4.3). Timestamps `muted`
  on their own line. Day separator `muted` + `divider` rules.
- Composer: §4.3. The "Suggest draft" output is labelled "Model output — review before
  sending" with sources — the label styling is `info-surface` / `info-text` in dark.
- Inspector (right): section headings `ink` 14px/600 (12px micro-headings keep 0 tracking
  per the D14 rule); property labels `muted` 13px, values `body` 14px, wrapping;
  "Not set" in `muted`; selects `field-surface` with `control-border`; owner action
  buttons follow the button rules (§2.3). Profile cover is `cover` `#1b3527`; profile
  avatar ring is `surface` (not white — see §4.2). Suggested-article cards: `surface` +
  `border`, "Insert" secondary button.
- Ticket actions More menu, conflict panel (`error-surface` / `error-text` + `surface`
  value cards + `border`), detail dock (Resolution / Time entry / Attachments):
  token surfaces, automatic. The conflict panel's value cards are `surface` on
  `error-surface` — verify the `border` edge is visible there.

## S3 — New-ticket form

- Centred card `surface` + `border`, 12px radius, on `canvas`. Fields `field-surface`
  with `control-border`; labels `body`; required asterisk `error-text`; help text
  `muted`. Two-column grid ≥1101px, stacked below — unchanged.
- Contact sidebar (~300px, ≥1280px): `surface` card; its honest empty state
  ("Choose a contact to see their details here.") in `muted` with a "New contact"
  secondary button. Unsaved-changes guard dialog: `surface` + dark dialog shadow.
- First-entry radios, lookup results, attachment rows: token controls, automatic.

## S4 — HQ dashboard

- KPI cards: `surface` + `border`, 12px radius. Numerals `ink` 32px/700 tabular (the
  `display` type — colour unchanged, it is `ink` in both themes). Labels `muted`
  below the numeral. Delta line: `success-text` / `error-text` / `muted`, literal wording
  ("No change since you opened this page"). Sparklines §4.4.
- Charts §4.4: volume chart Created `primary` vs Closed `muted` area; scope/time-range/
  timezone/last-refresh line in `muted`. Zero-data charts: honest empty state, never a
  flat dotted zero line.
- Work lists: ruled lists, rows link `ink` subject + `muted` meta. Failed sections keep
  their per-section Retry and never blank the dashboard; the error box is
  `error-surface` / `error-text`.
- Dashboard control bar: selects `field-surface`; "Customise dashboard" toggle and
  gallery cards token surfaces; "Added" state `selected` fill + `primary` text.
- Happiness donut §4.4; unrated shows "No ratings yet" in `muted` text.

## S5 — Reports / analytics

- Same KPI/chart language as S4 (§4.4). Reports table: ruled table, header
  `subtle-surface` + `muted`, rows `divider` separators, report names as `primary`
  links (14px). "Never run" in `muted` (a fact, not a shrug). "Create new report"
  primary button (bright fill + dark text); "Export as CSV" secondary.
- CSAT distribution bars §4.4; recent comments with ticket links (`primary`).
- Advanced-analytics unavailable state: plain text in `body`/`muted` on `surface` —
  never a marketing promo, never a dark promo card.
- Date-range filter, per-report Schedule action: token controls, automatic.

## S6 — Knowledge

- Module rail (Dashboard, Articles, Templates, Manage KB, Gallery, Moderation, Recycle
  Bin): same white-column behaviour as ticket views, now `surface`; group labels
  11px uppercase `muted`; selected row `selected` + `primary` text. Recycle Bin pinned
  at the rail bottom, same styling.
- List: status tabs as segmented control (§S1 pattern); columns Views/Comments/Likes/
  Dislikes/Last modified right-aligned tabular numerals in `body`; row title bold
  14px `ink`, author/date `muted`. Footer "Total records 1–3 of 3" in `muted`.
- Article view: tabs Article/Comments/Attachments/Insights/Feedback/History (token tab
  styling); "Published" dot+text badge (§4.2); "Was this article helpful?" thumbs with
  `subtle-surface` buttons; version/author/counts in `muted`.
- Reader: `body` text 14px/1.9, max 72ch, on `surface`; headings `ink`; code/pre blocks
  `field-surface` with `border`. Visibility "Agents" label `body`.
- Editor: title field, rich-text toolbar (buttons `muted`, active `selected` +
  `primary`), SEO fields, attachment row, Publish dropdown (primary button rules).
- KB dashboard cards, keyword stats, views chart, "Articles to revisit": §4.4 + S4
  language. Counts update immediately (unchanged rule).
- Gallery (Recent/Favourites/Folders, List/Grid): file rows/cards `surface` + `border`;
  empty "No files yet" per the S10 pattern.
- **Knowledge list/reader splitter:** §7 (340px default).

## S7 — Customers / Contacts (and Accounts)

- Directory: header "Customers" `ink` 24px; search `field-surface`; Contact/Account
  segmented control (§S1 pattern); table header `subtle-surface` + `muted`; rows
  `divider` separators; name bold 14px `ink`, email `muted`, Account column + relative
  time `muted`; A–Z jump list 12px `muted` letters, `primary` when active.
- Avatars: 5-tint rotation (§4.2) — the light red/blue/pink trio is still avoided; the
  dark tints are the token pairs.
- Detail (profile below the list in the same scroll region — no side-by-side panels,
  no splitter, §7): cover `cover` token, avatar ring `surface`, name `ink`, stats strip
  (All/Open/Overdue/Happiness/Traffic/Handling time) as `surface` cells with `ink`
  numerals + `muted` labels; tabs Overview/History/Activities/Tickets (token tabs);
  side panel fields with "Add"/"Edit" `primary` links; Followers tab.
- Forms (New/Edit customer): shared field system (§S3). VIP flag, internal handling
  notes (staff-only label `muted`), delete confirmation `error-surface` / `error-text`.

## S8 — Community

- List: same grammar as S1/S6 — header, filters, rows with right-aligned
  Views/Comments/Likes tabular numerals; title link `primary` 14px bold; author/date
  `muted`. "Category: Not set" in `muted` (never null).
- Topic detail: status dropdown ("Status: Not set"), "Add reply" primary button, tabs
  Question/Replies/Insights, share icons (brand SVGs on `subtle-surface` squares),
  linked-ticket chip (bordered chip, `primary` text + state dot), attachment row.
- New-topic form: §S3 field system; SEO section; "Pin this topic" / "Follow" /
  "Notify by email" checkboxes with `accent-color: primary` (automatic — the accent
  token flips to the bright value in dark; verify the checkbox checkmark stays visible
  on the bright fill: the native checkmark is dark-on-bright in dark mode via
  `color-scheme: dark`, §2.2).
- Moderation queue reuses the KB moderation pattern (same dark treatment as S6).

## S9 — Activities (Tasks / Calls / Events) + Agent/Team Queue, Tags, Scheduled Replies

- List: ruled rows, 18px Lucide icon in a `subtle-surface` square (never a blue circle),
  bold 14px title `ink`, sub-line `muted`, priority indicator (§4.2), status dropdown
  (dot+text, "Not started"), comment count icon `muted`, owner avatar (§4.2).
- Empty states are designed (§4.5): "No activities yet" bold `ink` + sub-line `muted` +
  "Add your first task" primary action — never a bare "No Activities available" in
  800px of dark void. The void is `canvas` in dark; the empty-state card is `surface`.
- Add-task form (§S3); task peek panel: "Mark as complete" primary button, timer
  `00:00:00` tabular `ink` with literal "Time logged" label `muted`, side panel
  property rows (§S2 inspector language), tabs Comments/History/Attachments.
- Agent queue kanban: columns Overdue / Due in 1 hour / Due in 6 hours or more / No due
  date — column headers `muted` 12px/600 with counts; cards `surface` + `border`,
  12px radius, ticket number + subject + state dot+text + channel icon + thread count.
  No splitter (§7 — columns flex).
- Team queue, Tags (rows with "0 tickets" in `muted`, Star/Filter/Edit), Scheduled
  replies ("Scheduled sending is off" in `muted` + "Set up scheduled replies" primary):
  token surfaces, automatic.

## S10 — Contracts

- List: shared toolbar language; rows contract name bold 14px link `primary`, account/
  number/plan/dates `body`/`muted`, expiry status dot+text (Active `success-text`,
  Expiring soon `warning-text`, Expired `error-text`). Header count always real
  ("0 contracts").
- Empty state: the S10 pattern — Priyo's geometric document mark in token colours on
  `surface`, bold "No contracts yet", grey sub-line, "New contract" primary action.
- New-contract form (§S3); lookups match existing records first; date pickers accept
  typed dates in the displayed format (native date inputs render dark via
  `color-scheme: dark` — verify the calendar popup is dark, not a white native popup).
- Detail: header + tabs Overview/Tickets/Activity; renewal action; expiry notification
  settings inline. Token surfaces, automatic.

## S11 — Setup / admin

- Overlay: `surface` panel on dark scrim (§4.5); "Setup" title Headline 24px/650 `ink`;
  centred search `field-surface` ("Search setup"); close X returns to the module.
  The top bar stays visible behind the overlay's close path (unchanged).
- Grid: 3 columns at 1440px (4 at 1920px, 2 at 1280px, 1 at 768px); group cards
  `surface` + `border`; group headings 14px/600 sentence case `ink`; Lucide icons in
  `subtle-surface` squares; item links 14px `body` rows with 13px `muted` hints.
  **No faint line-doodle wallpaper** (the redesign ban stands in both themes).
- "What's new" sidebar: plain `surface` card with dated update lines in `body`/`muted`
  — no dark promo card, no marketing numbers.
- Key pages reuse the shared list/form/table language (§S1/S3/S5): Active/Inactive tabs
  (segmented), toggles (track `subtle-surface`, thumb `surface`, on-state `primary` —
  verify the on-state thumb/track contrast: track `primary` `#5cc394` with `surface`
  `#132a1e` thumb is 7.03:1), SLA tiers Standard/Priority/Premium with
  first-response/resolution targets in tabular numerals, layout editor (click adds a
  field — drag optional; field-type chips `subtle-surface`), field-permission grid,
  audit-log table. **All Setup pages are token surfaces — the Setup overlay must never
  render a light page inside a dark app.**
- APIs page: daily API-credit usage chart §4.4; Assistant page demo cards labelled as
  examples (never as live features) — the example label is `info-surface` / `info-text`.

## S12 — Marketplace & integrations

- Header "Marketplace" + search + category chips (13px labels, `selected` fill +
  `primary` text when active). Cards: `surface` + `border`, name 14px/600 `ink`,
  description 13px `muted`, category tag `subtle-surface`, action buttons per §2.3
  (Install primary, Buy secondary, Activate secondary, Visit site ghost).
- Installed cards: "Installed" `success-text` + "Configure" + "Remove" (never a second
  Install). "Built by Priyo" tag: `selected` fill + `primary` text. Third-party cards:
  vendor name + "Third party" tag in `muted`.
- Install confirmation dialog: `surface` + dark dialog shadow; what it will access in
  `body`, who pays in `warning-text` when paid.
- **No Featured / Editor's pick merchandising** (the redesign delta stands in dark).
  Alphabetical order, "Installed" first — unchanged.

## S13 — Social / IM hub

- Not-configured card: centred `surface` card on `canvas`, Headline + one `body` line +
  one primary action + "How it works" link (`primary`). No channel-logo wall, no fake
  conversation count. The left views column stays.
- Configured: brands list with per-brand status dot+text (Connected `success-text`,
  Needs attention `warning-text`, Disconnected `error-text`); brand detail: linked
  accounts, keyword capture rules, posts to reply to, "Convert to ticket" (one click,
  primary button). Social posts render as ticket-queue rows (§S1 dark treatment) with
  the authentic brand icon (§4.2).
- IM hub (configured): the ticket workspace in another channel — same four-part shape,
  same tokens, same composer, **same splitters as S2** (§7). Channel switching is the
  Channels group in the views column (unchanged).

## S14 — Live-chat operator console + visitor widget

- **Console:** the four-part shape with the same column widths, tokens and splitters as
  S2 (§7 — it reuses the desk queue/conversation/inspector, so the splitters are
  inherited, not re-implemented). Queues My chats / Department chats / Feedback /
  Operators with real counts; operator list with real availability (one source of truth).
- **Chat list rows:** visitor name, chat number, date, state; unread chats carry the
  PR #11 green dot (§4.2).
- **Conversation:** visitor bubbles `surface` left, agent bubbles `agent-surface` right
  — **the same bubbles as tickets** (never pale-blue agent bubbles). Timestamps on
  their own metadata line under each bubble. Delivery/read state is literal ("Sent",
  "Delivered"/"Read" only with provider evidence) — checkmarks never imply read.
  Session-event centre divider `muted` text + `divider` rules.
- **Closed-chat strip:** neutral `subtle-surface` (`#1b3a29`) + `muted` text — "Chat
  completed · Ended by … · Show details". Never a green-outlined banner (the redesign
  ban stands in dark).
- **"Create ticket" button** (chat → ticket, one click): visible primary button in the
  chat header and closed-chat view — bright fill + dark text (§2.3). It must stay
  prominent in dark; do not let it sink into the header.
- **Operator status menu** (Available / Busy / Break) in the avatar menu: same
  availability everywhere (one source of truth).
- **Canned replies "/" picker:** `surface` menu + dark menu shadow; Public/Internal
  scope labels; Priyo's own reply set.
- **Routing & triggers:** departments, routing types, triggers — token forms/tables,
  automatic. Trigger ticket action ("create a ticket from a missed invite") is a
  secondary button.
- **Widget settings (Setup > Channels > Chat):** token forms; launcher style
  round-button-or-bar (Priyo names); launcher colour defaults to `primary` and is
  customisable within tokens — in dark the default launcher is the bright `primary`
  with a dark glyph; the colour picker must not offer a dark-on-dark combination that
  fails 4.5:1 (validate the chosen launcher colours against the widget background at
  save time and refuse a failing pair with the reason shown).
- **Visitor widget (public) — dark treatment:** the widget's own theme follows §3.7
  (visitor's system or its config, never the agent's theme). Its variables map to the
  dark tokens under `[data-theme="dark"]`:
  - `--widget-background` → `surface` `#132a1e`; `--widget-text` → `body` `#c8dccd`;
  - `--widget-accent` → `primary` `#5cc394`; `--widget-on-accent` → `#062015`
    (dark text on the bright accent — the visitor bubble and launcher button both use
    this pair, 7.91:1);
  - panel header: accent fill + on-accent text; nav tabs: `divider` bottom rule,
    active tab accent border + bold text; message input `field-surface`-equivalent
    (widget background) with a `control-border`-equivalent edge;
  - visitor messages: accent fill + on-accent text, bottom-right radius 4px;
    agent messages: `color-mix(text 7%, background)` fill — works in dark unchanged;
  - greeting card: widget background + `border`-equivalent edge + dark shadow;
    unread badge: on-accent fill + accent text + 2px accent border (inverted from
    light — verify it reads on the dark launcher);
  - offline state: "We're not available right now. Leave a message and we'll get back
    to you." in `body`/`muted`. **No "Powered by" / "Driven by" footer** (unchanged).
  - Home/Conversation tabs, "Type your message…" input, Send, minimise/close: token
    controls, automatic. The widget must never render a white panel inside a dark
    host page, and never a dark panel inside a light host page — it follows its own
    resolved theme, not the host page's.
- **Answer Hub / FAQs in the widget:** same KB + FAQ store as the portal (one store);
  article rows `divider` separators, titles `body`.
- **Not-enabled state:** "Live chat is not enabled" + "Enable live chat" + the
  credentials-ownership note — `surface` card on `canvas`, automatic.

## S15 — Customer portal (public site)

> Scope note (carried from REDESIGN-SPEC.md): the public-site elements — header search,
> hero, two-tile entry, escalation band, footer, public KB browsing, community-in-portal —
> describe a page that does not exist in this codebase and are **OUT OF SCOPE** for the
> redesign. They are out of scope for this round's *build* too, but the dark treatment
> below is the design to build them from when the page is built. What dark **must**
> cover now: the signed-in request list/detail, sign-in/register/recovery, and the S14
> widget (which floats on the portal).

- **Portal theme source:** visitor's OS (§3.7). The portal entry sets `dataset.theme`
  from `matchMedia` and listens for changes. No stored per-customer preference, no
  toggle, in this round.
- **Signed-in request list/detail (exists now):** portal rail follows the `rail` /
  `rail-text` dark tokens (same as the agent shell rail). Request rows: ruled rows on
  `surface`, number + subject `ink`/`body`, state dot+text, last update `muted`, unread
  green dot (§4.2). Selected request `selected` fill. Request detail: same bubbles as
  the agent conversation (white customer / pale-green agent in light → `surface` /
  `agent-surface` in dark), public reply composer (explicit "Public reply" mode,
  `surface` + `border`), file downloads (byte-identical, membership re-checked).
  **Only public articles and the customer's own tickets** (the personal-read boundary
  stands in both themes). No staff-only fields, no internal notes, no SLA internals —
  verify none of these leak as light-on-dark unreadable text either; they must not
  render at all.
- **Request-list/detail splitter:** §7 (300px default).
- **Sign-in / register / recovery (portal variant of S16):** same centred card as S16
  with portal wording ("Sign in to see your requests"); shared field system (§S3).
- **Future public help-centre page (design now, build later):** header `surface` +
  `divider` rule, brand mark per §2.4, centred search 40px `field-surface` +
  `primary` search button (bright fill + dark text — **never** an orange button);
  hero is a flat `cover`-token band (`#1b3527`) with a Headline in `ink`: "How can we
  help?"; tiles `surface` + `border`, Lucide icons in `subtle-surface` squares, active
  tile `selected` fill + `primary` title; escalation band `subtle-surface` with a
  `primary` pill button "Submit a request"; footer `surface` with a `divider` top rule
  ("Priyo" + "Support by Priyo") — **no** black footer, **no** "Powered by Zoho Desk",
  **no** orange back-to-top (back-to-top, if kept, is a `primary` circular button).
  Knowledge in the portal: published categories/articles visible; a category with no
  public articles is hidden, not shown empty. The widget floats bottom-right (§S14).

## S16 — Sign-in gate

- Full-page `canvas`; centred content; wordmark "P Priyo **CX**" — brand square per
  §2.4 (primary square + dark glyph), wordmark text `ink` / `muted`. Headline
  "Your team's support desk." `ink` 32px/650; supporting line `muted`; primary button
  "Open sample workspace" (preview) / "Sign in to Priyo CX" (production) per §2.3.
  Loading state "Checking your support session…" with spinner in `muted`; inline
  `desk-error` (`error-surface` / `error-text`) on failure. Preview label ("Local
  preview · synthetic customers and conversations") in `muted` on `canvas` (7.77:1).
- **No white flash:** the gate renders on `canvas` from the first paint — the cached
  theme (§3.5) must be applied before the gate mounts.

## S17 — Team Feeds

- Composer first ("Share an update with your team…") on `surface`; rich text + emoji
  buttons `muted`; "Share post" primary (§2.3) / "Cancel" secondary. Filter ("All
  posts"), "Create filter", search box: token controls. Posts: author avatar (§4.2) +
  name `ink`, relative time `muted`, body 14px/1.7 `body`, reactions/comments `muted`,
  "Follow" per post (`primary` link). Empty state "No posts yet" + "Start a
  conversation" per §4.5. Posting feedback (saving state, posted confirmation, explicit
  error) is unchanged in form — the confirmation is the semantic success pair.
- **Note:** Team Feeds was inside the old Night scope (rail-green in Night). In the real
  theme it is a normal `surface`-on-`canvas` screen. Any surviving Night styling on
  Feeds is a defect.

## S18 — Operations (Incidents, Approvals, Forms, Guides, Reviews, Shifts) + Action items

- **This is the one module not on tokens.** `styles.css` (the Operations shell:
  `.app-shell`, `.sidebar`, `.topbar`, `.queue`, `.inspector`, badges, forms) uses
  literal hex everywhere and declares `:root { color-scheme: light }`. Dark for
  Operations is therefore a **tokenisation task, not a free win** — see §9.3 for the
  literal→token mapping the engineer must apply. Until that mapping lands, Operations
  renders light inside a dark app, which is a defect, not a known gap.
- Once tokenised, Operations follows the same language as everywhere else: module
  heading "Support operations" `ink` + sub-line `muted`; nav (Incidents, Approvals,
  Forms, Guides, Quality reviews, Coverage, SLA policies, Routing rules, Macros,
  Automation, Community Q&A, Action items) as token links with `selected` + `primary`
  active state; tables 44px rows, sortable headers (`subtle-surface` + `muted`),
  tabular numerals; detail with linked case context and return link (`primary`).
  Action items show the real notification count in the top bar (badge, §S0) and in the
  nav label. The decorative team-note stays gone.
- **Badges** (`.badge-*` in `styles.css`): each literal pastel fill + dark text pair
  maps to a semantic dark pair — Investigating/Pending/Major → `warning-surface` /
  `warning-text`; Monitoring/Published/Approved/Resolved/Submitted →
  `success-surface` / `success-text`; Critical/Rejected/Escalate → `error-surface` /
  `error-text`; Minor/Draft/Completed/Archived → `subtle-surface` / `muted`;
  Identified/Continue/On shift → `info-surface` / `info-text`; Upcoming →
  `email-surface` / `email-text`. Same text, dark pairs.
- **Queue/inspector splitter:** §7 (inspector default 380px).
- **No new visual language for Operations** — the same tokens, type, tables and forms
  as everywhere else (DESIGN.md's "avoid inherited standalone dashboard styling" rule
  holds in dark too).

## S19 — Shared surfaces (global search, quick add, notifications, preferences, app launcher)

- **Global search palette:** §4.5. Scope tabs (Tickets / Customers / Articles /
  Everything) as token tabs; results grouped by type with the list row language;
  keyboard navigation, Esc closes, `/` reopens. Recent searches per-user. The palette
  must not render a light card over a dark app.
- **Quick add menu:** `surface` + dark menu shadow; rows label `body` + hint `muted` +
  kbd chip (§4.5). Shortcuts unchanged (T/K/Q/A/C/R/D/F/L/P/E/W).
- **Notifications panel:** tabs All / Mentions / Email failures; "Mark all as read";
  rows real text `body` + relative time `muted` + unread dot (§4.2); read rows at
  reduced emphasis (opacity rule unchanged — verify read rows stay legible in dark:
  read-row text must not drop below 4.5:1 after the opacity; if it does, use `muted`
  text instead of opacity for read rows in dark).
- **Preferences (avatar menu → Preferences):** §3.3 — Appearance Light/Dark/Auto, font
  size (unchanged scope), ticket defaults, detail view, accessibility, employee
  self-service. **No theme colour choices** (the one-theme rule stands in dark).
  The panel itself is `surface` + dark shadow.
- **App launcher (module grid):** Priyo modules only, Lucide icons, `surface` cards +
  `border`, hover `selected`. Never the Zoho catalogue.
- **Account menu (avatar):** name + role, availability toggle (one source of truth),
  Preferences, Setup, Administration, Support widget, Source and notices. No
  trial-expiry marketing, no "Refer and Earn", no "Rate Your Experience".

---

# 6. Splitter design (shared — one component, every site)

## 6.1 The shared component

- Build **one** splitter component (e.g. `PanelSplitter.tsx`) and **one** CSS class set
  (`.cx-splitter`), used at every site in §7. Do not build five bespoke drag handlers.
  The composer dock's resize (`TicketDesk.tsx` `startComposerResize` /
  `composerResizeKeys`) is the reference implementation for the interaction model:
  pointer events on the handle, keyboard on the focused handle, persisted value in
  `localStorage`. The composer itself is **not** rebuilt as a splitter — it is
  horizontal and height-based, and it stays as it is.
- The splitter sits **between** two panels in the flex row. It is not an overlay and it
  does not cover content. The panels it separates keep their own scroll regions; the
  splitter never scrolls with panel content.

## 6.2 Handle appearance

| State | Appearance |
|---|---|
| Resting | A 1px `divider` line between the panels. The handle's hit area is **9px wide** centred on that line (so it is grabbable), but only the 1px line is visible. Cursor `col-resize` on the hit area. |
| Hover | The line becomes a **3px band in `primary` at 40% opacity**, and a centred grip appears: three 3px dots stacked vertically, `muted` colour, inside a 20px-tall zone at the handle's vertical centre. Cursor `col-resize`. |
| Active / dragging | 3px solid `primary` band; grip dots in `primary`. The panels resize live (no ghost, no placeholder). |
| Keyboard focus (`:focus-visible`) | 2px `focus` ring with 2px offset around the 9px hit area (the ring is visible against both adjacent panels — `focus` is 8.79:1 on `surface`). |
| Touch | Splitters exist only at desktop widths (≥1101px, §6.5), so the primary input is mouse/keyboard. The 9px hit width is still the minimum — never a 1px-only grab target. |

- The handle is **not** a visible chrome bar, not a 30px icon strip, not a Zoho-style
  divider. At rest it is indistinguishable from the existing 1px pane divider — the
  affordance appears on hover/focus, the way the composer's resize grip appears only
  when the composer is open. This is deliberate: the redesign's "nothing extra or
  unwanted" bar applies to chrome as well as content.
- Reduced motion: no width transition during drag. A `splitter-dragging` class on the
  desk root disables the `transition: width 200ms ease-out` that `ui-redesign.css`
  puts on `.desk-views`, so a drag never lags behind the pointer. (That transition
  stays for the sidebar collapse toggle — it is only suspended while dragging.)

## 6.3 Behaviour

- **Drag:** pointer down on the handle starts the drag; `pointermove` resizes live;
  `pointerup` ends it and persists. Pointer capture on the handle so the drag survives
  leaving the handle. While dragging, text selection is suppressed on the desk root
  (`user-select: none` on the dragging class) and the cursor stays `col-resize` across
  the whole desk.
- **Clamping:** each panel has a min and a max (§7). The drag clamps at both ends.
  Additionally, the **conversation pane never goes below 360px** (DESIGN.md minimum
  reading width). A drag that would shrink the conversation below 360px stops at 360px
  — the dragged panel simply stops growing. This is the joint constraint that makes the
  two maxima safe at 1280px: queue max 420 + inspector max 420 + views 210 + rail 60 =
  1110, leaving 170px at 1280px — the 360px conversation floor clamps the drag before
  that happens. The engineer must implement the conversation floor, not just the panel
  min/max.
- **Double-click the handle** resets that panel to its default width (§7) and persists
  the reset (clears the stored value). This is the discoverable reset — no separate
  "Reset panel widths" control is added in this round.
- **Collapse is preserved and independent:** the inspector close button (⌘I / toggle)
  still closes the inspector; while closed, its splitter is not rendered. Reopening
  restores the stored width. The views-column collapse (rail toggle →
  `desk-sidebar-hidden` → 64px icon rail) is unchanged and has no splitter (§7).
  The composer collapse/expand is unchanged.
- **No inline width until the first drag:** the default width at any viewport is whatever
  the existing breakpoint CSS gives (§7 defaults). The splitter only writes an inline
  `width` style (and a stored value) once the user drags. A stored value is applied as
  an inline style on load, clamped to the current min/max.
- **Invalid stored values** (non-numeric, outside min/max after clamping, or from a
  narrower viewport) are clamped, not discarded silently — clamping keeps the user's
  intent (wide stays wide) while keeping the layout valid.

## 6.4 Keyboard

- The handle is focusable (`tabIndex={0}`) with `role="separator"`,
  `aria-orientation="vertical"`, an `aria-label` naming the panel it resizes
  ("Resize ticket list", "Resize details panel", "Resize article list", "Resize record
  details", "Resize request list"), `aria-valuenow` (current px),
  `aria-valuemin` / `aria-valuemax`, and `aria-controls` pointing at the panel's id.
- **ArrowLeft / ArrowRight:** ±20px (mirrors the composer's 20px step).
  **Shift + ArrowLeft / ArrowRight:** ±100px. **Home:** minimum width. **End:** maximum
  width. Every keypress persists immediately (same as the pointer drag's `pointerup`).
- The handle is reachable in normal Tab order (it sits between the two panels in DOM
  order) and never traps focus. The keyboard resize must not move focus or scroll the
  panels.

## 6.5 Breakpoints — splitters only where panels sit side-by-side

- **Splitters render only at desktop widths where both adjacent panels are docked
  side-by-side.** In this codebase that is **≥1101px** for the ticket workspace,
  knowledge, chat console and portal, and **≥901px** for Operations (whose inspector
  becomes a fixed drawer at ≤900px per `styles.css`).
- **Below the threshold the panels are drawers and the splitters do not exist:** no
  splitter element in the DOM, no keyboard target, no stored-width application. The
  existing drawer behaviour (Views drawer ≤1100px, inspector drawer ≤1100px, single
  working view ≤760px) is unchanged. A stored width is kept in `localStorage` and
  re-applied when the viewport returns to desktop — it is not deleted on resize.
- The splitter's rendering is gated on the **same docked condition as the panel it
  separates** (the engineer must not invent a second breakpoint check — reuse the
  condition that decides docked-vs-drawer for that panel).

## 6.6 Persistence

- One `localStorage` key per splitter, same pattern family as the composer's
  `priyo:composer-height` (per user, per browser, no server sync in this round):

| Splitter | Key |
|---|---|
| Ticket queue (S2) | `priyo:panel-queue` |
| Ticket inspector (S2) | `priyo:panel-inspector` |
| Knowledge list (S6) | `priyo:panel-knowledge` |
| Operations inspector (S18) | `priyo:panel-ops-inspector` |
| Portal request list (S15) | `priyo:panel-portal` |

- Value: integer px. Read on mount with the same defensive pattern as the composer
  (`Number(...)`, `Number.isFinite`, clamp to min/max, fall back to CSS default).
  Written on drag end, on every keyboard step, and on double-click reset (reset
  *removes* the key). `try/catch` around every access (private-mode storage can throw).
- Widths are per browser, not per agent account — the same as the composer height today.
  Server sync of panel widths is explicitly out of scope for this round.

---

# 7. Splitter decisions per surface (normative)

Defaults are the **current CSS widths at the current breakpoint** (§6.3: no inline width
until the first drag). The "default" column below is the value a double-click reset
restores, and the value the engineer uses as the fallback when no stored value exists.

| Surface | Splitter? | Panels | Default | Min | Max | Key |
|---|---|---|---|---|---|---|
| **S2 ticket workspace — queue** | **YES** | queue \| conversation | 285px (280 CSS; 310 ≥1600px) | 230px (= current `min-width`) | 420px | `priyo:panel-queue` |
| **S2 ticket workspace — inspector** | **YES** | conversation \| inspector | 270px (260 CSS; 285 ≥1600px) | 230px | 420px | `priyo:panel-inspector` |
| **S6 Knowledge** | **YES** | article list \| reader | 340px (current `.knowledge-list` width) | 260px | 520px | `priyo:panel-knowledge` |
| **S14 chat console** | **YES — inherited** | chat list \| conversation \| visitor inspector | Same as S2 (285 / 270) | Same as S2 | Same as S2 | Same keys as S2 (`priyo:panel-queue` / `priyo:panel-inspector`) — the console reuses the desk queue/conversation/inspector, so it shares the widths and the stored values. No separate keys, no separate component instance to maintain. |
| **S13 IM hub** | **YES — inherited** | Same desk columns as S2 | Same as S2 | Same as S2 | Same as S2 | Same keys as S2. IMHub renders in place of the ticket queue inside the same desk layout. |
| **S18 Operations** | **YES** | record queue \| inspector | 380px (current `.inspector` width in `styles.css`; 410 ≥1500px, 340 ≤1200px) | 300px | 560px | `priyo:panel-ops-inspector` |
| **S15 portal (signed-in)** | **YES** | request list \| request detail | 300px (current `.portal-layout` grid column) | 240px | 480px | `priyo:panel-portal` |
| Views column (`desk-views`) | **NO** | — | 190–210px by breakpoint (170 ≤1250px, 155 ≤900px) | — | — | — |
| S7 Customers | **NO** | — | — | — | — | — |
| S3 New ticket | **NO** | — | — | — | — | — |
| S9 Activities kanban | **NO** | — | — | — | — | — |
| S11 Setup overlay | **NO** | — | — | — | — | — |
| S4/S5 dashboards & reports | **NO** | — | — | — | — | — |
| S8 Community, S10 Contracts, S12 Marketplace, S17 Team Feeds | **NO** | — | — | — | — | — |
| S16 sign-in gate | **NO** | — | — | — | — | — |
| S19 overlays (search palette, notifications, preferences, launcher, quick add) | **NO** | — | — | — | — | — |
| Composer dock | **NO — already resizable** | — | 160px min / 55% max (unchanged) | — | — | `priyo:composer-height` (unchanged) |

## Why each NO

- **Views column:** navigation, not content. Its widths are breakpoint-defined
  (190/210/170/155px) and its content is fixed-length labels; resizing it adds no
  value and would fight the breakpoint rules. Collapse is via the existing rail toggle
  (→ 64px icon rail), which stays.
- **S7 Customers:** the directory table and the profile detail stack vertically — the
  profile renders below the list in the same scroll region. There are no side-by-side
  panels to split.
- **S3 New ticket:** single-use form; the 300px contact sidebar (≥1280px) is short,
  informational content that drops below the form at narrower widths. Resizing it does
  not help complete the form.
- **S9 kanban:** board columns flex to fill the available width; there are no fixed
  panels. Column widths are content-driven by design.
- **S11 Setup:** a card grid plus a "What's new" sidebar that sits below the grid at
  narrower widths. Not a side-by-side panel pair.
- **S4/S5:** KPI/chart grids. No fixed side panels.
- **S8/S10/S12/S17:** list/detail patterns where the detail is a separate view (or a
  stacked section), not a docked side panel.
- **S16:** a single centred card. Nothing to split.
- **S19:** overlays/popovers. Resizing a popover is not a panel operation.
- **Composer dock:** already resizable with the pattern the new splitters copy. Do not
  rebuild it; do not change its 160px min / 55% max / keyboard behaviour.

## Reader minimums the engineer must enforce

- Knowledge reader: never below **480px** wide (the 65–75ch reading measure). A drag
  that would shrink the reader below 480px stops — the list stops growing.
- Ticket conversation: never below **360px** (§6.3 joint constraint).
- Operations record queue (`.queue` is `flex: 1`): never below **480px** — the table
  needs it. A drag that would shrink the queue below 480px stops the inspector growing.
- Portal request detail: never below **480px**.

---

# 8. Preserves — nothing in this round may regress them

1. **The redesign (HEAD `5a880bc`)** and everything in `REDESIGN-SPEC.md`: the 20-screen
   structure, the token system, the side-by-side verdicts, the "Deliberately avoided"
   lists. Dark is a recolour of the redesign, not a redesign of the redesign.
2. **PR #12 top bar** (`TopBar.tsx`, `ui-topnav.css`): labelled module links, 168px
   search trigger, Add, bell with real count, module grid, avatar as the single
   account entry, "More" menu, collapse rules (secondary icon-only ≤1440px, all
   icon-only ≤1100px, search icon-only ≤1100px). The bar is never hidden and never navy
   — and in dark it is `surface`, never `rail` (§5 S0).
3. **PR #11 green dot** (`.inc16-unread-dot`, 8px, `--cx-color-focus`): size, position,
   `role="img"` + "Unread ticket" label, bold row text. Dark only changes its colour
   value (via the token). Never a count badge alone, never Zoho's green-outline pill.
4. **All 22 PR #7 UI fixes** (see `docs/UI-REDESIGN-PLACEMENT.md`): conversation-first
   layout, collapsible composer, live-chat reply from the ticket, visible Resolve
   button, queue-local search, central conversation, contextual inspector, no duplicate
   controls. Where a dark treatment conflicts with a fix, the fix wins.
5. **SLA delete fix:** `_tombstone` defined; SLA/routing deletes return 200. No visual
   change; the delete confirmations in Setup must keep working in dark.
6. **PR #9 placement inventory:** the removed/moved list stands — no resurrected Hide
   gear, no decorative team-note, no second toggle, no duplicate sort selects. Dark
   adds no chrome; splitters add one 1px divider each, not a control bar.
7. **The composer dock resize** (160px min, 55% max, keyboard-resizable, persisted):
   unchanged. The new splitters copy its pattern; they do not replace it.
8. **The 320px ticket-number truncation** (Increment 11, recorded decision): unchanged.
9. **SetupPersonal's non-theme workstation defaults** (default queue, list density,
   inspector tab, ticket columns): unchanged. Only the Theme field is rewired (§3.3).
10. **Font-size preference scope** (§3.6): unchanged.

---

# 9. Dark-mode leak sweep (the engineer must do this — dark fails without it)

A token override only recolours what reads tokens. The workspace CSS is full of literal
colours that will render as **light leaks** in dark: white cards, white menus, dark text
on dark surfaces, light shadows. This section is the method for finding them all.

## 9.1 Method

1. **Grep every workspace stylesheet** for literal colours:
   `#[0-9a-fA-F]{3,8}\b` and `rgba?\(` — across `apps/workspace/src/*.css`
   (`design-system.css`, `ui-topnav.css`, `ui-redesign.css`, `ui-fix-*.css`,
   `zoho-inc*.css`, `portal.css`, `widget.css`, `styles.css`).
2. **Each hit is one of three things:**
   - (a) **Replace with the matching cx token** — the light value must not change.
     This is the common case (e.g. `background: white` → `var(--cx-color-surface)`;
     `color: #526b5b` → the nearest token with the same light rendering).
   - (b) **Give it a dark override** in the dark sheet — for values that are genuinely
     theme-dependent and have no token (shadows §2.4, selection, scrollbar).
   - (c) **Delete it** — Night rules (§3.3), dead rules for removed UI.
3. **Verify by rendering, not by grep alone:** screenshot every screen in dark at
   1440px and 390px. Any white card, white menu, white flash, unreadable text, or
   light-only shadow is a leak. The tester re-runs the ui-ux-audit skill's width sweep
   in dark (§11).
4. **Zero-literal rule for new code:** the new splitter CSS, the dark sheet, and any
   touched rule use `var(--cx-*)` only. No new literal hex.

## 9.2 Known hotspots (do not miss these)

- `design-system.css`: dozens of literals — `#526b5b` / `#f1f6f1` / `#dce6dd` /
  `#f6faf5` / `#edf4ee` / `#f2f7f1` / `#eef2ed` / `#e1e9e2` / `#d8e7dd` / `#dcecdf`
  / `#ebdfba` / `#e8d9b1` / `#fffdf6` / `#f8eed3` / `#f3f7f1` / `#f4f7f1` / `#f3f6ee`
  / `#fff3ee` / `#174e34` (toast) / `#123e2b` (rail tooltip) / `#205940` (rail hover)
  / `#c2decd` (rail links) / `#a4d9b1` (brand dot) / `#d6e9da` (rail user) /
  `#173c2b` (workspace square) / `#cde7d5` (selection) / `#b1c6b8` (scrollbar) /
  literal `white` in `.desk-views`, `.desk-rail>a.active`, `.inbox-queue-tabs
  button.active`, `.thread-tools nav`, `.desk-customer-panel` selects, `.desk-signin`,
  `.desk-secondary:disabled`, and the `box-shadow` hex-alpha values
  (`#20382912`, `#153b2520`, `#153a2522`). Each needs (a) or (b).
- `ui-topnav.css` / `ui-fix-topbar.css`: top-bar chrome literals — the bar must be
  `surface` in dark, not a leftover white.
- `ui-redesign.css`: sidebar-collapse rules + the `transition: width 200ms` (§6.2).
- `zoho-inc*.css`: the Night block (§3.3) plus any other literal that renders in the
  ticket workspace (queue buckets, forward-to, compact items, merge/split).
- `portal.css`: portal layout literals (`.portal-layout`, request rows, thread).
- `widget.css`: widget variables are `var(--widget-*)` — map them to dark tokens (§5
  S14), and sweep its own literals (`color-mix` over `currentColor` is fine — it
  follows the text colour).
- `styles.css`: **the whole file** — see §9.3.

## 9.3 Operations (`styles.css`) — literal→token mapping

`styles.css` is a single-line minified file with no token usage at all. The engineer
either migrates it to cx tokens (preferred) or adds a `[data-theme="dark"]` override
block covering every literal below. The mapping is normative — these are the dark
values for each literal, derived from §1:

| Literal (light) | Dark value | Token / note |
|---|---|---|
| `#fff` (surface) | `#132a1e` | `surface` |
| `#f7f9f8` / `#fcfdfb` (page/queue bg) | `#0c1d14` | `canvas` |
| `#f8faf8` (table head) | `#1b3a29` | `subtle-surface` |
| `#f1f5f0` / `#edf3ec` / `#eef2eb` / `#f0f3f0` / `#f2f7ee` / `#edf5e8` / `#e9f0df` (hover/selected/fills) | `#1e4030` for selected rows, `#1b3a29` for hovers | `selected` / `subtle-surface` — selected rows are `selected`, hovers are `subtle-surface`; do not map them all to one value |
| `#23332d` / `#304738` / `#3d5544` (ink) | `#e9f4ec` | `ink` |
| `#596e5c` / `#49604b` / `#3d5b35` / `#48683a` (body) | `#c8dccd` | `body` |
| `#68766f` / `#768376` / `#7d8b7d` / `#819080` / `#7e8c7f` / `#748171` / `#839476` / `#8b9783` (muted) | `#9ab3a0` | `muted` |
| `#e5ebe7` / `#dce5da` / `#dfe6da` / `#dce4d7` / `#cfd9d1` / `#dce4dd` (borders) | `#2b4a39` | `border` |
| `#edf1ec` / `#e1e7e2` (row dividers) | `#213b2d` | `divider` |
| `#cbd7ce` / `#cbdccc` (field borders) | `#63876f` | `control-border` |
| `#143d33` / `#224d3f` / `#2b5948` (sidebar nav) | `#04160e` | `rail` |
| `#d0e0d7` / `#c8ddd0` / `#b9d7c3` / `#b6d0be` / `#b6cbbd` (sidebar text) | `#b7d3c0` | `rail-text` |
| `#356052` (sidebar borders) | `#213b2d` | `divider` |
| `#e9f0df` (sidebar active) | `#1e4030` | `selected` |
| `#204f36` (sidebar active text) | `#5cc394` | `primary` |
| `#24634b` / `#2c6a4b` / `#39774d` / `#194f3a` (green buttons/links) | `#5cc394` | `primary` |
| `#41815f` / `#659475` / `#65a17c` (focus rings) | `#7bd7a5` | `focus` |
| `#c8e7d3` (selection) | `#2a5240` | §2.4 |
| `#b9c9bd` (scrollbar) | `#3d5c48` | §2.4 |
| `#fff2d3` / `#fff4dd` (preview callout/notice) | `#382a13` bg / `#eec27a` text | `warning-surface` / `warning-text` |
| `#7c6127` / `#87622c` / `#72501a` (notice text) | `#eec27a` | `warning-text` |
| `#fff0ec` / `#fff2ed` (error bg) | `#3d1f1b` | `error-surface` |
| `#a24735` / `#a54239` / `#8b392a` / `#a6443e` (error text) | `#f6ada3` | `error-text` |
| `#f9e4e0` (rejected step marker) | `#3d1f1b` | `error-surface` |
| `#e8f1dd` / `#dcebd8` / `#bbd3a5` (approved step) | `#14301f` | `success-surface` |
| `#46783b` / `#467140` / `#446f31` (approved text) | `#7ed3a2` | `success-text` |
| `#fff3da` / `#faf4e9` (warning badge) | `#382a13` | `warning-surface` |
| `#8d641f` / `#92713a` (warning badge text) | `#eec27a` | `warning-text` |
| `#eaf0fb` (info badge) | `#17293e` | `info-surface` |
| `#4c6d9f` (info badge text) | `#a5c8ec` | `info-text` |
| `#eef0fa` (upcoming badge) | `#2b2342` | `email-surface` |
| `#676b98` (upcoming text) | `#cdbcf2` | `email-text` |
| `#f4f0f9` (review icon bg) | `#2b2342` | `email-surface` |
| `#87729b` (review icon) | `#cdbcf2` | `email-text` |
| `#f0f3fa` (guide icon bg) | `#17293e` | `info-surface` |
| `#63759a` (guide icon) | `#a5c8ec` | `info-text` |
| `#e5efde` (login emblem) | `#1b3a29` | `subtle-surface` |
| `#66884d` (login emblem icon) | `#5cc394` | `primary` |
| `#173d2d` (toast) | `#1e4a32` | §2.3 |
| `#f1f8eb` / `#c6d9b8` (toast text) | `#e9f4ec` | `ink` |
| `#132c254c` / `#132b2355` / `#153a2522` / `#14362422` / `#1534261f` (scrims/shadows) | `rgba(0,0,0,.55)` scrim / `rgba(0,0,0,.45)` shadow | `scrim` / §2.4 |
| `:root { color-scheme: light }` | `color-scheme: dark` under `[data-theme="dark"]` | §2.2 |
| `input/select/textarea` backgrounds `#fff` | `#0f241a` | `field-surface` |
| `input::placeholder` `#748079` | `#9ab3a0` | `muted` |

- The Operations inspector (`.inspector`, 380px) gets the splitter (§7) **after** the
  tokenisation — a splitter handle in token colours on a light-leaking shell would be
  invisible against the wrong background.
- The Operations sidebar (224px) is navigation — no splitter (§7).

---

# 10. Engineer handoff

## File map (where the work lands — spec only; the engineer decides the diff)

| Area | Files (existing) | Spec change |
|---|---|---|
| Tokens | `DESIGN.md`, `scripts/design-tokens.mjs`, `apps/workspace/src/design-tokens.css` (generated) | Add `colors_dark:` (§1) + emit `html[data-theme="dark"]` (§2.1). Regenerate + build check (drift covers both blocks). Also amend DESIGN.md Elevation (dark shadows §2.4), Buttons (filled-button text is `surface` §2.3), Focus (rail ring is the `focus` token in dark §4.5). |
| Theme plumbing | `apps/workspace/src/main.tsx` (or app entry), `hqTypes.ts`, `TopBar.tsx` | `dataset.theme`, cached `priyo:appearance` pre-paint (§3.5), one `matchMedia` listener (§3.4), server reconciliation (§3.5). |
| Night removal | `PreferencesPanel.tsx`, `hqTypes.ts`, `SetupPersonal.tsx`, `zoho-inc17.css` | §3.3, line by line. Delete "Night", `left_panel_light`, `hqAppearance`, `hqLightPanel`, the seven Night CSS rules, the "Light side panels" section. |
| Shared splitter | New `PanelSplitter.tsx` (+ `.cx-splitter` CSS, new file or in `design-system.css`) | §6: handle, drag, keyboard, persistence, aria, double-click reset, `splitter-dragging` class. |
| Ticket workspace | `TicketDesk.tsx`, `design-system.css` (`.desk-ticket-list`, `.desk-customer-panel` widths become inline-style-driven when a stored value exists) | Two splitters (§7). Chat console + IM hub inherit them. |
| Knowledge | `Knowledge.tsx`, `design-system.css` (`.knowledge-list` width) | One splitter (§7). |
| Operations | `Operations.tsx`, `styles.css` | Tokenise per §9.3 first, then one splitter (§7). |
| Portal | `CustomerPortal.tsx`, `portal.css` (`.portal-layout` grid) | One splitter (§7); portal theme from visitor OS (§3.7). |
| Widget | `SelfServiceWidget.tsx`, `widget.css`, `WidgetAdmin.tsx` | Map `--widget-*` to dark tokens (§5 S14); launcher-colour contrast validation at save time. |
| Leak sweep | All `apps/workspace/src/*.css` | §9.1–§9.2. No literal colour survives in a rendered dark surface. |
| Sign-in | `App.tsx` (sign-in gate), `design-system.css` (`.desk-signin`, `.desk-wordmark`) | Brand square §2.4; gate on `canvas` from first paint (§5 S16). |

## What NOT to touch

- No token, radius, spacing, type, layout, breakpoint or motion change beyond §1–§2.
- No new screens, no new modules, no new navigation. No theme colour picker (S19).
- No server sync of panel widths (localStorage only, §6.6).
- No per-customer portal theme preference or portal theme toggle (§3.7).
- No font-size extension beyond its current scope (§3.6).
- No push / PR / merge (standing user rule — report on completion; the coordinator
  owns delivery).

## Open questions for the coordinator (not blockers — the engineer can start)

1. The Operations tokenisation (§9.3) is the largest sub-task in this round. If it
   proves bigger than the rest of the round combined, the coordinator may split it
   out as its own increment — but it must land in the same delivery, because an
   Operations module that renders light inside a dark app is a visible defect, not a
   deferrable polish item.
2. The widget launcher-colour validation (§5 S14) needs a contrast check at save time.
   If the widget admin has no validation hook today, the engineer adds the check to
   the save path rather than inventing a new settings screen.

---

# 11. Tester checklist (verify per screen, in dark)

- [ ] **Theme switch:** Light → Dark → Auto in Preferences applies to the whole
  workspace immediately (tickets, HQ, Feeds, Setup, chat, portal, sign-in) with no
  reload and no loss of selection/draft/scroll. Auto follows the OS and live-updates
  on OS change. Reload keeps the theme (server value wins over cache).
- [ ] **Night is gone:** grep the UI strings, types, CSS and comments for `night`,
  `hqAppearance`, `hqLightPanel`, `left_panel_light`, "Light side panels", "Night
  darkens". Zero hits (except this spec and historical notes). No rail-green top bar
  in dark anywhere.
- [ ] **One preference:** changing the theme in Preferences and changing it in
  Setup > Personal shows the same value in the other place immediately. No divergence.
- [ ] **Contrast spot checks (dark):** body text and buttons on every screen hold
  4.5:1; focus ring visible when tabbing through the composer, inspector selects,
  error banner and top bar; touch targets 44px ≤760px (unchanged).
- [ ] **Side-by-side in dark:** screenshot each screen in dark next to the matching
  Zoho screen. Verdict must be "different product" for every screen.
- [ ] **No light leaks:** every screen at 1440px and 390px in dark — no white card,
  white menu, white flash on load, unreadable text, or light-only shadow. Pay
  attention to Operations (the §9.3 mapping), the Setup overlay, the search palette,
  the sign-in gate, and the widget.
- [ ] **Green dot:** 8px, `focus` colour, bold row text, on light and dark, selected
  and unselected rows, queue and portal and chat list.
- [ ] **Status language in dark:** dot+text states, SLA rows, pills, due chips, badges
  — text carries the meaning, colour never alone. Private notes amber-dark and
  visibly distinct from agent bubbles.
- [ ] **Charts in dark:** every chart/donut/sparkline/meter on HQ, Reports and KB
  dashboard reads on dark; text equivalents present; zero-data states honest.
- [ ] **Splitters — pointer:** drag each splitter (§7) to min, to max, and past the
  conversation/reader floor (it must stop at 360px / 480px). Panels resize live.
  Double-click resets to default and clears the stored key.
- [ ] **Splitters — keyboard:** Tab to each handle; ArrowLeft/Right ±20px,
  Shift+arrows ±100px, Home/End to min/max; `aria-valuenow` updates; focus never lost.
- [ ] **Splitters — persistence:** resize, reload, widths return. Resize, narrow the
  viewport below the threshold (drawers, no splitters), widen again — widths return.
- [ ] **Splitters — breakpoints:** at 1100px and below, no splitter element exists in
  the ticket workspace, knowledge, chat or portal; at 900px and below, none in
  Operations. Drawers work as before; collapse (⌘I, inspector close) works as before.
- [ ] **Splitters — no regressions:** conversation never below 360px; reader never
  below 480px; no horizontal page overflow at 320px; no overlap/clipping at
  1920/1440/1280/768/390 in either theme.
- [ ] **Preserves:** top bar labels + collapse rules; green-dot unread; all 22 PR #7
  fixes; Resolve as visible primary; SLA/routing delete returns 200; placement
  removals stay removed; composer resize unchanged; 320px ticket-number truncation
  unchanged.
- [ ] **Tokens:** `npm run build` passes (no drift, dark block covered); new code uses
  `var(--cx-*)` only, no literal hex.
- [ ] **States:** loading / empty / error / disabled / uncertain-write states on every
  changed screen, in dark; keyboard, focus ring, 200% zoom, Bengali, reduced motion.
- [ ] **Widget + portal:** widget renders correctly in dark on a dark host page and
  in light on a light host page (its own theme, §3.7); portal request list/detail in
  dark when the visitor OS is dark; sign-in/register/recovery in dark.
