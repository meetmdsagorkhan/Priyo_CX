# Zoho Desk — Visual UI Audit (design reference)

**Date:** Thu 10 Dec 2026, 14:27–14:32 Dhaka (4 min, cloud browser, 1920×959)
**Org:** Testbusiness (testbusinessltd), Enterprise trial, signed in as Md Sagor Khan / sagor@priyo.com (session already active, no sign-in needed)
**Purpose:** visual design reference for the Priyo_CX redesign — structure and feel, NOT a copy target.
**Changed nothing:** no settings touched, no records created or deleted. New-ticket form opened and Cancelled; reply composer opened and Cancelled (empty); Social "Get Started" not clicked.

## LEGAL-SAFE FRAMING (user, 2026-12-10)

Borrow Zoho's **structure and feel** (functional layout patterns). The **visual expression must be Priyo's own**: own colours, typography, iconography, spacing, component styling, wording. Never copy Zoho's assets, exact colour scheme, exact type, exact wording/labels, or a pixel-for-pixel replica of any screen. Per-screen test: feels like Zoho to use, but side-by-side it must look clearly like a different product. Also fix Zoho's rough edges below instead of copying them.

## Global shell (agent console)

- Dark navy top bar (near-black blue), white text links: Tickets, Knowledge Base, Contracts, Customers, Analytics, Activities, Community, Social, Chat, IM — plus org name, blue "+" quick-add, search, notification bell with red "3" badge, Marketplace, Setup gear, agent avatar ("Md Sagor Khan, Agent Online", green dot), 9-dot app switcher.
- Dark navy left rail on most modules; width is INCONSISTENT (icon-only ~68px on Tickets, ~215px labelled on KB/Customers/Activities/Analytics, absent on the new-ticket form).
- Persistent bottom bar at viewport base: My Pins, Chats, Contacts, Live Chat (blue, active), Need Help, search, calendar, clock, speaker, moon, blue "Live Chat" tab bottom-right.
- Body: pale grey-blue background (#f5f7fa-ish), white cards, 1px light-grey borders, soft shadows; Zoho blue (#2f7de1-ish) primary accent; red = urgent/required; green = closed/success.
- Typography: clean sans-serif throughout (exact family not confirmed): ~13px regular body, 11px uppercase grey section labels, bold ~14–16px titles, large light-weight numerals for KPIs.
- Recurring patterns: uppercase micro-labels, pill badges (Open = green outline, Closed = grey, High = red bold text, Not Started = grey pill), blue filled primary buttons, white/grey secondary buttons, icon buttons, tabular data with right-aligned numeric columns.
- Many pages take 10–60s to render, often blank white/pale screen or grey skeleton shimmer first.
- THREE visual systems coexist with no shared accent: navy/grey Desk console, flatter SalesIQ chat console, orange/green public portal.
- Density is low everywhere (only 3 tickets, 3 contacts, 3 articles, 2 topics, 1 chat): most screens >60% empty white space.

## 1. HQ Dashboard

White card grid on grey. Top row: large "Tickets Summary" card (Open 2, On Hold 0, Overdue 0, Unassigned 1; flat 4-week bar chart "Dec 07–Jan 04", "Export" link, "Compare" dropdown) beside "Happiness Rate" card (red-faced unhappy icon, "Not Rated") and "Team Feeds" card. Second row: "Top Departments" table (Support/3, General/0), "Ticket Traffic" white card with blank 4-week line chart, "Customer Satisfaction" (Very Bad 0 … Excellent 0). Bottom: "Unresolved Tickets" (#104, #110) and "Recently Added Tickets" (#102–#110). Very clean and airy; most charts empty/flat with almost no data; generous white space inside cards.

## 2. Tickets list

Icon-only left rail. Header "All Cases" (bold ~20px) with left/right chevrons, "Total Count: 3", "Classic View" dropdown. Filter ribbon: ALL (3) / OPEN (2) / ON HOLD (0) / OVERDUE (0) / MY TICKETS (0), "Search tickets" box, list/grid toggle, 3-dot menu, big blue "Add Ticket" button. Rows are card-like white strips: red ticket-type icon, blue bold title, red channel tag (FORUMS), "1 week ago", channel icon, right-aligned Priority (Low = grey) and Status (Open = green outline pill); bottom-left row range. One row per ticket, very readable; list occupies only the top third of the viewport.

## 3. Ticket detail — ticket workspace (#104)

Four columns at 1920px:
- (a) Ticket queue ~285px: search "in all views", filter/sort icons, ticket cards (red icon, bold title, FORUMS tag, "1 week ago", priority/status right).
- (b) ~30px vertical icon strip (Timeline active, People, Activities, Posts…) between queue and inspector.
- (c) Inspector/properties panel ~285px immediately LEFT of the conversation (unusual — most helpdesks put it right): "Ticket Properties" header; fields (Department, Team, Category —, Priority, Status Open, Channel Forums, Classification —, Agent, Contact -, Due Date, Ticket Created, Product, Time Spent 00:00:00) as grey label / bold value rows, own vertical scrollbar.
- (d) Conversation ~870px, widest column. Header: "#104 Request to create an article" (bold ~18px), status "Open" with chevron, tags "Muse test" + "+ Add Tags", blue "Post Reply" top-right. Timeline: comment bubble from "Md Sagor Khan, 1 week ago" with yellow "Comment Added" chip. Below: wide "Reply to the Forum Post" textarea with attachment icon and blue "Post Reply" button. Opening the composer replaces the area with a large white rich-text editor (toolbar: fonts, bold/italic/underline, colour, alignment, lists, link, image, table, emoji; "To" line; "Insert a template" icon; "1 more" tag) ~650px tall, bottom action bar: blue "Set Forum Status", blue "Post To Forum", white "Save Draft", "Cancel".
- Feel: dense but functional; fixed queue + fixed inspector squeeze the conversation; composer disproportionately tall for a one-line reply. Floating blue "Live Chat" tab bottom-right.

## 4. New-ticket form

Full-width centred white card ~1050px (left rail disappears). Header "Add a New Ticket", "Submit" (blue) and "Cancel" (white) pinned in a bottom action bar. Two-column grid of underline-style inputs (borderless except a bottom rule): Contact Name*, Subject*, Department (Support), Category, Priority (None), Classification, Agent, Status (Open), Channel (Agent Portal), Group, Description; "Additional Information" section (Product, Email, Phone, Ticket Created By, Ticket Created). Required labels red. Right sidebar ~300px: "RELATED DETAILS" (uppercase) with large flat illustration and empty state "No Contact chosen / Choose a contact to get contact details." Clean, modern, minimal — but underline fields look unfinished against the card and the right sidebar is almost entirely empty.

## 5. Knowledge Base

Dark navy left rail ~215px: Dashboard, Articles (active), "Testbusiness > General" category tree (General/0), Templates, Manage KB, Gallery, Moderation, Recycle Bin (pinned bottom), "Give Feedback". Status tabs row: PUBLISHED (underlined, blue), ALL DRAFT, REVIEW, ALL EXPIRED, ALL, ALL MY ARTICLES (grey), ALL ARCHIVED, "Article Metrics" dropdown, "View KB" link, "Search Articles" box, "Articles / List" toggle, "Knowledge Base Settings" link. Columns right-aligned: VIEWS / COMMENTS / LIKES / DISLIKES / LAST MODIFIED. Three article rows (avatar + bold title + author/date), then huge empty white area; footer "Total records 1-3". Competent list UI, very empty.

## 6. Customers / Contacts

Navy rail (Contact active, Account). Header "All Contacts" + "Import Contacts" button; sub-bar "3 Contacts" + "Total Count null" (literal bug), search box, list/grid toggle, 3-dot menu, blue "Add Contact" button. Rows are white cards: circular coloured initial avatars (red "M", blue "A", pink "S"), bold name, email below, right side "Account" column (Testbusiness) and relative time ("4 days ago"). A–Z letter jump list down the right edge. Only 3 contacts; rest of viewport empty white.

## 7. Activities

Navy rail (Activities, Calls, Tasks, Events). Header "All Activities" + "Search activities", list/grid toggle, blue "Add Activity" button. A single row: blue circle icon, bold "Muse test - Audit task" (with "0" badge), sub-line "Muse Test - 5 days ago", priority "High" in red bold, grey "Not Started" dropdown pill, comment icon, avatar. Sparsest screen in the product — one row in ~800px of white space.

## 8. Reports / Analytics / Dashboards

Dashboard: navy rail (Dashboards, Reports, Advanced Analytics, Radar). Six KPI white cards in a row: Open 3, On Hold 0, Overdue 2 (red), Due Today 0, Unassigned Due in 1h 0, Unassigned 1 — large light numerals, small grey labels. "Tickets Stats" panel with four pastel strip cards (blue "Created Tickets 3", orange "Resolved 1", green "Replied 1", grey "Response Time") above a flat dotted zero line chart (Dec 7–13). Bottom row: "Traffic Analysis" donut (empty), "Average Handling Time" bar chart (00:00, ~7 short bars), "Happiness Rate" donut (empty).
Reports list: "Static Reports (9)" — plain 4-column table (REPORT NAME / DESCRIPTION / LAST ACCESSED / MODIFIED) with blue links ("My Weekly Report", "Agent Performance Report", "Ticket Report"); every date cell a dash "-"; descriptions truncated with "…". Polished in structure but hollow with no data.

## 9. Contracts

Navy rail collapsed to a single "Views" icon. Header "All Contracts" + "Total Count null" (same literal bug), search, blue "Add Contract" button. Empty state centred: thin line-art illustration (contract document + gear), bold "You don't have any Contracts", grey "You don't have any contracts added yet." — clean, friendly empty state.

## 10. Community

Navy rail (Dashboard, Topics, Community, Members, Moderation, Give Feedback). Header "All Topics", sub-bar "2 Topics", search "Search Topics", blue "Add Topic" button. Same list pattern as Tickets/KB: blue bold titles, author/date lines, right-aligned Views/Comments/Likes (0/0/0). Grey skeleton shimmer rows while loading. Topic data carries "Category: null".

## 11. Social

NOT ENABLED. Full-page onboarding splash on pale grey: centred heading "Streamline Social Media Support", sub-text about connecting Facebook, Twitter, Instagram, Telegram, WhatsApp and Google Play, blue-outlined "Get Started" button (not clicked). Otherwise entirely empty; left rail shows only a "Brands" icon at the bottom.

## 12. Live chat — SalesIQ operator console

A visually distinct embedded app (lighter, flatter, its own chrome). Three columns: left queue rail ~200px — MY CHATS (My active 0, My missed 0, My closed #), DEPARTMENT CHATS (Active 0, Missed 0, Reopened, Closed 1, Monitored chats, "Active chats > 5 mins"), FEEDBACK, OPERATORS ("Testbusiness" dropdown, "No Operators Available" with person icon); middle chat list ~285px — "Closed chats 1", sort/filter/export icons, one chat "Muse Test #1, 04 Dec, 2026"; centre conversation — header "#1, testbusinessltd, Muse test - Support, Md Sagor Khan", message bubbles (visitor white/pale, agent pale blue with checkmarks), centred divider "You have ended this chat session at 04 Dec, 2026 | 12:54 PM", bottom bar green-outlined "CHAT COMPLETED / Ended by Md Sagor Khan when visitor was online, Show details"; right visitor inspector ~385px — large pink "M" avatar, "Muse Test, Dhaka, Dhaka, Bangladesh", local time "10 Dec, 2026 02:27 PM (GMT +06:00)", "More Info" link, Type "New Visitor", source icons (browser/OS/Chrome), IP address, "Chat initiated page" and "Current Page" (portal home URL, truncated), Lead score 0, Opportunity 0.01% (tiny gauge), collapsible sections "Conversation info / Recent chats / Notes / Activity".
REAL DEFECT: message timestamps overlap the bubble text — "12:53 PM" printed on top of the end of the visitor message, "5 December 2026" overlaps the canned-reply bubble. Otherwise the most modern-feeling module, but its look (flat, light) does not match Desk's navy/grey style.

## 13. Setup index

Opens as a full-screen overlay over the current module (white panel, faint line-doodle wallpaper). Top: "Setup" title, centred search box, "View All" and "Switch to Classic Setup" links, settings gear, X close. Content: 4-column card grid of groups with small coloured line icons — Organization (Organization Details, Preferences, Business Hours, Holidays, Workspaces); User Management (Agents, Roles, Profiles, Portal Users, Teams, Departments); Channels (Email, Social, Chat, Help Center, etc.); Self Service (Help Center, Community Forums, Social Media, Customer Happiness); Customization (Modules & Fields, Layouts, Templates, Workflows, Assignment Rules, Ticket Priority Matrix); Automation (Workflow, SLA, Assignment Rules, Blueprint); Data Administration (Import/Export, Data Backup, Storage, Custom Reports, Recycle Bin); Integrations (Zoho, Google, Marketplace, APIs, Webhooks). Right sidebar ~385px: "Feature Home" — dark promo card "A decade of customer happiness" (Happy customers: 5,000+; Happiness rate: 95%) and "Recent product updates" (What's new in Zoho Desk, Zia Skills, Live chat, Knowledge Base, Community). Scrolling reveals more groups: Developer Space (Deluge, Functions, Schedules, ZDK), ZIA (Zia Skills, Zia Agent), Privacy and Security (Audit Logs, IP Restrictions), personalization (lowercase heading — inconsistent casing), Automation Studio ("New" green pill). Most visually designed screen in Desk, but the wallpaper pattern and mixed heading casing feel decorative/inconsistent.

## 14. Customer portal

A completely different visual language from the agent console — a public website, not Desk chrome. White header: green line-logo + "Testbusiness", wide centred search bar ("Search articles" with orange search button), hamburger menu. Hero: full-width stock photo of smiling people under a grey overlay, centred white headline "Welcome to testbusinessltd Portal" (rendered as "Welcome totestbusinessltdPortal" — missing spaces) and a white search box with orange button. Below: two centred tiles with thin orange line icons — "Knowledge Base / Browse through our collection of articles, user guides and FAQs." (orange title = active) and "Tickets / View your previous tickets; know their statuses and solutions." Then a very large empty gap (~450px of white) before a light-grey band "Still can't find an answer? / Send us a ticket and we will get back to you." with a dark grey pill "Submit a ticket" button, and a black footer "Powered by Zoho Desk" plus an orange circular back-to-top button. Green circular live-chat widget floats bottom-right with a tooltip "Muse test - Hey ther…" (truncated) / "How can we help you?". Portal Knowledge Base page shows only "We have no content to display." — despite 3 articles existing on the agent side, nothing is visible to portal visitors (no published categories); the page loads mid-scrolled with the tile icons clipped under the header.

## Cross-cutting findings (designer: fix these, don't copy them)

- Three visual systems coexist (navy/grey Desk, flat SalesIQ, orange/green portal) with no shared accent colour — Priyo should have ONE coherent visual system across console, chat and portal.
- Density is low everywhere; most screens >60% empty white space with tiny data sets — Priyo's seeded preview should show the design at realistic density, not empty.
- Polish is highest in Setup, the ticket workspace and the portal hero; weakest in Activities/Contracts (single-row or empty) and the flat zero-data Analytics charts.
- Repeated rough edges to AVOID: literal "null" values rendered in the UI (Total Count null ×2, Category null); chat timestamps overlapping bubble text; portal heading missing spaces; truncated chat-widget tooltip; inconsistent left-rail width across modules; slow loads (blank white screens / skeleton shimmer, up to ~60s).
