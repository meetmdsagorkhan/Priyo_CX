// Team Feeds (Zoho rebuild, increment 17). Internal team feed over
// GET /cx/hq/feeds and POST /cx/hq/feeds (+ POST .../delete): composer,
// department filter, search. Posts are visible to every agent who can
// read the post's department; nothing is sent outside the team and there
// is no follower graph — this is a shared noticeboard, not a social
// network. Deleting is for the author or a manager.
import {useEffect,useRef,useState} from 'react'
import {LoaderCircle,MessageSquare,Search,Send,Trash2} from 'lucide-react'
import {api,dateTime} from './types'
import type {Group,User} from './types'
import type {FeedPost} from './hqTypes'

export default function TeamFeeds({user,groups}:{user:User;groups:Group[]}){
 const [posts,setPosts]=useState<FeedPost[]>([]);const [body,setBody]=useState('');const [filter,setFilter]=useState<'all'|'mine'>('all');const [groupId,setGroupId]=useState(0);const [query,setQuery]=useState('');const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [posting,setPosting]=useState(false);const [notice,setNotice]=useState('');const composerRef=useRef<HTMLTextAreaElement|null>(null)
 async function load(){setLoading(true);setError('');try{const params=new URLSearchParams();if(filter==='mine')params.set('filter','mine');if(groupId)params.set('group_id',String(groupId));if(query.trim())params.set('q',query.trim());const res=await api<{items:FeedPost[]}>('/hq/feeds?'+params.toString());setPosts(res.items)}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
 useEffect(()=>{void load()},[filter,groupId])
 useEffect(()=>{const timer=setTimeout(()=>void load(),300);return()=>clearTimeout(timer)},[query])
 async function post(){if(!body.trim())return;setPosting(true);setError('');setNotice('');try{const created=await api<FeedPost>('/hq/feeds','POST',{body:body.trim(),group_id:groupId||undefined,request_id:crypto.randomUUID()});setBody('');setPosts(old=>[created,...old]);setNotice(created?'Posted to your team.':'')}catch(e){setError((e as Error).message)}finally{setPosting(false)}}
 async function remove(id:string){try{await api('/hq/feeds/'+encodeURIComponent(id)+'/delete','POST',{});setPosts(old=>old.filter(p=>p.id!==id))}catch(e){setError((e as Error).message)}}
 return <section className="desk-reports hq-feeds"><header><div><h1>Team Feeds</h1><p>Share updates with your team — shift notes, heads-ups, wins. Only staff see this.</p></div></header>
  <div className="hq-composer" aria-label="Share with my team"><label htmlFor="hq-feed-body">Share with my team…</label><textarea id="hq-feed-body" ref={composerRef} rows={3} maxLength={2000} value={body} placeholder="Share with my team…" onChange={e=>setBody(e.target.value)}/><div className="hq-composer-footer"><span>{body.length}/2000</span><button type="button" className="desk-secondary" disabled={!body.trim()} onClick={()=>setBody('')}>Cancel</button><button type="button" className="desk-primary" disabled={posting||!body.trim()} onClick={()=>void post()}><Send size={15}/>{posting?'Posting…':'Share post'}</button></div></div>
  {notice&&<p className="hq-panel-note" role="status">{notice}</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  <div className="hq-feed-filters" role="group" aria-label="Feed filters">
   <button type="button" className={filter==='all'?'selected':''} aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>All feeds</button>
   <button type="button" className={filter==='mine'?'selected':''} aria-pressed={filter==='mine'} onClick={()=>setFilter('mine')}>My posts</button>
   <label>Department<select aria-label="Department" value={groupId} onChange={e=>setGroupId(Number(e.target.value))}><option value={0}>All departments</option>{groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
   <label className="desk-search"><Search size={16}/><input aria-label="Search the feed" placeholder="Search posts…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
  </div>
  {loading?<p className="desk-empty" role="status"><LoaderCircle size={18} className="spin"/>Loading the feed…</p>:posts.length===0?<div className="desk-empty"><MessageSquare size={30}/><h2>No posts yet</h2><p>Start a conversation — share the first update with your team.</p><button type="button" className="desk-secondary" onClick={()=>composerRef.current?.focus()}>Start a conversation</button></div>:<ul className="hq-feed-list">{posts.map(post=><li key={post.id}><div className="hq-feed-head"><span className="hq-feed-avatar">{post.author_name.split(' ').map(n=>n[0]).slice(0,2).join('')}</span><div><strong>{post.author_name}</strong><time>{dateTime(post.created_at)}</time></div>{(post.author_id===user.id||user.manager)&&<button type="button" className="desk-icon" aria-label="Delete post" onClick={()=>void remove(post.id)}><Trash2 size={15}/></button>}</div><p>{post.body}</p></li>)}</ul>}
 </section>
}
