export const OP_KINDS = ['incidents', 'approvals', 'forms', 'guides', 'reviews', 'shifts'] as const
export type OpKind = typeof OP_KINDS[number]

export const M1A_OP_SUBVIEWS = ['notifications', 'sla', 'routing', 'macros', 'community', 'automation'] as const
export type M1AOpSubview = typeof M1A_OP_SUBVIEWS[number]

export type OperationSubview = OpKind | M1AOpSubview

export function isOpKind(value: string): value is OpKind {
 return (OP_KINDS as readonly string[]).includes(value)
}

export function isOperationSubview(value: string): value is OperationSubview {
 return isOpKind(value) || (M1A_OP_SUBVIEWS as readonly string[]).includes(value)
}

export function parseOperationHash(hash: string): { subview: OperationSubview; recordId: string | null } {
 const path = hash.split('?')[0]
 const segments = path.split('/').filter(Boolean)
 if (segments[0] === '#community') {
  const rawId = segments[1] ? segments[1].trim() : ''
  return { subview: 'community', recordId: rawId ? decodeURIComponent(rawId) : null }
 }
 if (segments[0] === '#operations') {
  const seg1 = segments[1] || ''
  if (isOperationSubview(seg1)) {
   const rawId = segments[2] ? segments[2].trim() : ''
   return { subview: seg1, recordId: rawId ? decodeURIComponent(rawId) : null }
  }
  return { subview: 'incidents', recordId: null }
 }
 return { subview: 'incidents', recordId: null }
}
