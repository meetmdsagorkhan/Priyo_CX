import {formatDateTime} from './datetime'
import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {label, presentDate} from './present'
import {BookOpen,Search,ChevronRight,ArrowLeft,Copy,Check,Plus,ThumbsUp,ThumbsDown,Paperclip,MessageSquare,BarChart3,History,Star} from 'lucide-react'
import {api,dateTime,type Group,type User} from './types'
import {barPercent} from './chartMath'

import {draftStatusLabel,isExpired,isReviewOverdue,parseRelatedIds,parseTags,richHtmlToText,sanitizeRichHtml,seoWarnings} from './knowledgeDraft'
import RichEditor from './RichEditor'
import KbTemplates,{type KbTemplate} from './KbTemplates'
import KbModeration from './KbModeration'
import KbRecycleBin from './KbRecycleBin'
import KbManage from './KbManage'
import KbDashboard from './KbDashboard'
import KbGallery from './KbGallery'
import KbInsights from './KbInsights'
import GuidedFlows from './GuidedFlows'
import AttachmentDownload from './AttachmentDownload'
import SelfServiceWidget from './SelfServiceWidget'
import PanelSplitter,{usePanelWidth} from './PanelSplitter'
import './zoho-inc21.css'

type Article={id:number;answer_id?:number;title:string;category:string;visibility:string;updated_at:string;body?:string}
type DraftTranslation={locale:string;title:string;body:string}
type DraftAttachment={filename:string;size:number;'mime-type':string}
type Draft={id:string;group_id:number;author_id?:number;title:string;body:string;audience:'public'|'internal';status:'draft'|'approved'|'published'|'revoked';updated_at:string;locale:string;translations:DraftTranslation[];category_id:number|null;bridge_category_id?:string|null;category_name?:string|null;self_approved?:boolean;review_at:string|null;expires_at:string|null;related_article_ids:number[];related_unresolved:number[];attachments:DraftAttachment[];native_answer_id:number|null;review_overdue:boolean;expired:boolean;tags:string[];seo_title:string|null;seo_keywords:string|null;seo_description:string|null;visible_to:'agents'|'departments'|'public';visible_group_ids:number[];add_as_feedback:boolean;other_managers_exist?:boolean;publication_label?:string|null;recycled:boolean;versions:{title:string;updated_at:string}[]}
type KbCategory={id:string;name:string;native_category_id:number|null;active:boolean}
type KbComment={id:string;article_id:number|null;body:string;author_id:number;author_name:string|null;status:string;created_at:string}
type FeedbackItem={id:string;article_id:number|null;helpful:boolean;comment:string;author_id:number;author_name:string|null;created_at:string}
type Insight={views:number;likes:number;dislikes:number;helpful_yes:number;helpful_no:number;helpfulness_pct:number|null;comments_count:number;feedback_count:number}
type HistoryEvent={at:string|null;actor_id:number|null;action:string;detail:Record<string,unknown>;draft_id:string|null}
type ArticleAttachment={filename:string;size:number;'mime-type':string}
type Section='articles'|'templates'|'moderation'|'recycle'|'dashboard'|'manage'|'flows'|'widget'|'gallery'|'insights'
type ReaderTab='article'|'comments'|'attachments'|'insights'|'feedback'|'history'

/* Article visibility, in plain words: a public article is published, never
   a bare caps badge. The reader shows it as a dot + text badge. */
function visibilityLabel(visibility: string): string {
  return visibility === 'public' ? 'Published to help centre'
    : visibility === 'internal' ? 'Staff only — not in help centre'
    : visibility ? visibility.charAt(0).toUpperCase() + visibility.slice(1) : 'Not set'
}
const SECTIONS:{id:Section;label:string}[]=[
 {id:'articles',label:'Articles'},{id:'templates',label:'Templates'},{id:'moderation',label:'Moderation'},{id:'recycle',label:'Recycle bin'},{id:'dashboard',label:'Dashboard'},{id:'manage',label:'Manage knowledge'},{id:'flows',label:'Guided flows'},{id:'widget',label:'Help widget'},{id:'gallery',label:'Gallery'},{id:'insights',label:'Insights'},
]
const READER_TABS:{id:ReaderTab;label:string}[]=[
 {id:'article',label:'Article'},{id:'comments',label:'Comments'},{id:'attachments',label:'Attachments'},{id:'insights',label:'Insights'},{id:'feedback',label:'Feedback'},{id:'history',label:'History'},
]
export default function Knowledge({user,groups}:{user:User;groups:Group[]}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const [section,setSection]=useState<Section>('articles')
 const [tab,setTab]=useState<'published'|'drafts'>('published')
 const [draftFilter,setDraftFilter]=useState<'all'|'review'|'expired'>('all')
 const [query,setQuery]=useState('');const [rows,setRows]=useState<Article[]>([]);const [article,setArticle]=useState<Article|null>(null);const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [copied,setCopied]=useState(false);const [offset,setOffset]=useState(0);const [next,setNext]=useState<number|null>(null);const [articleLoading,setArticleLoading]=useState(false);const [revision,setRevision]=useState(0);const articleRequest=useRef(0)
 const [drafts,setDrafts]=useState<Draft[]>([]),[newDraft,setNewDraft]=useState(false),[editingId,setEditingId]=useState<string|null>(null),[draftTitle,setDraftTitle]=useState(''),[draftBody,setDraftBody]=useState(''),[draftAudience,setDraftAudience]=useState<'internal'|'public'>('internal'),[draftBusy,setDraftBusy]=useState(false)
 const [draftReview,setDraftReview]=useState(''),[draftExpiry,setDraftExpiry]=useState(''),[draftRelated,setDraftRelated]=useState(''),[draftBnTitle,setDraftBnTitle]=useState(''),[draftBnBody,setDraftBnBody]=useState(''),[draftFile,setDraftFile]=useState<{filename:string;data:string}|null>(null)
 const [draftGroup,setDraftGroup]=useState(writableGroups[0]?.id||0)
 const [draftLocale,setDraftLocale]=useState('en-us'),[draftTags,setDraftTags]=useState(''),[draftSeoTitle,setDraftSeoTitle]=useState(''),[draftSeoKeywords,setDraftSeoKeywords]=useState(''),[draftSeoDescription,setDraftSeoDescription]=useState(''),[draftVisibleTo,setDraftVisibleTo]=useState<'agents'|'departments'|'public'>('agents'),[draftVisibleGroups,setDraftVisibleGroups]=useState<number[]>([]),[draftAddFeedback,setDraftAddFeedback]=useState(false)
 const [categories,setCategories]=useState<KbCategory[]>([]),[draftBridgeCategory,setDraftBridgeCategory]=useState('')
 const [readerTab,setReaderTab]=useState<ReaderTab>('article')
 const [comments,setComments]=useState<KbComment[]>([]),[commentBody,setCommentBody]=useState(''),[commentNotice,setCommentNotice]=useState('')
 const [insights,setInsights]=useState<Insight|null>(null)
 const [feedback,setFeedback]=useState<FeedbackItem[]>([]),[feedbackHelpful,setFeedbackHelpful]=useState<boolean|null>(null),[feedbackComment,setFeedbackComment]=useState('')
 const [history,setHistory]=useState<HistoryEvent[]>([])
 const [articleAttachments,setArticleAttachments]=useState<ArticleAttachment[]>([]),[articleFile,setArticleFile]=useState<{filename:string;data:string}|null>(null),[articleScanner,setArticleScanner]=useState<{configured:boolean;detail:string}|null>(null)
 const [notice,setNotice]=useState('')
 const [errorRetry,setErrorRetry]=useState(false)
 function fail(err:unknown){setErrorRetry(false);setError((err as Error).message)}
 /* Dark-mode round — article list splitter (DARK-SPEC.md §7): list |
    reader, default 340px (the CSS width), 260–520px, reader never
    below 480px. No inline width until the first drag; desktop only
    (≥1101px), where the two panes sit side-by-side. */
 const [kbStored,setKbWidth,resetKbWidth]=usePanelWidth('priyo:panel-knowledge',260,520)
 const [kbDesktop,setKbDesktop]=useState(()=>window.matchMedia('(min-width:1101px)').matches)
 const kbColumnsRef=useRef<HTMLDivElement>(null);const kbListRef=useRef<HTMLElement>(null)
 const [kbColumnsWidth,setKbColumnsWidth]=useState(0);const [kbMeasuredList,setKbMeasuredList]=useState(0)
 useEffect(()=>{const media=window.matchMedia('(min-width:1101px)');const changed=()=>setKbDesktop(media.matches);media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed)},[])
 useLayoutEffect(()=>{const measure=()=>{const columns=kbColumnsRef.current;if(columns){setKbColumnsWidth(columns.clientWidth);if(kbListRef.current)setKbMeasuredList(kbListRef.current.clientWidth)}};measure();const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(measure):null;if(kbColumnsRef.current&&observer)observer.observe(kbColumnsRef.current);window.addEventListener('resize',measure);return()=>{observer?.disconnect();window.removeEventListener('resize',measure)}},[section,tab])
 const kbCurrent=kbStored??(kbMeasuredList||340)
 const kbCap=kbColumnsWidth>0?Math.max(260,kbColumnsWidth-480-9):520
 const kbEffective=kbStored===null?kbCurrent:Math.min(kbStored,kbCap)
 const kbMax=Math.max(kbEffective,Math.min(520,kbCap))
 // D17 — auto-select the first article on desktop, like the inbox
 // auto-selects its first ticket, so Knowledge does not open onto a
 // mostly empty "Select an article" pane. Phone keeps the list: below
 // 761px opening an article hides the list, so no auto-select there.
 // The flag is per search: a new query re-arms it, and an explicit
 // "Back to articles" disarms it for the rest of that list.
 const autoSelectDone=useRef(false)
 useEffect(()=>{let current=true;setLoading(true);setError('');const timer=setTimeout(()=>api<{items:Article[];next_offset:number|null}>('/desk/knowledge?q='+encodeURIComponent(query)+'&offset='+offset).then(data=>{if(current){setRows(old=>offset?[...old,...data.items]:data.items);setNext(data.next_offset)}}).catch(e=>{if(current){setErrorRetry(true);setError(e.message)}}).finally(()=>{if(current)setLoading(false)}),200);return()=>{current=false;clearTimeout(timer)}},[query,offset,revision])
 useEffect(()=>{
  if(section!=='articles'||tab!=='published'||!rows.length||article||articleLoading||autoSelectDone.current)return
  if(!matchMedia('(min-width:761px)').matches)return
  autoSelectDone.current=true
  void open(rows[0].id)
 },[rows,article,articleLoading,tab,section])
 useEffect(()=>{void api<{items:KbCategory[]}>('/desk/knowledge/categories').then(d=>setCategories(d.items)).catch(()=>setCategories([]))},[])
 function loadDrafts(){void api<{items:Draft[]}>('/desk/knowledge/drafts').then(d=>setDrafts(d.items)).catch(e=>setError((e as Error).message))}
 useEffect(()=>{if(tab==='drafts')loadDrafts()},[tab])
 function resetDraftForm(){
  setDraftTitle('');setDraftBody('');setDraftBnTitle('');setDraftBnBody('');setDraftReview('');setDraftExpiry('');setDraftRelated('');setDraftFile(null);setEditingId(null);setDraftLocale('en-us');setDraftTags('');setDraftSeoTitle('');setDraftSeoKeywords('');setDraftSeoDescription('');setDraftVisibleTo('agents');setDraftVisibleGroups([]);setDraftAddFeedback(false);setDraftBridgeCategory('')
 }
 useEffect(()=>{const open=()=>{if(window.location.hash.includes('?new=1')){setTab('drafts');openDraftForm()}};open();window.addEventListener('hashchange',open);return()=>window.removeEventListener('hashchange',open)},[])
 function openDraftForm(draft?:Draft){
  if(draft){
   setEditingId(draft.id);setDraftGroup(draft.group_id);setDraftTitle(draft.title);setDraftBody(draft.body);setDraftAudience(draft.audience);setDraftLocale(draft.locale)
   setDraftBridgeCategory(draft.bridge_category_id||'')
   setDraftReview(draft.review_at||'');setDraftExpiry(draft.expires_at||'');setDraftRelated((draft.related_article_ids||[]).join(', '))
   const bn=draft.translations.find(t=>t.locale==='bn');setDraftBnTitle(bn?.title||'');setDraftBnBody(bn?.body||'')
   setDraftTags((draft.tags||[]).join(', '));setDraftSeoTitle(draft.seo_title||'');setDraftSeoKeywords(draft.seo_keywords||'');setDraftSeoDescription(draft.seo_description||'')
   setDraftVisibleTo(draft.visible_to||'agents');setDraftVisibleGroups(draft.visible_group_ids||[]);setDraftAddFeedback(draft.add_as_feedback||false)
  }else resetDraftForm()
  setNewDraft(true)
 }
 function useTemplate(template:KbTemplate){
  resetDraftForm();setDraftTitle(template.title);setDraftBody(template.body);setDraftLocale(template.locale)
  setDraftTags((template.tags||[]).join(', '));setDraftSeoTitle(template.seo_title||'');setDraftSeoKeywords(template.seo_keywords||'');setDraftSeoDescription(template.seo_description||'')
  if(template.category_id)setDraftBridgeCategory(template.category_id)
  setSection('articles');setTab('drafts');setNewDraft(true)
  setNotice(`Draft started from template “${template.title}”. It still needs approval before publishing.`)
 }
 async function saveDraft(e:React.FormEvent){
  e.preventDefault();if(!draftTitle.trim()||!draftBody.trim()||!draftGroup||draftBusy)return
  setDraftBusy(true);setError('');setNotice('')
  try{
   const translations=draftBnTitle.trim()&&draftBnBody.trim()?[{locale:'bn',title:draftBnTitle.trim(),body:draftBnBody.trim()}]:[]
   const common={title:draftTitle.trim(),body:draftBody.trim(),audience:draftAudience,locale:draftLocale,bridge_category_id:draftBridgeCategory||null,translations,review_at:draftReview||null,expires_at:draftExpiry||null,related_article_ids:parseRelatedIds(draftRelated),tags:parseTags(draftTags),seo_title:draftSeoTitle.trim()||null,seo_keywords:draftSeoKeywords.trim()||null,seo_description:draftSeoDescription.trim()||null,visible_to:draftVisibleTo,visible_group_ids:draftVisibleTo==='departments'?draftVisibleGroups:[],add_as_feedback:draftAddFeedback}
   let createdId=editingId
   if(editingId){
    await api(`/desk/knowledge/drafts/${editingId}`,'PATCH',common)
   }else{
    const created=await api<{id:string}>('/desk/knowledge/drafts','POST',{group_id:draftGroup,...common})
    createdId=created.id
   }
   if(draftFile&&createdId){
    try{await api(`/desk/knowledge/drafts/${createdId}/attachments`,'POST',draftFile)}
    catch(attachErr){
     // The draft itself saved; only the file failed. Stay on this
     // draft so saving again updates it instead of duplicating it.
     setEditingId(createdId);loadDrafts()
     setError(`Draft saved, but “${draftFile.filename}” was not attached: ${(attachErr as Error).message} Choose the file again and save — this updates the same draft, it will not create another.`)
     return
    }
   }
   resetDraftForm();setNewDraft(false);loadDrafts();setNotice('Draft saved.')
  }
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function approveDraft(id:string,selfApprove=false){
  setDraftBusy(true);setError('')
  try{const r=await api<{self_approved?:boolean}>(`/desk/knowledge/drafts/${id}/approve`,'POST',selfApprove?{self_approve:true,acknowledge:true}:{});if(r.self_approved)setNotice('Draft self-approved. As the only manager there was no second reviewer; this is recorded in the audit log.');loadDrafts()}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function publishDraft(draft:Draft){
  setDraftBusy(true);setError('')
  try{await api(`/desk/knowledge/drafts/${draft.id}/publish`,'POST',{});loadDrafts();setOffset(0);setRevision(n=>n+1);setNotice(draft.audience==='internal'?'Published for staff only. It appears under Published for the team and is not in the help centre.':'Published. It now appears under Published and in the help centre.')}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function revokeDraft(id:string){
  setDraftBusy(true);setError('')
  try{await api(`/desk/knowledge/drafts/${id}/revoke`,'POST',{});loadDrafts()}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function recycleDraft(id:string){
  setDraftBusy(true);setError('')
  try{await api(`/desk/knowledge/drafts/${id}/recycle`,'POST',{});loadDrafts();setNotice('Moved to the recycle bin. Restore it from Recycle bin.')}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function editArticle(id:number){
  setDraftBusy(true);setError('')
  try{
   await api(`/desk/knowledge/${id}/edit-draft`,'POST',{group_id:draftGroup||writableGroups[0]?.id})
   setNotice('A new draft was started from this article. Edit it, then approve and publish to update the live article.')
   setTab('drafts');loadDrafts()
  }catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function revokeArticle(id:number){
  setDraftBusy(true);setError('')
  try{await api(`/desk/knowledge/${id}/revoke`,'POST',{});setArticle(null);setRevision(n=>n+1)}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 async function recycleArticle(id:number){
  setDraftBusy(true);setError('')
  try{await api(`/desk/knowledge/${id}/recycle`,'POST',{});setArticle(null);setRevision(n=>n+1);setNotice('Article moved to the recycle bin.')}
  catch(err){fail(err)}finally{setDraftBusy(false)}
 }
 function onDraftFile(file:File|undefined){
  if(!file){setDraftFile(null);return}
  const reader=new FileReader()
  reader.onload=()=>{const text=String(reader.result||'');const data=text.includes(',')?text.split(',')[1]:text;setDraftFile({filename:file.name,data})}
  reader.onerror=()=>setError('Could not read that file. Try again.')
  reader.readAsDataURL(file)
 }

 function onArticleFile(file:File|undefined){
  if(!file){setArticleFile(null);return}
  const reader=new FileReader()
  reader.onload=()=>{const text=String(reader.result||'');const data=text.includes(',')?text.split(',')[1]:text;setArticleFile({filename:file.name,data})}
  reader.onerror=()=>setError('Could not read that file. Try again.')
  reader.readAsDataURL(file)
 }
 function loadReaderData(id:number){
  setInsights(null);setComments([]);setFeedback([]);setHistory([]);setArticleAttachments([])
  void api<Insight>(`/desk/knowledge/articles/${id}/insights`).then(setInsights).catch(()=>setInsights(null))
  void api<{items:KbComment[]}>(`/desk/knowledge/articles/${id}/comments`).then(d=>setComments(d.items)).catch(()=>setComments([]))
  void api<{items:FeedbackItem[]}>(`/desk/knowledge/articles/${id}/feedback`).then(d=>setFeedback(d.items)).catch(()=>setFeedback([]))
  void api<{events:HistoryEvent[]}>(`/desk/knowledge/articles/${id}/history`).then(d=>setHistory(d.events)).catch(()=>setHistory([]))
  void api<{items:ArticleAttachment[];attachment_scanner?:{configured:boolean;detail:string}}>(`/desk/knowledge/articles/${id}/attachments`).then(d=>{setArticleAttachments(d.items);setArticleScanner(d.attachment_scanner??null)}).catch(()=>setArticleAttachments([]))
  void api(`/desk/knowledge/articles/${id}/view`,'POST',{}).catch(()=>undefined)
  // Zoho rebuild consolidation — increment 24: the reports aggregate
  // (GET /reports/kb-feedback) reads its own view/helpfulness store, so
  // also record the view there. Fire-and-forget; a failure here must
  // never break the reader.
  void api(`/desk/knowledge/${id}/view`,'POST',{}).catch(()=>undefined)
 }
 async function open(id:number){const request=++articleRequest.current;setError('');setArticle(null);setArticleLoading(true);setReaderTab('article');try{const result=await api<Article>('/desk/knowledge/'+id);if(request===articleRequest.current){setArticle(result);setCopied(false);loadReaderData(id)}}catch(e){if(request===articleRequest.current)setError((e as Error).message)}finally{if(request===articleRequest.current)setArticleLoading(false)}}
 async function vote(vote:'like'|'dislike'){
  if(!article)return
  setError('')
  try{const counts=await api<Insight>(`/desk/knowledge/articles/${article.id}/vote`,'POST',{vote});setInsights(old=>old?{...old,likes:counts.likes,dislikes:counts.dislikes}:old)
   // Zoho rebuild consolidation — increment 24: mirror the vote into
   // the reports helpfulness store (GET /reports/kb-feedback).
   void api(`/desk/knowledge/${article.id}/helpfulness`,'POST',{helpful:vote==='like'}).catch(()=>undefined)}
  catch(err){fail(err)}
 }
 async function postComment(e:React.FormEvent){
  e.preventDefault();if(!article||!commentBody.trim())return
  setError('');setCommentNotice('')
  try{await api(`/desk/knowledge/articles/${article.id}/comments`,'POST',{body:commentBody.trim()});setCommentBody('');setCommentNotice('Thanks — your comment is waiting for approval and will appear once a supervisor approves it.')}
  catch(err){fail(err)}
 }
 async function postFeedback(e:React.FormEvent){
  e.preventDefault();if(!article||feedbackHelpful===null)return
  setError('')
  try{
   await api(`/desk/knowledge/articles/${article.id}/feedback`,'POST',{helpful:feedbackHelpful,comment:feedbackComment.trim()})
   setFeedbackHelpful(null);setFeedbackComment('');loadReaderData(article.id)
  }catch(err){fail(err)}
 }
 async function uploadArticleAttachment(){
  if(!article||!articleFile)return
  setError('')
  try{
   await api(`/desk/knowledge/articles/${article.id}/attachments`,'POST',articleFile)
   setArticleFile(null);loadReaderData(article.id)
  }catch(err){fail(err)}
 }
 const filteredDrafts=drafts.filter(d=>draftFilter==='all'?true:draftFilter==='review'?isReviewOverdue(d.review_at,d.status):isExpired(d.expires_at,d.status))
 const articleBodyHtml=article?.body&&article.body.includes('<')?sanitizeRichHtml(article.body):''
 return<section className="desk-knowledge"><header><div><h1>Knowledge</h1><p>Answers and procedures available to your support team.</p></div></header>
 <nav className="kb21-sections" aria-label="Knowledge sections">{SECTIONS.map(s=><button key={s.id} className={section===s.id?'selected':''} aria-current={section===s.id?'page':undefined} onClick={()=>setSection(s.id)}>{s.label}</button>)}</nav>
 {notice&&<p className="kb21-notice" role="status">{notice}<button onClick={()=>setNotice('')}>Dismiss</button></p>}
 {error&&<p className="desk-error" role="alert">{error}{errorRetry&&<button onClick={()=>{setError('');setRevision(n=>n+1);setOffset(0)}}>Retry article list</button>}<button onClick={()=>setError('')}>Dismiss</button></p>}
 {section==='templates'&&<KbTemplates groups={groups} user={user} onUse={useTemplate}/>}
 {section==='moderation'&&<KbModeration/>}
 {section==='recycle'&&<KbRecycleBin/>}
 {section==='dashboard'&&<KbDashboard/>}
 {section==='manage'&&<KbManage groups={groups} user={user}/>}
 {section==='flows'&&<GuidedFlows groups={groups} user={user}/>}
 {section==='widget'&&<div className="kb21-section"><div className="kb21-section-head"><div><h2>Help widget</h2><p>The self-service panel customers see in the help center and the embeddable widget.</p></div></div><SelfServiceWidget preview/></div>}
 {section==='gallery'&&<KbGallery groupId={writableGroups[0]?.id??groups[0]?.id??0}/>}
 {section==='insights'&&<KbInsights/>}
 {section==='articles'&&<><div className="queue-display-actions kb21-article-tabs">
  <button className={'desk-secondary'+(tab==='published'?' selected':'')} onClick={()=>setTab('published')}>Published</button>
  <button className={'desk-secondary'+(tab==='drafts'?' selected':'')} onClick={()=>setTab('drafts')}>Drafts</button>
  {tab==='published'&&<label className="desk-search"><Search size={16}/><input aria-label="Search knowledge" placeholder="Search articles…" value={query} onChange={e=>{autoSelectDone.current=false;setQuery(e.target.value);setOffset(0)}}/></label>}
  {writableGroups.length>0&&<button className="desk-primary" onClick={()=>{if(tab!=='drafts')setTab('drafts');openDraftForm()}}><Plus size={15}/>{tab==='drafts'?'New draft':'New article'}</button>}
 </div>
 {tab==='drafts'&&<div className="queue-display-actions kb21-article-tabs">
  <button className={'desk-secondary'+(draftFilter==='all'?' selected':'')} onClick={()=>setDraftFilter('all')}>All drafts</button>
  <button className={'desk-secondary'+(draftFilter==='review'?' selected':'')} onClick={()=>setDraftFilter('review')}>Review due</button>
  <button className={'desk-secondary'+(draftFilter==='expired'?' selected':'')} onClick={()=>setDraftFilter('expired')}>Expired</button>
 </div>}
 {tab==='drafts'?<div className="knowledge-drafts">{newDraft&&<form className="new-customer-intake" onSubmit={e=>void saveDraft(e)}><fieldset disabled={draftBusy}>
  <label>Department<select required aria-label="Draft department" value={draftGroup} onChange={e=>setDraftGroup(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
  <label>Article title<input required minLength={3} maxLength={240} value={draftTitle} onChange={e=>setDraftTitle(e.target.value)}/></label>
  <label>Language<select aria-label="Article language" value={draftLocale} onChange={e=>setDraftLocale(e.target.value)}><option value="en-us">English (US)</option><option value="bn">Bengali</option></select></label>
  <label>Audience<select value={draftAudience} onChange={e=>{const next=e.target.value as 'internal'|'public';setDraftAudience(next);setDraftVisibleTo(next==='public'?'public':'agents')}}><option value="internal">Internal only — staff, not in the help centre</option><option value="public">Public — published to the help centre</option></select></label>
  <RichEditor label="Article content" value={draftBody} onChange={setDraftBody} disabled={draftBusy}/>
  <label>Bengali title (optional)<input maxLength={240} value={draftBnTitle} onChange={e=>setDraftBnTitle(e.target.value)} placeholder="বাংলা শিরোনাম"/></label>
  <RichEditor label="Bengali content (optional)" value={draftBnBody} onChange={setDraftBnBody} disabled={draftBusy} placeholder="বাংলা বিষয়বস্তু"/>
  <label>Category (required to publish)<select aria-label="Article category" value={draftBridgeCategory} onChange={e=>setDraftBridgeCategory(e.target.value)}><option value="">Choose a category…</option>{categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
  <label>Tags (comma separated)<input value={draftTags} onChange={e=>setDraftTags(e.target.value)} placeholder="billing, refund"/></label>
  <label>Title tag (SEO)<input maxLength={70} value={draftSeoTitle} onChange={e=>setDraftSeoTitle(e.target.value)} placeholder="Shown in search results"/></label>
  <label>Meta keywords<input maxLength={255} value={draftSeoKeywords} onChange={e=>setDraftSeoKeywords(e.target.value)} placeholder="billing, refund, payment"/></label>
  <label>Meta description<textarea rows={2} maxLength={160} value={draftSeoDescription} onChange={e=>setDraftSeoDescription(e.target.value)} placeholder="One or two sentences for search results"/></label>
  {seoWarnings({seo_title:draftSeoTitle,seo_keywords:draftSeoKeywords,seo_description:draftSeoDescription}).map(w=><p key={w} className="kb21-hint">{w}</p>)}
  <label>Visible to<select value={draftVisibleTo} onChange={e=>setDraftVisibleTo(e.target.value as 'agents'|'departments'|'public')}>{draftAudience==='public'?<option value="public">Everyone (help centre)</option>:<><option value="agents">All agents</option><option value="departments">Named departments</option></>}</select></label>
  <p className="kb21-hint">{draftAudience==='public'?'A public article is visible to everyone in the help centre once published.':'An internal article stays with staff; it never appears in the help centre.'}</p>
  {draftVisibleTo==='departments'&&<fieldset><legend>Departments</legend>{groups.map(g=><label key={g.id} className="kb21-check"><input type="checkbox" checked={draftVisibleGroups.includes(g.id)} onChange={()=>setDraftVisibleGroups(old=>old.includes(g.id)?old.filter(v=>v!==g.id):[...old,g.id])}/>{g.name}</label>)}</fieldset>}
  <label className="kb21-check"><input type="checkbox" checked={draftAddFeedback} onChange={e=>setDraftAddFeedback(e.target.checked)}/>Add as feedback — let readers comment on this article once it is published</label>
  <label>Review by<input type="date" value={draftReview} onChange={e=>setDraftReview(e.target.value)}/></label>
  <label>Expires on<input type="date" value={draftExpiry} onChange={e=>setDraftExpiry(e.target.value)}/></label>
  <label>Related article ids<input value={draftRelated} onChange={e=>setDraftRelated(e.target.value)} placeholder="e.g. 11, 12"/></label>
  <label>Attachment (PDF, PNG, JPEG or text; scanned before saving)<input type="file" onChange={e=>onDraftFile(e.target.files?.[0])}/></label>{draftFile&&<p>{draftFile.filename} attached — it will be scanned when the draft is saved.</p>}
 </fieldset><footer><button type="button" className="desk-secondary" onClick={()=>{resetDraftForm();setNewDraft(false)}}>Cancel</button><button type="submit" className="desk-primary" disabled={draftBusy}>{draftBusy?'Saving…':editingId?'Save changes':'Save draft'}</button></footer></form>}
 {tab==='drafts'&&drafts.length>0&&<div className="knowledge-strip" aria-label="Authored articles by status">{(()=>{const counts:Record<string,number>={};for(const d of drafts)counts[d.status]=(counts[d.status]??0)+1;const entries=Object.entries(counts).sort((a,b)=>b[1]-a[1]);const max=entries[0]?.[1]??1;return <><span className="knowledge-strip-title">{drafts.length} authored article{drafts.length===1?'':'s'} by status</span>{entries.map(([status,n])=><span key={status} className="knowledge-strip-row"><span>{label(status)}</span><span className="chart-bar-track"><span className="chart-bar-fill" style={{width:barPercent(n,max)+'%'}}/></span><strong>{n}</strong></span>)}</>})()}</div>}{!filteredDrafts.length?<EmptyState><BookOpen size={28}/><h2>{draftFilter==='all'?'No authored drafts yet':'No drafts in this view'}</h2><p>Create a draft to prepare new team or help-center procedures.</p></EmptyState>:<div className="knowledge-list">{filteredDrafts.map(d=><div key={d.id} className="new-customer-intake"><strong>{d.title}</strong><p>{d.publication_label||draftStatusLabel(d.status,d.audience)}</p><p>{label(d.audience)} · {label(d.status)} · Updated {dateTime(d.updated_at)}</p><p>{richHtmlToText(d.body).slice(0,240)}</p>{d.translations.map(t=><p key={t.locale}>{t.locale==='bn'?'Bengali':'English'}: {t.title}</p>)}{d.tags.length>0&&<p>Tags: {d.tags.join(', ')}</p>}{d.versions.length>0&&<p>{d.versions.length} earlier version{d.versions.length>1?'s':''} saved</p>}{d.review_at&&<p>Review by {presentDate(d.review_at, d.review_at)}{isReviewOverdue(d.review_at,d.status)?' — review overdue':''}</p>}{d.expires_at&&<p>Expires {presentDate(d.expires_at, d.expires_at)}{isExpired(d.expires_at,d.status)?' — expired':''}</p>}{d.related_article_ids.length>0&&<p>{d.related_article_ids.length} related {d.related_article_ids.length===1?'article':'articles'}</p>}{d.related_unresolved.length>0&&<p>Some related articles could not be found.</p>}{d.attachments.length>0&&<div><p>Attachments:</p><ul>{d.attachments.map(a=><li key={a.filename}><AttachmentDownload url={'/priyo/cx/desk/knowledge/drafts/'+d.id+'/attachments/'+encodeURIComponent(a.filename)} filename={a.filename} size={a.size} onRemove={(d.status==='draft'||d.status==='approved')&&writableGroups.some(g=>g.id===d.group_id)?async()=>{await api(`/desk/knowledge/drafts/${d.id}/attachments/${encodeURIComponent(a.filename)}/delete`,'POST',{})}:undefined} onRemoved={()=>{loadDrafts();setNotice(`Removed ${a.filename} from the draft.`)}}/></li>)}</ul></div>}{d.native_answer_id!==null&&d.native_answer_id!==undefined&&<p>{d.audience==='internal'?'Live for staff only':'Live in the help centre'}</p>}<div className="kb21-row">
  {(d.status==='draft'||d.status==='approved')&&writableGroups.some(g=>g.id===d.group_id)&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>openDraftForm(d)}>Edit draft</button>}
  {d.status==='draft'&&user.manager&&writableGroups.some(g=>g.id===d.group_id)&&(d.author_id===user.id?(d.other_managers_exist===false?<><span className="kb-approve-note">You are the only manager, so there is no second reviewer. You can self-approve — it is recorded in the audit log.</span><button className="desk-secondary" disabled={draftBusy} onClick={()=>void approveDraft(d.id,true)}>Self-approve (sole manager)</button></>:<span className="kb-approve-note">Another manager must approve your draft — authors cannot approve their own work while a second manager exists.</span>):<button className="desk-secondary" disabled={draftBusy} onClick={()=>void approveDraft(d.id)}>Approve draft</button>)}
  {d.status==='approved'&&user.manager&&writableGroups.some(g=>g.id===d.group_id)&&<button className="desk-primary" disabled={draftBusy} onClick={()=>void publishDraft(d)}>{d.audience==='internal'?'Publish for staff only':'Publish to help centre'}</button>}
  {d.status==='published'&&user.manager&&writableGroups.some(g=>g.id===d.group_id)&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>void revokeDraft(d.id)}>Revoke article</button>}
  {user.manager&&writableGroups.some(g=>g.id===d.group_id)&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>void recycleDraft(d.id)}>Move to recycle bin</button>}
 </div></div>)}</div>}</div>:<>{rows.length>0&&<div className="knowledge-strip" aria-label="Loaded articles by category">{(()=>{const byAnswer=new Map<number,string>();for(const r of rows)byAnswer.set(r.answer_id??r.id,r.category);const counts:Record<string,number>={};for(const cat of byAnswer.values())counts[cat]=(counts[cat]??0)+1;const top=Object.entries(counts).sort((a,b)=>b[1]-a[1]).slice(0,6);const max=top[0]?.[1]??1;return <><span className="knowledge-strip-title">{byAnswer.size} loaded article{byAnswer.size===1?'':'s'}{rows.length!==byAnswer.size?` (${rows.length} language versions)`:''} by category</span>{top.map(([cat,n])=><span key={cat} className="knowledge-strip-row"><span>{cat}</span><span className="chart-bar-track"><span className="chart-bar-fill" style={{width:barPercent(n,max)+'%'}}/></span><strong>{n}</strong></span>)}</>})()}</div>}<div ref={kbColumnsRef} className={'knowledge-columns '+(article||articleLoading?'article-open':'')}><section ref={kbListRef} id="kb-list" className="knowledge-list" aria-label="Knowledge articles" style={kbDesktop&&kbStored!==null?{width:kbEffective,flex:'none'}:undefined}>{loading&&!rows.length?<LoadingState>Loading knowledge articles…</LoadingState>:!rows.length?<EmptyState><BookOpen size={28}/><h2>{error?'Knowledge is unavailable':query?'No matching articles':'No accessible articles yet'}</h2><p>{writableGroups.length>0?'Write one with “New article”: it starts as a draft, and is published once it is approved.':'Articles you have access to appear here once they are written.'}</p></EmptyState>:rows.map(r=><button className={article?.id===r.id?'selected':''} key={r.id} onClick={()=>void open(r.id)}><BookOpen size={17}/><span><small>{r.category} · {visibilityLabel(r.visibility)}</small><strong>{r.title}</strong></span><ChevronRight size={15}/></button>)}{next!==null&&<button onClick={()=>setOffset(next)} disabled={loading}>Load more articles</button>}</section>{kbDesktop&&<PanelSplitter label="Resize article list" controlsId="kb-list" value={kbEffective} minWidth={260} maxWidth={kbMax} panelSide="left" onChange={setKbWidth} onReset={resetKbWidth} onDraggingChange={dragging=>kbColumnsRef.current?.classList.toggle('splitter-dragging',dragging)}/>}<article className="knowledge-reader" aria-busy={articleLoading}>{articleLoading?<LoadingState>Loading article…</LoadingState>:!article?<EmptyState><BookOpen size={30}/><h2>Select an article</h2><p>Read the approved context before drafting a response.</p></EmptyState>:<><button className="knowledge-back" onClick={()=>{autoSelectDone.current=true;articleRequest.current++;setArticle(null);setArticleLoading(false)}}><ArrowLeft size={14}/>Back to articles</button><div className="knowledge-meta">{article.category} · <span className="cx-visibility-badge"><span className={'cx-visibility-dot' + (article.visibility === 'public' ? ' cx-visibility-dot-published' : '')} />{visibilityLabel(article.visibility)}</span></div><h2>{article.title}</h2>{article.updated_at&&<p className="knowledge-date">Updated {dateTime(article.updated_at)}</p>}
 <nav className="kb21-reader-tabs" aria-label="Article sections">{READER_TABS.map(t=><button key={t.id} className={readerTab===t.id?'selected':''} aria-current={readerTab===t.id?'page':undefined} onClick={()=>setReaderTab(t.id)}>{t.label}</button>)}</nav>
 {readerTab==='article'&&<>{articleBodyHtml?<div className="kb21-article-body" dangerouslySetInnerHTML={{__html:articleBodyHtml}}/>:<p className="knowledge-body">{article.body}</p>}
 <div className="kb21-helpful"><span>Was this article helpful?</span><button className="desk-secondary" aria-label="Yes, this article was helpful" title="Yes, this article was helpful" onClick={()=>void vote('like')}><ThumbsUp size={14}/> Yes{insights!==null&&` (${insights.likes})`}</button><button className="desk-secondary" aria-label="No, this article was not helpful" title="No, this article was not helpful" onClick={()=>void vote('dislike')}><ThumbsDown size={14}/> No{insights!==null&&` (${insights.dislikes})`}</button></div>
 <div className="kb21-row"><button className="desk-copy" onClick={()=>{void navigator.clipboard.writeText(richHtmlToText(article.body||'')).then(()=>setCopied(true)).catch(()=>setError('Could not copy. Select the text and copy it manually.'))}}>{copied?<Check size={14}/>:<Copy size={14}/>} {copied?'Copied':'Copy article text'}</button>
 {user.manager&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>void editArticle(article.id)}>Edit</button>}
 {user.manager&&article.visibility!=='archived'&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>void revokeArticle(article.id)}>Unpublish</button>}
 {user.manager&&<button className="desk-secondary" disabled={draftBusy} onClick={()=>void recycleArticle(article.id)}>Move to recycle bin</button>}</div></>}
 {readerTab==='comments'&&<div><h3><MessageSquare size={16}/> Comments</h3>
  {!comments.length?<p className="kb21-hint">No approved comments yet. Comments wait for approval before they appear here.</p>
  :comments.map(c=><div key={c.id} className="new-customer-intake"><p>{c.body}</p><p>{c.author_name||'Team member'} · {dateTime(c.created_at)}</p></div>)}
  <form onSubmit={e=>void postComment(e)}><label>Add a comment<textarea required minLength={3} maxLength={4000} rows={3} value={commentBody} onChange={e=>setCommentBody(e.target.value)} placeholder="Ask a question or suggest an improvement…"/></label><footer><button type="submit" className="desk-primary" disabled={!commentBody.trim()}>Post comment</button></footer></form>
  {commentNotice&&<p className="kb21-notice" role="status">{commentNotice}</p>}
 </div>}
 {readerTab==='attachments'&&<div><h3><Paperclip size={16}/> Attachments</h3>
  {!articleAttachments.length?<p className="kb21-hint">No attachments on this article yet.</p>
  :<ul>{articleAttachments.map(a=><li key={a.filename}><AttachmentDownload url={'/priyo/cx/desk/knowledge/articles/'+article.id+'/attachments/'+encodeURIComponent(a.filename)} filename={a.filename} size={a.size} onRemove={user.manager?async()=>{await api(`/desk/knowledge/articles/${article.id}/attachments/${encodeURIComponent(a.filename)}/delete`,'POST',{})}:undefined} onRemoved={()=>{loadReaderData(article.id);setNotice(`Removed ${a.filename} from the article.`)}}/></li>)}</ul>}
  {articleScanner&&!articleScanner.configured?<p className="desk-error" role="alert">Attachments cannot be added right now. {articleScanner.detail}</p>:<>
  <label>Attach a file (PDF, PNG, JPEG or text; max 20 MB; scanned before saving)<input type="file" onChange={e=>onArticleFile(e.target.files?.[0])}/></label>
  {articleFile&&<p>{articleFile.filename} ready — it will be scanned when uploaded.</p>}
  <button className="desk-primary" disabled={!articleFile} onClick={()=>void uploadArticleAttachment()}>Upload attachment</button></>}
 </div>}
 {readerTab==='insights'&&<div><h3><BarChart3 size={16}/> Insights</h3>
  {insights===null?<p className="kb21-hint">Insights are unavailable right now.</p>
  :<div className="kb21-stats"><div className="kb21-stat"><strong>{insights.views}</strong><span>Views</span></div><div className="kb21-stat"><strong>{insights.likes}</strong><span>Likes</span></div><div className="kb21-stat"><strong>{insights.dislikes}</strong><span>Dislikes</span></div><div className="kb21-stat"><strong>{insights.helpfulness_pct===null?'—':insights.helpfulness_pct+'%'}</strong><span>Helpful</span></div><div className="kb21-stat"><strong>{insights.comments_count}</strong><span>Comments</span></div><div className="kb21-stat"><strong>{insights.feedback_count}</strong><span>Feedback</span></div></div>}
  <p className="kb21-hint">Views count article reads; helpfulness comes from reader feedback. Counts start when this version of the knowledge base began recording them.</p>
 </div>}
 {readerTab==='feedback'&&<div><h3><Star size={16}/> Feedback</h3>
  {!feedback.length?<p className="kb21-hint">No reader feedback yet.</p>
  :feedback.map(f=><div key={f.id} className="new-customer-intake"><p>{f.helpful?'Helpful':'Not helpful'}{f.comment?` — ${f.comment}`:''}</p><p>{f.author_name||'Team member'} · {dateTime(f.created_at)}</p></div>)}
  <form onSubmit={e=>void postFeedback(e)}><fieldset><legend>Was this article helpful?</legend>
   <label className="kb21-check"><input type="radio" name="kb21-feedback" checked={feedbackHelpful===true} onChange={()=>setFeedbackHelpful(true)}/>Yes, it helped</label>
   <label className="kb21-check"><input type="radio" name="kb21-feedback" checked={feedbackHelpful===false} onChange={()=>setFeedbackHelpful(false)}/>No, it did not help</label>
  </fieldset><label>What could be better? (optional)<textarea rows={2} maxLength={4000} value={feedbackComment} onChange={e=>setFeedbackComment(e.target.value)}/></label>
  <footer><button type="submit" className="desk-primary" disabled={feedbackHelpful===null}>Send feedback</button></footer></form>
 </div>}
 {readerTab==='history'&&<div><h3><History size={16}/> History</h3>
  {!history.length?<p className="kb21-hint">No recorded history for this article yet. Edits, approvals, publications and revocations appear here.</p>
  :<ul>{history.map((event,index)=><li key={index}>{event.at?formatDateTime(event.at,{labelled:true}):'—'} · {event.action.replace('knowledge.','').replaceAll('_',' ')}{event.detail&&typeof event.detail.title==='string'?` — ${event.detail.title as string}`:''}</li>)}</ul>}
 </div>}
 </>}</article></div></>}</>}</section>

}
