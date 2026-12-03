// Phase 7 — engagement, workforce, admin (trimmed scope) input validation.
// Pure functions, mirrored by the bridge endpoints of the same names.
// Nothing here sends anything: a survey invitation is a queued record,
// never a delivery claim.
export const NPS_MIN = 0
export const NPS_MAX = 10
export const CES_MIN = 1
export const CES_MAX = 7

export type SurveyKind = 'nps' | 'ces'

export function validateSurveyScore(kind: SurveyKind, score: unknown): string | null {
	if (typeof score !== 'number' || !Number.isInteger(score)) return 'Score must be a whole number.'
	const low = kind === 'nps' ? NPS_MIN : CES_MIN
	const high = kind === 'nps' ? NPS_MAX : CES_MAX
	if (score < low || score > high) return `${kind.toUpperCase()} scores must be ${low}-${high}.`
	return null
}

export function isDetractor(kind: SurveyKind, score: number): boolean {
	return kind === 'nps' ? score <= 6 : score <= 2
}

export function npsScore(promoters: number, detractors: number, total: number): number | null {
	if (total <= 0) return null
	return Math.round((100 * (promoters - detractors)) / total * 10) / 10
}

export function validateSuppressionInput(input: {customer_id: unknown; channel: unknown; reason: unknown}): string | null {
	if (typeof input.customer_id !== 'number' || !Number.isInteger(input.customer_id) || input.customer_id <= 0) {
		return 'Choose a customer to suppress.'
	}
	if (!['all', 'email', 'whatsapp', 'sms', 'portal'].includes(String(input.channel))) {
		return 'Choose a channel to suppress.'
	}
	if (typeof input.reason !== 'string' || input.reason.trim().length < 3) {
		return 'Give a suppression reason of at least 3 characters.'
	}
	return null
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

export function validateShiftTimes(start: string, end: string): string | null {
	if (!HHMM.test(start) || !HHMM.test(end)) return 'Shift times must be HH:MM (24-hour).'
	const toMinutes = (value: string) => {
		const [h, m] = value.split(':').map(Number)
		return h * 60 + m
	}
	if (toMinutes(end) <= toMinutes(start)) return 'Shift end time must be after start time on the same day.'
	return null
}

export function validateRosterInput(input: {
	agent_id: unknown
	weekday: unknown
	start_time: string
	end_time: string
	rotation_weeks?: number
	rotation_start?: string | null
}): string | null {
	if (typeof input.agent_id !== 'number' || !Number.isInteger(input.agent_id) || input.agent_id <= 0) {
		return 'Choose an agent for the roster.'
	}
	if (typeof input.weekday !== 'number' || !Number.isInteger(input.weekday) || input.weekday < 0 || input.weekday > 6) {
		return 'Weekday must be 0 (Monday) to 6 (Sunday).'
	}
	const times = validateShiftTimes(input.start_time, input.end_time)
	if (times) return times
	const weeks = input.rotation_weeks ?? 1
	if (weeks > 1 && !input.rotation_start) {
		return 'rotation_start (YYYY-MM-DD) is required when rotation_weeks > 1.'
	}
	if (input.rotation_start && !/^\d{4}-\d{2}-\d{2}$/.test(input.rotation_start)) {
		return 'rotation_start must be YYYY-MM-DD.'
	}
	return null
}

export function validateForecastInput(input: {
	history: Array<{date: string; tickets: unknown}>
	tickets_per_agent_per_day: unknown
	growth_percent?: number
}): string | null {
	if (!Array.isArray(input.history) || input.history.length < 3) {
		return 'Forecast history needs at least 3 days.'
	}
	const seen = new Set<string>()
	for (const day of input.history) {
		if (!/^\d{4}-\d{2}-\d{2}$/.test(day.date)) return 'History dates must be YYYY-MM-DD.'
		if (seen.has(day.date)) return 'History dates must be unique.'
		seen.add(day.date)
		if (typeof day.tickets !== 'number' || !Number.isInteger(day.tickets) || day.tickets < 0) {
			return 'Daily ticket counts must be whole numbers of 0 or more.'
		}
	}
	if (typeof input.tickets_per_agent_per_day !== 'number' || !Number.isInteger(input.tickets_per_agent_per_day) || input.tickets_per_agent_per_day < 1) {
		return 'Tickets per agent per day must be a whole number of 1 or more.'
	}
	return null
}

export function forecastSummary(averageDailyTickets: number, requiredAgents: number): string {
	return `${averageDailyTickets} tickets/day average → ${requiredAgents} agent${requiredAgents === 1 ? '' : 's'} required.`
}

export function validateHandoverInput(input: {
	outgoing_agent_id: unknown
	incoming_agent_id: unknown
	ticket_ids: unknown
	notes: unknown
}): string | null {
	if (typeof input.outgoing_agent_id !== 'number' || input.outgoing_agent_id <= 0) {
		return 'Choose a handover owner.'
	}
	if (typeof input.incoming_agent_id !== 'number' || input.incoming_agent_id <= 0) {
		return 'Choose a follow-up owner.'
	}
	if (input.outgoing_agent_id === input.incoming_agent_id) {
		return 'Handover owner and follow-up owner must be different agents.'
	}
	if (!Array.isArray(input.ticket_ids) || input.ticket_ids.length < 1) {
		return 'Hand over at least one ticket.'
	}
	if (typeof input.notes !== 'string' || input.notes.trim().length < 5) {
		return 'Add handover notes of at least 5 characters.'
	}
	return null
}

export function maskEmail(email: string): string {
	const at = email.indexOf('@')
	if (at <= 0) return email
	return `${email[0]}***${email.slice(at)}`
}
