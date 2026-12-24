/** Increment 18 — shared Community types and pure helpers for the staff
 *  (StaffCommunity) and portal (PortalCommunity) views. No React, no
 *  network calls here, so this module is unit-testable in node.
 *  Endpoint shapes mirror services/bridge/priyo_bridge/community.py. */

export type TopicType = 'question' | 'discussion' | 'announcement' | 'idea'
export type TopicStatus = 'open' | 'answered' | 'closed'
export type TopicSort = 'recent' | 'newest' | 'most_viewed' | 'most_liked' | 'most_replied'

export const TOPIC_TYPES: { value: TopicType; label: string }[] = [
 { value: 'question', label: 'Question' },
 { value: 'discussion', label: 'Discussion' },
 { value: 'announcement', label: 'Announcement' },
 { value: 'idea', label: 'Idea' },
]
export const TOPIC_STATUSES: { value: TopicStatus; label: string }[] = [
 { value: 'open', label: 'Open' },
 { value: 'answered', label: 'Answered' },
 { value: 'closed', label: 'Closed' },
]
export const TOPIC_SORTS: { value: TopicSort; label: string }[] = [
 { value: 'recent', label: 'Recent topics' },
 { value: 'newest', label: 'Newest first' },
 { value: 'most_viewed', label: 'Most viewed' },
 { value: 'most_liked', label: 'Most liked' },
 { value: 'most_replied', label: 'Most replied' },
]
/** Category choices offered when no forum of that name exists yet. */
export const TOPIC_CATEGORIES = ['General', 'Billing', 'Account', 'Technical']

export const MAX_TAGS = 10
export const MAX_EMAIL_TO = 5
export const MAX_TOPIC_FILES = 3
export const TOPIC_FILE_MAX_BYTES = 20 * 1024 * 1024
export const TOPIC_FILE_MAX_TOTAL_BYTES = 20 * 1024 * 1024
export const FEATURED_IMAGE_MAX_BYTES = 1 * 1024 * 1024
export const FEATURED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/gif']
const EMAIL_PATTERN = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/
const TAG_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 _\-]{0,39}$/

export type AttachmentMeta = { filename: string; 'mime-type': string; size: number }
export type CommunityReply = {
 id: string; body: string; author_name: string; staff: boolean;
 attachments: AttachmentMeta[]; created_at: string; moderation?: string | null
}
export type CommunityTopic = {
 id: string; title: string; body: string; category: string; type: TopicType; status: TopicStatus;
 forum_id: string | null; tags: string[]; seo: { title_tag: string; use_in_title: boolean; meta_keywords: string; meta_description: string };
 email_to: string[]; sticky: boolean; views: number; comments: number; likes: number; votes: number;
 followers: number; following: boolean; ticket_requested: boolean;
 featured_image: (AttachmentMeta & { data?: string }) | null;
 attachments: AttachmentMeta[]; author_id: number; author_name: string;
 accepted_reply_id: string | null; escalated_ticket_id?: number | null;
 replies: CommunityReply[]; created_at: string; updated_at: string; last_activity_at?: string;
 moderation?: string | null;
 insights?: {
  views: number; replies: number; votes: number; accepted: boolean;
  first_staff_reply_at: string | null; contributors: string[]; tags: string[];
  followers: number; ticket_requested: boolean
 }
}
export type CommunityForum = {
 id: string; name: string; description: string; category: string; position: number;
 topics: number; replies: number; views: number; created_at: string
}
export type CommunityDashboard = {
 totals: {
  topics: number; open: number; answered: number; closed: number; replies: number;
  views: number; votes: number; forums: number; unassigned_topics: number;
  ticket_requested: number; open_reports: number; suppressed_topics: number;
  active_blocks: number; deleted: number
 }
 top_topics: CommunityTopicSummary[]
 most_replied: CommunityTopicSummary[]
 recent: CommunityTopicSummary[]
 ticket_requests: CommunityTopicSummary[]
 forums: CommunityForum[]
 top_contributors: { name: string; replies: number }[]
}
export type CommunityTopicSummary = {
 id: string; title: string; type: TopicType; status: TopicStatus; category: string;
 forum_id: string | null; author_name: string; views: number; replies: number; votes: number;
 sticky: boolean; ticket_requested: boolean; escalated_ticket_id?: number | null; created_at: string
}
export type ModerationReport = {
 id: string; target: 'topic' | 'reply'; target_id: string; target_author_id: number;
 reason: string; reporter_staff: boolean; reporter_id: number; status: 'open' | 'resolved';
 decision: string | null; resolved_by: number | null; created_at: string;
 // Human labels resolved by the bridge (D22): UI shows these, never raw ids.
 reporter_name?: string | null; target_author_name?: string | null;
 target_title?: string | null
}
export type ModerationQueue = {
 open_reports: ModerationReport[]; resolved_reports: ModerationReport[];
 suppressed_topics: Record<string, unknown>[]; suppressed_replies: Record<string, unknown>[];
 active_blocks: Record<string, unknown>[]
}
export type RecycleBin = {
 topics: (Record<string, unknown> & { replies: number })[];
 replies: (Record<string, unknown> & { topic_title: string })[];
}

export type NewTopicInput = {
 title: string; body: string; category: string; type: TopicType; forum_id: string | null;
 tags: string; seoTitle: string; seoUseInTitle: boolean; seoKeywords: string; seoDescription: string;
 emailTo: string; follow: boolean; sticky: boolean; wantsTicket: boolean
}

/** Client-side mirror of the server validation in community.py. Returns the
 *  first problem, or null when the form is valid. */
export function validateNewTopic(input: NewTopicInput): string | null {
 if (input.title.trim().length < 4) return 'Give the topic a title of at least 4 characters.'
 if (input.title.trim().length > 200) return 'Keep the title to 200 characters or fewer.'
 if (input.body.trim().length < 10) return 'Write at least 10 characters for the topic.'
 if (input.body.trim().length > 8000) return 'Keep the topic to 8,000 characters or fewer.'
 if (input.category.trim().length < 2) return 'Choose a category for the topic.'
 const tags = splitList(input.tags)
 if (tags.length > MAX_TAGS) return `A topic holds at most ${MAX_TAGS} tags.`
 for (const tag of tags) {
  if (!TAG_PATTERN.test(tag)) return 'Tags use letters, numbers, spaces, hyphens and underscores, at most 40 characters each.'
 }
 const emails = splitList(input.emailTo)
 if (emails.length > MAX_EMAIL_TO) return `A post can be emailed to at most ${MAX_EMAIL_TO} people.`
 for (const email of emails) {
  if (!EMAIL_PATTERN.test(email)) return 'Email addresses for this post must be valid email addresses.'
 }
 if (input.seoTitle.length > 70) return 'Keep the SEO title tag to 70 characters or fewer.'
 if (input.seoKeywords.length > 255) return 'Keep SEO meta keywords to 255 characters or fewer.'
 if (input.seoDescription.length > 160) return 'Keep the SEO meta description to 160 characters or fewer.'
 return null
}

export function splitList(value: string): string[] {
 return value.split(',').map(part => part.trim()).filter(Boolean)
}

/** Build the exact POST payload the bridge expects from form state. */
export function buildNewTopicPayload(input: NewTopicInput): Record<string, unknown> {
 return {
  title: input.title.trim(), body: input.body.trim(), category: input.category.trim(),
  type: input.type, forum_id: input.forum_id || null, tags: splitList(input.tags),
  seo: {
   title_tag: input.seoTitle.trim(), use_in_title: input.seoUseInTitle,
   meta_keywords: input.seoKeywords.trim(), meta_description: input.seoDescription.trim(),
  },
  email_to: splitList(input.emailTo), follow: input.follow, wants_ticket: input.wantsTicket,
  sticky: input.sticky,
 }
}

export function emptyNewTopic(): NewTopicInput {
 return {
  title: '', body: '', category: 'General', type: 'question', forum_id: null, tags: '',
  seoTitle: '', seoUseInTitle: false, seoKeywords: '', seoDescription: '',
  emailTo: '', follow: true, sticky: false, wantsTicket: false,
 }
}

export function validateFeaturedImage(file: File): string | null {
 if (!FEATURED_IMAGE_TYPES.includes(file.type)) return 'A featured image must be a JPEG, PNG or GIF file.'
 if (file.size === 0 || file.size > FEATURED_IMAGE_MAX_BYTES) return 'A featured image must be nonempty and at most 1 MB.'
 return null
}

/** Client-side mirror of the server's 20 MB scan-gated attachment limits. */
export function validateTopicFiles(files: File[]): string | null {
 if (files.length > MAX_TOPIC_FILES) return `Choose up to ${MAX_TOPIC_FILES} files per topic or reply.`
 const total = files.reduce((sum, file) => sum + file.size, 0)
 if (files.some(file => file.size === 0 || file.size > TOPIC_FILE_MAX_BYTES)) return 'Each attachment must be nonempty and at most 20 MB.'
 if (total > TOPIC_FILE_MAX_TOTAL_BYTES) return 'Attachments must total at most 20 MB.'
 return null
}

export type TopicFilter = { query: string; type: TopicType | 'all'; status: TopicStatus | 'all'; forumId: string | null }

export function filterCommunityTopics(items: CommunityTopic[], filter: TopicFilter): CommunityTopic[] {
 const needle = filter.query.trim().toLowerCase()
 return items.filter(item => {
  if (filter.type !== 'all' && item.type !== filter.type) return false
  if (filter.status !== 'all' && item.status !== filter.status) return false
  if (filter.forumId && item.forum_id !== filter.forumId) return false
  if (needle && !(`${item.title} ${item.body} ${item.tags.join(' ')} ${item.category}`.toLowerCase().includes(needle))) return false
  return true
 })
}

export function sortCommunityTopics(items: CommunityTopic[], sort: TopicSort): CommunityTopic[] {
 const sticky = items.filter(item => item.sticky)
 const rest = items.filter(item => !item.sticky)
 const by = (value: (item: CommunityTopic) => number | string) => [...rest].sort((a, b) => {
  const left = value(a); const right = value(b)
  return typeof left === 'number' && typeof right === 'number' ? right - left : String(right).localeCompare(String(left))
 })
 switch (sort) {
  case 'newest': return [...sticky, ...by(item => item.created_at)]
  case 'most_viewed': return [...sticky, ...by(item => item.views)]
  case 'most_liked': return [...sticky, ...by(item => item.likes)]
  case 'most_replied': return [...sticky, ...by(item => item.comments)]
  default: return [...sticky, ...by(item => item.last_activity_at || item.updated_at)]
 }
}

function escapeHtml(text: string): string {
 return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

/** True when a topic/reply body was written by the shared RichEditor
 *  (HTML), rather than the old lightweight-markup editor. The shared
 *  editor is the only writer of such bodies since consolidation. */
export function isRichHtmlBody(text: string): boolean {
 return /<(p|ul|ol|li|strong|em|u|h[23]|a|img|table|blockquote|br)[\s>]/.test(text)
}

/** Render a stored topic/reply body as safe HTML. HTML bodies go through
 *  the caller-supplied sanitiser (the shared editor's allowlist);
 *  anything else takes the legacy lightweight-markup path below.
 *  The sanitiser is a parameter — not an import — because this module
 *  is also loaded by the node test harness over a data: URL, which
 *  cannot resolve relative imports. */
export function renderTopicBody(text: string, sanitizeHtml: (html: string) => string): string {
 return isRichHtmlBody(text) ? sanitizeHtml(text) : renderRichPreview(text)
}

/** Render the lightweight markup the old minimal editor stored (**bold**,
 *  *italic*, __underline__, "- " / "1. " list lines) as safe HTML.
 *  Plain text passes through unchanged apart from escaping. */
export function renderRichPreview(text: string): string {
 const lines = escapeHtml(text).split('\n')
 const out: string[] = []
 let list: 'ul' | 'ol' | null = null
 const inline = (line: string) => line
  .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
  .replace(/__([^_]+)__/g, '<u>$1</u>')
 const closeList = () => { if (list) { out.push(list === 'ul' ? '</ul>' : '</ol>'); list = null } }
 for (const line of lines) {
  const bullet = line.match(/^\s*-\s+(.*)$/)
  const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/)
  if (bullet) {
   if (list !== 'ul') { closeList(); out.push('<ul>'); list = 'ul' }
   out.push(`<li>${inline(bullet[1])}</li>`)
  } else if (numbered) {
   if (list !== 'ol') { closeList(); out.push('<ol>'); list = 'ol' }
   out.push(`<li>${inline(numbered[1])}</li>`)
  } else {
   closeList()
   out.push(line.trim() ? `<p>${inline(line)}</p>` : '<p>&nbsp;</p>')
  }
 }
 closeList()
 return out.join('')
}

/** Text copied/shared for a topic. There is no public permalink: the
 *  community is sign-in-only, so social share buttons would dead-end at
 *  sign-in and are deliberately not offered (see README). */
export function communityShareText(topic: CommunityTopic, url: string): string {
 return `${topic.title} — Priyo community\n${url}`
}
