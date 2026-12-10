# Zoho Desk — Visual Reference for the Priyo_CX Redesign

**Purpose:** the visual reference the Priyo_CX designer works from. Structure and feel to borrow; expression to NOT copy.
**Sources:**
- `ZOHO-AUDIT.md` — live feature inventory, two audit runs, 5 Dec 2026, Testbusiness org (Enterprise trial), signed in as Md Sagor Khan / sagor@priyo.com.
- `ZOHO-VISUAL-AUDIT.md` — fresh visual audit, 10 Dec 2026, 14:27–14:32 Dhaka, cloud browser, 1920×959, 14 screens. Nothing changed/created/deleted in Zoho during that run.
- This file was first written 10 Dec 2026 from both sources together (no earlier version existed on disk).

## HARD BOUNDARY (user, 2026-12-10)

**Borrow Zoho's structure and feel. NEVER copy Zoho's visual expression.**
The redesign must feel like it works like Zoho, but a side-by-side screenshot comparison must look clearly like a different product. Per screen: feels like Zoho to use, looks like Priyo.

- **Safe to borrow:** functional layout patterns — top bar navigation, multi-column ticket workspace, list + detail patterns, dashboard KPI cards, tabbed detail pages, left module rails, filter ribbons, queue columns, inspector panels, setup index grid.
- **NEVER reproduce:** Zoho's assets, exact colour scheme, exact typeface/type scale, exact wording/labels, distinctive component styling, or a pixel-for-pixel replica of any screen.
- **Priyo's expression comes from Priyo's own system:** `DESIGN.md` and `apps/workspace/src/design-system.css` tokens own colours, type, spacing and components in this codebase (the build rejects token drift). Express every borrowed structure through Priyo tokens. Do not introduce Zoho colours or Zoho Puvi into the Priyo system.
- **Also fix Zoho's defects instead of copying them** — see "Zoho defects: fix, don't copy" at the end.
- **Preserve what Priyo already has:** PR #12 top horizontal bar with labels, PR #11 green-dot, PR #7 UI fixes. Zoho's top-bar pattern is already Priyo's navigation model; this reference aligns with it, it does not replace it.

**How to read each screen below:** (1) layout structure, (2) navigation & information hierarchy, (3) density & workflow feel, (4) generic structure (borrowable) vs distinctive Zoho expression, (5) DELIBERATELY AVOID REPRODUCING EXACTLY.

---

## 0. Global shell (agent console)

### Layout structure
- **Top bar, dark, full-width, always present.** Left: company logo, then module links (Tickets, Knowledge Base, Contracts, Customers, Analytics, Activities, then a "More" overflow holding Community, Social, Chat, IM). Centre: org-name dropdown ("Testbusiness"). Right, in order: blue "+" quick-add button, quick-action dropdown, global search (magnifier, placeholder "Search in Tickets", Esc closes), notification bell with red badge "3", Marketplace button, Setup gear, agent avatar with name + availability ("Md Sagor Khan, Agent Online", green dot), 9-dot app-switcher grid.
- **Left rail on most modules — but width is inconsistent in Zoho:** icon-only ~68px on Tickets; labelled ~215px on KB / Customers / Activities / Analytics; absent entirely on the new-ticket form. (See defects: Priyo must pick ONE rail behaviour and keep it consistent.)
- **Persistent bottom bar at the viewport base:** My Pins, Chats, Contacts, Live Chat (blue when active), Need Help, search-across-apps, app-grid icon, keyboard, megaphone, clock, accessibility, dark-mode (moon) icons; a blue "Live Chat" tab floats bottom-right.
- **Body:** pale grey-blue background, white cards, 1px light-grey borders, soft shadows. Content is a white card grid on the grey body.
- **Overlays:** notification panel (tabs incl. "EMAIL FAILURE", "Mark All As Read", settings gear, Close, "ALL" dropdown); profile menu (My Profile, Zoho Account, MY AVAILABILITY toggle, "Email Online" dropdown, Preferences, Portals, Help, Feature Home, Mobile Apps, Refer and Earn, Rate Your Experience, trial-expiry notice, Upgrade, Account Administrator, Extend Trial, Switch Trial edition, Sign Out); Preferences popup (Appearance Light/Night/Auto, "Make left panel light" checkbox, Theme colour choices, Display Font Type, Display Font Size in 5 steps, Ticket Default Preferences, Detail View Preferences, Accessibility Controls, Employee Self-Service Preferences); Quick Action menu with its own search box and keyboard shortcuts (Add New Ticket T+, Article K+, Contract Q+, Account A+, Contact C+, Report R+, Dashboard D+, Topic F+, Call L+, Task P+, Event E+, WhatsApp Message W+); Applications menu — a full Zoho app launcher grouped SERVICE / SALES & MARKETING / FINANCE / EMAIL & COLLABORATION / HR / CUSTOM SOLUTIONS / LEGAL / SECURITY / PROJECT MANAGEMENT.

### Navigation & information hierarchy
- The top bar is the primary navigation: modules first, org context in the centre, creation/search/alerts/settings/identity on the right. The left rail is secondary — it navigates *within* the current module (views, queues, tags, sub-sections), not between modules.
- Global search and quick-add are always one click away; notifications and availability status are always visible. The agent's online state is part of the chrome, not a settings page.
- The app launcher treats Desk as one app inside a much larger suite — that is Zoho's ecosystem surface, not a Priyo pattern.

### Density & workflow feel
- Low density everywhere in the audited org (3 tickets, 3 contacts, 3 articles, 2 topics, 1 chat): most screens are >60% empty white space. The chrome is calm and airy; nothing shouts. The feel is "quiet office tool", not "dense command centre".
- **Priyo's seeded preview must show the design at realistic density, not empty** — Zoho's screens only look good because the chrome is restrained; with real data the same chrome must stay readable.
- Pages are slow: 10–60s to render, often a blank white/pale screen or grey skeleton shimmer first. That slowness is a defect, not a feel to copy.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** top-bar module nav + centred org switcher + right-side create/search/bell/settings/avatar cluster; module-internal left rail; persistent bottom utility bar; white cards on a pale body; notification panel with tabs and mark-all-read; quick-add menu with shortcuts; availability toggle in the profile menu.
- **Distinctively Zoho:** the dark navy top bar + navy rail pairing; the bottom bar's exact icon set (megaphone, keyboard, moon); the 9-dot launcher opening the whole Zoho catalogue; "My Pins / Need Help" as bottom-bar concepts.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The dark navy (near-black blue) top bar and navy left rail as a colour pairing.
- Zoho blue (#2f7de1-ish) as the primary accent; the red "3" notification badge style.
- Typography: the ~13px regular body / 11px uppercase grey section labels / bold 14–16px titles scale as a Zoho look; the "Zoho Puvi" display font named in Preferences.
- Labels/wording: "Headquarters", "Team Feeds", "My Pins", "Need Help", "Feature Home", "Refer and Earn", "Rate Your Experience", "Switch Trial edition", "Email Online", "Make left panel light", the Quick Action shortcut letters (T+/K+/Q+…).
- The 9-dot Zoho app launcher and its category groupings (SERVICE / SALES & MARKETING / …).
- The bottom bar's exact iconography and the floating blue "Live Chat" tab treatment.

---

## 1. HQ Dashboard (Home)

### Layout structure
- White card grid on the grey body. Top row: large "Tickets Summary" card (Open 2, On Hold 0, Overdue 0, Unassigned 1; flat 4-week bar chart "Dec 07–Jan 04", "Export" link, "Compare" dropdown) beside a "Happiness Rate" card (red-faced unhappy icon, "Not Rated") and a "Team Feeds" card.
- Second row: "Top Departments" table (Support/3, General/0), "Ticket Traffic" white card with blank 4-week line chart, "Customer Satisfaction" (Very Bad 0 … Excellent 0).
- Bottom: "Unresolved Tickets" (#104, #110) and "Recently Added Tickets" (#102–#110) lists.
- Controls: "Headquarters" scope dropdown (Only me / Testbusiness), "..." (More) menu, "Add Component" button, "Customize Dashboard" (pencil). Empty state at audit: "Reports are still loading..." spinner.
- "Add Component" panel, 3 tabs: Gallery — 10 prebuilt dashboards (Overview, Knowledge Base, Agents Performance, All Tickets, Ticket Insights, Ticket Categories, Ticket Response Time, Agent Load, SLA Metrics, Open Tickets); KPI Cards — 5 cards (Total Tickets with count + red "New tickets created", Total Open Tickets, Total Unresolved Tickets, Total Closed Tickets, Happiness Rate donut); Widgets and Embeds — 5 cards (Traffic by Channels donut, Happiness Rate donut, Ticket SLA Details bar, Today's Ticket Status donut, Today's Ticket Trends bar); each card has an "Add to Dashboard" link and a preview; "Show more" at the panel bottom.

### Navigation & information hierarchy
- Summary first (counts), then trends (traffic, satisfaction), then work lists (unresolved, recent) at the bottom. The dashboard is a glance-then-drill surface: KPI cards answer "how are we doing", the lists answer "what do I do next".
- Scope control ("Only me" vs whole org) sits at the top, before any data — the same dashboard serves a personal and a team view.

### Density & workflow feel
- Very clean and airy; most charts empty/flat with almost no data; generous white space inside cards. Works as a calm morning check-in, not a wall of numbers. With real data the card grid must not become noisy — the restraint is the point.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** KPI card row → trend charts → work lists; a component gallery for adding prebuilt widgets/KPIs; a personal-vs-org scope switch; per-card Export/Compare actions.
- **Distinctively Zoho:** the "Headquarters" naming for the scope; the specific gallery of 10 prebuilt dashboards; the red-faced unhappy icon for an unrated Happiness card.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The label "Headquarters" (and "Customize Dashboard" pencil treatment as a Zoho phrase).
- The exact KPI card set and wording ("Total Tickets / New tickets created", "Happiness Rate" donut at 0%).
- The red unhappy-face icon for unrated happiness.
- Zoho's chart styling (flat pastel bars, dotted zero line — see §8).

---

## 2. Team Feeds

### Layout structure
- Internal team social feed. Top: "Share with my team..." composer (rich text, emoji icon), "Share Post" and "Cancel" buttons. Below: "All Feeds" filter, "Create Filter", search box, "..." menu, "Start a Conversation" empty-state button.

### Navigation & information hierarchy
- Composer first, feed second — posting is the primary action, reading is secondary. Filters sit between composer and feed, so the feed is always viewed through a lens.

### Density & workflow feel
- A quiet internal social surface; in the audit it was empty (a test post attempt did not publish — composer stayed blank after Share Post). The feel is "team wall", deliberately lighter than the ticket queue.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** composer-on-top team feed with filters and search; a "Start a Conversation" empty state.
- **Distinctively Zoho:** the "Team Feeds" name itself; the "Share with my team..." prompt wording.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The name "Team Feeds" and the composer placeholder "Share with my team...".
- The "All Feeds / Create Filter" filter wording.

---

## 3. Tickets list

### Layout structure
- Icon-only left rail: HQ, Team Feeds, Views, Agent Queue, Team Queue, Tags, Scheduled Replies.
- Header: "All Cases" (bold ~20px) with left/right chevrons, "Total Count: 3", "Classic View" dropdown (Classic / Compact / Table; Work Modes: Status / Handshake / Countdown / Priority).
- Filter ribbon: ALL (3) / OPEN (2) / ON HOLD (0) / OVERDUE (0) / MY TICKETS (0), "Search tickets" box, list/grid toggle, 3-dot menu, big blue "Add Ticket" button.
- View dropdown ("All Tickets") with search box and ~20 built-in views (All Tickets, Unresolved Tickets, My Tickets, Unresolved My Tickets, Open Tickets, Overdue Tickets, Tickets Due Today, Recently Modified/Added, Due This Week/Month, Due In 2 Days, High Priority Tickets, My Open Tickets, Escalated Tickets, Escalated SLA, Tickets with Attachments, First Response Due, Resolution Due, On Hold Tickets, All Cases) plus "Create a new view" and "Manage Views".
- Sort control (Due Date, Recent Thread [selected], Modified, Created; Latest First [selected] / Oldest First), "+" (Add new Ticket), info "i" icon explaining card contents, "Filter" button.
- Filter panel fields: Contact, Status, Product, Ticket Owner, Created By/Modified By, Created/Modified Time, Customer Responded, Account, Due Date, Priority, Channel, Ticket Closed, Classifications, Team, Ticket On Hold, Layout, Skills, Language, Parent Ticket, Locked Time, Source Ticket; "Add" button, "Clear" link. "My saved filters" opens the same panel.
- Rows are card-like white strips: red ticket-type icon, blue bold title, red channel tag (e.g. FORUMS), "1 week ago", channel icon, right-aligned Priority (Low = grey) and Status (Open = green outline pill); bottom-left row range. One row per ticket. List occupies only the top third of the viewport at audit density.

### Navigation & information hierarchy
- View → filter ribbon → search → rows. The view dropdown is the primary navigation (what set of tickets am I looking at); the ribbon is a fast status cut; search is scoped to tickets. The left rail's Views/Queue/Tags are alternate ways into the same list.
- Each row carries identity (number + title), state (status pill, priority), origin (channel tag/icon, contact/account), and recency — everything needed to triage without opening the ticket.

### Density & workflow feel
- One row per ticket, very readable, airy. The card-strip row (rather than a dense table) is what makes scanning feel light. At real volume this pattern needs to stay scannable — row height and right-aligned status/priority are doing the work.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** view dropdown with built-in + custom views; status-count filter ribbon; card-strip rows with right-aligned status/priority; Classic/Compact/Table density switch; work-mode switch (Status/Handshake/Countdown/Priority); saved filters; the left rail's Views/Queue/Tags grouping.
- **Distinctively Zoho:** the red ticket-type icon + red channel tag pairing; the "Classic View" naming; work-mode names "Handshake" and "Countdown".

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Red ticket-type icons and red uppercase channel tags (FORUMS etc.) as a visual signature.
- The status pill styling (Open = green outline pill; High = red bold text; Not Started = grey pill) in Zoho's exact colours and shapes.
- Labels: "All Cases", "Classic View", work modes "Handshake" / "Countdown", "My saved filters".
- The view list's exact wording and ordering (e.g. "Escalated SLA", "First Response Due").

---

## 4. Ticket detail — the ticket workspace

### Layout structure — four columns at 1920px
- **(a) Ticket queue ~285px (left):** search "in all views", filter/sort icons, ticket cards (red icon, bold title, FORUMS tag, "1 week ago", priority/status right).
- **(b) ~30px vertical icon strip** between queue and inspector (Timeline active, People, Activities, Posts…) — a rail of section icons.
- **(c) Inspector/properties panel ~285px, immediately LEFT of the conversation** (unusual — most helpdesks put it right): "Ticket Properties" header; fields as grey label / bold value rows (Department, Team, Category —, Priority, Status Open, Channel Forums, Classification —, Agent, Contact -, Due Date, Ticket Created, Product, Time Spent 00:00:00), own vertical scrollbar.
- **(d) Conversation ~870px, widest column.** Header: "#104 Request to create an article" (bold ~18px), status "Open" with chevron, tags "Muse test" + "+ Add Tags", blue "Post Reply" top-right. Timeline: comment bubble from "Md Sagor Khan, 1 week ago" with yellow "Comment Added" chip. Below: wide "Reply to the Forum Post" textarea with attachment icon and blue "Post Reply" button.
- **Header action row (from the feature audit):** Back, ticket number, subject, "Follow", "Mark as Unread", "Send Feedback" (opens feedback editor), "Apply Macro" (search box + "Create new Macro" link), "Create a Contract", "Remote Assist" (opens Zoho Assist), "Close Ticket" button, "More Action ..." menu (Edit E, Follow Shift+W, Create Side Chat, Mark as Unread, Mark Spam Shift+S, Delete, Clone).
- **Second row:** "Conversations" dropdown ("1 THREAD"), "Reply All", "Reply Actions" dropdown (Reply All, Reply, Forward), "Add a Tag", "Send feedback".
- **Reply composer (Reply All):** From (agent email), To, Cc/Bcc toggles, "Templates" dropdown, full formatting toolbar (Bold, Italic, Underline, Strikethrough, Font Color, Background Color, Font, size 10, Align, Text direction, Bulleted/Numbered lists, Indent, Line Spacing, Insert Image, Clear Formatting, Format Painter, Insert, Spell Check with language list, More), survey "How was your experience?" (Good/Bad image), quoted original email, "Browse Files", "Attach From Cloud", "Send" dropdown, Cancel, "Save draft".
- **Opening the composer replaces the area with a large white rich-text editor ~650px tall** (toolbar: fonts, bold/italic/underline, colour, alignment, lists, link, image, table, emoji; "To" line; "Insert a template" icon; "1 more" tag), bottom action bar: blue "Set Forum Status", blue "Post To Forum", white "Save Draft", "Cancel".
- **Comment composer:** same toolbar plus Insert Table and Format; "Comment" (Private toggle — on = private) dropdown, Cancel.
- **Right rail (icon rail):** Ticket Properties, Timeline, Side Chats, Suggested KB, Followers, Skills. Tabs: Timeline (activity log, e.g. "Today, 05 Dec 2026 12:59 AM — Md Sagor Khan Created Ticket"), Side Chats (empty: "No Side Chats", Add a Side Chat, filter, search), Suggested KB (article card, "+ Add Article", "Useful articles"), Followers (empty: "Add Followers", "Follow this Ticket"), Skills (empty: "No Skills available", "Add Skills").
- **Sub-tabs at the bottom of detail:** Resolution (editor, "Notify Contact" checkbox checked, Save, "Save And Add Article", Clear disabled), Time Entry ("All Time Entry" dropdown, "Filter by Total Time Spent", "Add Time Entry", "Billable"/"Non Billable" sub-tabs, Total Time 00:00:00, Total Cost BDT 0, columns Ticket Number/Status/Time Spent/Cost/Date), Attachment ("Attach From Cloud", "Browse Files", empty "This Ticket has no Attachments").
- **Add Time Entry form:** Ticket #, Date, Agent, Hour (hh)/Min (mm)/Total (00:00), Description, Cost Per Hour (BDT 0.00), Charge Type dropdown (None), Mode dropdown (Manual), Billable checkbox, Submit/Cancel.
- **SLA display:** "First Response Due — Not Set", "Resolution Due — Not Set" in the header area.
- **"MoreTabs" in detail:** ACTIVITY, APPROVAL, HISTORY.
- Floating blue "Live Chat" tab bottom-right. Merge / Split / Link actions were NOT found in any visible ticket menu (a real gap — Priyo should provide them).

### Navigation & information hierarchy
- Queue (what else is waiting) → inspector (what this ticket IS) → conversation (what was SAID). The inspector sitting left of the conversation is Zoho's most distinctive structural choice: properties are read before the thread, and the conversation gets the widest column anyway.
- The thin icon strip is a second-level switcher inside the workspace (timeline / people / activities / posts) without leaving the ticket.
- Reply is the dominant action (blue, top-right and bottom); everything else (macro, side chat, contract, remote assist, close) is one menu away.

### Density & workflow feel
- Dense but functional; fixed queue + fixed inspector squeeze the conversation. The composer is disproportionately tall (~650px) for a one-line reply — that oversizing is a Zoho quirk, not a target. The label/value inspector rows and the yellow "Comment Added" chip make the thread's history scannable at a glance.
- Priyo's own approved composition (per AGENTS.md/DESIGN.md: queue-local search, central conversation, contextual inspector) already matches this shape — the reference confirms the shape, Priyo keeps its own placement and styling.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** 4-part workspace (queue + icon strip + inspector + conversation); inspector as label/value rows with its own scroll; reply composer with templates, Cc/Bcc, private-comment toggle, save-draft; timeline/activity log; suggested-KB panel; side chats; followers; time-entry and resolution sub-tabs; SLA due display in the header.
- **Distinctively Zoho:** inspector on the LEFT of the conversation; the ~30px icon strip between queue and inspector; the yellow "Comment Added" chip; the ~650px-tall composer; "Remote Assist" opening Zoho Assist from the ticket header.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The inspector-left-of-conversation placement is structural and borrowable in principle, but do NOT copy its exact widths (~285px/30px/285px/870px) or its grey-label/bold-value row styling.
- The yellow "Comment Added" chip; the red ticket icon in queue cards.
- Labels/wording: "Post Reply", "Set Forum Status", "Post To Forum", "Reply Actions", "Apply Macro", "Create a Contract", "Remote Assist", "Mark as Unread", "Send Feedback", "Add a Tag", "Suggested KB", "Useful articles", "No Side Chats", "No Skills available", "Save And Add Article", "First Response Due — Not Set".
- The composer toolbar's exact button set/order and the "How was your experience? Good/Bad" survey block inside the reply composer.
- "MoreTabs" naming (ACTIVITY, APPROVAL, HISTORY).

---

## 5. New-ticket form

### Layout structure
- Full-width centred white card ~1050px; **the left rail disappears** on this screen. Header "Add a New Ticket", "Submit" (blue) and "Cancel" (white) pinned in a bottom action bar.
- Two-column grid of **underline-style inputs** (borderless except a bottom rule): Contact Name*, Subject*, Department (Support), Category, Priority (None), Classification, Agent, Status (Open), Channel (Agent Portal), Group, Description; "Additional Information" section (Product, Email, Phone, Ticket Created By, Ticket Created). Required labels red.
- Right sidebar ~300px: "RELATED DETAILS" (uppercase) with large flat illustration and empty state "No Contact chosen / Choose a contact to get contact details."
- Fields (feature audit): Contact Name* (lookup; typing a new name offers "Create New Contact"), Account Name (lookup), Subject*, Description* (rich-text editor), Status* (default Open), Priority (-None-, High, Medium, Low), Channel (Phone, Twitter, Email, Facebook, Web, Chat, Forums, Feedback Widget, Instagram), Department, Ticket Owner, Due Date (date-time picker), Classification (-None-, Question, Problem, Feature, Others), Product, Layout (Default), Ticket Closed Time, Tags, Attachment (Browse Files / Attach From Cloud), "Add More..." (Language, Source Ticket, Custom fields — none). Submit disabled until required fields valid (spinner while submitting); Cancel prompts "Are you sure you want to leave this page? You have unsaved changes." (Leave / Stay).

### Navigation & information hierarchy
- One screen, one job: create. Required fields first and marked; "Additional Information" is a second, collapsible-feeling section; the right sidebar shows what the chosen contact brings with it (related details) — the form is also a lookup surface.

### Density & workflow feel
- Clean, modern, minimal — but the underline fields look unfinished against the card and the right sidebar is almost entirely empty. The minimalism only works when the contact sidebar has something to show; empty, it is dead space.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** centred single-card create form; two-column field grid; required-field marking; bottom pinned Submit/Cancel bar; lookup fields that offer inline creation ("Create New Contact"); a related-details sidebar that fills in once a contact is chosen; unsaved-changes guard on Cancel.
- **Distinctively Zoho:** underline-only inputs; the large flat illustration in the empty related-details sidebar; the "RELATED DETAILS" uppercase sidebar heading.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Underline-style inputs (borderless except a bottom rule) as the field style.
- The flat illustration + "No Contact chosen / Choose a contact to get contact details." empty state.
- Labels: "Add a New Ticket", "RELATED DETAILS", "Additional Information", "Add More...", channel list wording ("Feedback Widget", "Forums").
- The unsaved-changes prompt wording ("Are you sure you want to leave this page? You have unsaved changes.").

---

## 6. Knowledge Base

### Layout structure
- Dark navy left rail ~215px: Dashboard, Articles (active), "Testbusiness > General" category tree (General/0), Templates, Manage KB, Gallery, Moderation, Recycle Bin (pinned bottom), "Give Feedback".
- Status tabs row: PUBLISHED (underlined, blue), ALL DRAFT, REVIEW, ALL EXPIRED, ALL, ALL MY ARTICLES (grey), ALL ARCHIVED, "Article Metrics" dropdown, "View KB" link, "Search Articles" box, "Articles / List" toggle, "Knowledge Base Settings" link.
- Columns right-aligned: VIEWS / COMMENTS / LIKES / DISLIKES / LAST MODIFIED. Article rows: avatar + bold title + author/date. Three rows, then huge empty white area; footer "Total records 1-3".
- List page tabs: Published / All draft / Review / All expired / All outdated / All unpublished; Filter button; "Display preferences" dropdown. Onboarding state: "Start adding Articles" with Start writing / Learn more / Play video.
- Article editor: Title textbox, "Change Language" dropdown (English US), "Choose Category" dropdown, toolbar (same editor family, size 14), "Add Attachment" (max 20 MB), "Add Tags", SEO section (Title tag, Use in <title> tag, Meta keywords, Meta description), "Article is visible to: Agents" dropdown, "Add as Feedback" toggle, Publish dropdown / Cancel.
- Article view: tabs ARTICLE / COMMENT / ATTACHMENT / INSIGHTS / FEEDBACK / HISTORY; "Was this article helpful?" (thumbs up/down), "Mark as Draft", "Unpublish", Edit, "Change Language", "More Action" menu, "PUBLISHED" badge, Version 1.0, "Created by …", Views/Comments/Likes/Dislikes, "Add Attachment".
- Manage KB: Manage Access (Categories and Articles — Department/Role dropdowns; Subcategories and Articles), Organize Categories (Active/Inactive tabs, "Create Category", search, Disable switch), Sort Articles.
- Templates: onboarding "Create Beautiful Articles with Templates" — Start writing, Learn more, Play video; tabs Published templates / Draft templates.
- Gallery: Recent / Favorites / Folders; All / Images / PDF / Audio / Videos tabs; New menu (Folder / Upload Files / Upload Folder); List/Grid view; upload; search. (Genuinely empty at audit: "No Item(s)".)
- Moderation: tabs Waiting approval / Moderated, "Comments" filter, "All category" dropdown, empty "There are no comments".
- Recycle Bin: tabs Articles / Categories; per-row "Restore" / "Delete Permanently", "Empty Recycle Bin", "View all categories".
- KB Dashboard: cards Articles, Likes, Dislikes, Feedback, Article Usage; Keyword Search Stats (Popular/Failed 0.00%, "No keywords to display"); Article Views chart (All Sources/All Users/Registered/Anonymous); Likes/Dislikes of Registered Users; Article Usage Metrics ("synced every 12 hours"); Time to re-visit your Articles ("Limited usage"); Most Referenced Articles; Trending Articles (Views/Likes/Dislikes tabs); Article Effectiveness. Date range Last 24 hours / 7 days (default) / 30 days / 365 days / Custom; Refresh button. (Note: dashboard counts lag — article count took ~50 min to update; agent views don't count.)
- Right-side "ASAP Help" widget overlay (on KB pages): "Hi there! How can I help you today?", search articles, cards Knowledge Base / Tickets / Community / Guided Conversation / Answer Bot / Business Messaging, "Ask a question" textbox, "Leave a message" link, "Powered by Zoho Desk", Home/Conversation tabs, close button.

### Navigation & information hierarchy
- Rail = KB areas (Dashboard → Articles → Templates → Manage → Gallery → Moderation → Recycle Bin); tabs = publication lifecycle (Published → Draft → Review → Expired → All). The article's lifecycle state is the primary filter, not its topic.
- Article view tabs separate content (ARTICLE) from conversation (COMMENT), files (ATTACHMENT), performance (INSIGHTS), feedback (FEEDBACK) and audit (HISTORY).

### Density & workflow feel
- Competent list UI, very empty at audit density. The right-aligned engagement columns (views/comments/likes/dislikes) make article performance scannable — the list is a performance table as much as a content list.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** lifecycle status tabs; right-aligned engagement metrics columns; article view with content/comment/insights/feedback/history tabs; category tree in the rail; templates gallery; moderation queue; recycle bin with restore/permanent-delete; SEO fields on the article editor; visibility scoping (Agents vs public).
- **Distinctively Zoho:** the "ASAP Help" overlay widget with its six cards; the "PUBLISHED" badge treatment; the KB Dashboard's specific card set ("Time to re-visit your Articles", "Article Effectiveness").

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Labels: "Manage KB", "View KB", "Article Metrics", "Display preferences", "Start adding Articles", "Create Beautiful Articles with Templates", "Was this article helpful?", "Mark as Draft", "Add as Feedback", "Choose Category", "Change Language", "Time to re-visit your Articles", "Article Effectiveness".
- The "ASAP Help" widget: its greeting, six-card layout, and "Powered by Zoho Desk" footer.
- The status-tab styling (PUBLISHED underlined in blue) and the "PUBLISHED" badge.
- The KB Dashboard card names and the "synced every 12 hours" note.

---

## 7. Customers / Contacts (and Accounts)

### Layout structure
- Navy rail (Contact active, Account). Header "All Contacts" + "Import Contacts" button; sub-bar "3 Contacts" + "Total Count null" (literal bug — see defects), search box, list/grid toggle, 3-dot menu, blue "Add Contact" button.
- Controls (shared list): Contact/Account toggle, "All Contacts" dropdown (All Contacts, My Contacts, My Favorite Contacts, Recently Modified/Added Contacts, Create a new view, Manage Views), Filter, "Classic View" dropdown, Sort "...", "+" Add new Contact, info "i", A–Z alphabetical jump list on the right edge, "Search in Contacts" box.
- Rows are white cards: circular coloured initial avatars (red "M", blue "A", pink "S"), bold name, email below, right side "Account" column (Testbusiness) and relative time ("4 days ago"). Only 3 contacts; rest of viewport empty white.
- Contact detail: header "Follow" button, "Mark as Spam", "More Action" menu (Edit, Follow, Delete, Mark Spam); tabs Overview / History / Activities / Ticket Interaction / Tickets; stats All Tickets 1, Open Tickets 1, Overdue Tickets 0, Happiness 0%, Traffic Analysis 1 Phone (100%), Average Handling Time — First Response 00:00, Response 00:00, Resolution 00:00; side panel Contact Owner, Email/Mobile/Phone/Language/Facebook/Twitter (each with "Add..." link), Created Time, Layout; "Followers" tab. (Note: Tickets section showed "No Tickets available" while counts showed 1 — a loading inconsistency.)
- Import/export lives in Setup > Data Administration, not on the Customers list — no per-list import/export button was seen.

### Navigation & information hierarchy
- Contact/Account toggle at the top switches the same list between people and companies. The A–Z jump list is the fast path in a long directory; search is the fast path when you know the name. Detail tabs separate the person's story (Overview/History/Activities) from their tickets (Ticket Interaction/Tickets).

### Density & workflow feel
- Card rows with big initial avatars feel friendly and scannable at small scale; the A–Z rail is the only dense element on the screen. The detail page's stats row (tickets, happiness, traffic, handling time) gives an agent the whole relationship in one glance.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** contact/account toggle on one list; A–Z jump list; avatar + name + email card rows with account + recency on the right; contact detail with stats strip + tabbed history/tickets + side panel of contact fields with per-field "Add..." links.
- **Distinctively Zoho:** the coloured initial avatars in red/blue/pink; the "My Favorite Contacts" view; the Happiness % stat on a contact.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Circular coloured initial avatars in Zoho's exact palette (red "M", blue "A", pink "S").
- Labels: "All Contacts", "My Favorite Contacts", "Import Contacts", "Ticket Interaction", "Mark as Spam", "Add..." per-field links as a pattern is fine, but not Zoho's exact field set/order.
- The stats-strip wording ("Traffic Analysis 1 Phone (100%)", "Average Handling Time — First Response / Response / Resolution").

---

## 8. Activities (Tasks / Calls / Events)

### Layout structure
- Navy rail (Activities, Calls, Tasks, Events). Header "All Activities" + "Search activities", list/grid toggle, blue "Add Activity" button. "Add Activity" dropdown (Add Call, Add Task, Add Event).
- List controls: "All Activities" dropdown, Filter, Classic View, Sort "...", info "i". Empty state: "No Activities available".
- A single row at audit: blue circle icon, bold "Muse test - Audit task" (with "0" badge), sub-line "Muse Test - 5 days ago", priority "High" in red bold, grey "Not Started" dropdown pill, comment icon, avatar. Sparsest screen in the product — one row in ~800px of white space.
- Add Task form: Subject*, Ticket (lookup), Due Date (date picker), Task Owner, Contact Name (lookup), Status (default Not Started), Priority (default High), "Set Reminder" switch, Description, Related Details — Contact Information ("Choose Contact"), Submit/Cancel.
- Task detail (peek panel): "Mark As Complete" button, timer 00:00:00, "More Action" menu, "Task Properties" side panel (Key Information: Task Owner, Status Not Started, Priority High, Due Date, Modified By), Save/Cancel, tabs Comments / History / Attachments.
- Calls list and Events list repeat the same pattern (own dropdown, Filter, Classic View, Sort, "Add new Call/Event" button, empty state). No call or event was created in the audit.

### Navigation & information hierarchy
- One module, three types (Calls / Tasks / Events) switched in the rail; one shared list pattern. The task row puts status (the dropdown pill) and priority where the eye lands — state is actionable inline, not just displayed.

### Density & workflow feel
- The emptiest module in the product. The single-row screen shows the pattern clearly: icon + title + sub-line left, priority + status pill + comment + avatar right. It works; it just has nothing to show.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** unified activities list with type switching in the rail; inline status pill as a dropdown (change state without opening); task peek panel with timer, properties side panel, and Comments/History/Attachments tabs; reminder switch on the task form.
- **Distinctively Zoho:** the blue circle task icon; the "0" badge on the task title; the "Mark As Complete" + live timer pairing.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Labels: "All Activities", "Add Activity", "Set Reminder", "Mark As Complete", "Task Properties", "Key Information".
- The status pill styling (grey "Not Started" dropdown pill) and red-bold "High" priority text.
- The blue circle activity icon.

---

## 9. Live Chat — SalesIQ operator console

### Layout structure — a visually distinct embedded app
- **Three columns:** left queue rail ~200px — MY CHATS (My active 0, My missed 0, My closed #), DEPARTMENT CHATS (Active 0, Missed 0, Reopened, Closed 1, Monitored chats, "Active chats > 5 mins"), FEEDBACK, OPERATORS ("Testbusiness" dropdown, "No Operators Available" with person icon); middle chat list ~285px — "Closed chats 1", sort/filter/export icons, one chat "Muse Test #1, 04 Dec, 2026"; centre conversation — header "#1, testbusinessltd, Muse test - Support, Md Sagor Khan", message bubbles (visitor white/pale, agent pale blue with checkmarks), centred divider "You have ended this chat session at 04 Dec, 2026 | 12:54 PM", bottom bar green-outlined "CHAT COMPLETED / Ended by Md Sagor Khan when visitor was online, Show details"; right visitor inspector ~385px — large pink "M" avatar, "Muse Test, Dhaka, Dhaka, Bangladesh", local time "10 Dec, 2026 02:27 PM (GMT +06:00)", "More Info" link, Type "New Visitor", source icons (browser/OS/Chrome), IP address, "Chat initiated page" and "Current Page" (portal home URL, truncated), Lead score 0, Opportunity 0.01% (tiny gauge), collapsible sections "Conversation info / Recent chats / Notes / Activity".
- **Chat module state when not enabled:** "Chat is not enabled", "Enable Chat" button, "Zoho SalesIQ" badge, warning that chat-to-ticket operations use the enabler's credentials.
- **Operator status menu:** Available (current) / Busy / Break. (Note: status showed "Available" in SalesIQ while the Desk profile popup showed "Chat Offline" — two separate statuses. The console OPERATORS panel said "No Operators Available" even while Available and after handling a chat.)
- **Canned replies:** 9 defaults (Feedback, issue reported, issue fixed, Apologies, Pricing enquiry, Forward/Internal Transfer, Acknowledge, Repeated Visitor Greetings, New visitor Greetings — all Public, Enabled). Typing "/" opens the canned-reply picker; the reply inserts and sends.
- **Departments, routing, triggers:** departments with operator + transcript/feedback/missed notification toggles; Chat Routing rules (audience condition → Route to All available operators; types First available / Least loaded / Route one by one / Simultaneous routing); Visitor Routing rules; Triggers (audience condition, on landing, "Send a chat invite", operator, initiate after N seconds, greeting). Triggers offer only proactive invite / JS API — no ticket action.
- **Widget settings (SalesIQ brand):** Website channel Installation tab (embed code, toggles for restrict-to-websites / hide on mobile / visitor tracking); Launcher (Type Standard/Custom; Style Coin/Slider; colour Solid #356B58; launcher message; Hide launcher when brand offline; Seasonal Theme); Messenger/Home (size Large, Theme Light, Home page Enabled, widgets Chat/Articles/FAQs Enabled, Previous conversations Disabled); Chat/Forms (Operator display, Conversational form, online/offline form fields Message*/Name/Email/Phone/Departments*, transcript emailing on, message controls voice notes/attachments/emojis/read receipts on, edit/delete off; audio/video/screen share paid-gated); Response message; Rating and feedback (emoji rating, 3 emojis Bad/Okay/Good with per-emoji messages, feedback on); Help (Knowledge Base tab Traditional/AI powered, Articles + FAQs widgets — Desk KB articles are NOT synced into SalesIQ); Configurations (chat/call waiting time 60 s, idle chat closure after 4 hours, closing message, custom CSS upload up to 1 MB).
- **Bottom-bar "Live Chat" toggle** opens a SalesIQ widget overlay: "Zoho Presales - Desk — We are not available right now. Leave a message", "Welcome to Zoho Presales — How can I help you?", textbox "Type your message here", Send, Home/Conversation tabs, "Driven by Zoho SalesIQ", minimise/close.
- **Answer Hub:** Articles empty; FAQs (10 SalesIQ defaults, Public/Published/Enabled). Publishing requires a Category.
- **Zobot:** "No bots found — Create a new bot from scratch or upgrade your plan to import a bot". Paid-gated (not enabled): Outbound, Calls, UAQs, WhatsApp/Instagram/Facebook Messenger/Telegram/WeChat/LINE channels, Answer Bot, Zobot import, Audit Logs, Profanity Library, Tags, Company Scoring, Call Routing, Import, Profiles.
- **Chat-to-ticket conversion: NO manual "convert to ticket" button exists** in this UI (checked active/closed chat Options menus, Desk Chat module, Triggers). A ticket must be created manually from the transcript or via automation outside the UI. **This is a real Zoho gap Priyo_CX should solve better: one-click chat → ticket.**

### Navigation & information hierarchy
- Queue (my chats / department chats / feedback / operators) → chat list → conversation → visitor inspector. Same four-part shape as the ticket workspace, but the inspector is on the RIGHT here (unlike the ticket inspector on the left) and the visitor — not the ticket — is what the inspector describes.
- The visitor inspector front-loads identity, location, local time, type, source, and scores before the collapsible detail sections.

### Density & workflow feel
- The most modern-feeling module in Zoho — lighter, flatter, its own chrome — but its look does not match Desk's navy/grey style. That mismatch is the lesson: chat must feel like part of Priyo, not an embedded second product.
- **REAL DEFECT:** message timestamps overlap the bubble text — "12:53 PM" printed on top of the end of the visitor message, "5 December 2026" overlaps the canned-reply bubble. Fix, don't copy.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** 4-part chat console (queues / chat list / conversation / visitor inspector); canned replies via "/" picker; routing rules with audience conditions and routing types (first available / least loaded / one-by-one / simultaneous); proactive triggers with delay + greeting; emoji rating + feedback after close; visitor inspector with location, local time, source, lead score; chat-completed banner with "Show details".
- **Distinctively Zoho:** the flat SalesIQ look itself; the green-outlined "CHAT COMPLETED" banner; the "Opportunity 0.01%" gauge; "Zobot", "Answer Hub" as product names.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- SalesIQ's flat light visual system as a second style inside the product; the green-outlined "CHAT COMPLETED" banner and its wording ("Ended by … when visitor was online").
- Launcher colour Solid #356B58; the "Coin/Slider" launcher styles; "Seasonal Theme".
- Labels: "MY CHATS", "DEPARTMENT CHATS", "Monitored chats", "Active chats > 5 mins", "No Operators Available", "Answer Hub", "Zobot", "Driven by Zoho SalesIQ", "Chat is not enabled", "Enable Chat".
- The canned-reply default set and their names ("Repeated Visitor Greetings", "Forward/Internal Transfer").
- The visitor inspector's exact field set/order ("Lead score", "Opportunity 0.01%", "Chat initiated page").
- The widget overlay wording ("We are not available right now. Leave a message", "Welcome to Zoho Presales — How can I help you?", "Type your message here").

---

## 10. Reports / Analytics / Dashboards

### Layout structure
- **Dashboard:** navy rail (Dashboards, Reports, Advanced Analytics, Radar). Six KPI white cards in a row: Open 3, On Hold 0, Overdue 2 (red), Due Today 0, Unassigned Due in 1h 0, Unassigned 1 — large light numerals, small grey labels. "Tickets Stats" panel with four pastel strip cards (blue "Created Tickets 3", orange "Resolved 1", green "Replied 1", grey "Response Time") above a flat dotted zero line chart (Dec 7–13). Bottom row: "Traffic Analysis" donut (empty), "Average Handling Time" bar chart (00:00, ~7 short bars), "Happiness Rate" donut (empty).
- **Analytics (Overview Dashboard):** left Dashboards / Reports / Advanced Analytics / Radar; "Overview" dropdown, "Last 24 Hours" date filter, "..." menu. KPI cards: Open 2, On Hold 0, Overdue 0, Due Today 0, Unassigned Due in 1h 0, Unassigned 0. "Tickets Stats" (hourly line chart, New 2, On Hold 0, Closed 0, Backlog 1 average, average handling time 0h). "Traffic Analysis" (donut: 2 tickets — 1 Email, 1 Phone). "Average Handling Time" (horizontal bar: First Response 00:00, Response 00:00, Resolution 00:00). "Happiness Rate" (donut: 0%, Good/Okay/Bad).
- **Reports list:** "All Reports" dropdown, "Static Reports" (9): Agent Availability, Agent Performance, Incoming Threads, Lifecycle Report, Reopened Tickets, Resolution Time, Response Time, SLA Tickets, Tickets Stages — all with Last Accessed/Modified "—". "Create New Report" button, "Export as CSV" button, "..." menu. Plain 4-column table (REPORT NAME / DESCRIPTION / LAST ACCESSED / MODIFIED) with blue links; every date cell a dash "-"; descriptions truncated with "…".
- **Radar:** the in-app "Radar" link opens an external marketing page — no in-app Radar screen exists. (Real-time mobile insights, agent leaderboard — marketing, not product.)
- **Advanced Analytics:** "Integrate Zoho Analytics" promo — "Integrate Now", "Learn more", stats (CSAT 2,840, 94%, 4.7 Stars), "Ask Zia", "+24% Growth", "Zia Insights", "25+ chart types", note "Zoho Analytics Add-on" required.
- Report scheduling/export: only "Export as CSV" was seen on the Reports list; per-report scheduling was not opened.

### Navigation & information hierarchy
- Dashboards (visual, KPI-first) vs Reports (tabular, named, exportable) vs Advanced Analytics (external add-on) are three separate doors in the same rail. The dashboard answers "now"; the reports list answers "show me the named report and let me take it out as CSV".

### Density & workflow feel
- Polished in structure but hollow with no data: flat zero line charts, empty donuts, dash-filled date cells. The KPI-card row is the strongest element — six numbers, one glance. The pastel strip cards above the chart are a good "headline metrics before the chart" pattern.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** KPI card row with large light numerals + small grey labels; pastel headline strip cards above a chart; traffic donut + handling-time bars + happiness donut as a standard bottom row; static-reports table with export-as-CSV; date-range filter on the dashboard.
- **Distinctively Zoho:** the six specific KPIs (incl. "Unassigned Due in 1h"); the "Tickets Stats" panel composition; "Radar" as a rail item that leaves the app.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The exact KPI set and wording ("Unassigned Due in 1h", "Tickets Stats", "Traffic Analysis", "Average Handling Time", "Happiness Rate").
- The pastel strip-card colours (blue/orange/green/grey) and the dotted zero line chart style.
- Labels: "Static Reports", "Advanced Analytics", "Radar", "Ask Zia", "Zia Insights", "Integrate Now", "Export as CSV" as a phrase is generic — the button treatment in Zoho blue is what's Zoho's.
- The report names themselves (Agent Availability, Lifecycle Report, Tickets Stages, SLA Tickets…).

---

## 11. Contracts

### Layout structure
- Navy rail collapsed to a single "Views" icon. Header "All Contracts" + "Total Count null" (same literal bug as Contacts), search, blue "Add Contract" button.
- Empty state centred: thin line-art illustration (contract document + gear), bold "You don't have any Contracts", grey "You don't have any contracts added yet." — clean, friendly empty state.
- List controls: "All Contracts" dropdown, Filter, Classic View, Sort "...", "+ Add new Contract", info "i".
- New Contract form: Contract Owner, Contract Name*, Contract Number, Account Name* (lookup — typing an existing account name offered to create a NEW account rather than matching it), Product Name (lookup), Contract Start Date* (date picker "dd MMM yyyy" — typed dates were NOT accepted), Contract End Date, Support Plan* (lookup via "Search Support Plan" — typing "Standard" returned "No Support Plan found"), Description, "Contract Expiry Notification — Whom to notify: Choose Agents", Submit/Cancel (Cancel prompts "Are you sure you want to leave this page?"). NO contract was created (form abandoned).

### Navigation & information hierarchy
- Same list pattern as Tickets/Contacts (dropdown → filter → sort → search → add), so an agent who knows one list knows them all. The contract form's lookups (account, product, support plan) are the hierarchy: a contract hangs off an account and a plan.

### Density & workflow feel
- The empty state is the best in the product: illustration + bold line + grey sub-line, centred, calm. The form's lookup failures (account not matched, typed dates rejected, plan not found) are Zoho rough edges to fix, not copy.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** the shared list pattern; the centred illustrated empty state (bold line + grey sub-line); contract form with account/product/plan lookups and expiry-notification agent picker.
- **Distinctively Zoho:** the thin line-art contract+gear illustration style; the "Views"-only collapsed rail.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The contract+gear line illustration.
- Labels: "All Contracts", "You don't have any Contracts", "You don't have any contracts added yet.", "Contract Expiry Notification — Whom to notify", "Search Support Plan".
- The "dd MMM yyyy" date-picker format as a visual.

---

## 12. Community

### Layout structure
- Navy rail (Dashboard, Topics, Community, Members, Moderation, Give Feedback). Header "All Topics", sub-bar "2 Topics", search "Search Topics", blue "Add Topic" button.
- List controls: "Recents" dropdown, "Type: All" dropdown, "Status: All status" dropdown, "Classic View" dropdown, "Display preferences" dropdown, "List View Widget" dropdown, "Search in recents" box. Columns Views/Comments/Likes. Topic rows: blue bold titles, author/date lines, right-aligned Views/Comments/Likes (0/0/0). Grey skeleton shimmer rows while loading. Topic data carries "Category: null" (literal bug).
- Topic detail: "No status" dropdown, "Add Reply" button, "Menu" button, tabs QUESTION / REPLY / INSIGHTS, "Share" (Facebook/Twitter/LinkedIn), linked "Ticket ID: #104" (publishing a topic auto-creates a ticket), "Add an attachment" (max 20 MB).
- New Topic form: Type dropdown (Question), "Publish" dropdown, Preview, Cancel; Title textbox; rich-text toolbar (same editor family); Attachment (max 20 MB); SEO section (Title tag, Use in <title> tag, Meta keywords, Meta description); PROPERTIES/CONTENT tabs; Category, Tags, "Email this post to" (max 5), "Follow this topic" checkbox, "Make this topic sticky" checkbox, Featured image (JPEG/PNG/GIF, max 1 MB, 1350×1080).

### Navigation & information hierarchy
- Same list grammar as Tickets/KB (header → filters → rows with right-aligned counts). The topic detail's QUESTION/REPLY/INSIGHTS tabs separate the post from its discussion and its performance. The auto-created ticket link makes the community↔support connection visible on the topic itself.

### Density & workflow feel
- Familiar and consistent with the rest of Desk; the skeleton shimmer while loading is the honest loading pattern Zoho uses here (but loads still take up to ~60s — see defects).

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** community list with type/status filters and engagement columns; topic detail with question/reply/insights tabs; auto-created ticket link on a topic; new-topic form with type, SEO section, sticky/follow options, featured image.
- **Distinctively Zoho:** the "Recents" dropdown as the view switcher; "List View Widget" dropdown.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Labels: "All Topics", "Recents", "Type: All", "Status: All status", "List View Widget", "Add Reply", "Make this topic sticky", "Follow this topic", "Email this post to".
- The QUESTION / REPLY / INSIGHTS tab styling.
- The "Ticket ID: #104" link treatment as a Zoho visual (the link itself is a good idea; style it Priyo's way).

---

## 13. Social

### Layout structure
- **NOT ENABLED.** Full-page onboarding splash on pale grey: centred heading "Streamline Social Media Support", sub-text about connecting Facebook, Twitter, Instagram, Telegram, WhatsApp and Google Play, blue-outlined "Get Started" button (not clicked). Otherwise entirely empty; left rail shows only a "Brands" icon at the bottom.
- Intended flow (from the feature audit): Getting Started → Create Brand → Import Brand; Brand A / Brand B; Link Social Accounts; Keyword Capture; Brands; Create Posts; Reply Posts; Convert Tickets. No social account was connected (would touch real external accounts).

### Navigation & information hierarchy
- A single onboarding page, not a module: one heading, one explanation, one action. The "Brands" concept (a brand = a connected set of social accounts) is the organising unit the module would be built around.

### Density & workflow feel
- Deliberately empty — a sales/onboarding page inside the console. The feel to borrow is "one clear next step", not the emptiness.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** a full-page unconfigured-module splash with one heading, one explanation, one primary action; "brand" as the organising unit for social accounts; the Getting Started → Create Brand → Import Brand flow diagram.
- **Distinctively Zoho:** the "Streamline Social Media Support" headline and the "How it works" diagram's exact steps/branding.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The headline "Streamline Social Media Support" and its sub-text.
- The blue-outlined "Get Started" button style.
- The "Brands" rail icon placement (a lone icon at the bottom of the rail).

---

## 14. IM (Instant Messaging)

### Layout structure
- **NOT set up.** Promo page: "The NEW way to reach Customers!" — ONE platform for WhatsApp, Telegram, LINE, WeChat, Business Messaging, Messenger, Instagram; "Get Started" / "Product Demo" buttons; "All Conversations (36)" mockup; "Increase Productivity". Not enabled in the audit.

### Navigation & information hierarchy
- Same pattern as Social: a promo page standing in for a module, with channel logos as the content and a mockup conversation count as the proof point.

### Density & workflow feel
- Marketing page inside the console. The borrowable idea is the channel list as the value proposition; the rest is Zoho marketing.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** a unified messaging module concept (one inbox for WhatsApp/Telegram/LINE/WeChat/Messenger/Instagram); a promo page with a conversation-count mockup for an unconfigured channel module.
- **Distinctively Zoho:** the "The NEW way to reach Customers!" headline and the "All Conversations (36)" mockup.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The headline, the "Get Started / Product Demo" button pairing, and the mockup's exact numbers.
- The channel list presented as Zoho presents it (order, logos, naming).

---

## 15. Agent Queue / Team Queue / Tags / Scheduled Replies (Tickets left panel)

### Layout structure
- **Agent Queue:** agent "Md Sagor Khan (02)", "Countdown Mode" dropdown, columns "Due in 6 hours and more (2)" / Overdue / "Due in 1 hour" / "No Due Date"; cards show ticket number, subject, status, channel icon, thread count.
- **Team Queue:** "Countdown Mode" dropdown, "Add New Team" button, empty state "No Teams available yet".
- **Tags:** tag "callback" (0 tickets), Star, Filter, Edit, "Classic View", Sort "...", info "i".
- **Scheduled Replies:** empty state "No scheduled replies yet", "Enable Now" button, "Learn More" link (scheduled-reply sending is off by default).

### Navigation & information hierarchy
- The queue is a time-based board, not a list: columns are urgency buckets, and "Countdown Mode" changes how time is shown. Tags and scheduled replies are utilities hanging off the same left rail, not top-level modules.

### Density & workflow feel
- The kanban-by-due-date board is the most "working tool" of the left-rail items — it answers "what is due when" at a glance, where the ticket list answers "what exists".

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** due-date bucket columns (overdue / due in 1h / due in 6h+ / no due date); a countdown display mode; team queue with "Add New Team"; tag view with star/filter/edit; scheduled replies as an opt-in utility with an enable step.
- **Distinctively Zoho:** the "Countdown Mode" name; the exact bucket labels ("Due in 6 hours and more").

### DELIBERATELY AVOID REPRODUCING EXACTLY
- Labels: "Agent Queue", "Team Queue", "Countdown Mode", "Due in 6 hours and more", "No Teams available yet", "No scheduled replies yet", "Enable Now".
- The queue card's exact composition (number/subject/status/channel icon/thread count in Zoho's styling).

---

## 16. Setup index

### Layout structure
- **Opens as a full-screen overlay over the current module** (white panel, faint line-doodle wallpaper). Top: "Setup" title, centred search box, "View All" and "Switch to Classic Setup" links, settings gear, X close.
- Content: **4-column card grid of groups with small coloured line icons** — Organization (Organization Details, Preferences, Business Hours, Holidays, Workspaces); User Management (Agents, Roles, Profiles, Portal Users, Teams, Departments); Channels (Email, Social, Chat, Help Center, etc.); Self Service (Help Center, Community Forums, Social Media, Customer Happiness); Customization (Modules & Fields, Layouts, Templates, Workflows, Assignment Rules, Ticket Priority Matrix); Automation (Workflow, SLA, Assignment Rules, Blueprint); Data Administration (Import/Export, Data Backup, Storage, Custom Reports, Recycle Bin); Integrations (Zoho, Google, Marketplace, APIs, Webhooks).
- **Right sidebar ~385px: "Feature Home"** — dark promo card "A decade of customer happiness" (Happy customers: 5,000+; Happiness rate: 95%) and "Recent product updates" (What's new in Zoho Desk, Zia Skills, Live chat, Knowledge Base, Community).
- Scrolling reveals more groups: Developer Space (Deluge, Functions, Schedules, ZDK), ZIA (Zia Skills, Zia Agent), Privacy and Security (Audit Logs, IP Restrictions), personalization (lowercase heading — inconsistent casing), Automation Studio ("New" green pill).
- **Setup home (feature audit) groups:** ORGANIZATION (Company, Rebranding, Business Hours, Holiday Lists, Departments, Customer Happiness, Gamescope, Products, Trial Extension); USER MANAGEMENT (Agents, Zia Agents, Teams, Roles, Profiles, Data Sharing); CHANNELS (Email, Phone, Chat, Help Center, Instant Messaging, Social, Web Forms, Community); SELF SERVICE (Guided Conversations, ASAP); CUSTOMIZATION (Buttons, Modules and Tabs, Layouts and Fields, General Settings, Notifications, Languages, Skills, Email Templates, Ticket Templates, Time Tracking); AUTOMATION (Assignment Rules, Workflows, Blueprint, Macros, SLA, Supervisor Rules, Support Plans, Schedules, Automation Studio [New]); DATA ADMINISTRATION (Sandbox, Import, Export, Data Backup, Zwitch, Bulk Action Log, Recycle Bin); INTEGRATIONS (Marketplace, Zoho, Microsoft, Others); DEVELOPER SPACE (APIs, Connections, Functions, Webhooks, Mobile, Extensions); ZIA (Intelligence, Anomaly, Field Predictions, Answer Bot, Generative AI); PRIVACY AND SECURITY (Data Subject Requests, Read Receipts, Audit Log, Attachments Control, Masking & Redaction, Trusted Domains, Email Recipients, PII Anonymization, Allowlist and Blocklist); PERSONALIZATION (My Profile, My Information, Preferences, Workstation). Plus Feature Home, "Recent product updates", Documentation, Videos.
- **Key setup pages (patterns worth borrowing):** Company (Employee Count, Primary Contact, Currency Locale, Phone, Edit); Business Hours (Active/Inactive tabs, "New Business Hour", empty state with columns NAME / TIME ZONE / OPERATIONAL HOURS / HOLIDAY LIST / ACTIVE); Departments (Active/Inactive tabs, "New Department", row: name, Default, Public, Active, created by/date); Customer Happiness (toggle ON; Rating Question; ratings Good/Okay/Bad with "Response on rating/feedback" sub-links; "Add Rating Link: To every outgoing Ticket response / When a Ticket is closed"; "Customize Template"; "Reopen Ticket" and "Notify owner" options; 9 built-in survey templates); Agents (Active/All Agents tabs, "New Agent", row with name, PRIMARY, email, role, state switch); Teams ("Team Assignment" toggle ON, "New Team", columns TEAM NAME / DESCRIPTION / SOURCES); Roles (tree: org > CEO > Manager, "Expand All / Collapse All", "New Role"); Email (support address, Friendly name, "Email Fetching" ON, Last Modified, "New Support Email Address"; subpages Support Email Address / From Address / DKIM Authentication / Advanced Configuration); Help Center (Manage Portals — 1 portal, Default, URL); Web Forms ("You haven't configured any Feedback Widget. Create Feedback Widget"); Guided Conversations (NOT enabled — promo, "Create New Flow", template gallery: Account/Order/Subscription Management, 10 templates); ASAP (NOT configured — "Create Widget", "Scan QR…"); Layouts and Fields (subpages Layouts / Layout Rules / Validation Rules / Fields List / Field Dependencies / Field Permissions / Search Fields / Ticket Status; "Add Layout"; field types Single Line, Multi-Line, Integer, Percent, Decimal, Currency, Date, Date/Time, Email, Phone, Pick List, Multi-Select, URL, Checkbox, LookUp, Coloured Picklist, Coloured Multiselect, Formula; drag-into-layout editor; custom-field limits); Email Templates (groups Agent Notification ~20, Contact Notification ~20, Secondary Contact ~10, Team Notification ~10; columns Template Name / Type / Last Modified); Ticket Templates ("New Ticket Template", columns Name / Show to Contact in Help Center, "No rows found"); Assignment Rules (Direct Assignment / Round Robin; "Click to disable" toggle; empty state); Workflows (Rules / Alerts / Tasks / Field Updates, Custom Functions; empty state "There are no rules created yet!"; "Create Rule"); Blueprint ("Introducing Blueprint — Design a process that agents follow", states and transitions, "Create Blueprint", "Access The Default Blueprint", "Perform Sample Transitions"); Macros (same sub-item pattern as Workflows); SLA (ACTIVE/INACTIVE tabs, "New SLA", "Execute on ticket create / field update", "Disable Escalations" toggle; 4 built-ins: Priority based SLA [High 6h, Medium 24h, Low 2 days], Gold [6h/12h/24h], Silver [12h/24h/2 days], Bronze [24h/2 days/3 days]); Support Plans (empty state, Ticket based / unlimited, each plan associated with an SLA, "New Support Plan"); Schedules (SCHEDULES / LOGS tabs, "New Schedule", columns SCHEDULE NAME / LAST RUN / NEXT RUN / FREQUENCY / LAST MODIFIED / ALL STATUS); Import (wizard: tickets, contacts, accounts, KB articles, products, calls, events, tasks; upload file, auto field mapping); Export ("New Export", CSV, filter by views/criteria/time period); APIs (OAuth 2.0; Daily API credit usage chart 0–5,000; Base 5,000 credits/day; Concurrency 5; subpages API Details / Dashboard / Usage Matrix / Usage Alerts); Zia Intelligence ("Zia — AI Powered Virtual Assistant", "Enable Zia Services" button, NOT enabled; demo cards Ticket Auto Tags, ZIA Notification, ZIA Sentiment, Ticket Reply Assistant); Audit Log (filter "ALL MODULES" / date, columns Module / Activity / Performed By / Date & Time).
- In-app ASAP help panel lists help categories with article counts (Setting Up 33, Automating Desk 45, Managing Tickets 42, Tracking Tickets 17, Managing Reports 32, Managing Users 14, Managing Agents 31, Managing Customers 21, Managing Contracts 19, Multi-Channel Support 50, Managing Knowledge Base 32, Managing Community 21, Integrations 37, Data Administration 21, Mobile Apps 6, Managing Accounts 10, Desk SDK 29, Miscellaneous 11).
- **Phone setup is NOT a settings page** — it renders the Telephony Marketplace (~180 providers; Zoho Voice featured; no native phone settings, no provider configured).
- **Chat settings page rendered the Telephony Marketplace instead of chat settings** in this org — a Zoho routing quirk.

### Navigation & information hierarchy
- Setup is an overlay, not a page — you never lose your place in the module underneath. Search ("Search in Setup") is the primary way in; the grouped card grid is the browse way in. The "Feature Home" sidebar is product news, not settings — it sits beside settings, not inside them.

### Density & workflow feel
- The most visually designed screen in Desk: grouped cards, small coloured icons, a promo sidebar. But the wallpaper pattern and mixed heading casing (one lowercase "personalization" heading) feel decorative/inconsistent — polish with rough edges.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** full-screen setup overlay with centred search; grouped card grid (Organization / Users / Channels / Self Service / Customization / Automation / Data / Integrations / Developer / AI / Privacy / Personalization); per-group item lists; a "what's new" sidebar; Active/Inactive tabs on list settings; toggle-first settings (happiness ON, team assignment ON, email fetching ON); SLA plan tiers (Gold/Silver/Bronze with response/resolution targets); layout editor with draggable field types; field-permission grid per profile; validation rules listed by field.
- **Distinctively Zoho:** the line-doodle wallpaper; the "Feature Home" dark promo card; "Switch to Classic Setup"; the Zia/AI grouping as a top-level setup area.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The faint line-doodle wallpaper and the small coloured line icons in Zoho's style.
- The dark "A decade of customer happiness" promo card (5,000+ happy customers, 95% happiness rate).
- Labels: "Feature Home", "Switch to Classic Setup", "View All", "Gamescope", "Zwitch", "Zia", "Zia Agents", "Zia Skills", "Zia Insights", "Ask Zia", "Deluge", "ZDK", "Automation Studio", "Guided Conversations", "ASAP", "Blueprint", "Ticket Priority Matrix", "Workspaces", "Portal Users", "My Profile / My Information / Workstation".
- The SLA tier names Gold / Silver / Bronze and their exact hour targets.
- The "There are no rules created yet!" empty-state wording (and its exclamation-mark tone).
- The setup group names as Zoho words them ("Data Subject Requests", "Masking & Redaction", "PII Anonymization", "Allowlist and Blocklist") — the concepts are generic; the exact labels are Zoho's.

---

## 17. Ecosystem — Marketplace & integrations (visual pattern)

### Layout structure
- Marketplace: browse by category, click an extension card, then Install (free), Buy Now (paid), Activate (Zoho product), or Visit Website (external). Featured: CloudTalk, Servetel, MySQL AppiWorks, Reward Rally; Editor's pick: ChatGPT Helper, Zingtree, Aircall, Shopify Orders.
- Categories with counts: Agent Productivity 42, Telephony 41, Customer Service 32, Sales & Marketing 30, Help desk 25, SMS 23, Collaboration 22, Productivity 17, Project management 17, Zoho Desk 17, Customer support 16, Ticket management 15, Finance 13, Marketing 12, Automation 11, E-Commerce 11, IT and Administration 11, WhatsApp 10, CRM 7, Ecommerce 7.
- Sections: Sales & Marketing, Finance (Stripe 360, Zoho Inventory, Zoho Billing, Freshbooks, Zoho Expense, Xero), Collaboration (WOZTELL, Zoho Cliq, Slack, TeamViewer, GoTo Webinar, CloudApp), IT and Administration, Project Management (Jira, Zoho Projects, Asana, Zoho Sprints, Trello, Azure DevOps), Analytics & Reports, E-Commerce (WooCommerce, ChannelReply, Bigcommerce, Shopify Orders, Shopify), Self Service, Channels (Gupshup WhatsApp, Zalo, MessageBird, Plivo SMS/MMS, HelloSend, Twilio SMS, Twilio Channel, Swyx, Foneco), Agent Productivity, Automation (Zapier, Pipedream, Integromat, Zoho Flow), AI (Netomi Virtual Agent, ChatGPT, Zoho Translator, Sentimental Jessica, Email Translator, Auto-Detect Trending Issues), Data Migration, E-Signature (Zoho Sign, AdobeSign, Docusign).
- Zoho-native integrations: CRM, Bigin, Projects, Analytics, Assist (ENABLED), Lens (ENABLED), Invoice, Books, Inventory, Billing, Flow, Cliq, NEW Zia Agents; platform extensions: FSM, Calendar, Qntrl, Sprints, Meeting, Survey, WorkDrive, Bookings, Campaigns, Sign, Vault, Expenses, Translator.
- Third-party: Google (Calendar, Translator), Microsoft (Office 365, Teams, PowerBI, Sentiment Analysis), Slack, WhatsApp (IM, Gupshup, Pinnacle, Twilio, MessageBird, Plivo, HelloSend, Zalo, Swyx), ~150 telephony providers (RingCentral, Twilio, Aircall, CloudTalk, Exotel, Knowlarity, Five9, Genesys Cloud, Amazon Connect…), JIRA/Asana/Trello/Azure DevOps, Zapier/Pipedream/Integromat/Flow, Shopify/WooCommerce/Bigcommerce, Stripe/Freshbooks/Xero, Docusign/AdobeSign/Zoho Sign, ChatGPT/Netomi, SurveyGizmo/Typeform, DHL. Setup > Integrations > Others: SMS Add-on, JIRA, Slack, Zapier (1000+ apps). No extension was installed in either audit.

### Navigation & information hierarchy
- Category counts first (how big is each shelf), then cards. The Install / Buy Now / Activate / Visit Website action on each card tells you the commercial relationship before you click.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** category-browsed extension directory with per-category counts; card actions that distinguish free install / paid / native activation / external site; a native-vs-third-party split.
- **Distinctively Zoho:** the category names and counts themselves; "Editor's pick" / "Featured" merchandising; the Zoho product names throughout.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The Marketplace card design and the Install / Buy Now / Activate / Visit Website action labels as a set.
- Category names ("Agent Productivity", "Zoho Desk" as a category) and their counts.
- Any Zoho product name, logo, or "ENABLED" badge treatment (Assist, Lens, Cliq, Flow, FSM, Qntrl, Zia Agents…).

---

## 18. Customer portal (public site — a third visual system)

### Layout structure
- **A completely different visual language from the agent console** — a public website, not Desk chrome. White header: green line-logo + "Testbusiness", wide centred search bar ("Search articles" with orange search button), hamburger menu.
- Hero: full-width stock photo of smiling people under a grey overlay, centred white headline "Welcome to testbusinessltd Portal" (rendered as "Welcome totestbusinessltdPortal" — missing spaces, a real defect) and a white search box with orange button.
- Below: two centred tiles with thin orange line icons — "Knowledge Base / Browse through our collection of articles, user guides and FAQs." (orange title = active) and "Tickets / View your previous tickets; know their statuses and solutions."
- Then a very large empty gap (~450px of white) before a light-grey band "Still can't find an answer? / Send us a ticket and we will get back to you." with a dark grey pill "Submit a ticket" button, and a black footer "Powered by Zoho Desk" plus an orange circular back-to-top button.
- Green circular live-chat widget floats bottom-right with a tooltip "Muse test - Hey ther…" (truncated, a real defect) / "How can we help you?".
- Portal Knowledge Base page shows only "We have no content to display." — despite 3 articles existing on the agent side, nothing is visible to portal visitors (no published categories); the page loads mid-scrolled with the tile icons clipped under the header.

### Navigation & information hierarchy
- Search is the hero action (twice: header and hero). The two tiles are the only navigation: read (KB) or track (Tickets). The "still can't find an answer" band is the escalation path to submitting a ticket.

### Density & workflow feel
- Airy to a fault: a ~450px dead gap between the tiles and the help band. The hero photo + headline is the warmest moment in all of Zoho's UI; the rest is sparse. The portal is where Zoho feels most like a public website and least like a tool.

### Generic structure (borrowable) vs distinctive Zoho expression
- **Borrowable:** public portal with header search + hero search; two-tile entry (Knowledge Base / Tickets); a "still can't find an answer" escalation band with a submit-ticket action; a floating chat widget.
- **Distinctively Zoho:** the orange/green portal palette; the thin orange line icons; the stock-photo hero with grey overlay; the black "Powered by Zoho Desk" footer.

### DELIBERATELY AVOID REPRODUCING EXACTLY
- The orange search button + green logo + black footer colour system (orange/green portal palette).
- The thin orange line icons on the KB/Tickets tiles.
- Labels: "Welcome to … Portal", "Browse through our collection of articles, user guides and FAQs.", "View your previous tickets; know their statuses and solutions.", "Still can't find an answer?", "Send us a ticket and we will get back to you.", "Submit a ticket", "Powered by Zoho Desk".
- The stock-photo hero treatment (smiling people under a grey overlay, centred white headline).
- The green circular chat widget and its truncated tooltip pattern.

---

## Cross-cutting findings

### Three visual systems, no shared accent — Priyo must have ONE
- Navy/grey Desk console, flat light SalesIQ chat console, and orange/green public portal coexist with no shared accent colour. **Priyo should have one coherent visual system across console, chat and portal** — same tokens, same type, same component styling everywhere. This is the single biggest structural lesson: unify, don't mirror Zoho's fragmentation.
- The ticket workspace's inspector-on-the-left vs the chat console's inspector-on-the-right is the same fragmentation inside one product. Priyo should pick one inspector side and keep it everywhere (per the approved Priyo composition: queue-local search, central conversation, contextual inspector).

### Density
- Low everywhere; most screens >60% empty white space at audit data volumes. **Priyo's seeded preview must show the design at realistic density** — the design must be judged with real-looking data, not empty states. Empty states themselves should follow Zoho's best pattern (Contracts: illustration + bold line + grey sub-line) in Priyo's own illustration style, not Zoho's line art.

### Polish gradient
- Highest polish: Setup index, the ticket workspace, the portal hero. Weakest: Activities/Contracts (single-row or empty) and the flat zero-data Analytics charts. Priyo's bar should be the polished end, everywhere — including the sparse screens.

### Zoho defects: fix, don't copy
1. **Literal "null" values rendered in the UI** — "Total Count null" (Contacts and Contracts headers), "Category: null" (Community topic data). Priyo: never render a raw null; show "—", "0", or "Not set".
2. **Chat timestamps overlapping bubble text** — "12:53 PM" printed on top of the end of the visitor message; "5 December 2026" overlaps the canned-reply bubble. Priyo: timestamps must have reserved space outside the bubble, never overlaid.
3. **Portal heading missing spaces** — "Welcome totestbusinessltdPortal". Priyo: portal headlines must be composed from separate strings with proper spacing, never concatenated org names.
4. **Truncated chat-widget tooltip** — "Muse test - Hey ther…". Priyo: widget titles must ellipsize gracefully with a full title on hover, and respect their character limit in the editor.
5. **Inconsistent left-rail widths** — icon-only ~68px on Tickets, ~215px labelled on KB/Customers/Activities/Analytics, absent on the new-ticket form. Priyo: one rail behaviour, consistent across modules.
6. **Slow blank/skeleton loads** — 10–60s blank white screens or grey skeleton shimmer before content; KB Dashboard counts lagged ~50 min behind publishing; SalesIQ Reports stayed 0 after a test chat. Priyo: fast loads, honest loading states, and counts that update immediately; skeleton shimmer is acceptable only if brief.
7. **Status inconsistencies** — SalesIQ "Available" vs Desk profile "Chat Offline" (two separate statuses); console OPERATORS panel "No Operators Available" while Available and after handling a chat; contact detail "No Tickets available" while counts showed 1; "Agent Offline" flashed once during a reload. Priyo: one source of truth per status, everywhere.
8. **Form/lookup rough edges** — contract form offered to create a NEW account when typing an existing account name; typed dates not accepted in the "dd MMM yyyy" picker; "Standard" support-plan search returned "No Support Plan found"; layout editor fields must be dragged (clicking does nothing); KB article count briefly showed "New: undefined Updated: NaN" on first paint; KB Gallery and KB Dashboard iframes rendered blank on first audit (slow, not broken — but the blank first impression is the defect).
9. **Chat-to-ticket gap** — no manual "convert to ticket" button anywhere in SalesIQ/Desk. Priyo must provide one-click chat → ticket (a stated Priyo_CX improvement over Zoho).
10. **Ticket Merge / Split / Link not found** in any visible ticket menu. Priyo should provide them.
11. **Portal KB empty despite published articles** — no published categories meant visitors saw "We have no content to display." Priyo: publishing a category/article must visibly publish it; the portal must never contradict the agent console.

### What "feels like Zoho" means for the designer (the test)
- Top-bar module navigation with the org in the centre and create/search/alerts/settings/identity on the right.
- A ticket workspace built as queue → inspector → conversation, with the conversation widest.
- Lists that triage at a glance: status pills, priority, channel, recency, right-aligned counts.
- KPI cards → charts → work lists on dashboards.
- Lifecycle tabs (Published/Draft/Review/Expired) on content lists.
- A setup surface organised as a searchable grouped grid, opened as an overlay.
- One coherent Priyo visual system expressing all of it — so that side by side with Zoho Desk, the screenshots are unmistakably a different product.

### Sources & provenance
- Feature inventory: `~/workspace/priyo-cx-team/ZOHO-AUDIT.md` (5 Dec 2026, two runs; includes the supplement re-checking blank pages and the SalesIQ end-to-end enablement/test).
- Visual audit: `~/workspace/priyo-cx-team/.zoho-redesign/ZOHO-VISUAL-AUDIT.md` (10 Dec 2026, 14:27–14:32 Dhaka, 1920×959, 14 screens; nothing changed/created/deleted).
- Unverified items carried forward from the feature audit (say so plainly): bulk actions on the ticket list not tested; edit-ticket form not opened separately (assumed same fields as New Ticket); ~30 Setup pages indexed but not individually opened; Marketplace prices not opened per-extension; SalesIQ operator screens for widget settings/canned responses/routing/availability were inspected in the supplement run; Anomaly and Answer Bot pages showed only the generic Zia promo page.
- If a future visual audit arrives, update this file: add its findings per screen and revise the "DELIBERATELY AVOID" notes if it reveals more Zoho-specific expression.
