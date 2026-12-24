import {createRoot} from 'react-dom/client'
import SupportWidget from './SupportWidget'
import {applyOsTheme} from './hqTypes'
// Dark-mode round: the public widget follows the *visitor's* OS theme
// (or its own config once loaded), never the agent's preference —
// apply the OS theme before first paint.
applyOsTheme()
import '@fontsource-variable/manrope'
import './styles.css'
import './design-system.css'
import './portal.css'
import './widget.css'
import './dark-theme.css' // Dark round: last, so its html[data-theme="dark"] overrides win

/* Diagnostics (D66/D67): a JS error inside the widget must not leave a
   silently hidden frame — log it, tell the loader, and show a visible
   fallback message in the panel area. */
function reportEntryError(message:string){
 console.error('[Priyo widget] failed to start: '+message)
 try{
  const parent=new URL(new URLSearchParams(location.search).get('parent')||location.origin).origin
  if(window.parent!==window)window.parent.postMessage(
   {type:'priyo-support:diagnostic',reason:'widget-error',detail:message},parent)
 }catch{/* parent origin unreadable: console error above still stands */}
 const root=document.getElementById('root')
 if(root&&!root.hasChildNodes()){
  root.innerHTML='<p role="alert" style="font:14px system-ui,sans-serif;padding:16px">Support is temporarily unavailable. Please try again later.</p>'
  if(window.parent!==window)window.parent.postMessage(
   {type:'priyo-support:resize',state:'closed',position:'right'},
   new URL(new URLSearchParams(location.search).get('parent')||location.origin).origin)
 }
}
window.addEventListener('error',event=>reportEntryError(event.message||'unknown error'))
window.addEventListener('unhandledrejection',event=>reportEntryError(String(event.reason??'unknown rejection')))

try{
 createRoot(document.getElementById('root')!).render(<SupportWidget/>)
}catch(error){
 reportEntryError(error instanceof Error?error.message:String(error))
}
