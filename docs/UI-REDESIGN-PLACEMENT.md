# UI redesign — placement inventory

Screen-by-screen audit of every button and control in the Apple-level
rebuild (`ui-redesign-apple`). Rule: a control stays only if it helps the
user do the job, sits where the user expects it, and is not a duplicate.
Removed or moved items are called out with the reason; everything else
stays in place. Source: control inventory extracted from the 21 source
files (`/tmp/inventory.txt`, ~353 controls) plus the pixel-level check
(`pixel-check.py`, 0 findings at 1920/1440/1280/768/390).

## Removed

| Control | Where | Why it goes |
| --- | --- | --- |
| Standalone Hide gear (`hq-hide`, 26px Settings icon) | TopBar, far right | Exact duplicate of the More menu's "Hide top bar". One way to hide is enough; the gear's meaning was unreadable. |
| Decorative team-note ("Good support starts with a clear next step.") | Operations sidebar bottom | Decorative copy, not a control, earns no place in a working sidebar. |
| Two of the three "Toggle ticket views" buttons | Rail toggle, queue header, chat header | Three buttons did one job. Merged to one rail toggle (desktop) + one labelled "Views" button (narrow widths, where the rail toggle is hidden). Distinct labels per width, one job each. |
| Two `<select>` sort controls | Queue toolbar | Replaced by one Sort button (menu) + one separate direction icon button. The selects sized to their longest option and pushed the direction control off the pane. |

## Moved / changed (not removed)

| Control | Change | Why |
| --- | --- | --- |
| Support widget rail icon | Settings gear → LayoutTemplate icon | It shared the Administration gear: two identical gears, two destinations. The widget now has its own mark. |
| "Source and notices" links (App rail, Operations) | Raw `.txt` navigation → in-app `#notices` route | The raw file left the app with no way back. The file is still reachable as Download inside the page. Customer Portal keeps the raw link (new tab) — it has no `#notices` route. |
| Toolbar menus (All views, Saved filters, Sort, More) | Absolute popovers → fixed popovers anchored to the trigger's viewport rect | The toolbar has `overflow-x:hidden` (no horizontal scrollbar, spec §2); absolute menus were clipped to the bar's height and only the first item peeked out. |
| Inspector drawer (≤1100px) | Added the missing `position:fixed` | The modal rules set top/right/bottom/width but never `position`, so the panel stayed in flow, grew to ~1164px and crushed the conversation to 0px. |
| Views drawer (≤760px) | Added the missing `position:fixed` | Same missing-position bug: the drawer stayed in flow and squeezed the queue to ~123px. (761–1100px already set it.) |

## Stays — per screen

**Queue toolbar.** Queue search; status tabs Open / Pending / Closed;
All views; Saved filters; Sort + direction; More (work mode, layout);
Refresh tickets; list heading ("Recently updated · N on this page",
now with a tooltip); pagination. All stay: each is the one way to do
its job. Collapse order at narrow widths is shorten → wrap → overflow
menu; the bar never scrolls horizontally.

**Ticket detail header.** Back; customer identity; Open native ticket
(hidden ≤760px); Refresh conversation; Case tools (More); inspector
toggle (⌘I); Resolve / Reopen; status + SLA as separate wrapping pills.
All stay; the pills no longer overlap the status.

**Conversation.** Mode buttons (Email reply / Web reply / Live chat /
Private note / Forward); Cc/Bcc disclosure (inline on desktop,
disclosure ≤760px, full-width stacked fields at 390px); Saved replies;
Knowledge; Rich text; Attach files; Send; collapse / expand; resize
grip. "Suggest draft" stays: it is a real KB-grounded API call
(`/desk/tickets/:id/copilot-suggest`), not a decorative AI button.
Detail dock below (Resolution / Time entry / Attachments) stays.

**Inspector.** Note; View support history; Change assignee with real
buttons (Assign to me / Unassign / Auto-route, no longer bare 10px
text); SLA rows with gaps; Ticket fields; Linked cases; Quick macros;
Time logged; Reminders; Side chats; Followers; Contact details. All
stay; nothing here was duplicated.

**Customers.** Search; New customer; Follow / Favourite / Spam / Delete;
profile tabs; View support history; View contract; Check saved profile.
All stay.

**Knowledge.** Search; New article; category filters; article actions.
All stay.

**Reports (Headquarters).** Refresh; Pause live updates; Dashboard /
Scope / Department selects; Use this dashboard; New dashboard;
Customise / Duplicate / Delete; per-section Retry; chart data tables
(new: text equivalent for every chart). All stay. The volume chart
stays inside its card (containment contract).

**Operations / Incidents.** Sidebar nav (Incidents, Macros, Automation,
Community Q&A, Action items, …); Support inbox; Help center; Sign in /
Check session again (error recovery). Stays, minus the team-note above.
Incidents now reuses the App session (no full-screen splash) and shows
shell + per-pane skeletons while loading.

**Settings (Setup).** Back; search; per-page actions. All stay.

**Landing (App launcher).** Module links (Tickets, Customers,
Knowledge, Reports, Operations, …). All stay: the launcher is the
directory of modules; listing Support widget there as well as in the
rail is the index doing its job, not a duplicate.

**TopBar.** Search (icon-only trigger ≤640px, expands in place);
Add (icon-only ≤1100px); notifications bell; preferences; apps;
avatar. Avatar stays alongside the prefs button: the avatar is
identity (who is signed in), prefs is the control — different jobs,
same panel destination. Avatar and bell are never hidden and never
pushed off-screen.

## Deliberate near-duplicates (kept, with reason)

- **Resolve (header pills) vs Close/Reopen (Ticket actions menu).**
  Header is the primary action; the menu is the secondary path for
  power users. Different hierarchy, not a duplicate.
- **Refresh tickets (queue) vs Refresh conversation (detail).**
  Different scopes: the queue list vs the open conversation.
- **Per-section Retry buttons (Reports).** One per failed section;
  each retries its own load.
- **"Try again" (queue error) vs SLA retry.** Scoped to different
  failures.
- **Two "End conversation" buttons (Live chat).** Trigger vs confirm
  dialog action — different roles.
