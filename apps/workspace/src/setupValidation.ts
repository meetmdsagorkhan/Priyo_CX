// Increment 26 — Settings / admin: shared validation + the searchable Setup index.
// Pure functions only, so the node test suite can exercise them without React.

export type SetupPageId =
  | 'organisation' | 'people' | 'custom' | 'data' | 'dev' | 'privacy' | 'personal' | 'helpdesk' | 'channels' | 'import'

export type SetupIndexEntry = {
  id: string
  section: string
  title: string
  blurb: string
  keywords: string
} & (
  // A page inside Setup: the result opens it.
  {page: SetupPageId; href?: undefined} |
  // D14 — an Admin shortcut: team, access and automation live outside
  // Setup, so the result is a plain link to where the thing lives.
  {href: string; page?: undefined}
)

export const SETUP_INDEX: SetupIndexEntry[] = [
  {id: 'staff', page: 'helpdesk', section: 'Helpdesk', title: 'Staff and departments', blurb: 'Invite agents and administrators, department access, switch people off.', keywords: 'agent invite staff department group access administrator deactivate unlock'},
  {id: 'email-mailboxes', page: 'channels', section: 'Channels', title: 'Email', blurb: 'Mailboxes the helpdesk reads (IMAP) and sends from (SMTP).', keywords: 'email mailbox imap smtp relay gmail outlook zoho app password'},
  {id: 'messengers', page: 'channels', section: 'Channels', title: 'Messengers', blurb: 'WhatsApp, Facebook Messenger, Instagram and Telegram connections and webhooks.', keywords: 'whatsapp messenger facebook instagram telegram bot token webhook meta channel'},
  {id: 'website-chat', page: 'channels', section: 'Channels', title: 'Website chat', blurb: 'Live chat in the support widget: switch it on, limits, install script.', keywords: 'live chat website widget visitor chat queue agents available'},
  {id: 'zendesk-import', page: 'import', section: 'Data', title: 'Import from Zendesk', blurb: 'Copy customers, tickets, conversations and files in from Zendesk, read-only; keep catching up until the cut-over.', keywords: 'zendesk import migrate migration history tickets customers api token move'},
  {id: 'send-log', page: 'channels', section: 'Channels', title: 'Send log', blurb: 'Every email and messenger message sent, with decisions for uncertain sends.', keywords: 'send log outbox delivery uncertain failed resend bounce'},
  {id: 'channel-advanced', page: 'channels', section: 'Channels', title: 'Advanced settings', blurb: 'Tries, time-outs, attachment size, mail checking interval, automatic email texts, provider addresses.', keywords: 'retry backoff timeout attachment size acknowledgement template graph api version'},
  {id: 'saved-replies', page: 'helpdesk', section: 'Helpdesk', title: 'Saved replies', blurb: 'Ready-made answers agents insert into replies.', keywords: 'saved reply canned response text module template'},
  {id: 'helpdesk-switches', page: 'helpdesk', section: 'Helpdesk', title: 'Helpdesk switches', blurb: 'Acknowledgements, notifications, portal sign-up and password reset.', keywords: 'settings acknowledgement auto reply notification signup registration password reset'},
  {id: 'two-step', page: 'helpdesk', section: 'Helpdesk', title: 'Two-step sign-in', blurb: 'Protect your account with a code from your phone.', keywords: 'two-step 2fa mfa totp authenticator security code'},
  {id: 'company', page: 'organisation', section: 'Organisation', title: 'Company', blurb: 'Name, contact, currency and locale for this workspace.', keywords: 'company organisation name currency BDT locale phone address'},
  {id: 'rebranding', page: 'organisation', section: 'Organisation', title: 'Rebranding', blurb: 'Customer portal name, colours and footer.', keywords: 'brand logo colours portal theme rebrand'},
  {id: 'business-hours', page: 'organisation', section: 'Organisation', title: 'Business hours', blurb: 'Named opening calendars with timezone and holiday lists.', keywords: 'hours calendar timezone opening working schedule'},
  {id: 'holiday-lists', page: 'organisation', section: 'Organisation', title: 'Holiday lists', blurb: 'Shared holiday dates used by every business-hours calendar.', keywords: 'holiday public holiday dates list'},
  {id: 'products', page: 'organisation', section: 'Organisation', title: 'Products', blurb: 'The product catalogue tickets and contracts can point at.', keywords: 'product catalogue sku category'},
  {id: 'happiness', page: 'organisation', section: 'Organisation', title: 'Customer happiness', blurb: 'Satisfaction ratings, Good / Okay / Bad, and what a bad rating does.', keywords: 'csat satisfaction rating survey happy good bad reopen'},
  {id: 'gamescope', page: 'organisation', section: 'Organisation', title: 'Quality board', blurb: 'Team quality leaderboard.', keywords: 'leaderboard gamification quality board'},
  {id: 'agents', page: 'people', section: 'People & access', title: 'Agents', blurb: 'Agent directory. Add or deactivate agents in Priyo Helpdesk.', keywords: 'agent user directory admin role'},
  {id: 'teams', page: 'people', section: 'People & access', title: 'Teams', blurb: 'Teams, their members and which channels they take.', keywords: 'team group members assignment channels'},
  {id: 'roles', page: 'people', section: 'People & access', title: 'Roles', blurb: 'Roles and who holds them.', keywords: 'role hierarchy CEO manager permissions'},
  {id: 'profiles', page: 'people', section: 'People & access', title: 'Profiles', blurb: 'Permission profiles: which modules each profile can read or change.', keywords: 'profile permissions access read write'},
  {id: 'data-sharing', page: 'people', section: 'People & access', title: 'Data sharing', blurb: 'Who can see which group’s tickets.', keywords: 'sharing visibility data access group'},
  {id: 'modules-tabs', page: 'custom', section: 'Customisation', title: 'Modules & tabs', blurb: 'Show or hide modules, and add custom tabs.', keywords: 'module tab hide show customise navigation'},
  {id: 'layouts-fields', page: 'custom', section: 'Customisation', title: 'Layouts & fields', blurb: 'Ticket layouts, custom fields, layout rules, validation rules, dependencies and field permissions.', keywords: 'layout field builder form validation rule dependency permission search status'},
  {id: 'general', page: 'custom', section: 'Customisation', title: 'General settings', blurb: 'Timezone, date format, language and ticket numbering.', keywords: 'general timezone date format language prefix week'},
  {id: 'notifications', page: 'custom', section: 'Customisation', title: 'Notifications', blurb: 'Who is told about which ticket event, and with which template.', keywords: 'notification alert email rule event sla'},
  {id: 'languages', page: 'custom', section: 'Customisation', title: 'Languages', blurb: 'English and Bengali for the portal and widget.', keywords: 'language english bengali bn locale translation'},
  {id: 'skills', page: 'custom', section: 'Customisation', title: 'Skills', blurb: 'Skills agents can hold, used by routing.', keywords: 'skill routing expertise assign agent'},
  {id: 'time-tracking', page: 'custom', section: 'Customisation', title: 'Time tracking', blurb: 'Billable defaults, rounding and cost rates.', keywords: 'time billable cost rate rounding hours'},
  {id: 'email-templates', page: 'custom', section: 'Customisation', title: 'Email templates', blurb: 'Notification templates for agents, contacts and teams.', keywords: 'email template notification variable subject body'},
  {id: 'ticket-templates', page: 'custom', section: 'Customisation', title: 'Ticket templates', blurb: 'Prefilled new-ticket forms, optionally shown to contacts.', keywords: 'ticket template prefilled form portal'},
  {id: 'sandbox', page: 'data', section: 'Data', title: 'Sandbox', blurb: 'Request a sandbox refresh. Priyo has no second environment yet.', keywords: 'sandbox test environment copy refresh'},
  {id: 'backups', page: 'data', section: 'Data', title: 'Data backup', blurb: 'Backup schedules, verification records and the restore drill.', keywords: 'backup restore drill verify checksum schedule'},
  {id: 'migration', page: 'data', section: 'Data', title: 'Migration', blurb: 'Field mappings and preview-only import jobs from other help desks.', keywords: 'migration zwitch import zendesk crisp csv mapping'},
  {id: 'bulk-log', page: 'data', section: 'Data', title: 'Bulk action log', blurb: 'Every bulk ticket update, from the audit chain.', keywords: 'bulk log history action audit'},
  {id: 'exports', page: 'data', section: 'Data', title: 'Exports', blurb: 'Bulk export job manifests.', keywords: 'export csv download data'},
  {id: 'recycle-bin', page: 'data', section: 'Data', title: 'Recycle bin', blurb: 'Restore or permanently remove deleted setup records.', keywords: 'recycle bin trash restore delete purge'},
  {id: 'connections', page: 'dev', section: 'Developer', title: 'Connections', blurb: 'Generic third-party API connections. Channel connections live elsewhere.', keywords: 'connection oauth api third party provider secret'},
  {id: 'functions', page: 'dev', section: 'Developer', title: 'Functions', blurb: 'Custom function definitions. Stored, never executed here.', keywords: 'function code deluge custom script trigger'},
  {id: 'webhooks', page: 'dev', section: 'Developer', title: 'Webhooks', blurb: 'Outbound subscriptions and HMAC-verified inbound receivers.', keywords: 'webhook subscription endpoint event hmac inbound'},
  {id: 'mobile', page: 'dev', section: 'Developer', title: 'Mobile', blurb: 'Mobile app configuration: deep links and push.', keywords: 'mobile app push fcm apns deep link'},
  {id: 'extensions', page: 'dev', section: 'Developer', title: 'Extensions', blurb: 'Extensions already installed. The marketplace is a separate build.', keywords: 'extension installed app marketplace addon'},
  {id: 'dsr', page: 'privacy', section: 'Privacy & security', title: 'Data subject requests', blurb: 'Access, correction, portability and erasure requests, due in 30 days.', keywords: 'dsr gdpr data subject erasure access portability rectification'},
  {id: 'read-receipts', page: 'privacy', section: 'Privacy & security', title: 'Read receipts', blurb: 'Which channels report delivery and reads.', keywords: 'read receipt delivery seen timeline'},
  {id: 'audit-log', page: 'privacy', section: 'Privacy & security', title: 'Audit log', blurb: 'Who did what, when — with tamper-evident verification.', keywords: 'audit log history verify chain security'},
  {id: 'attachments', page: 'privacy', section: 'Privacy & security', title: 'Attachments control', blurb: 'Size limits and allowed or blocked file types.', keywords: 'attachment file type size scan quarantine'},
  {id: 'trusted-domains', page: 'privacy', section: 'Privacy & security', title: 'Trusted domains', blurb: 'Domains the widget, portal and API may be embedded on.', keywords: 'trusted domain allowlist origin widget portal'},
  {id: 'email-recipients', page: 'privacy', section: 'Privacy & security', title: 'Email recipients', blurb: 'Which addresses and domains outbound mail may go to.', keywords: 'email recipient allow block outbound address'},
  {id: 'anonymization', page: 'privacy', section: 'Privacy & security', title: 'PII anonymization', blurb: 'Anonymization policy and bulk jobs for bridge-held data.', keywords: 'anonymize pii mask hash delete privacy'},
  {id: 'allow-block', page: 'privacy', section: 'Privacy & security', title: 'Allowlist & blocklist', blurb: 'Global allow and block entries for email, domain, IP and user.', keywords: 'allowlist blocklist block allow ip spam'},
  {id: 'my-profile', page: 'personal', section: 'Personal', title: 'My profile', blurb: 'Your own profile as the workspace sees it.', keywords: 'profile me account agent'},
  {id: 'my-information', page: 'personal', section: 'Personal', title: 'My information', blurb: 'Your job title, phone, location and bio.', keywords: 'information contact details bio title'},
  {id: 'workstation', page: 'personal', section: 'Personal', title: 'Workstation', blurb: 'Your own layout defaults: queue, density, columns and inspector tab.', keywords: 'workstation layout defaults queue density columns theme'},
  // D14 — Admin shortcuts (SetupHome's "Admin shortcuts" section, now
  // part of the searchable index so "SLA" finds SLA policies instead of
  // only the substring false positives "eSLAtion" / "tranSLAtion").
  {id: 'shortcut-team-access', href: '#setup/people', section: 'Admin shortcuts', title: 'Team & access', blurb: 'Agents, teams, roles, profiles and data sharing — Setup › People.', keywords: 'team access agents teams roles profiles data sharing'},
  {id: 'shortcut-sla-policies', href: '#operations/sla', section: 'Admin shortcuts', title: 'SLA policies', blurb: 'First-response, update and resolution targets per department — Operations › SLA policies.', keywords: 'sla first response update resolution target policy department service level agreement'},
  {id: 'shortcut-routing-rules', href: '#operations/routing', section: 'Admin shortcuts', title: 'Routing rules', blurb: 'Keyword, skill and capacity rules for Auto-route — Operations › Routing rules.', keywords: 'routing rule keyword skill capacity auto-route assign'},
  {id: 'shortcut-macros', href: '#operations/macros', section: 'Admin shortcuts', title: 'Macros', blurb: 'One-click ticket actions — Operations › Macros.', keywords: 'macro one-click ticket action'},
  {id: 'shortcut-automation', href: '#operations/automation', section: 'Admin shortcuts', title: 'Automation', blurb: 'Workflows, assignment rules, processes, supervisor rules and schedules — Operations › Automation.', keywords: 'automation workflow assignment rule process supervisor schedule'},
]

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function searchSetupIndex(query: string): SetupIndexEntry[] {
  const needle = query.trim().toLowerCase()
  if (!needle) return SETUP_INDEX
  const words = needle.split(/\s+/)
  // D14 — word-boundary-aware ranking: a word that starts a word in the
  // title outranks one in keywords/section, which outranks one in the
  // blurb, which outranks a bare substring ("sla" inside "translation"
  // is a substring hit only). Every query word must match somewhere.
  // Within a score, index order is kept (Array.sort is stable).
  const scored: {entry: SetupIndexEntry; score: number}[] = []
  for (const entry of SETUP_INDEX) {
    const title = entry.title.toLowerCase()
    const section = entry.section.toLowerCase()
    const keywords = entry.keywords.toLowerCase()
    const blurb = entry.blurb.toLowerCase()
    let score = 0
    let matched = true
    for (const word of words) {
      const boundary = new RegExp(`\\b${escapeRegExp(word)}`)
      if (boundary.test(title)) score += 10
      else if (boundary.test(section) || boundary.test(keywords)) score += 5
      else if (boundary.test(blurb)) score += 3
      else if (title.includes(word) || section.includes(word) || keywords.includes(word) || blurb.includes(word)) score += 1
      else { matched = false; break }
    }
    if (matched) scored.push({entry, score})
  }
  return scored.sort((a, b) => b.score - a.score).map(s => s.entry)
}

export function isValidHexColour(value: string): boolean {
  return /^#[0-9a-fA-F]{6}$/.test(value)
}

export function isValidDomain(value: string): boolean {
  return /^(?=.{1,253}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$/.test(value)
}

export function isValidTimeWindow(value: string): boolean {
  const match = /^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$/.exec(value)
  if (!match) return false
  return match[1] + match[2] < match[3] + match[4]
}

export const TEMPLATE_VARIABLES = [
  'customer_name', 'agent_name', 'ticket_number', 'ticket_subject', 'ticket_status',
  'ticket_priority', 'organisation_name', 'portal_link', 'ticket_link', 'due_date',
]

export function unknownTemplateVariables(text: string): string[] {
  const found = [...text.matchAll(/\{\{\s*([a-z_]+)\s*\}\}/g)].map(m => m[1])
  return [...new Set(found.filter(v => !TEMPLATE_VARIABLES.includes(v)))]
}

export function parseHolidayDates(text: string): {ok: true, dates: string[]} | {ok: false, error: string} {
  const lines = text.split(/[\n,]+/).map(s => s.trim()).filter(Boolean)
  const dates: string[] = []
  for (const line of lines) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(line)) return {ok: false, error: `“${line}” is not a YYYY-MM-DD date.`}
    const parsed = new Date(line + 'T00:00:00Z')
    if (Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== line) {
      return {ok: false, error: `“${line}” is not a real calendar date.`}
    }
    dates.push(line)
  }
  return {ok: true, dates: [...new Set(dates)].sort()}
}

export const TICKET_COLUMNS = [
  {key: 'number', label: 'Number'}, {key: 'subject', label: 'Subject'},
  {key: 'customer', label: 'Customer'}, {key: 'status', label: 'Status'},
  {key: 'priority', label: 'Priority'}, {key: 'owner', label: 'Owner'},
  {key: 'created', label: 'Created'}, {key: 'updated', label: 'Updated'},
  {key: 'channel', label: 'Channel'}, {key: 'sla', label: 'SLA'}, {key: 'tags', label: 'Tags'},
]

export const SETUP_ENDPOINTS = {
  org: '/desk/setup/org',
  people: '/desk/setup/people',
  custom: '/desk/setup/custom',
  data: '/desk/setup/data',
  dev: '/desk/setup/dev',
  privacy: '/desk/setup/privacy',
  personal: '/desk/setup/personal',
} as const
