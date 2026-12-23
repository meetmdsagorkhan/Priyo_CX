import {ShieldAlert} from 'lucide-react'
import type {GuardResult} from './outboundGuard'

/** Shown above the composer when the bridge refused a customer-facing
    message. "Send anyway" exists only for warnings; a card number or
    CVC must be removed. Nothing was sent when this is visible. */
export default function OutboundGuardNotice({result, sending, onEdit, onOverride}: {result: GuardResult; sending: boolean; onEdit: () => void; onOverride: () => void}) {
  return (
    <div className="desk-error outbound-guard" role="alert" id="composer-guard">
      <p className="outbound-guard-title"><ShieldAlert size={16} aria-hidden="true"/> <strong>{result.message}</strong> Nothing was sent.</p>
      <ul>
        {result.findings.map((f, i) => (
          <li key={f.kind + i}>
            <strong>{f.label}</strong>{f.excerpt ? <> — <span className="outbound-guard-excerpt">{f.excerpt}</span></> : null}
            <span>{f.guidance}</span>
          </li>
        ))}
      </ul>
      <div className="outbound-guard-actions">
        <button type="button" className="desk-secondary" onClick={onEdit} disabled={sending}>Edit message</button>
        {result.overridable
          ? <button type="button" className="desk-secondary" onClick={onOverride} disabled={sending}>{sending ? 'Sending…' : 'Send anyway (recorded in the audit log)'}</button>
          : <span className="outbound-guard-note">This can't be sent as written. Remove it, or refer to a card by its last four digits.</span>}
      </div>
    </div>
  )
}
