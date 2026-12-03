import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = await readFile(new URL('../src/aiValidation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
 QA_CRITERIA,
 validateQaReviewInput,
 qaOverall,
 validateCopilotFeedback,
 copilotLabelText,
 validatePromptVersionInput,
 evalRunSummary,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const fullScores = {accuracy: 4, empathy: 5, communication: 4, process: 3, compliance: 5, resolution: 4}

test('QA review validation requires every rubric criterion scored 1-5 and refuses AI scores', () => {
 assert.equal(QA_CRITERIA.length, 6)
 assert.equal(validateQaReviewInput({group_id: 1, ticket_id: 101, agent_id: 7, scores: fullScores}), null)
 assert.equal(qaOverall(fullScores), 4.17)
 assert.match(
  validateQaReviewInput({group_id: 1, ticket_id: 101, agent_id: 7, scores: fullScores, ai_score: {overall: 5}}),
  /AI-assisted scoring is out of scope/)
 assert.match(
  validateQaReviewInput({group_id: 1, ticket_id: 101, agent_id: 7, scores: {accuracy: 5}}),
  /Missing rubric criterion: empathy/)
 assert.match(
  validateQaReviewInput({group_id: 1, ticket_id: 101, agent_id: 7, scores: {...fullScores, empathy: 6}}),
  /integers 1-5/)
})

test('Copilot feedback validation requires edited text for edited outcomes and labels model output', () => {
 assert.equal(validateCopilotFeedback({outcome: 'accepted'}), null)
 assert.equal(validateCopilotFeedback({outcome: 'rejected', reason: 'Wrong article.'}), null)
 assert.match(
  validateCopilotFeedback({outcome: 'edited'}),
  /must include the edited text/)
 assert.equal(validateCopilotFeedback({outcome: 'edited', edited_text: 'Fixed reply.'}), null)
 assert.match(copilotLabelText('model_output'), /Model output — review before sending/)
})

test('Prompt version validation requires name, prompt, policy and source versions', () => {
 const base = {name: 'Copilot v1', prompt_text: 'Answer only from the cited sources.', policy_version: 'policy-1', source_version: 'kb-1'}
 assert.equal(validatePromptVersionInput(base), null)
 assert.match(validatePromptVersionInput({...base, name: 'x'}), /at least 3 characters/)
 assert.match(validatePromptVersionInput({...base, prompt_text: 'short'}), /at least 10 characters/)
 assert.match(validatePromptVersionInput({...base, policy_version: ''}), /policy version/)
 assert.match(validatePromptVersionInput({...base, source_version: '  '}), /source version/)
 assert.equal(evalRunSummary({total: 6, passed: 5, failed: 1}), '5/6 cases passed (83%).')
 assert.equal(evalRunSummary({total: 0, passed: 0, failed: 0}), 'No cases ran.')
})
