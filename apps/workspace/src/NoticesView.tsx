import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,Download,LifeBuoy} from 'lucide-react'

/* "Source and notices" as an in-app view (UI redesign, spec §7).
 * The old rail/launcher links navigated the whole browser to the raw
 * text/plain file, unmounting all app chrome with no in-app way back.
 * This route fetches the same file and renders it inside the workspace:
 * header with a visible Back button, focus moves in on open and returns
 * to the rail trigger on close, Escape goes back. The raw file is still
 * reachable, but only as a Download action inside the page.
 * The hash we came from is remembered so Back restores the exact view. */

let lastHashBeforeNotices = '#tickets'

export function rememberNoticesEntry(hash: string) {
  if (hash.split('?')[0] !== '#notices') lastHashBeforeNotices = hash || '#tickets'
}

export default function NoticesView() {
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const headingRef = useRef<HTMLHeadingElement>(null)
  const backRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    fetch('/priyo/workspace/third-party-notices.txt')
      .then((res) => {
        if (!res.ok) throw new Error('Could not load the notices file (' + res.status + ').')
        return res.text()
      })
      .then((body) => { if (active) { setText(body); setLoading(false) } })
      .catch((e) => { if (active) { setError((e as Error).message); setLoading(false) } })
    return () => { active = false }
  }, [])

  useEffect(() => {
    headingRef.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); goBack() }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      // Top-nav redesign round 2: the rail trigger is gone — "Source and
      // notices" lives in the account (avatar) menu, so focus returns
      // to the avatar, the entry point that opens that menu.
      document.querySelector<HTMLElement>('.hq-user-chip')?.focus()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function goBack() {
    location.hash = lastHashBeforeNotices
  }

  return (
    <div className="notices-view">
      <header className="notices-header">
        <button ref={backRef} type="button" className="desk-secondary" onClick={goBack}>
          <ArrowLeft size={16} /> Back
        </button>
        <h1 ref={headingRef} tabIndex={-1}><LifeBuoy size={18} /> Source and notices</h1>
        <a className="desk-secondary" href="/priyo/workspace/third-party-notices.txt" download>
          <Download size={16} /> Download (.txt)
        </a>
      </header>
      {loading ? (
        <div className="notices-body" role="status" aria-busy="true">
          <p>Loading source and licence notices…</p>
        </div>
      ) : error ? (
        <div className="notices-body" role="alert">
          <p className="desk-error">{error}</p>
          <p>
            <button type="button" className="desk-secondary" onClick={() => location.reload()}>Try again</button>{' '}
            <a className="desk-secondary" href="/priyo/workspace/third-party-notices.txt" download>Download the file instead</a>
          </p>
        </div>
      ) : (
        <pre className="notices-body" tabIndex={0}>{text}</pre>
      )}
    </div>
  )
}
