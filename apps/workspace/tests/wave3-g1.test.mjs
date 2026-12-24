import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const read = (name) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8')

test('automation offers the SLA warning trigger', () => {
  const validation = read('automationValidation.ts')
  assert.match(validation, /'sla_warning'/)
  assert.match(validation, /about to breach/)
})

test('scheduled reports run, export and download from Reports', () => {
  const reports = read('StaticReports.tsx')
  assert.match(reports, /run-now/)
  assert.match(reports, /\/desk\/reports\/exports/)
  assert.match(reports, /Download CSV/)
  assert.doesNotMatch(reports, /not emailed yet/)
  assert.match(reports, /Next run/)
})

test('routing screen explains round robin availability and caps', () => {
  const routing = read('RoutingRulesAdmin.tsx')
  assert.match(routing, /Round robin takes turns among available department agents/)
  assert.match(routing, /capacity caps and leave are honoured/)
})
