// Phase 6 — AI assistance: pure validators for the copilot feedback,
// QA review (human-only scoring) and evaluation programme forms.
// No network access here; the bridge enforces the same rules server-side.

export const QA_CRITERIA = ['accuracy', 'empathy', 'communication', 'process', 'compliance', 'resolution'] as const
export type QaCriterion = (typeof QA_CRITERIA)[number]

export type QaReviewInput = {
  group_id: number
  ticket_id: number
  agent_id: number
  scores: Partial<Record<QaCriterion, number>>
  sampled_via?: string | null
  notes?: string | null
  // AI-assisted scoring stays out until an evaluation programme exists for QA scores.
  ai_score?: unknown
}

export function validateQaReviewInput(input: QaReviewInput): string | null {
  if (!input.group_id || input.group_id < 1) return 'A support group is required.'
  if (!input.ticket_id || input.ticket_id < 1) return 'A ticket is required.'
  if (!input.agent_id || input.agent_id < 1) return 'A reviewed agent is required.'
  if (input.ai_score !== undefined && input.ai_score !== null)
    return 'AI-assisted scoring is out of scope until an evaluation programme exists for QA scores.'
  for (const criterion of QA_CRITERIA) {
    const value = input.scores[criterion]
    if (value === undefined || value === null) return `Missing rubric criterion: ${criterion}.`
    if (!Number.isInteger(value) || value < 1 || value > 5)
      return `Rubric scores must be integers 1-5: ${criterion}.`
  }
  return null
}

export function qaOverall(scores: Record<QaCriterion, number>): number {
  const values = QA_CRITERIA.map((c) => scores[c])
  return Math.round((values.reduce((a, b) => a + b, 0) / values.length) * 100) / 100
}

export type CopilotFeedbackInput = {
  outcome: 'accepted' | 'edited' | 'rejected'
  edited_text?: string | null
  reason?: string | null
}

export function validateCopilotFeedback(input: CopilotFeedbackInput): string | null {
  if (!['accepted', 'edited', 'rejected'].includes(input.outcome)) return 'Feedback outcome is required.'
  if (input.outcome === 'edited' && !(input.edited_text || '').trim())
    return 'An edited suggestion must include the edited text.'
  return null
}

export function copilotLabelText(label: string): string {
  return label === 'model_output'
    ? 'Model output — review before sending. Never a verified fact.'
    : 'Suggestion'
}

export type PromptVersionInput = {
  name: string
  prompt_text: string
  policy_version: string
  source_version: string
}

export function validatePromptVersionInput(input: PromptVersionInput): string | null {
  if (!input.name || input.name.trim().length < 3) return 'A prompt name of at least 3 characters is required.'
  if (!input.prompt_text || input.prompt_text.trim().length < 10)
    return 'Prompt text of at least 10 characters is required.'
  if (!input.policy_version || !input.policy_version.trim()) return 'A policy version is required.'
  if (!input.source_version || !input.source_version.trim()) return 'A source version is required.'
  return null
}

export type EvalRunSummary = { total: number; passed: number; failed: number }

export function evalRunSummary(run: EvalRunSummary): string {
  if (!run.total) return 'No cases ran.'
  const rate = Math.round((run.passed / run.total) * 100)
  return `${run.passed}/${run.total} cases passed (${rate}%).`
}
