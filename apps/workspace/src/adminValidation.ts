export type SlaPolicyInput = {
 group_id: number
 name: string
 priority_id: number | null
 first_response_minutes: number
 resolution_minutes: number
 warn_percent: number
}

export type RoutingRuleInput = {
 group_id: number
 name: string
 keyword: string
 priority_id: number | null
 target_owner_id: number | null
 set_priority_id: number | null
 active: boolean
}

export type MacroInput = {
 group_id: number
 title: string
 state_id: number | null
 priority_id: number | null
 note_body: string
}

export function isUncertainWriteError(err: unknown): boolean {
 if (err && typeof err === 'object' && 'status' in err && typeof (err as { status: unknown }).status === 'number') {
  return (err as { status: number }).status >= 500
 }
 return true
}

export function slaStatusMeta(status: string): { label: string; badgeClass: string; tone: 'ok' | 'warn' | 'danger' } {
 if (status === 'met') return { label: 'Met', badgeClass: 'badge badge-monitoring', tone: 'ok' }
 if (status === 'on_track') return { label: 'On track', badgeClass: 'badge badge-monitoring', tone: 'ok' }
 if (status === 'near_breach') return { label: 'Near breach', badgeClass: 'badge badge-pending', tone: 'warn' }
 if (status === 'breached') return { label: 'Breached', badgeClass: 'badge badge-critical', tone: 'danger' }
 return { label: status.replaceAll('_', ' ') || 'Unknown', badgeClass: 'badge badge-minor', tone: 'warn' }
}

export function worstSlaStatus(first: string, resolution: string): string {
 const rank: Record<string, number> = { breached: 4, near_breach: 3, on_track: 2, met: 1 }
 return (rank[first] || 0) >= (rank[resolution] || 0) ? first : resolution
}

export function validateSlaPolicyInput(input: SlaPolicyInput): string | null {
 if (!Number.isInteger(input.group_id) || input.group_id <= 0) return 'Choose a writable support department.'
 const name = input.name.trim()
 if (name.length < 2 || name.length > 120) return 'Policy name must be between 2 and 120 characters.'
 if (input.priority_id !== null && (!Number.isInteger(input.priority_id) || input.priority_id <= 0)) {
  return 'Priority filter must be valid.'
 }
 if (!Number.isInteger(input.first_response_minutes) || input.first_response_minutes < 5 || input.first_response_minutes > 10080) {
  return 'First response target must be an integer between 5 and 10,080 minutes.'
 }
 if (!Number.isInteger(input.resolution_minutes) || input.resolution_minutes < 15 || input.resolution_minutes > 43200) {
  return 'Resolution target must be an integer between 15 and 43,200 minutes.'
 }
 if (input.resolution_minutes < input.first_response_minutes) {
  return 'Resolution target must be at least as long as first-response target.'
 }
 if (!Number.isInteger(input.warn_percent) || input.warn_percent < 50 || input.warn_percent > 99) {
  return 'Warning threshold must be between 50% and 99%.'
 }
 return null
}

export function buildSlaPolicyPayload(input: SlaPolicyInput): SlaPolicyInput {
 return {
  group_id: input.group_id,
  name: input.name.trim(),
  priority_id: input.priority_id,
  first_response_minutes: input.first_response_minutes,
  resolution_minutes: input.resolution_minutes,
  warn_percent: input.warn_percent,
 }
}

export function validateRoutingRuleInput(input: RoutingRuleInput): string | null {
 if (!Number.isInteger(input.group_id) || input.group_id <= 0) return 'Choose a writable support department.'
 const name = input.name.trim()
 if (name.length < 2 || name.length > 120) return 'Rule name must be between 2 and 120 characters.'
 if (input.keyword.trim().length > 120) return 'Keyword filter cannot exceed 120 characters.'
 if (input.priority_id !== null && (!Number.isInteger(input.priority_id) || input.priority_id <= 0)) {
  return 'Match priority must be valid.'
 }
 if (input.target_owner_id !== null && (!Number.isInteger(input.target_owner_id) || input.target_owner_id <= 0)) {
  return 'Choose a valid target assignee.'
 }
 if (input.set_priority_id !== null && (!Number.isInteger(input.set_priority_id) || input.set_priority_id <= 0)) {
  return 'Choose a valid target priority.'
 }
 if (input.target_owner_id === null && input.set_priority_id === null) {
  return 'Specify a target assignee or priority to apply.'
 }
 return null
}

export function buildRoutingRulePayload(input: RoutingRuleInput): RoutingRuleInput {
 return {
  group_id: input.group_id,
  name: input.name.trim(),
  keyword: input.keyword.trim(),
  priority_id: input.priority_id,
  target_owner_id: input.target_owner_id,
  set_priority_id: input.set_priority_id,
  active: input.active,
 }
}

export function validateMacroInput(input: MacroInput): string | null {
 if (!Number.isInteger(input.group_id) || input.group_id <= 0) return 'Choose a writable support department.'
 const title = input.title.trim()
 if (title.length < 2 || title.length > 120) return 'Macro title must be between 2 and 120 characters.'
 const noteBody = input.note_body.trim()
 if (noteBody.length > 4000) return 'Private note cannot exceed 4,000 characters.'
 if (input.state_id !== null && (!Number.isInteger(input.state_id) || input.state_id <= 0)) {
  return 'Choose a valid ticket status.'
 }
 if (input.priority_id !== null && (!Number.isInteger(input.priority_id) || input.priority_id <= 0)) {
  return 'Choose a valid ticket priority.'
 }
 if (input.state_id === null && input.priority_id === null && noteBody.length === 0) {
  return 'Configure at least one ticket change or private note for the macro.'
 }
 return null
}

export function buildMacroPayload(input: MacroInput): MacroInput {
 return {
  group_id: input.group_id,
  title: input.title.trim(),
  state_id: input.state_id,
  priority_id: input.priority_id,
  note_body: input.note_body.trim(),
 }
}

export function escalateLockKey(userId: number, topicId: string): string {
 return `priyo:community-escalate:${userId}:${topicId}`
}

export function filterCommunityTopics<T extends { title: string; body: string; category?: string }>(items: T[], query: string): T[] {
 const needle = query.trim().toLowerCase()
 if (!needle) return items
 return items.filter(item => (`${item.title} ${item.body} ${item.category || ''}`).toLowerCase().includes(needle))
}
