import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const validationSrc = await readFile(new URL('../src/adminValidation.ts', import.meta.url), 'utf8')
const validationJs = ts.transpileModule(validationSrc, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
 slaStatusMeta,
 worstSlaStatus,
 validateSlaPolicyInput,
 buildSlaPolicyPayload,
 validateRoutingRuleInput,
 buildRoutingRulePayload,
} = await import('data:text/javascript;base64,' + Buffer.from(validationJs).toString('base64'))

const baseSla = {
 group_id: 1, name: 'Standard SLA', priority_id: null,
 first_response_minutes: 30, resolution_minutes: 240, warn_percent: 80,
 update_minutes: 60, update_mode: 'between_agent_updates',
 business_start_hour: 9, business_end_hour: 18,
}

test('SLA policy validation accepts the update clock and rejects an update target past resolution', () => {
 assert.equal(validateSlaPolicyInput(baseSla), null)
 assert.match(
  validateSlaPolicyInput({...baseSla, update_minutes: 300}),
  /must not exceed the resolution target/)
 assert.match(
  validateSlaPolicyInput({...baseSla, update_mode: 'hourly'}),
  /Update mode/)
 assert.match(
  validateSlaPolicyInput({...baseSla, business_start_hour: 18, business_end_hour: 9}),
  /end after the start/)
 assert.equal(validateSlaPolicyInput({...baseSla, update_minutes: null}), null)
 assert.deepEqual(buildSlaPolicyPayload({...baseSla, name: '  Padded  '}).update_minutes, 60)
})

test('Routing rule validation rejects a direct target on skill modes and accepts least-busy with a fallback', () => {
 const skill = {
  group_id: 1, name: 'Payments routing', keyword: 'payment', priority_id: null,
  target_owner_id: null, set_priority_id: null, active: true,
  mode: 'least_busy', required_skills: ['payments'], fallback_owner_id: 7,
 }
 assert.equal(validateRoutingRuleInput(skill), null)
 assert.deepEqual(buildRoutingRulePayload(skill).required_skills, ['payments'])
 assert.match(
  validateRoutingRuleInput({...skill, target_owner_id: 7, fallback_owner_id: null}),
  /choose the assignee/)
 assert.match(
  validateRoutingRuleInput({...skill, mode: 'direct', required_skills: ['payments']}),
  /Required skills only apply/)
 assert.match(
  validateRoutingRuleInput({...skill, mode: 'direct', target_owner_id: 7, fallback_owner_id: 7}),
  /Fallback assignee must differ/)
})

test('SLA status meta covers the waiting-customer update state and the worst status includes it', () => {
 assert.equal(slaStatusMeta('waiting_customer').label, 'Waiting on customer')
 assert.equal(worstSlaStatus('on_track', 'waiting_customer', 'met'), 'on_track')
 assert.equal(worstSlaStatus('on_track', 'breached', 'met'), 'breached')
 assert.equal(worstSlaStatus('waiting_customer', 'waiting_customer'), 'waiting_customer')
})
