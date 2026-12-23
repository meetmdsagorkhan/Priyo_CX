# Unified messaging inbox (Chatwoot-style) on Priyo Helpdesk — gaps and build order

Owner request, 20 December 2026: "We already build system as like Zammad. Now we need to build Chatwoot with that
system. Could you please review and complete the full application?"

Meaning: Priyo Helpdesk (our own core, `BRIDGE_CORE_BACKEND=local`) keeps its ticket desk and also becomes a
Chatwoot-style conversational inbox: every channel in one place, live, with assignment, mentions, snooze, labels,
contact identity across channels, automation and reports. Nothing here adds Chatwoot itself; it is our code.

## Review (20 Dec 2026)

28 Chatwoot features were checked against the code (backend module, frontend screen, and whether it works on the
local core rather than only with Zammad or the test transport). Summary of what was found before this round:

| Area | State before | Notes |
|---|---|---|
| Statuses open / pending / resolved | Works | Snooze-until and timed wake-up were missing |
| Assignment, round robin, capacity | Works from the desk | Email/messenger/portal tickets were never routed: the background loop needed a Zammad token nobody set |
| Automation rules | Built, never triggered | The core fired no events |
| SLA escalation | Built, never ran | Same background loop |
| Notifications | Approvals, incidents, reminders only | No "assigned to you", "customer replied", mentions |
| @mentions in notes | Missing | |
| Real-time updates in the desk | Missing (live chat only) | Agents had to press refresh |
| Teams | Records only | "Teams are departments" |
| Inbox settings per channel | Department only | No agents, greeting, hours, auto-assign per inbox |
| Labels | Tickets yes; contacts no | Zendesk-imported tags go to a table the desk does not read |
| Canned responses "/" | Live chat only | Ticket composer uses a panel |
| Contacts | Directory, CSV, saved views | No merge; WhatsApp/Telegram senders never join an existing customer |
| Conversation custom attributes | Values on tickets (round 2.6) | Lookup, formula and encrypted fields not filled in |
| Website widget | Chat, name/email, rating | No away hours, typing, files, email follow-up, identity check |
| Campaigns | Draft/approve only | Sending not built (decision D8) |
| Macros | Status, snooze, priority, note, assign/team, labels, attributes, reply (round 2.6) | — |
| AI | Keyword suggestions | No real provider (owner decision pending) |
| Reports | Many; labels (2.3), agent statuses (2.7), inboxes, teams and satisfaction (2.10) | — |
| Integrations | Webhooks (all eight events), tokens with rate limits and the API channel since round 2.9 | — |
| Channels | Email, WhatsApp, Messenger, Instagram, Telegram built | Not tested live; SMS/LINE test transport only |
| Ticket merge on local core | Probably broken | `ticket_merge.py` sets state "merged", which the core refuses |

## Built in round 1 (20 Dec 2026)

1. **Background work on the local core** (`core/service_account.py`, `service_identity.py`, `sla_scheduler.py`):
   a built-in automation account (cannot sign in, hidden from staff and people lists, not counted as an
   administrator, token minted in-process every tick and never stored in plain text). The loop now always runs
   in local mode; its interval is a setting (Setup › Channels › Advanced › Background work, default 20 s).
   SLA escalation and the routing sweep now actually run in production once deployed.
2. **Event processing** (`core_events.py`): follows `core_ticket_events` from a saved position (never replays
   history or imports). Tickets from outside (email, messenger, chat, portal) are routed and run
   `ticket_created` rules; customer messages run `ticket_updated` rules and tell the owner; assignment tells the
   new owner; snoozed tickets wake (pending reminder → open and owner told; pending close → closed).
3. **Notifications** in the bell: assigned to you, customer replied, mentioned, snooze ended (bridge records
   `agent_notifications`, never twice, pruned after 30 days). Tabs "Mentions" and "My tickets".
4. **@mentions** in private notes (`MentionPicker.tsx`, `inbox.py` `mentions`): by agent id; only agents who can
   read the ticket are told; a name removed from the note is not told; refused on customer messages.
5. **Snooze** (`SnoozeControl.tsx`, `inbox.py` `pending_time`): presets and a custom time; "then come back open"
   or "then close"; "Wake now". The status list no longer offers a pending state without a time.
6. **Live desk** (`desk_stream.py`, `liveDesk.ts`): server-sent events with hints only (changed ticket ids the
   agent may read, new notifications); the queue and the open conversation refresh quietly; the bell recounts.
   The stream ends every 5 minutes and reconnects, so permission changes apply quickly.

Known limit: routing a ticket on the local core needs PostgreSQL (routing keeps its transaction open across the
assignment; SQLite allows one writer). Production uses PostgreSQL; `scripts/run_local_core.py` (SQLite) cannot
auto-route.

## Built in round 2.1 (20 Dec 2026)

- **WhatsApp senders join the known customer** (`core/contacts.py` `customer_by_phone`, hooked into
  `core/channels.py` `_contact`): only when exactly one active customer (customer role only, not merged) has that
  number as phone or mobile. Settings in Setup › Channels › Advanced › Contacts: matching on/off (default on) and
  the country calling code for numbers saved without one (default none; for Bangladesh enter 880). Messenger,
  Instagram and Telegram give no phone number, so those senders still become new customers until merged.
- **Customer merge** (`POST /cx/desk/customers/{id}/merge`, managers, local core only; screen: customer profile ›
  Merge): moves tickets (each with a history row), messenger identities, Zendesk import links; fills the kept
  customer's empty fields; keeps the old email address on the merged record so mail from it files under the kept
  customer; moves portal sign-in (with two-step sign-in) only if the kept customer has none; signs the merged
  customer out. Bridge records: consent — the stricter choice wins; active survey suppressions copied; follows and
  favourites moved (their audit history kept on a tombstone). A spam flag is not copied. Cannot be undone; a
  repeated request id answers with the first result.
- **Ticket merge on the local core**: the merged ticket is set to "merged" directly in the core after the same
  checks (a plain update still refuses that state). It used to fail after posting the note.

Not covered: merging staff accounts (refused), undoing a merge, merging organisations. (Suggesting duplicates: round 2.11.)

## Built in round 2.2 (20 Dec 2026)

- **Inbox settings** for each mailbox and messenger connection (Setup › Channels › Inbox settings; administrators;
  `core/inboxes.py`, `inbox_assignment.py`; stored in `core_settings` as `inbox:<mail|channel>:<id>`, no schema
  change; all off by default; forgotten when a connection is deleted):
  - **agents** for the inbox (none ticked = everyone who can own tickets in its department) and **assignment in
    turn** with an optional open-ticket limit per agent. Runs in the background loop after department routing
    rules (`core_events`), for new conversations and for an unassigned one that gets a customer message. Agents on
    leave or marked unavailable for routing are skipped; nobody available leaves it unassigned.
  - **greeting**, and **business hours** (time zone, times per weekday) with an **away message** sent instead
    outside them. At most one automatic message per new conversation; stored as a system message and queued like a
    reply (queued is not delivered); not a first response for SLA. Email: replaces the helpdesk acknowledgement
    for that mailbox; never from an import-only mailbox or for automatic mail. Messengers: only when the
    connection is on and the reply window allows.
- **Teams as assignees**: Setup › People › Teams now has members and "Give tickets to members in turn". In the
  conversation details, "Give to a team" moves the ticket to the team's department, keeps the owner if a member,
  else the next available member in turn (when on), else unassigned for the team; "Remove team". The department's
  "Team assignment" switch now blocks it when off. API: `GET /cx/desk/teams`, `GET|POST /cx/desk/tickets/{id}/team`.
- The ticket header link no longer points at the old Zammad screen: it opens the ticket in a new workspace tab.

Not covered: a team's own open-ticket limit; website chat greeting/hours (2.5);
day spans past midnight must be split at 00:00. Assignment in the loop was tested on PostgreSQL only.

## Built in round 2.3 (20 Dec 2026)

- **One set of ticket labels** (`labels.py`, `ticket_fields.py`): a ticket's tags are the bridge overlay's plus the
  core's (`core_ticket_tags`, where the Zendesk import puts them). Saving tags writes the same list to both (core only
  when the core has the ticket, so nothing changes with Zammad); rename and delete change both and customer labels.
  Imported Zendesk tags therefore show, filter, count and can be removed in the desk. Core search understands
  `tag:name`.
- **Customer labels**: `GET|PUT /cx/desk/customers/{id}/labels` (any agent who can see the customer; up to 20; same
  spelling rules as ticket tags; audited). Profile › Labels with suggestions; the directory shows them and filters
  by them (`#customers?label=…`); a customer merge keeps both customers' labels. The Tags view shows customer counts.
- **Label report**: Reports › Labels (`GET /cx/desk/reports/labels?days=7|30|90`): per label, tickets created in the
  period, open, closed, average first response and resolution, customers with the label; CSV export; links to the
  ticket list (`#tickets?tag=…`) and the directory. Only tickets the agent can read; at most the first 1,000 tickets
  of the period are counted (as the other reports).

Not covered: labels in automation conditions on the core, label trends over time.

## Built in round 2.4 (20 Dec 2026)

- **"/" saved replies** (`SlashReplies.tsx`): typing `/word` at the start of a word in the plain-text composer
  (notes, email, web, messenger, live chat) lists matching saved replies; arrows choose, Enter or Tab inserts,
  Esc closes. Same checks as the Saved replies panel (fetched again before insert; unresolved placeholders refused;
  internal knowledge only in notes). Enter with the list open inserts and never sends.
- **Emoji** (`EmojiButton.tsx`): a fixed, searchable set of 32 support emoji, inserted at the caret. No dependency,
  nothing loaded from outside.
- **Signatures** (`composer_extras.py`, `MySignature.tsx`): each agent's own signature in Setup › Personal
  (`GET|PUT /cx/desk/me/signature`, up to 1,000 characters, `{agent_name}`), with a default for "Add my signature".
  The server adds it below email, web and messenger replies (`signature: true`), before the outbound safety check, so
  what is checked, stored and sent is the same. Never on private notes.
- **Quoted reply** (`quote: true`, email replies only): the customer's newest public message is quoted below the
  reply ("On …, … wrote:" and `>` lines; a `<blockquote>` in rich text; cut at 4,000 characters).

Not covered: shared/department signatures, emoji in the rich-text editor and "/" in it, quoting a chosen message.

## Built in round 2.11 (21 Dec 2026)

- **Possible duplicates** (`GET /cx/desk/customers/{id}/duplicates`, managers, local core): other active customers
  with the same phone number (compared as in WhatsApp matching, so the country-code setting matters), the same
  email address apart from dots and +tags in the part before @, or the same full name. Staff and merged customers
  never appear; at most 10, strongest match first. The merge panel lists them above the search; choosing one goes
  to the usual confirmation. Suggestions only: nothing is merged automatically.
- **My teams' tickets**: `GET /cx/desk/tickets?team=mine` (or `team=<team id>`) lists tickets now given to a team
  I am in, combined with the usual view, search and filters (newest 500 team assignments). A ticket moved to
  another department since is left out. Link in the inbox navigation; the queue shows "My teams' tickets" with
  Clear filter.
- **Rating on the ticket**: `GET /cx/desk/tickets/{id}/satisfaction` (anyone who can read the ticket); the ticket
  panel shows the stars, date and the customer's comment when there is a rating.
- **Label colours and descriptions**: `PUT /cx/desk/tags/{tag}/style` {color: grey/blue/green/amber/red or null,
  description ≤200}. Colours use the design system's status colours. Shown and edited in the Tags view; renames carry
  the style (merging onto a styled label keeps that label's); delete clears it. A cleared style keeps an empty record
  because audit rows point at it.

Not covered: label colours on ticket list chips and in the customer panel (Tags view only); duplicate suggestions
in the directory list (merge panel only); phone matching between numbers written with and without the country code
when Setup has no country code.

## Built in round 2.10 (21 Dec 2026)

Three new tabs in Reports (`reports_inbox.py`, `GroupReport.tsx`, `SatisfactionReport.tsx`), each with a 7/30/90-day
period and CSV export. Local core only; elsewhere the tabs say so. The label report came in round 2.3.

- **Inboxes**: tickets created in the period, per mailbox or messenger/API connection they came in through (the
  same rule as inbox settings, `core/inboxes.inbox_of`). Tickets from no inbox are grouped by channel (web form,
  phone, live chat, created by an agent…). Columns: tickets, open, closed, average first response and resolution,
  ratings. Every readable inbox is listed, even one with no tickets.
- **Teams**: the same columns per team for tickets now given to the team, plus "No team". A ticket moved to another
  department afterwards has no team, the same rule as the conversation.
- **Satisfaction**: ratings given in the period (portal and rating email): average, share satisfied (4–5), stars,
  per department, per agent (the ticket's owner) and per channel, and the latest 50 comments with links to the
  tickets.
- Only departments the agent can read are counted. Ticket rows come from the same search as the other reports, so the
  1,000-ticket cap applies and is shown.

## Built in round 2.9, part 3 (21 Dec 2026)

- **The other four webhook events are sent** (`webhooks_out.py`), still only while the Webhooks switch is on:
  - `ticket.resolved`: a close by anyone but the ticket's customer (an agent, a rule, the pending-close timer).
    It comes with `ticket.closed`; a close by the customer sends only `ticket.closed`.
  - `customer.created`: customers added after the switch was turned on. Imported ones and staff are excluded. A
    customer belongs to no department, so every department's subscription may ask for it. Name, email and phone go
    only to subscriptions with "Include message text and customer contact details" ticked; the others get ids only.
  - `sla.breached`: once per escalation record of the SLA sweep, to the ticket's department.
  - `article.published`: when a knowledge draft is published, to the draft's department. The body has ids, audience
    and titles, never the article body.
- **API rate limit per token**: Setup › Channels › Advanced › Webhooks › "API requests per token per minute"
  (default 120; 0 = no limit). More calls in a sliding minute get 429 with `Retry-After`; answers carry
  `X-RateLimit-Limit` / `X-RateLimit-Remaining`. Counted per bridge process. Unknown tokens count like failed
  sign-ins from that address (429 after too many).

## Built in round 2.9, part 2 (20 Dec 2026)

- **API channel** (fifth channel kind `api`, message type `api message`; `core/channels.py`, Setup › Channels ›
  Messengers and API › Add API channel; format in `docs/API_CHANNEL.md`): Priyo's own systems post customer messages
  `{contact:{id,name,email,phone}, message:{id,text}}` to the connection's receive address, signed
  `X-Priyo-Signature: sha256=HMAC(secret, "<X-Priyo-Timestamp>.<body>")`, at most 5 minutes old. A repeated message
  id is kept once. A switched-off channel answers 409 and keeps nothing. A new contact joins the customer with the same
  email address, else the same phone number.
- **Replies** go through the same outbox as WhatsApp/Telegram: the worker posts them to the callback address,
  signed the same way. Retried only when nothing reached the receiver (no connection, 429). A timeout or a 5xx answer
  is **uncertain** and never retried automatically. Redirects and other answers fail. https only; private and local
  addresses are refused. No callback address → receive only, and the desk says why agents cannot reply.
- The signing secret is made by Priyo when the connection is added and shown once (stored encrypted). Inbox
  settings (agents, greeting, away message) work for it like any connection; the inbox has an "API channel" source.
- **Schema revision 10**: widens the database check `ck_core_channel_kind` on PostgreSQL. Forward-only. SQLite
  cannot change a check, so an old SQLite preview database (made before revision 10) still refuses API channels;
  start a new preview data folder.

## Built in round 2.9, part 1 (20 Dec 2026)

- **Outgoing webhooks really sent** (`webhooks_out.py`, `WebhooksAdmin.tsx`, Setup › Developer space › Webhooks):
  ticket created, ticket changed, ticket closed and public message added (customer or agent; never private notes)
  are queued per matching subscription of the ticket's department from the ticket history, with fixed delivery ids
  (never twice), and sent by the worker from `core_jobs`. Signed: `X-Priyo-Signature: sha256=HMAC(secret,
  "<X-Priyo-Timestamp>.<body>")`; receivers drop duplicates by `X-Priyo-Delivery`. The secret is generated per
  subscription, stored encrypted (core secret key) and shown once; "New secret" replaces it. Message text only when
  the subscription asks for it.
- **Retries**: only when nothing reached the receiver or it answered 429/5xx, with the Sending tries and waits.
  A request whose answer never came is **uncertain** and never retried automatically; "Send again" (same delivery
  id) is an administrator's choice. Other answers and redirects fail at once. https only; addresses that resolve to
  private, loopback or link-local networks are refused.
- **Switch**: Setup › Channels › Advanced › Webhooks › "Send outgoing webhooks", **off by default**: nothing is queued
  or sent. Test ping is queued like any delivery and its answer shows in the delivery log (14 days kept).
- The other four events followed in part 3.
- **API tokens** (`api_tokens.py`, `ApiTokens.tsx`, Setup › Personal › API tokens): an agent makes up to 10 personal
  tokens, shown once (only the hash is stored), sees when each was last used and revokes them; administrators also
  see and revoke everyone's. The automation account's token is never listed.
- **Priyo's API over HTTP**: `/priyo/cx/api/v1/…` answers the Zammad-compatible calls of the local core
  (`core/calls.py`) for other systems. Only `Authorization: Token token=…` signs in there — cookies are removed, so a
  web page can never use an agent's session. Before this, the local core's API was reachable only inside the bridge.
- Rate limits per token followed in part 3, the API channel in part 2.

## Built in round 2.8 (20 Dec 2026)

- **My notification choices** (Setup › Personal › Notifications, `notification_prefs.py`, `NotificationSettings.tsx`):
  per kind — assigned to me, mentioned in a note, customer wrote on my ticket, my snooze ended, new ticket nobody
  owns in my department (new, off by default) — the agent picks bell, email and browser pop-up.
- **Email**: mentions, customer messages, ended snoozes and new tickets are emailed when the agent wants it and the
  helpdesk switch "Email agents about mentions, customer replies, ended snoozes and new tickets" is on (Setup ›
  Channels › Advanced › Agent notifications, **off by default**). Sent through the outbox from the ticket
  department's mailbox with a fixed request id (never twice), ticket number and subject only, never customer text.
  Optional "Helpdesk web address" adds a direct link. Assignment emails keep their existing switch and now also
  respect the agent's choice.
- **Bell off**: the notice is not shown (kept hidden only so an email is never sent twice).
- **Browser pop-ups** (`BrowserNotifier.tsx`): while Priyo is open but not in front, new bell items of the chosen kinds
  pop up (at most three at a time; the notification id as tag so two tabs show it once). The browser's permission is
  asked only from the "Allow browser notifications" button. Nothing pops up for items that existed before the tab
  opened.
- Bell panel: each item now says what it is (Assigned to you, Mention, Customer message, …) and links to the settings.

## Built in round 2.7 (20 Dec 2026)

- **One agent status** (`agent_status.py`, `AgentStatusMenu.tsx`): Available / Busy / On a break / Offline from the
  top bar, stored in the per-agent record website chat already used, so chat and tickets read the same status.
- **Automatic Away**: every open Priyo tab sends a heartbeat about once a minute with the seconds since the agent last
  used it (a hidden tab counts as unused). An Available agent idle for the set minutes (Setup › Channels › Advanced ›
  Agent status, default 15, 0 = off) becomes Away (stored as Offline, marked automatic); using Priyo again brings them
  back to Available. Background work catches closed tabs. Busy, Break and a chosen Offline are never changed.
- **Assignment by status**: switch "Give new tickets only to agents who are Available" (off by default). When on,
  inbox turn-taking, team turn-taking and skill / least-busy routing skip agents who are not Available; agents who
  never set a status count as Available. Website chats always went only to Available agents.
- **Live board** (Reports › Live pulse › Agents now, `AgentBoard.tsx`): each agent of the viewer's departments with
  status (Away marked automatic), open tickets, active chats and last activity.
- Note: "Stop accepting chats" on the live-chat screen sets the same status to Offline, so with the switch on that
  agent also gets no new tickets until they are Available again.

## Built in round 2.6 (20 Dec 2026)

- **Custom attribute values on tickets** (`ticket_attributes.py`, `TicketAttributes.tsx`, `AttributeInput.tsx`): the
  department's custom ticket fields (Setup › Customization) now hold values per ticket, one record per ticket
  (kind `ticket_attributes`). Every value is checked against its type and options (text, long text, email, phone,
  web address, whole number, decimal, percent, currency, date, date and time, yes/no, pick list, multi-select).
  Field permissions apply: Read Only is shown but cannot be changed, Don't show is left out. Required fields still
  empty are named ("Still needed"); they do not block closing. Changes go to the audit trail.
  Not filled in: lookup, formula and encrypted fields (shown read-only with the reason).
- **Macros** (`macros.py`, `MacroEditor.tsx`, `macroSteps.ts`): besides status, priority and a private note, a macro
  can now snooze for N hours (pending states), assign to whoever applies it, a named agent or nobody, give the ticket
  to a team of its department, add and remove labels, set custom attributes and reply to the customer over the
  ticket's own channel (placeholders {customer_name} {agent_name} {number} {title}). Macros can be edited.
  Order: the reply first through the normal guarded send (a refused reply changes nothing, answered with 422 and the
  reason); then one native write for status, priority, owner and note; then team, labels, attributes. One request id
  is applied once; an uncertain result is never replayed (409) and a reply that went out is named in the message.
  The ticket panel previews the steps and marks the customer reply as public.
- Macros set attributes without the applying agent's field permissions (the supervisor who wrote the macro decides).

## Built in round 2.5 (20 Dec 2026)

All off until an administrator switches them on (Setup › Channels › Website chat, and Advanced › Satisfaction).

- **Away hours and greeting** (`core/website_chat.py`, stored as `inbox:website:1`): the website chat has its own
  greeting, business hours and away message, like a mailbox. Outside hours the widget shows the away message and
  offers the request form instead of a chat.
- **Typing** both ways (`chat_session_typing`; stored as a "typing until" time on the chat, written at most every
  2.5 s per connection, cleared on send).
- **Files** in chat both ways (`chat_extras.py`): PNG, JPEG, PDF or text with matching content, at most the set size
  (≤ 5 MB) and 20 a chat, scanned before anything is stored (no scanner, no file). Pictures preview inline.
- **Chats filed as tickets** (`chat_followup.py`, background tick): each ended chat with a visitor message becomes a
  ticket in the chosen department, customer found or made by email, transcript as a private note with the files
  attached, owned by the agent; open when nobody answered or the visitor had the last word. The ticket continues by
  email. A chat already turned into a ticket by hand is not filed twice.
- **Transcript email** on the visitor's request, and **missed-reply email** (agent messages written after the visitor
  was last seen): system messages on that ticket, sent by the outbox from the department's mailbox.
- **Signed visitors (HMAC)**: the website passes `{identifier, hash, name, email}` to `widget.js`
  (`window.priyoSupport.user` or `priyoSupport.identify()`); `hash` = HMAC-SHA256(secret, identifier) made on the
  website's server. The secret is made in Setup, stored encrypted, shown once. A good signature marks the visitor
  verified and uses the website's name and email; a bad one makes a guest.
- **Satisfaction email** (`csat_email.py`): when any ticket is resolved (not by its customer), one email per ticket
  with a private link to a 1–5 rating page; opening it records nothing, pressing a rating does. Suppressed customers
  get none; ratings land in the same table as portal ratings. Starts from "now" when first run.

Not covered: files in the satisfaction page, the visitor's own transcript
download, proactive chat triggers on the core, typing over several bridge processes faster than the 2 s poll.
Not verified: delivery of any of these emails to a real mailbox (local data has no sending mailbox).

## Build order for the rest

| # | Work | Main files |
|---|---|---|
| 2.1 (done) | Contact identity across channels (match phone/email), merge contacts, fix ticket merge on the core | `core/channels.py:650`, `customer_directory.py`, `ticket_merge.py`, `core/tickets.py` (merge endpoint), `Customers.tsx` |
| 2.2 (done) | Inbox settings: agents, greeting, business hours, auto-assign per connection; teams as assignees | `core/models.py` `CoreChannelAccount`, `core/channels_admin.py`, `core/mail_admin.py`, `sla_routing.py`, `ticket_queues.py`, `SetupChannels.tsx`, `SetupPeople.tsx` |
| 2.3 (done) | Labels everywhere: read core tags in the desk, labels on contacts, label report | `ticket_fields.py`, `core/tickets.py`, `customer_directory.py`, `reports_analytics.py` |
| 2.4 (done) | Composer: "/" saved replies in tickets, emoji, signatures, quoted reply | `TicketDesk.tsx`, `RichEditor.tsx`, `SavedReplies.tsx`, `inbox.py` |
| 2.5 (done) | Website widget: away hours, typing, files, email follow-up after the visitor leaves, transcript email, HMAC identity, CSAT email on resolve | `chat_socket.py`, `widget.py`, `live_chat.py`, `surveys.py`, `core/mail.py`, `VisitorChat.tsx`, `WidgetAdmin.tsx` |
| 2.6 (done) | Conversation custom attributes (values on tickets) and macros that assign, label and reply | `setup_custom.py`, `ticket_fields.py`, `macros.py`, `TicketDesk.tsx`, `MacrosAdmin.tsx` |
| 2.7 (done) | Agent availability in ticket routing, automatic away when idle, live board with agent statuses | `chat_ops.py`, `sla_routing.py`, `Pulse.tsx` |
| 2.8 (done) | Notification preferences, email for mentions/assignments, browser notifications | `setup_personal.py`, `core_events.py`, `core/mail.py`, `liveDesk.ts` |
| 2.9 (done: webhooks, tokens, API channel; revision 10) | Integrations: send outgoing webhooks from the job table, API token screen, API inbox channel | `setup_dev.py`, `core/models.py` `CoreJob`, `worker.py`, `core/setup_admin.py`, `core/channels.py` |
| 2.10 (done) | Reports: inbox, team, label, ticket CSAT | `reports_inbox.py`, `labels.py`, `GroupReport.tsx`, `SatisfactionReport.tsx` |
| 2.11 (done) | Leftovers that need no owner decision: suggest duplicate customers, "my team's tickets" filter, the customer's rating and comment in the ticket panel, label colours and descriptions | `customer_directory.py`, `ticket_queues.py`, `inbox.py`, `labels.py`, `Customers.tsx`, `TicketDesk.tsx`, `InboxNavigation.tsx` |
| later | Campaigns sending (needs decision D8), SMS/LINE providers, AI provider (owner decision), mobile apps | |

Every item still needs live verification with real channels; none of this proves delivery to real customers.
