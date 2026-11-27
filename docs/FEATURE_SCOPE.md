# Priyo CX — complete catalogue and added benchmark scope

All **34 modules and 568 original requirements** below remain required. This is the delivery scope, not a completion claim. Original IDs and wording are preserved from the supplied catalogue. Current implementation evidence remains in IMPLEMENTATION_STATUS.md and VERIFICATION.md.

The approved interface is documented in [DESIGN.md](../DESIGN.md). New screens use the shared design-system.css tokens and existing controls.

## Original catalogue — every requirement

### 1. Unified Omnichannel Inbox

- **CX-01-001** — Centralized inbox for website live chat, mobile-app chat, email, WhatsApp, Facebook Messenger, Instagram, SMS, Telegram, and supported additional channels.
- **CX-01-002** — Inbound and outbound voice-call records within the customer conversation history.
- **CX-01-003** — Two-way messaging, allowing agents to receive and reply without switching applications.
- **CX-01-004** — Unified conversation timeline with messages, attachments, calls, internal notes, and earlier interactions.
- **CX-01-005** — Multiple inboxes by team, department, brand, or product; personal, team, unassigned, and shared views.
- **CX-01-006** — Conversation assignment, reassignment, transfer, and agent handover.
- **CX-01-007** — Internal notes, private collaboration, and @mentions.
- **CX-01-008** — Typing indicators, read receipts, delivery status, and online/offline presence where channel APIs support them.
- **CX-01-009** — Files, screenshots, documents, voice notes, and other supported media.
- **CX-01-010** — Saved replies, templates, quick responses, and multilingual message translation.
- **CX-01-011** — Conversation tags, categories, labels, and custom fields.
- **CX-01-012** — Snooze, reopen, close, archive, and follow-up actions.
- **CX-01-013** — Collision detection when multiple agents view or respond to a conversation.
- **CX-01-014** — Full-text search across messages, attachments, customers, and linked tickets.
- **CX-01-015** — One-click and rule-based automatic chat-to-ticket conversion with complete history preserved.
- **CX-01-016** — Customer- and agent-initiated audio/video calls and screen sharing from supported live-chat widgets.

### 2. Advanced Ticket Management

- **CX-02-001** — Create tickets manually or automatically from chats, email, social messages, calls, web forms, API events, and AI triage.
- **CX-02-002** — Configurable statuses including New, Open, Pending, On Hold, Solved, and Closed.
- **CX-02-003** — Priority levels including Urgent, High, Normal, and Low, with configurable additional levels.
- **CX-02-004** — Unique ticket identifiers and complete chronological activity history.
- **CX-02-005** — Assign tickets to agents, specialist queues, teams, and departments.
- **CX-02-006** — Separate ticket owner and follow-up owner where needed.
- **CX-02-007** — Public replies, private notes, collaboration, and attachments.
- **CX-02-008** — Tags, categories, subcategories, custom fields, and custom ticket forms.
- **CX-02-009** — Merge duplicates, split unrelated issues, link related tickets, and create parent-child relationships.
- **CX-02-010** — Capture ticket origin, customer identity, assigned agents, handovers, and final resolution.
- **CX-02-011** — SLA timers for first response, next response, periodic updates, and resolution.
- **CX-02-012** — Warn before SLA deadlines and automatically escalate breached cases.
- **CX-02-013** — Automatically reopen resolved cases when a customer replies, under configurable rules.
- **CX-02-014** — Bulk assignment, status updates, tagging, closing, and other mass actions.
- **CX-02-015** — Scheduled reminders and follow-up tasks.
- **CX-02-016** — Mandatory resolution notes and configurable closure checks.
- **CX-02-017** — Automatic customer notifications on ticket changes.
- **CX-02-018** — Trigger CSAT surveys after resolution and preserve a searchable audit trail.

### 3. Customer 360° Profile

- **CX-03-001** — Unified customer identity across live chat, email, phone, social media, and other channels.
- **CX-03-002** — Name, email, phone, language, timezone, and communication preferences.
- **CX-03-003** — Link multiple verified contact methods and social accounts to the same profile.
- **CX-03-004** — Timeline of tickets, conversations, calls, notes, and support events.
- **CX-03-005** — Customer tags, segments, account type, and custom attributes.
- **CX-03-006** — Account status and product/service details from permitted connected systems.
- **CX-03-007** — Authorized transaction or activity references from internal systems.
- **CX-03-008** — Previous complaints, escalations, repeat contacts, and recurring issues.
- **CX-03-009** — CSAT history, feedback, and prior support outcomes.
- **CX-03-010** — Assigned relationship owner, account manager, or dedicated agent.
- **CX-03-011** — Important internal customer notes and handling instructions.
- **CX-03-012** — Duplicate identity detection and permission-controlled profile merging.
- **CX-03-013** — Segmentation using customer behavior, profile attributes, and interaction history.
- **CX-03-014** — Sensitive-field masking and field-level access restrictions.
- **CX-03-015** — AI-generated customer summaries and historical insights.
- **CX-03-016** — Custom timeline events from external and internal platforms.

### 4. Agent Workspace & Productivity Tools

- **CX-04-001** — Personalized dashboard and configurable workspace layout.
- **CX-04-002** — Multiple simultaneous tickets and conversations in tabs or split panes.
- **CX-04-003** — Keyboard shortcuts and a command palette for common actions.
- **CX-04-004** — Shared and personal canned responses, snippets, and templates.
- **CX-04-005** — Rich-text response composer for supported channels.
- **CX-04-006** — AI-powered reply suggestions, rewriting, summarization, and translation.
- **CX-04-007** — Internal notes, @mentions, collaborative handling, and quick handovers.
- **CX-04-008** — Customer profile and related tickets visible alongside each conversation.
- **CX-04-009** — Knowledge-base search and article insertion within the composer.
- **CX-04-010** — Online, Busy, Away, Offline, and custom availability statuses.
- **CX-04-011** — Agent workload and active conversation counts.
- **CX-04-012** — Draft saving and recovery across workspace navigation.
- **CX-04-013** — Handover notes and complete conversation context.
- **CX-04-014** — Notification center for assignments, mentions, escalations, and follow-ups.
- **CX-04-015** — One-click create-ticket, start-call, request-screen-share, and approved workflow actions.
- **CX-04-016** — Personal performance overview, dark mode, accessibility, and layout customization.

### 5. Smart Routing & Workflow Automation

- **CX-05-001** — Routing based on channel, issue type, priority, language, department, or customer segment.
- **CX-05-002** — Round-robin, least-busy, skill-based, and priority-based assignment.
- **CX-05-003** — Availability-aware, capacity-aware, and VIP/specialist routing.
- **CX-05-004** — Business-hours, shift-based, after-hours, and holiday rules.
- **CX-05-005** — Automatic classification, tagging, and priority suggestions.
- **CX-05-006** — SLA-, urgency-, sentiment-, and unresolved-issue-based escalations.
- **CX-05-007** — Time-based reminders, periodic customer updates, and follow-up automations.
- **CX-05-008** — Event-based rules for ticket creation, reply, handover, assignment, and status changes.
- **CX-05-009** — AND/OR conditions, nested rules, exceptions, and ordered priorities.
- **CX-05-010** — Visual drag-and-drop no-code workflow builder.
- **CX-05-011** — Automated shift handovers and reassignment flows.
- **CX-05-012** — Internal and external notifications triggered by workflow events.
- **CX-05-013** — Macros and reusable multi-step actions.
- **CX-05-014** — Approval gates for sensitive or restricted operations.
- **CX-05-015** — Workflow test mode, simulation, version history, and execution logs.
- **CX-05-016** — Call external APIs and trigger webhooks from workflows.
- **CX-05-017** — Integration with n8n, Zapier, Make, and custom automations.

### 6. Knowledge Base & Help Center

- **CX-06-001** — Public customer help center and private internal knowledge base.
- **CX-06-002** — Articles organized by categories, subcategories, and collections.
- **CX-06-003** — Rich editor with text, media, attachments, and step-by-step procedures.
- **CX-06-004** — Multilingual and localized help-center experiences.
- **CX-06-005** — Content segmentation by product, brand, customer type, or permission.
- **CX-06-006** — Internal SOPs, troubleshooting guides, and support playbooks.
- **CX-06-007** — Draft, review, approval, publish, archive, and restore workflows.
- **CX-06-008** — Article version history, ownership, and publication scheduling.
- **CX-06-009** — Scheduled content expiration and review reminders.
- **CX-06-010** — Full-text and AI-powered semantic knowledge search.
- **CX-06-011** — Context-aware article suggestions in conversations and tickets.
- **CX-06-012** — Agent-assisted insertion and customer self-service recommendations.
- **CX-06-013** — AI article drafting, rewriting, and maintenance suggestions.
- **CX-06-014** — Article usefulness ratings and customer feedback.
- **CX-06-015** — Views, searches, search failures, and article-performance analytics.
- **CX-06-016** — Identify unanswered questions and knowledge gaps.
- **CX-06-017** — Permission-controlled AI retrieval from approved knowledge sources.

### 7. AI Agent Copilot

- **CX-07-001** — Draft replies grounded in approved knowledge and authorized customer context.
- **CX-07-002** — Change tone to professional, concise, friendly, or empathetic.
- **CX-07-003** — Correct grammar, spelling, and formatting.
- **CX-07-004** — Translate inbound messages and draft multilingual replies.
- **CX-07-005** — Summarize lengthy interactions, tickets, and prior customer history.
- **CX-07-006** — Generate shift handover notes and resolution summaries.
- **CX-07-007** — Recommend ticket category, priority, tags, and routing.
- **CX-07-008** — Detect intent, urgency, sentiment, and potential escalation.
- **CX-07-009** — Recommend the next best action and relevant SOP steps.
- **CX-07-010** — Surface knowledge-base articles with supporting sources where available.
- **CX-07-011** — Intelligent SOP assistant explaining authorized processes.
- **CX-07-012** — Draft private notes and structured case summaries.
- **CX-07-013** — Detect missing evidence or customer information.
- **CX-07-014** — Recommend a human escalation when agent authority is exceeded.
- **CX-07-015** — Flag potentially incorrect, unsupported, or noncompliant draft statements.
- **CX-07-016** — Require agents to accept, edit, or reject suggestions before sending.
- **CX-07-017** — Capture feedback to evaluate and improve assistant quality.

### 8. AI Customer Support Agent

- **CX-08-001** — Customer-facing AI chat on website, mobile app, and supported messaging channels.
- **CX-08-002** — Natural-language understanding and customer intent detection.
- **CX-08-003** — Answers grounded in approved knowledge and permitted customer data.
- **CX-08-004** — Multilingual conversation support.
- **CX-08-005** — Automated issue categorization and structured information collection.
- **CX-08-006** — Guided troubleshooting and step-by-step customer instructions.
- **CX-08-007** — Personalized answers using authorized account and service details.
- **CX-08-008** — API-enabled actions only for explicitly approved tasks.
- **CX-08-009** — Collect required case context before escalating to a human.
- **CX-08-010** — Transfer to a human agent with full messages, attachments, and AI summary.
- **CX-08-011** — Escalate complaints, sensitive requests, low-confidence answers, and complex issues.
- **CX-08-012** — Configurable policies listing permitted and prohibited AI actions.
- **CX-08-013** — Clearly disclose AI identity and offer a human support option.
- **CX-08-014** — Recognize failed troubleshooting and repeated customer questions.
- **CX-08-015** — Monitor answer confidence, fallback frequency, and escalation outcomes.
- **CX-08-016** — Support text and voice-based interactions where enabled.
- **CX-08-017** — Improve through reviewed conversations and published knowledge changes.

### 9. AI Quality & Conversation Intelligence

- **CX-09-001** — Conversation tagging and topic classification.
- **CX-09-002** — Sentiment detection and identification of dissatisfaction.
- **CX-09-003** — AI-assisted quality scoring using configurable criteria.
- **CX-09-004** — Detect missed troubleshooting steps, inaccuracies, or inappropriate tone.
- **CX-09-005** — Identify compliance-sensitive statements and risky wording.
- **CX-09-006** — Track repeat contacts, unresolved issues, and unnecessary escalation.
- **CX-09-007** — Surface frequent complaints and emerging product issues.
- **CX-09-008** — Suggest fixes for knowledge gaps and outdated help content.
- **CX-09-009** — Identify cases likely to need specialist or management escalation.
- **CX-09-010** — Analyze trends by agent, team, channel, issue, product, and period.
- **CX-09-011** — Support root-cause investigation and recurring-issue detection.
- **CX-09-012** — Predict dissatisfaction or potential churn as advisory indicators.
- **CX-09-013** — Recommend interactions for manual QA review.
- **CX-09-014** — Allow searchable analytics across AI-tagged conversations.
- **CX-09-015** — Manager dashboards for quality trends and remediation opportunities.
- **CX-09-016** — Permit reviewers to correct AI findings and classifications.

### 10. Proactive Customer Engagement & Campaigns

- **CX-10-001** — Targeted email, live chat, SMS, push, and supported messaging campaigns.
- **CX-10-002** — Dynamic segments based on profile, activity, support history, or custom events.
- **CX-10-003** — Welcome campaigns, onboarding sequences, and proactive assistance.
- **CX-10-004** — Activity-triggered messages and lifecycle communications.
- **CX-10-005** — Maintenance notices, incident alerts, and service announcements.
- **CX-10-006** — In-app banners, pop-ups, notifications, and announcements.
- **CX-10-007** — Visitor-based engagement using page or interaction context.
- **CX-10-008** — Scheduled, recurring, and event-triggered campaigns.
- **CX-10-009** — Reusable templates and merge-field personalization.
- **CX-10-010** — Bulk delivery respecting provider limits and permitted messaging windows.
- **CX-10-011** — Communication preferences, consent, and unsubscribe handling.
- **CX-10-012** — Approval rules for sensitive or large-audience communications.
- **CX-10-013** — Delivery, opens, clicks, replies, and conversion analytics where measurable.
- **CX-10-014** — Frequency caps and suppression to avoid unwanted duplicates.
- **CX-10-015** — Re-engagement and customer follow-up journeys.
- **CX-10-016** — Route campaign replies back into the unified inbox and ticket system.

### 11. Customer Feedback & Surveys

- **CX-11-001** — CSAT surveys after tickets, chats, and calls.
- **CX-11-002** — Net Promoter Score (NPS) and Customer Effort Score (CES).
- **CX-11-003** — Thumbs up/down, star, emoji, and numeric rating options.
- **CX-11-004** — Custom survey questions and conditional forms.
- **CX-11-005** — Delivery by email, live chat, web portal, and supported channels.
- **CX-11-006** — Automatic triggers after resolution or other lifecycle events.
- **CX-11-007** — Free-text comments and feedback categories.
- **CX-11-008** — Link feedback to customer, agent, team, ticket, and conversation.
- **CX-11-009** — Escalate negative ratings and customer dissatisfaction.
- **CX-11-010** — Reopen tickets or assign a follow-up for poor experiences.
- **CX-11-011** — Survey delivery, completion, and response-rate tracking.
- **CX-11-012** — CSAT trends by team, agent, channel, product, and period.
- **CX-11-013** — Analyze qualitative comments using AI with human review.
- **CX-11-014** — Apply frequency caps and duplicate-survey prevention.

### 12. Customer Self-Service Portal

- **CX-12-001** — Secure registration, sign-in, and authenticated portal access.
- **CX-12-002** — Create support tickets and select relevant issue types.
- **CX-12-003** — Track status and progress of existing tickets.
- **CX-12-004** — Reply to cases and upload additional documents.
- **CX-12-005** — View historical support requests and relevant conversation records.
- **CX-12-006** — Search knowledge-base articles and troubleshooting instructions.
- **CX-12-007** — Launch live chat or request a human agent.
- **CX-12-008** — Request a callback where that service is available.
- **CX-12-009** — Receive case updates and important notifications.
- **CX-12-010** — View requests for missing evidence or customer action.
- **CX-12-011** — Access published announcements and known incidents.
- **CX-12-012** — Display relevant support-linked account data from authorized integrations.
- **CX-12-013** — Manage language and communication preferences.
- **CX-12-014** — Responsive mobile-friendly interface and brand styling.
- **CX-12-015** — Identity verification for sensitive support requests.
- **CX-12-016** — Submit satisfaction ratings and feedback.

### 13. Analytics, Dashboards & Reporting

- **CX-13-001** — Executive overview of customer experience and service operations.
- **CX-13-002** — Real-time ticket volume, conversation volume, and backlog.
- **CX-13-003** — First-response, next-response, and full resolution times.
- **CX-13-004** — SLA target compliance, near-breaches, and breach counts.
- **CX-13-005** — Live chat response and queue waiting time.
- **CX-13-006** — Missed-call rates and callback timing.
- **CX-13-007** — Ticket status distribution, reopen rates, and aging.
- **CX-13-008** — Agent workload, ownership, and current assignments.
- **CX-13-009** — Team, department, channel, and shift comparisons.
- **CX-13-010** — CSAT, NPS, CES, and QA score reporting.
- **CX-13-011** — Productivity, agent performance, and capacity statistics.
- **CX-13-012** — Handover counts and outstanding follow-up completion.
- **CX-13-013** — First-contact resolution and repeat-contact analysis.
- **CX-13-014** — AI containment, automation, escalations, and human handoffs.
- **CX-13-015** — Trends in complaints, incidents, and issue categories.
- **CX-13-016** — Custom report builder, filters, charts, and calculated metrics.
- **CX-13-017** — Scheduled daily, weekly, and monthly reports.
- **CX-13-018** — Export reports to Excel, CSV, and PDF.
- **CX-13-019** — Permission-controlled dashboard sharing.
- **CX-13-020** — Custom KPI goals and automatic performance alerts.

### 14. Agent Quality Assurance & Coaching

- **CX-14-001** — Configurable QA rubrics and scorecards.
- **CX-14-002** — Accuracy, empathy, communication, process, compliance, and resolution criteria.
- **CX-14-003** — Manual QA for chats, tickets, emails, and calls.
- **CX-14-004** — AI-assisted scoring subject to reviewer oversight.
- **CX-14-005** — Random, risk-based, and targeted interaction sampling.
- **CX-14-006** — Agent-level coaching history and training records.
- **CX-14-007** — Written feedback, improvement guidance, and coaching meetings.
- **CX-14-008** — Coaching actions with deadlines and owners.
- **CX-14-009** — Agent acknowledgement of performance feedback.
- **CX-14-010** — Review disputes, recalibration, and score corrections.
- **CX-14-011** — Compare human evaluations and AI-assisted assessments.
- **CX-14-012** — Identify recurring quality gaps and training needs.
- **CX-14-013** — Recommend training or SOP refresher content.
- **CX-14-014** — Trends by agent, team, and period.
- **CX-14-015** — Recognize consistently strong customer service.
- **CX-14-016** — Track coaching completion and effectiveness.

### 15. Workforce Management

- **CX-15-001** — Agent rosters, shift schedules, and recurring rotation patterns.
- **CX-15-002** — Multiple daily shifts and seven-day operating schedules.
- **CX-15-003** — Timezone-aware schedules and coverage displays.
- **CX-15-004** — Attendance, working status, and agent availability tracking.
- **CX-15-005** — Leave, holidays, time off, and break management.
- **CX-15-006** — Current staffing and workload by support queue.
- **CX-15-007** — Capacity limits for simultaneous chats and active cases.
- **CX-15-008** — Documented shift handover and case transfer workflows.
- **CX-15-009** — Named handover owner and specific follow-up owner.
- **CX-15-010** — Forecast volumes and plan staffing requirements.
- **CX-15-011** — Identify understaffed queues and coverage gaps.
- **CX-15-012** — Balance assignment loads across available agents.
- **CX-15-013** — Agent utilization, workload, and availability reporting.
- **CX-15-014** — Shift-level productivity and SLA analytics.
- **CX-15-015** — Schedule-change notices and internal alerts.
- **CX-15-016** — Additional coverage or overtime tracking where required.

### 16. Administration, Security & Access Control

- **CX-16-001** — Super Admin, Admin, Manager, Team Lead, Agent, Viewer, and custom roles.
- **CX-16-002** — Role-based access control (RBAC) and granular permissions.
- **CX-16-003** — Permissions for customers, inboxes, tickets, reports, and integrations.
- **CX-16-004** — Team, department, and organization structure management.
- **CX-16-005** — Invite, activate, suspend, and deactivate agents.
- **CX-16-006** — Support multiple brands, products, and business units.
- **CX-16-007** — Single sign-on (SSO) and multifactor authentication.
- **CX-16-008** — Session limits, password policies, and device/security settings.
- **CX-16-009** — Tamper-evident audit history for sensitive actions.
- **CX-16-010** — Customer data restrictions and personal-information masking.
- **CX-16-011** — Data retention, export, anonymization, and deletion functions.
- **CX-16-012** — Limit access to sensitive financial or account information.
- **CX-16-013** — Policies for AI actions and human approvals.
- **CX-16-014** — Call recording, screen-sharing, and remote-support access settings.
- **CX-16-015** — Configure SLA, routing, surveys, templates, and automation policies.
- **CX-16-016** — Security alerts and anomalous access monitoring.
- **CX-16-017** — Record communication consent and contact preferences.
- **CX-16-018** — Reusable role templates and permission profiles.

### 17. Integrations, API, Webhooks & Developer Platform

- **CX-17-001** — WhatsApp Business Platform; Facebook Messenger; Instagram Direct Messages and supported comment workflows.
- **CX-17-002** — Telegram, LINE, WeChat, WeCom, and supported additional official messaging channels.
- **CX-17-003** — X and Discord when official integration permissions and use cases allow.
- **CX-17-004** — Custom messaging channel adapters and connectors.
- **CX-17-005** — Two-way messaging, attachments, templates, identity mapping, and delivery events where supported.
- **CX-17-006** — Gmail/Google Workspace and Microsoft Outlook/Microsoft 365.
- **CX-17-007** — IMAP/SMTP accounts and supported email gateways.
- **CX-17-008** — Twilio, compatible SIP telephony, PBX, and calling providers.
- **CX-17-009** — SMS providers and configurable communication gateways.
- **CX-17-010** — Salesforce, HubSpot, Zoho CRM, and Pipedrive.
- **CX-17-011** — Shopify, WooCommerce, and other supported commerce tools.
- **CX-17-012** — Stripe and suitable billing/payment platforms through permission-controlled APIs.
- **CX-17-013** — Slack, Microsoft Teams, Jira, Linear, GitHub, Asana, and ClickUp.
- **CX-17-014** — Google Drive, Google Sheets, Notion, Confluence, and SharePoint.
- **CX-17-015** — Zapier, Make, n8n, and custom workflow services.
- **CX-17-016** — Internal company databases, dashboards, and proprietary systems.
- **CX-17-017** — Public REST API with OpenAPI reference documentation.
- **CX-17-018** — Secure API tokens, OAuth 2.0, and granular permission scopes.
- **CX-17-019** — Incoming and outgoing signed webhooks.
- **CX-17-020** — Event subscriptions for customers, conversations, messages, tickets, assignment, status, and SLA changes.
- **CX-17-021** — Webhook retries, failure review, and replay controls.
- **CX-17-022** — API rate limiting, usage reports, and integration audit logs.
- **CX-17-023** — Idempotency protection to prevent duplicate actions.
- **CX-17-024** — Website live-chat JavaScript SDK, mobile SDKs, and embeddable widgets.
- **CX-17-025** — Custom channel-adapter and external application framework.
- **CX-17-026** — Embedded apps, sidebar widgets, and custom actions inside the agent interface.
- **CX-17-027** — Integration-health dashboard and connection troubleshooting.
- **CX-17-028** — Third-party channel availability and individual features are limited by each provider's APIs, authorizations, messaging policies, and charges.

### 18. System Reliability, Platform Operations & Migration

- **CX-18-001** — Real-time application and service health monitoring.
- **CX-18-002** — Uptime and service-availability dashboards.
- **CX-18-003** — Centralized error tracking, logs, and diagnostics.
- **CX-18-004** — Application and integration performance monitoring.
- **CX-18-005** — Failed-message, failed-job, and delivery-error alerts.
- **CX-18-006** — Automatic retry and recoverable background processing.
- **CX-18-007** — Message delivery tracking and integration failure visibility.
- **CX-18-008** — Queue monitoring for tickets, messages, and asynchronous jobs.
- **CX-18-009** — Internal incident alerts and service notifications.
- **CX-18-010** — Scheduled backup and restoration capability.
- **CX-18-011** — Disaster-recovery controls and operational visibility.
- **CX-18-012** — Import and export of relevant platform records.
- **CX-18-013** — Zendesk migration for tickets, contacts, agents, and knowledge where export permits.
- **CX-18-014** — Crisp migration for contacts, conversations, and knowledge where export permits.
- **CX-18-015** — Preserve historical messages, attachments, timestamps, and references where technically possible.
- **CX-18-016** — Data import reconciliation, validation, and exception reports.
- **CX-18-017** — Duplicate detection and controlled migration mapping.
- **CX-18-018** — Environment and platform configuration controls.
- **CX-18-019** — Planned maintenance announcements and operational history.
- **CX-18-020** — Monitoring for API failures, webhooks, and delayed synchronization.

### 19. Advanced Ticket Types & Linked Case Management

- **CX-19-001** — Standard customer support tickets and internal back-office tickets.
- **CX-19-002** — Problem tickets for recurring issues and task tickets for internal actions.
- **CX-19-003** — Parent-child ticket structures for multi-team cases.
- **CX-19-004** — Relationship links between cases without merging customer records.
- **CX-19-005** — Separate fields, forms, statuses, and SLAs by ticket type.
- **CX-19-006** — Internal ownership and assignment for linked tasks.
- **CX-19-007** — Visibility into parent, child, and dependency progress.
- **CX-19-008** — Optional parent completion when required child work finishes.
- **CX-19-009** — Notifications on related-ticket changes and completions.
- **CX-19-010** — Complete history of case relationships and dependencies.

### 20. Dynamic Forms Inside Chat & Tickets

- **CX-20-001** — Configurable forms embedded in live chat and tickets.
- **CX-20-002** — Pre-chat, offline contact, and issue-specific request forms.
- **CX-20-003** — Conditional questions and dynamic field visibility.
- **CX-20-004** — Required/optional fields, dropdowns, checkboxes, radio buttons, dates, and uploads.
- **CX-20-005** — Field validation and data-entry formatting rules.
- **CX-20-006** — Prepopulate known customer information where authorized.
- **CX-20-007** — Save submissions against conversations and related tickets.
- **CX-20-008** — Trigger ticket creation, categorization, or routing from form responses.
- **CX-20-009** — Request missing information and supporting documents within chat.
- **CX-20-010** — Reusable multi-channel forms where supported.
- **CX-20-011** — Multi-step forms with clear progress and completion states.
- **CX-20-012** — Restricted storage and handling for sensitive responses.

### 21. Incident & Mass-Issue Management

- **CX-21-001** — Create major incident records and classify impact and severity.
- **CX-21-002** — Link large numbers of affected customer tickets to an incident.
- **CX-21-003** — Assign an incident coordinator and participating teams.
- **CX-21-004** — Track investigation, updates, milestones, and resolution.
- **CX-21-005** — Show active incidents to agents to prevent redundant investigation.
- **CX-21-006** — Detect unusual spikes in common issue categories.
- **CX-21-007** — Notify affected customers through available channels.
- **CX-21-008** — Publish incident notices to help centers and portals.
- **CX-21-009** — Bulk-update all incident-linked tickets.
- **CX-21-010** — Resolve or follow up linked cases when the incident is fixed.
- **CX-21-011** — Maintain incident timeline and internal collaboration notes.
- **CX-21-012** — Report incident response time, resolution, and recurring causes.

### 22. Process Blueprint & Approval Workflows

- **CX-22-001** — Visual process designer with customizable stages and transitions.
- **CX-22-002** — Mandatory actions before moving from one stage to the next.
- **CX-22-003** — Required fields, evidence, or documents at selected stages.
- **CX-22-004** — Single-step and multilevel approval chains.
- **CX-22-005** — Manager approval for restricted or sensitive actions.
- **CX-22-006** — Conditional authorization according to request type or amount.
- **CX-22-007** — Role-based approvers and delegation rules.
- **CX-22-008** — Rejection, correction, and resubmission paths.
- **CX-22-009** — Automatically route the case to the next responsible team.
- **CX-22-010** — Reminders or escalation for pending approvals.
- **CX-22-011** — Approval history with user identity and timestamps.
- **CX-22-012** — Customer updates where stage changes are public.
- **CX-22-013** — Downstream automated steps after approved actions.
- **CX-22-014** — Process compliance and bottleneck reporting.

### 23. Live Chat Calling, Screen Sharing & Remote Assistance

- **CX-23-001** — Customer-initiated and agent-initiated voice calls from live chat.
- **CX-23-002** — Customer-initiated and agent-initiated video calls from live chat.
- **CX-23-003** — Browser-based real-time calling with supported network and device permissions.
- **CX-23-004** — Call invitation, accept, reject, cancel, and end actions.
- **CX-23-005** — Microphone and camera permissions, mute, camera toggle, and device selection.
- **CX-23-006** — Call duration, participants, and linked interaction history.
- **CX-23-007** — Missed-call handling and callback requests.
- **CX-23-008** — Agent transfer and escalation for active calls where supported.
- **CX-23-009** — Optional call recording with explicit applicable consent.
- **CX-23-010** — Call transcription and AI-generated post-call summaries.
- **CX-23-011** — Attach the call to the current conversation or ticket.
- **CX-23-012** — Create a new ticket from a call or append the call to an existing case.
- **CX-23-013** — Customer shares screen with agent; agent shares screen with customer.
- **CX-23-014** — Request, approve, and revoke screen-sharing sessions inside chat.
- **CX-23-015** — Share screen, browser tab, or application window as browser permissions permit.
- **CX-23-016** — Explicit consent and clear indication while sharing is active.
- **CX-23-017** — Pause, resume, and stop screen sharing at any time.
- **CX-23-018** — Share screens during supported audio/video calls.
- **CX-23-019** — Co-browsing of supported website experiences.
- **CX-23-020** — Optional on-screen annotations and visual guidance.
- **CX-23-021** — Separate opt-in authorization for any permitted remote device control.
- **CX-23-022** — Session logging, privacy safeguards, and recording controls.
- **CX-23-023** — End shared access automatically when sessions terminate.

### 24. Guided Conversations & Interactive Troubleshooting

- **CX-24-001** — Drag-and-drop troubleshooting flow builder.
- **CX-24-002** — Branching decision trees based on customer answers.
- **CX-24-003** — Step-by-step guided instructions with checkpoints.
- **CX-24-004** — Interactive buttons, menus, and quick-reply prompts.
- **CX-24-005** — Different guidance by issue type, product, or account context.
- **CX-24-006** — Collect structured customer information at appropriate stages.
- **CX-24-007** — Display relevant articles, screenshots, and videos.
- **CX-24-008** — Ask whether the attempted fix solved the problem.
- **CX-24-009** — Proceed to another solution when a step fails.
- **CX-24-010** — Escalate to a human or create a ticket as required.
- **CX-24-011** — Resume a partially completed guide.
- **CX-24-012** — Multilingual guides and reusable templates.
- **CX-24-013** — Flow completion, abandonment, and failure analytics.
- **CX-24-014** — Contextual AI recommendations during troubleshooting.

### 25. Community Forum & Customer Q&A

- **CX-25-001** — Public or authenticated customer discussion spaces.
- **CX-25-002** — Topics, categories, questions, and threaded replies.
- **CX-25-003** — Suggest ideas and discuss product questions.
- **CX-25-004** — Upvotes, likes, and other reactions.
- **CX-25-005** — Mark accepted answers and community solutions.
- **CX-25-006** — Search all community discussions.
- **CX-25-007** — Agent, product-team, and moderator participation.
- **CX-25-008** — Pin and highlight high-value discussions.
- **CX-25-009** — Content moderation, spam reports, and user restrictions.
- **CX-25-010** — Contribution recognition and community reputation badges.
- **CX-25-011** — Convert unresolved discussions into support tickets.
- **CX-25-012** — Promote useful answers into approved help-center articles.
- **CX-25-013** — Reply and mention notifications.
- **CX-25-014** — Community engagement and resolution analytics.

### 26. Time Tracking & Effort Analysis

- **CX-26-001** — Manual time logging on tickets and internal tasks.
- **CX-26-002** — Optional active-work timer with start, pause, resume, and stop.
- **CX-26-003** — Multiple agents can record time on the same ticket.
- **CX-26-004** — Categorize effort as investigation, reply, escalation, follow-up, or other work.
- **CX-26-005** — Capture internal back-office work time.
- **CX-26-006** — Measure effort across shifts and handovers.
- **CX-26-007** — Compare estimated and actual effort.
- **CX-26-008** — Optional billable/non-billable classification.
- **CX-26-009** — Supervisor review and correction of submitted time.
- **CX-26-010** — Average handling effort by issue type, agent, and team.
- **CX-26-011** — Investigate effort spent on reopened or repeat cases.
- **CX-26-012** — Export time reports and resource summaries.
- **CX-26-013** — Optional internal cost analysis using configurable rates.

### 27. Product Onboarding & In-App Guidance

- **CX-27-001** — Interactive product tours and guided walkthroughs.
- **CX-27-002** — In-app onboarding checklists with progress tracking.
- **CX-27-003** — Contextual tooltips and feature explanations.
- **CX-27-004** — Welcome banners, announcements, and discovery prompts.
- **CX-27-005** — Guided assistance for key product workflows.
- **CX-27-006** — Personalized onboarding by customer segment or account type.
- **CX-27-007** — Activity-based messages and nudges.
- **CX-27-008** — Embedded videos, help articles, and support links.
- **CX-27-009** — In-app help that opens contextual support.
- **CX-27-010** — Push reminders and onboarding follow-ups.
- **CX-27-011** — Completion, drop-off, and abandonment analytics.
- **CX-27-012** — Dismiss, postpone, and resume onboarding controls.
- **CX-27-013** — Localized content and language options.
- **CX-27-014** — Run A/B tests on onboarding flows.

### 28. Campaign Experiments, A/B Testing & Customer Journeys

- **CX-28-001** — A/B testing of email subjects, message content, and templates.
- **CX-28-002** — Experiments for chat greetings, widgets, banners, and onboarding prompts.
- **CX-28-003** — Alternate versions of customer engagement journeys.
- **CX-28-004** — Dynamic segmentation and eligible audience targeting.
- **CX-28-005** — Randomized/control-group audience allocation.
- **CX-28-006** — Define measurable goals and conversion events.
- **CX-28-007** — Multi-step journeys with timed waits and event-based branching.
- **CX-28-008** — Frequency caps, suppression, and consent-aware delivery.
- **CX-28-009** — Merge fields and customer-specific personalization.
- **CX-28-010** — Trigger follow-ups from customer activity or responses.
- **CX-28-011** — Compare variant performance and conversion results.
- **CX-28-012** — Experiment dashboards with relevant statistics.
- **CX-28-013** — Pause, resume, or stop experiments and journeys.
- **CX-28-014** — Approval gates for launching new campaigns.

### 29. Advanced AI Testing, Simulation & AI Command Center

- **CX-29-001** — Central AI Command Center covering active AI agents and workflows.
- **CX-29-002** — Live AI conversation and escalation oversight.
- **CX-29-003** — Human-handoff reporting and AI resolution monitoring.
- **CX-29-004** — Pre-publication testing of prompts, policies, and knowledge changes.
- **CX-29-005** — Simulated customer interactions and challenging test scenarios.
- **CX-29-006** — Automated tests of answer correctness and relevance.
- **CX-29-007** — Identify hallucinations, missing evidence, and unsupported answers.
- **CX-29-008** — Test compliance with internal policies and prohibited-action rules.
- **CX-29-009** — Review source usage and knowledge retrieval quality.
- **CX-29-010** — Compare prompt, model, and knowledge-base versions.
- **CX-29-011** — Track latency, model usage, and AI operating costs.
- **CX-29-012** — AI containment, deflection, escalation, and failure dashboards.
- **CX-29-013** — Human review and correction of bad outputs.
- **CX-29-014** — Collect failures as repeatable regression tests.
- **CX-29-015** — Alerts for quality deterioration and recurring AI mistakes.
- **CX-29-016** — Approval, publishing, rollback, and version tracking for AI configuration.
- **CX-29-017** — Identify common failure themes and missing knowledge.

### 30. AI Image, Screenshot & Document Understanding

- **CX-30-001** — Analyze customer-uploaded screenshots and images.
- **CX-30-002** — Read supported documents and attachments.
- **CX-30-003** — Recognize visible error messages and app states.
- **CX-30-004** — Extract relevant text from images where technically supported.
- **CX-30-005** — Summarize screenshot content for human support agents.
- **CX-30-006** — Recommend troubleshooting based on observed issues.
- **CX-30-007** — Suggest issue category using the attached evidence.
- **CX-30-008** — Compare images against approved documentation where possible.
- **CX-30-009** — Summarize relevant uploaded-document content.
- **CX-30-010** — Detect missing details required for investigation.
- **CX-30-011** — Image-aware responses in eligible AI conversations.
- **CX-30-012** — Redact or protect sensitive visual information where possible.
- **CX-30-013** — Request human review when images are ambiguous or low-quality.
- **CX-30-014** — Link AI analysis with the original attachment and case history.

### 31. Custom Objects & Modules

- **CX-31-001** — Define custom data objects and custom field types.
- **CX-31-002** — Configure relationships among custom objects, customers, and tickets.
- **CX-31-003** — Link custom records directly to conversations and case histories.
- **CX-31-004** — Search, filter, and create views for custom records.
- **CX-31-005** — Build custom create/edit forms.
- **CX-31-006** — Apply permission rules for object types and individual fields.
- **CX-31-007** — Configure statuses, lifecycle flows, and validations.
- **CX-31-008** — Trigger workflow automation based on custom-object changes.
- **CX-31-009** — REST API access and webhook subscriptions for custom records.
- **CX-31-010** — Reporting, dashboards, and export for custom-object data.
- **CX-31-011** — Import records from business systems.
- **CX-31-012** — Example objects: payment investigation, onboarding review, account-verification request, or service application.

### 32. Extension Marketplace & Embedded Applications

- **CX-32-001** — Searchable application and extension directory.
- **CX-32-002** — Install, enable, disable, update, and remove extensions.
- **CX-32-003** — Private extensions for organization-specific workflows.
- **CX-32-004** — Approved third-party extension support.
- **CX-32-005** — Embedded sidebar panels in tickets and customer profiles.
- **CX-32-006** — Custom actions and buttons inside agent workspaces.
- **CX-32-007** — Read external records through permitted integrations.
- **CX-32-008** — Trigger approved external actions from extension interfaces.
- **CX-32-009** — Secure OAuth connections where relevant.
- **CX-32-010** — Fine-grained permissions for extension scopes and access.
- **CX-32-011** — Extension versions, updates, diagnostics, and error reporting.
- **CX-32-012** — Developer guides, templates, and extension lifecycle tools.
- **CX-32-013** — Enable apps for specific teams or the full organization.
- **CX-32-014** — Administrative installation approval and governance.

### 33. Customer-Facing Ticket Progress & Status Updates

- **CX-33-001** — Customer-visible progress and status of each support request.
- **CX-33-002** — Configurable stages such as Received, Under Review, Awaiting Information, In Progress, and Resolved.
- **CX-33-003** — Notify customers when public status changes.
- **CX-33-004** — Request documents or information through a secure reply flow.
- **CX-33-005** — Allow customer replies and public case comments.
- **CX-33-006** — Keep internal agent notes hidden from customers.
- **CX-33-007** — Display a customer-facing timeline of meaningful milestones.
- **CX-33-008** — Show the next planned update time when an approved estimate exists.
- **CX-33-009** — Send resolution and reopening notifications.
- **CX-33-010** — Schedule post-resolution follow-ups where appropriate.
- **CX-33-011** — Optional customer acknowledgement of completed work.
- **CX-33-012** — Consistent updates across portal, email, and supported channels.
- **CX-33-013** — Configure notification frequency to prevent overload.
- **CX-33-014** — Collect customer feedback after case completion.

### 34. Support Gamification & Agent Engagement

- **CX-34-001** — Award points for qualifying support activities using transparent configurable rules.
- **CX-34-002** — Score resolved issues, positive CSAT, strong QA, and SLA performance.
- **CX-34-003** — Bonus recognition for complex resolutions, teamwork, and helping colleagues.
- **CX-34-004** — Accumulate experience points (XP) and optional achievement levels.
- **CX-34-005** — Customize scoring by role, team, challenge, or activity.
- **CX-34-006** — Derive points from verified support metrics and activity events.
- **CX-34-007** — Maintain a traceable points history and adjustment log.
- **CX-34-008** — Achievement badges for support milestones and professional growth.
- **CX-34-009** — Individual and team trophies.
- **CX-34-010** — Quality, customer satisfaction, and SLA recognition.
- **CX-34-011** — Teamwork, collaboration, and knowledge-sharing awards.
- **CX-34-012** — Weekly, monthly, quarterly, and yearly achievements.
- **CX-34-013** — Custom achievement artwork, naming, and criteria.
- **CX-34-014** — Individual and team/department leaderboards.
- **CX-34-015** — Weekly, monthly, and configurable-period rankings.
- **CX-34-016** — Competitions focused on CSAT, QA, SLA, and case quality.
- **CX-34-017** — Seasonal contests, special competitions, and progress goals.
- **CX-34-018** — Personal achievements and challenge-progress dashboards.
- **CX-34-019** — Shared team goals and group achievements.
- **CX-34-020** — Fair comparisons adjusted for shift, role, workload, complexity, or tenure where appropriate.
- **CX-34-021** — Optional private rankings and restricted visibility for sensitive metrics.
- **CX-34-022** — Daily, weekly, monthly, and event-based missions.
- **CX-34-023** — Individual and group challenges and measurable milestones.
- **CX-34-024** — Manager-created skill improvement or service challenges.
- **CX-34-025** — Coaching/training completion awards.
- **CX-34-026** — Knowledge-base contribution and SOP improvement challenges.
- **CX-34-027** — Challenge completion messages and digital rewards.
- **CX-34-028** — Configure points, award rules, eligibility, and competitions.
- **CX-34-029** — Set achievement milestones and campaign dates.
- **CX-34-030** — Pause, close, or reset challenges.
- **CX-34-031** — Review source activity behind each awarded score.
- **CX-34-032** — Approve manual recognition and audited adjustments.
- **CX-34-033** — Track participation, engagement, and competition analytics.
- **CX-34-034** — Link recognition to QA, coaching, and staff development.
- **CX-34-035** — Do not reward raw speed or ticket volume alone.
- **CX-34-036** — Balance metrics around quality, CSAT, adherence, and successful resolution.
- **CX-34-037** — Detect or exclude artificial duplicate tickets and premature closures.
- **CX-34-038** — Account for ticket complexity, role expectations, shift differences, and workload.
- **CX-34-039** — Do not punish approved leave or planned absence through unfair scoring.
- **CX-34-040** — Flag suspicious or manipulated point accumulation.
- **CX-34-041** — Publish scoring rules and provide correction or appeal mechanisms.
- **CX-34-042** — Permit meaningful recognition without mandatory public competition.
- **CX-34-043** — Include accessibility and opt-out/visibility controls.

## Added Zoho Desk capability reconciliation

The benchmark adds the functional families below. Related module links are candidates for detailed equivalence review, not assertions that every requirement implements the vendor feature. Regional/API availability, providers, media, AI and native configuration need separate acceptance. The visible pricing page currently ends at Enterprise, while comparison markup also mentions Ultimate; that discrepancy remains open. A complete edition-by-edition row audit remains unfinished. See [machine-readable register](ZOHO_PARITY.json).

| ID | Functional target | Related catalogue modules | Source |
| --- | --- | --- | --- |
| ZD-001 | Scoped ticket lifecycle | 2 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-002 | Private collaboration and external side conversations | 1, 2, 4 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-003 | Resolution capture and article promotion | 2, 6 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-004 | Tags, spam handling and ticket organization | 1, 2 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-005 | Merge, split, clone and linked cases | 2, 19 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-006 | Following, pinning and read state | 1, 4 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-007 | Ownership, sharing and approvals | 2, 16, 22 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-008 | Bulk and scheduled dispatch with outbox | 2, 4, 5 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-009 | Rich composition, drafts and reusable replies | 1, 4 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-010 | Search, shortcuts and work queues | 1, 4 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-011 | Agent collision and live collaboration | 1, 4 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-012 | Voice, IVR and call history | 1, 17, 23 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-013 | Omnichannel transport and conversation continuity | 1, 17 | [Official reference](https://help.zoho.com/portal/en/kb/desk/support-channels/instant-messaging/general/articles/introduction-to-instant-messaging) |
| ZD-014 | WhatsApp templates and account coexistence | 1, 17 | [Official reference](https://help.zoho.com/portal/en/kb/desk/support-channels/instant-messaging/whatsapp/articles/integrating-whatsapp-with-zoho-desk) |
| ZD-015 | WhatsApp inbound and outbound calls | 1, 17, 23 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-016 | Arattai adapter | 17 | [Official reference](https://help.zoho.com/portal/en/kb/desk/support-channels/instant-messaging/arattai/articles/integrating-arattai-business-with-instant-messaging) |
| ZD-017 | WeCom adapter | 17 | [Official reference](https://help.zoho.com/portal/en/kb/desk/support-channels/instant-messaging/wecom/articles/wecom-integration-in-instant-messaging) |
| ZD-018 | Messaging bots, transfers and surveys | 1, 8, 11 | [Official reference](https://help.zoho.com/portal/en/kb/desk/support-channels/instant-messaging/general/articles/introduction-to-instant-messaging) |
| ZD-019 | Website and mobile support widgets | 1, 12, 17, 23 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-020 | Rules, macros and timer automation | 5 | [Official reference](https://www.zoho.com/desk/automation.html) |
| ZD-021 | Direct, sequential, workload and skill routing | 5, 15 | [Official reference](https://www.zoho.com/desk/automation.html) |
| ZD-022 | Service commitments and escalation | 2, 5, 15 | [Official reference](https://www.zoho.com/desk/automation.html) |
| ZD-023 | Visual process transitions | 22 | [Official reference](https://help.zoho.com/portal/en/kb/desk/automation/blueprint/articles/creating-a-blueprint-in-zoho-desk) |
| ZD-024 | Conditional automation orchestration | 5, 22 | [Official reference](https://www.zoho.com/desk/automation.html) |
| ZD-025 | Guided self-service flows | 8, 20, 24 | [Official reference](https://www.zoho.com/desk/self-service.html) |
| ZD-026 | Public and internal knowledge | 6 | [Official reference](https://www.zoho.com/desk/self-service.html) |
| ZD-027 | Branded multilingual help centers | 6, 12, 16 | [Official reference](https://www.zoho.com/desk/self-service.html) |
| ZD-028 | Customer community | 25 | [Official reference](https://www.zoho.com/desk/self-service.html) |
| ZD-029 | Customer ticket portal | 12, 33 | [Official reference](https://www.zoho.com/desk/self-service.html) |
| ZD-030 | AI-assisted response and writing | 7 | [Official reference](https://help.zoho.com/portal/en/kb/desk/zia/overview/articles/understanding-zia-s-capabilities) |
| ZD-031 | Summaries, sentiment, tone and topics | 7, 9 | [Official reference](https://help.zoho.com/portal/en/kb/desk/zia/overview/articles/understanding-zia-s-capabilities) |
| ZD-032 | AI categorization and field extraction | 5, 7, 9 | [Official reference](https://help.zoho.com/portal/en/kb/desk/zia/overview/articles/understanding-zia-s-capabilities) |
| ZD-033 | Knowledge-grounded autonomous assistance | 8, 29 | [Official reference](https://help.zoho.com/portal/en/kb/desk/zia/overview/articles/understanding-zia-s-capabilities) |
| ZD-034 | AI service diagnostics | 9, 13, 29 | [Official reference](https://help.zoho.com/portal/en/kb/desk/zia/overview/articles/understanding-zia-s-capabilities) |
| ZD-035 | Customer and account records | 3, 16 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-036 | Operational metrics and custom reporting | 13 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-037 | Knowledge, messaging and process analytics | 6, 13, 22, 25 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-038 | Mobile agent and supervisor work | 4, 13, 17 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-039 | Custom records and related data | 31 | [Official reference](https://help.zoho.com/portal/en/kb/desk/customization/modules/articles/customizing-standard-modules-zoho-desk) |
| ZD-040 | Isolated configuration sandboxes | 18, 31 | [Official reference](https://help.zoho.com/portal/en/kb/desk/data-administration/sandbox/articles/working-with-sandbox-in-zoho-desk) |
| ZD-041 | API, SDK and embedded extensions | 17, 32 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-042 | Security, audit and privacy | 16, 18 | [Official reference](https://www.zoho.com/desk/features.html) |
| ZD-043 | Agent engagement and quality safeguards | 14, 34 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |
| ZD-044 | Effort and optional billable time | 26 | [Official reference](https://www.zoho.com/desk/pricing-comparison.html) |

## What counts as delivered

A target needs an implemented path, permission/visibility checks, meaningful acceptance evidence, failure and receipt recovery where writes occur, and live-provider qualification where an external service is involved. A screenshot, route, upstream feature name, fixture scanner or queued reply does not satisfy that gate. No original requirement is removed by a vendor comparison.
