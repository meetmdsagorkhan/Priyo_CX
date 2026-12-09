import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = await readFile(new URL('../src/phase7Validation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
	validateSurveyScore,
	isDetractor,
	npsScore,
	validateSuppressionInput,
	validateShiftTimes,
	validateRosterInput,
	validateForecastInput,
	forecastSummary,
	validateHandoverInput,
	maskEmail,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('NPS/CES score validation uses the right ranges and detractor bands', () => {
	assert.equal(validateSurveyScore('nps', 0), null)
	assert.equal(validateSurveyScore('nps', 10), null)
	assert.match(validateSurveyScore('nps', 11), /NPS scores must be 0-10/)
	assert.match(validateSurveyScore('nps', -1), /NPS scores must be 0-10/)
	assert.equal(validateSurveyScore('ces', 1), null)
	assert.equal(validateSurveyScore('ces', 7), null)
	assert.match(validateSurveyScore('ces', 8), /CES scores must be 1-7/)
	assert.match(validateSurveyScore('ces', 0), /CES scores must be 1-7/)
	assert.match(validateSurveyScore('nps', 6.5), /whole number/)
	assert.equal(isDetractor('nps', 6), true)
	assert.equal(isDetractor('nps', 7), false)
	assert.equal(isDetractor('ces', 2), true)
	assert.equal(isDetractor('ces', 3), false)
	assert.equal(npsScore(5, 2, 10), 30)
	assert.equal(npsScore(0, 1, 1), -100)
	assert.equal(npsScore(0, 0, 0), null)
})

test('Suppression input requires a customer, a channel and a reason', () => {
	assert.equal(validateSuppressionInput({customer_id: 30, channel: 'all', reason: 'Asked to stop.'}), null)
	assert.match(validateSuppressionInput({customer_id: 0, channel: 'all', reason: 'Asked to stop.'}), /Choose a customer/)
	assert.match(validateSuppressionInput({customer_id: 30, channel: 'smoke-signal', reason: 'Asked to stop.'}), /Choose a channel/)
	assert.match(validateSuppressionInput({customer_id: 30, channel: 'email', reason: 'no'}), /at least 3 characters/)
})

test('Shift and roster validation refuses bad times and missing rotation starts', () => {
	assert.equal(validateShiftTimes('09:00', '13:00'), null)
	assert.match(validateShiftTimes('9:00', '13:00'), /HH:MM/)
	assert.match(validateShiftTimes('18:00', '09:00'), /end time must be after start time/)
	assert.equal(validateRosterInput({agent_id: 7, weekday: 0, start_time: '09:00', end_time: '13:00'}), null)
	assert.match(validateRosterInput({agent_id: 7, weekday: 7, start_time: '09:00', end_time: '13:00'}), /Weekday must be 0/)
	assert.match(
		validateRosterInput({agent_id: 8, weekday: 0, start_time: '09:00', end_time: '17:00', rotation_weeks: 2}),
		/rotation_start .* is required/)
	assert.equal(
		validateRosterInput({agent_id: 8, weekday: 0, start_time: '09:00', end_time: '17:00', rotation_weeks: 2, rotation_start: '2026-11-23'}),
		null)
})

test('Forecast validation requires 3+ unique days and a positive agent capacity', () => {
	const history = [
		{date: '2026-11-17', tickets: 10},
		{date: '2026-11-18', tickets: 12},
		{date: '2026-11-19', tickets: 8},
	]
	assert.equal(validateForecastInput({history, tickets_per_agent_per_day: 8}), null)
	assert.match(validateForecastInput({history: history.slice(0, 2), tickets_per_agent_per_day: 8}), /at least 3 days/)
	assert.match(validateForecastInput({history: [history[0], history[0], history[1]], tickets_per_agent_per_day: 8}), /unique/)
	assert.match(validateForecastInput({history, tickets_per_agent_per_day: 0}), /1 or more/)
	assert.equal(forecastSummary(10, 2), '10 tickets/day average → 2 agents required.')
	assert.equal(forecastSummary(10, 1), '10 tickets/day average → 1 agent required.')
})

test('Handover validation requires two different owners, tickets and notes', () => {
	const base = {outgoing_agent_id: 7, incoming_agent_id: 8, ticket_ids: [101], notes: 'Follow up on the trace.'}
	assert.equal(validateHandoverInput(base), null)
	assert.match(validateHandoverInput({...base, incoming_agent_id: 7}), /different agents/)
	assert.match(validateHandoverInput({...base, ticket_ids: []}), /at least one ticket/)
	assert.match(validateHandoverInput({...base, notes: 'Hi'}), /at least 5 characters/)
})

test('Masked email keeps the first letter and the domain', () => {
	assert.equal(maskEmail('customer@example.invalid'), 'c***@example.invalid')
	assert.equal(maskEmail('a@b.invalid'), 'a***@b.invalid')
})
