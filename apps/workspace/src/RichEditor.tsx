import {useEffect,useRef} from 'react'
import {Bold,Italic,Underline,Heading2,Heading3,List,ListOrdered,Link2,Image,Table,Eraser,Pilcrow} from 'lucide-react'
import {sanitizeRichHtml} from './knowledgeDraft'

// Shared rich-text editor for Priyo CX (increment 21).
//
// Used by the Knowledge article draft form, and built to be reused by
// the ticket reply composer (increment 16) with the same contract:
//   value: an HTML string; onChange: the sanitised HTML string.
// No new dependency: formatting runs on the browser's built-in
// contentEditable commands (document.execCommand). That API is
// deprecated but still works in every supported browser, and it keeps
// the editor dependency-free; if it is ever removed, this one file is
// the only place to replace. Output is passed through
// sanitizeRichHtml on every change, so pasted markup is reduced to
// the same allowlist the Knowledge screen renders.
//
// The editable is UNCONTROLLED after mount (D54/D43): React must never
// re-apply innerHTML while the author types, because replacing the DOM
// destroys the caret, it resets to the start, and every next character
// is prepended — the text comes out reversed. The initial HTML is set
// once through the ref; later outside changes (template fill, draft
// load, reset) are applied only while the editor is not focused and
// the value is not the one this editor just emitted.
type Props={value:string;onChange:(html:string)=>void;label?:string;placeholder?:string;disabled?:boolean;id?:string}
export default function RichEditor({value,onChange,label,placeholder,disabled,id}:Props){
 const editor=useRef<HTMLDivElement>(null)
 const lastEmitted=useRef(value)
 const mounted=useRef(false)
 useEffect(()=>{
  if(!editor.current)return
  if(!mounted.current){
   mounted.current=true
   editor.current.innerHTML=value
   lastEmitted.current=value
   return
  }
  // Outside change (template fill, draft load, reset): apply it only
  // when it is not our own emission and the author is not typing here.
  if(value!==lastEmitted.current&&document.activeElement!==editor.current){
   editor.current.innerHTML=value
   lastEmitted.current=value
  }
 },[value])
 function emit(){
  if(!editor.current)return
  const clean=sanitizeRichHtml(editor.current.innerHTML)
  lastEmitted.current=clean
  onChange(clean)
 }
 function blur(){
  // Sanitise the visible DOM once the caret has left, so pasted markup
  // is reduced without ever fighting the caret mid-typing.
  if(!editor.current)return
  const clean=sanitizeRichHtml(editor.current.innerHTML)
  if(editor.current.innerHTML!==clean)editor.current.innerHTML=clean
  lastEmitted.current=clean
  onChange(clean)
 }
 function command(name:string,arg?:string){
  if(disabled)return
  editor.current?.focus()
  document.execCommand(name,false,arg)
  emit()
 }
 function formatBlock(tag:string){
  if(disabled)return
  editor.current?.focus()
  document.execCommand('formatBlock',false,tag)
  emit()
 }
 function addLink(){
  if(disabled)return
  const url=window.prompt('Link address (https://…)')
  if(!url)return
  if(!/^https?:\/\//i.test(url)){window.alert('Use a full https:// address for the link.');return}
  command('createLink',url)
 }
 function addImage(){
  if(disabled)return
  const url=window.prompt('Image address (https://…)')
  if(!url)return
  if(!/^https?:\/\//i.test(url)){window.alert('Use a full https:// address for the image.');return}
  command('insertImage',url)
 }
 function addTable(){
  if(disabled)return
  editor.current?.focus()
  document.execCommand('insertHTML',false,'<table><tbody><tr><td>Header</td><td>Header</td></tr><tr><td></td><td></td></tr></tbody></table><p></p>')
  emit()
 }
 const buttons:{label:string;title:string;icon:React.ReactNode;run:()=>void}[]=[
  {label:'Bold',title:'Bold',icon:<Bold size={15}/>,run:()=>command('bold')},
  {label:'Italic',title:'Italic',icon:<Italic size={15}/>,run:()=>command('italic')},
  {label:'Underline',title:'Underline',icon:<Underline size={15}/>,run:()=>command('underline')},
  {label:'Paragraph',title:'Paragraph',icon:<Pilcrow size={15}/>,run:()=>formatBlock('p')},
  {label:'Heading 2',title:'Heading 2',icon:<Heading2 size={15}/>,run:()=>formatBlock('h2')},
  {label:'Heading 3',title:'Heading 3',icon:<Heading3 size={15}/>,run:()=>formatBlock('h3')},
  {label:'Bullet list',title:'Bullet list',icon:<List size={15}/>,run:()=>command('insertUnorderedList')},
  {label:'Numbered list',title:'Numbered list',icon:<ListOrdered size={15}/>,run:()=>command('insertOrderedList')},
  {label:'Add link',title:'Add link',icon:<Link2 size={15}/>,run:addLink},
  {label:'Add image',title:'Add image by address',icon:<Image size={15}/>,run:addImage},
  {label:'Insert table',title:'Insert table',icon:<Table size={15}/>,run:addTable},
  {label:'Clear formatting',title:'Clear formatting',icon:<Eraser size={15}/>,run:()=>command('removeFormat')},
 ]
 return <div className="kb21-editor">
  {label&&<span className="kb21-editor-label">{label}</span>}
  <div className="kb21-editor-toolbar" role="toolbar" aria-label={label||'Formatting'}>
   {buttons.map(button=><button key={button.label} type="button" className="kb21-editor-button" title={button.title} aria-label={button.label} disabled={disabled} onClick={e=>{e.preventDefault();button.run()}}>{button.icon}</button>)}
  </div>
  <div ref={editor} id={id} className="kb21-editor-body" contentEditable={!disabled} suppressContentEditableWarning
   role="textbox" aria-multiline="true" aria-label={label||'Article content'} data-placeholder={placeholder||'Write the article…'}
   onInput={emit} onBlur={blur}/>
 </div>
}
