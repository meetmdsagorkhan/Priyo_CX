// Global search palette (Zoho rebuild, increment 17). One query across
// tickets, customers, articles and community, from GET /cx/hq/search.
// Each section loads independently: a failed section shows its own error
// and the rest still render — never a blank palette because one source
// failed. Esc closes; the palette never claims a result it did not get.
import {stateLabel} from './ticketCore'
import {EmptyState} from './States'
import {useEffect,useRef,useState} from 'react'
import {Search,LoaderCircle} from 'lucide-react'
import {api} from './types'
import type {GlobalSearchResult} from './hqTypes'
import {isSectionError,LAUNCHER_MODULES,QUICK_ADD_ACTIONS} from './hqTypes'
import {allCommands,matchCommands,stepIndex} from './commandPalette'

const COMMANDS=allCommands(LAUNCHER_MODULES,QUICK_ADD_ACTIONS)

export default function GlobalSearch({open,onClose}:{open:boolean;onClose:()=>void}){
 const [query,setQuery]=useState('');const [results,setResults]=useState<GlobalSearchResult|null>(null);const [loading,setLoading]=useState(false);const [error,setError]=useState('');const inputRef=useRef<HTMLInputElement|null>(null);const timerRef=useRef<ReturnType<typeof setTimeout>|null>(null)
 useEffect(()=>{if(open){inputRef.current?.focus();inputRef.current?.select()}},[open])
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};if(open)window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[open,onClose])
 const paletteRef=useRef<HTMLDivElement|null>(null)
 // Arrow keys move through every result (commands and search hits); Enter follows the focused link.
 function arrowKeys(e:React.KeyboardEvent){if(e.key!=='ArrowDown'&&e.key!=='ArrowUp')return;const links=Array.from(paletteRef.current?.querySelectorAll<HTMLAnchorElement>('a.hq-result')??[]);if(links.length===0)return;e.preventDefault();const at=links.indexOf(document.activeElement as HTMLAnchorElement);const next=stepIndex(at,links.length,e.key);if(next<0)inputRef.current?.focus();else links[next].focus()}
 const commands=matchCommands(COMMANDS,query)
 useEffect(()=>{
  if(timerRef.current)clearTimeout(timerRef.current)
  const needle=query.trim()
  if(needle.length<2){setResults(null);setError('');setLoading(false);return}
  setLoading(true)
  timerRef.current=setTimeout(()=>{
   void api<GlobalSearchResult>('/hq/search?q='+encodeURIComponent(needle)).then(data=>{setResults(data);setError('')}).catch(e=>{setError((e as Error).message);setResults(null)}).finally(()=>setLoading(false))
  },300)
  return()=>{if(timerRef.current)clearTimeout(timerRef.current)}
 },[query])
 if(!open)return null
 const sections=results?.sections
 return <div className="hq-palette-backdrop" onClick={onClose}><div className="hq-palette" role="dialog" aria-label="Search everything" ref={paletteRef} onKeyDown={arrowKeys} onClick={e=>e.stopPropagation()}>
  <div className="hq-palette-input"><Search size={17}/><input ref={inputRef} aria-label="Search tickets, customers, articles and community" placeholder="Search tickets, customers, articles, community…" value={query} onChange={e=>setQuery(e.target.value)}/>{loading&&<LoaderCircle size={16} className="spin"/>}<kbd>Esc</kbd></div>
  {commands.length>0&&<section className="hq-search-section hq-command-section" aria-label="Commands">{(['Go to','Create'] as const).map(group=>{const rows=commands.filter(c=>c.group===group);return rows.length===0?null:<div key={group}><div className="hq-search-heading"><strong>{group}</strong></div>{rows.map(c=><a key={c.key} className="hq-result hq-command" href={c.href} onClick={onClose}><strong>{c.label}</strong><span>{c.hint}</span></a>)}</div>})}</section>}
  {query.trim().length===0&&<p className="hq-palette-hint">Type to search tickets, customers and articles · ↑ ↓ to move · Enter to open · Esc to close</p>}
  {query.trim().length>0&&query.trim().length<2&&<p className="hq-palette-hint">Type at least 2 characters to search.</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {sections&&<>
   <SearchSection title="Tickets" href="#tickets" error={isSectionError(sections.tickets)?sections.tickets.error:null}>
    {!isSectionError(sections.tickets)&&sections.tickets.items.length===0&&<EmptyState compact>No tickets match.</EmptyState>}
    {!isSectionError(sections.tickets)&&sections.tickets.items.map(t=><a key={t.id} className="hq-result" href={'#tickets?ticket='+t.id} onClick={onClose}><strong>#{t.number}</strong><span>{t.title}</span><em>{stateLabel(t.state)}</em></a>)}
   </SearchSection>
   <SearchSection title="Customers" href="#customers" error={isSectionError(sections.customers)?sections.customers.error:null}>
    {!isSectionError(sections.customers)&&sections.customers.items.length===0&&<EmptyState compact>No customers match.</EmptyState>}
    {!isSectionError(sections.customers)&&sections.customers.items.map(c=><a key={c.id} className="hq-result" href={'#tickets?customer='+c.id+'&view=all'} onClick={onClose}><strong>{c.name}</strong><span>{c.email||'No email'}</span><em>{c.phone||''}</em></a>)}
   </SearchSection>
   <SearchSection title="Knowledge base" href="#knowledge" error={isSectionError(sections.articles)?sections.articles.error:null}>
    {!isSectionError(sections.articles)&&sections.articles.items.length===0&&<EmptyState compact>No articles match.</EmptyState>}
    {!isSectionError(sections.articles)&&sections.articles.items.map(a=><a key={a.id} className="hq-result" href="#knowledge" onClick={onClose}><strong>{a.title}</strong><span>{a.category}</span><em>Article</em></a>)}
   </SearchSection>
   <SearchSection title="Community" href="#operations/community" error={isSectionError(sections.community)?sections.community.error:null}>
    {!isSectionError(sections.community)&&sections.community.items.length===0&&<EmptyState compact>No topics match.</EmptyState>}
    {!isSectionError(sections.community)&&sections.community.items.map(t=><a key={t.id} className="hq-result" href={'#operations/community/'+t.id} onClick={onClose}><strong>{t.title}</strong><span>{t.category||'General'}</span><em>Topic</em></a>)}
   </SearchSection>
   <p className="hq-palette-hint">Showing up to 5 results per section. Open the section for the full list.</p>
  </>}
 </div></div>
}

function SearchSection({title,href,error,children}:{title:string;href:string;error:string|null;children:React.ReactNode}){
 return <section className="hq-search-section" aria-label={title}><div className="hq-search-heading"><strong>{title}</strong><a href={href}>Open {title.toLowerCase()}</a></div>{error?<p className="hq-section-error" role="alert">{title} search is unavailable: {error}</p>:children}</section>
}
