// Reusable draggable panel splitter (dark-mode round, Dec 2026,
// DARK-SPEC.md §6). One component for every splitter site (§7).
//
// Copies the composer dock's resize contract in TicketDesk
// (`startComposerResize` / `composerResizeKeys`): pointer drag on the
// handle, keyboard resize, persisted value in localStorage. The
// composer itself is not rebuilt — it is horizontal and height-based,
// and it stays as it is.
//
// Rendering is gated by the PARENT on the same docked condition as the
// panel the splitter separates (§6.5): below the threshold the panels
// are drawers and this component is not rendered at all — no element in
// the DOM, no keyboard target, no stored-width application. This
// component carries no breakpoint of its own.
//
// Handle (§6.2): at rest a 1px `divider` line; the hit area is 9px
// wide centred on it. On hover the line becomes a 3px `primary` band
// at 40% opacity and a three-dot grip appears; while dragging the band
// is solid `primary` and the dots are `primary`. Keyboard focus gets a
// 2px `focus` ring with 2px offset. Double-click resets the panel to
// its default width and clears the stored value (no separate reset
// control). While dragging, the parent adds a `splitter-dragging` class
// to the desk root (via `onDraggingChange`): it disables the sidebar
// width transition, suppresses text selection and holds `col-resize`.
import {useRef, useState} from 'react'
import {clearStoredPanelWidth, clampPanelWidth, readStoredPanelWidth, storePanelWidth} from './panelWidths'

/** Stored width, or null when the user never dragged (CSS governs). */
export function usePanelWidth(storageKey: string, minWidth: number, maxWidth: number): [number | null, (width: number) => void, () => void] {
  const [width, setWidthState] = useState<number | null>(() => readStoredPanelWidth(storageKey, minWidth, maxWidth))
  const setWidth = (next: number) => {
    const clamped = clampPanelWidth(next, minWidth, maxWidth, minWidth)
    setWidthState(clamped)
    storePanelWidth(storageKey, clamped)
  }
  const reset = () => {
    clearStoredPanelWidth(storageKey)
    setWidthState(null)
  }
  return [width, setWidth, reset]
}

export default function PanelSplitter({label, controlsId, value, minWidth, maxWidth, panelSide, onChange, onReset, onDraggingChange, step = 20}: {
  label: string
  controlsId: string
  /** Current width in px, for aria-valuenow. */
  value: number
  minWidth: number
  /** Effective maximum: the spec max, already capped by the
   *  conversation/reader floor the parent enforces (§6.3). */
  maxWidth: number
  /** 'left': dragging right widens the panel (ticket queue, knowledge
   *  list, portal list). 'right': dragging right narrows it (ticket
   *  inspector, Operations inspector). */
  panelSide: 'left' | 'right'
  onChange: (width: number) => void
  /** Double-click reset: restore the default width, clear the key. */
  onReset: () => void
  onDraggingChange?: (dragging: boolean) => void
  /** px per arrow-key press; the composer uses 20. */
  step?: number
}) {
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{startX: number; startWidth: number} | null>(null)
  function setDraggingState(next: boolean) {
    setDragging(next)
    onDraggingChange?.(next)
  }
  function startDrag(e: React.PointerEvent<HTMLDivElement>) {
    e.preventDefault()
    drag.current = {startX: e.clientX, startWidth: value}
    setDraggingState(true)
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  function moveDrag(e: React.PointerEvent<HTMLDivElement>) {
    const current = drag.current
    if (!current) return
    const delta = e.clientX - current.startX
    onChange(clampPanelWidth(panelSide === 'left' ? current.startWidth + delta : current.startWidth - delta, minWidth, maxWidth, value))
  }
  function endDrag(e: React.PointerEvent<HTMLDivElement>) {
    if (!drag.current) return
    drag.current = null
    setDraggingState(false)
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
  }
  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    if (e.key === 'Home') { onChange(minWidth); return }
    if (e.key === 'End') { onChange(maxWidth); return }
    const direction = e.key === 'ArrowRight' ? 1 : -1
    const magnitude = e.shiftKey ? 100 : step
    onChange(value + direction * (panelSide === 'left' ? 1 : -1) * magnitude)
  }
  return <div role="separator" aria-orientation="vertical" aria-label={label} aria-controls={controlsId} aria-valuenow={value} aria-valuemin={minWidth} aria-valuemax={maxWidth} tabIndex={0} className="cx-splitter" data-dragging={dragging ? 'true' : 'false'} onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag} onKeyDown={onKeyDown} onDoubleClick={onReset}><span className="cx-splitter-dots" aria-hidden="true"><span className="cx-splitter-dot" /><span className="cx-splitter-dot" /><span className="cx-splitter-dot" /></span></div>
}
