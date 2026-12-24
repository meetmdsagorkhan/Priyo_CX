import {useEffect,useMemo,useRef,useState} from 'react'
import {LoadingState} from './States'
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
  const [query, setQuery] = useState('')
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

  const sections = useMemo(() => {
    const out: {title: string; body: string}[] = []
    let title = 'Notices'
    let body: string[] = []
    const flush = () => { if (body.join('').trim()) out.push({title, body: body.join('\n').trim()}) }
    const lines = text.split('\n')
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i]
      const next = lines[i + 1] || ''
      const isHeading = (/^#{1,3} /.test(line)) ||
        (line.trim().length > 2 && line.trim().length <= 80 && /^[=\-~_]{3,}$/.test(next.trim()))
      if (isHeading) {
        flush()
        title = line.replace(/^#{1,3} /, '').trim()
        body = []
        if (/^[=\-~_]{3,}$/.test(next.trim())) i++
      } else body.push(line)
    }
    flush()
    return out.length ? out : [{title: 'Notices', body: text}]
  }, [text])
  const shown = query.trim()
    ? sections.filter(sec => (sec.title + '\n' + sec.body).toLowerCase().includes(query.trim().toLowerCase()))
    : sections
  const sectionId = (title: string, index: number) =>
    'notices-' + index + '-' + title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')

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
          <LoadingState label="Loading source and licence notices…"/>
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
        <div className="notices-page">
          <div className="notices-tools">
            <label>Search notices
              <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Licence, library or keyword" />
            </label>
            {query ? <p role="status">{shown.length} {shown.length === 1 ? 'section matches' : 'sections match'} “{query}”.</p> : null}
          </div>
          {sections.length > 1 ? (
            <nav className="notices-nav" aria-label="Notice sections">
              {sections.map((sec, i) => (
                <a key={sectionId(sec.title, i)} href={'#' + sectionId(sec.title, i)}
                  onClick={e => { e.preventDefault(); document.getElementById(sectionId(sec.title, i))?.scrollIntoView({block: 'start'}) }}>
                  {sec.title}
                </a>
              ))}
            </nav>
          ) : null}
          {shown.length === 0 ? <p className="notices-body">No section matches “{query}”. Clear the search to see all notices.</p> :
            shown.map(sec => {
              const index = sections.indexOf(sec)
              return (
                <section key={sectionId(sec.title, index)} id={sectionId(sec.title, index)} className="notices-section notices-body">
                  <h3>{sec.title}</h3>
                  <pre>{sec.body}</pre>
                </section>
              )
            })}
        </div>
      )}
    </div>
  )
}
