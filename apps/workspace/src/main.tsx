import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import {initTheme} from './hqTypes'
// Dark-mode round: apply the cached theme (agent console) or the
// visitor's OS theme (portal) before the first paint, so dark-mode
// users never get a white flash on load.
initTheme()
import '@fontsource-variable/manrope'
import './styles.css'
import './zoho-inc16.css'
import './zoho-inc17.css'
import './zoho-inc18.css'
import './zoho-inc19.css'
import './zoho-inc20.css'
import './zoho-inc21.css' // Shared RichEditor styles: the editor is also used by TicketDesk and the community pages, not only Knowledge
import './zoho-inc22.css'
import './zoho-inc23.css'
import './zoho-inc24.css'
import './zoho-inc25.css'
import './zoho-inc26.css'
import './zoho-inc27.css'
import './ui-fix-supervisor.css'
import './ui-fix-topbar.css'
// UI fix — portal / phone batch (audit D12–D21): responsive customer table,
// widget preview launcher, contracts search sizing. Imported last so its
// phone rules win over the fixed-width table rules in design-system.css.
import './ui-fix-portal.css'
// UI fix — ticket workspace batch (audit D1–D8, D16): collapsible and
// resizable composer, collapsible detail-tabs dock, live-chat reply
// from the ticket, visible Resolve, one-row queue controls, waiting
// sort. Imported last so its layout rules win over design-system.css.
import './ui-fix-desk.css'
// UI redesign — Apple-level rebuild (DESIGN-SPEC.md). Imported last so its
// rules win over design-system.css, zoho-inc*.css and the ui-fix batches.
import './ui-redesign.css'
// Top-navigation layout, round 2 (Dec 2026): the left rail is gone and
// TopBar is the product navigation. Imported after ui-redesign.css so
// its shell / top-bar / queue rules win.
import './ui-topnav.css'
import './ui-polish.css' // UI polish round (Dec 2026): token-only refinements
import './ui-wave4.css' // Wave 4: D1-D65 UI polish, responsive/dark proof
import './dark-theme.css' // Dark round: last, so its html[data-theme="dark"] overrides win
// zoho-inc28.css and zoho-inc29.css are imported by their own components (TicketPresence, PortalRegister, PortalRecovery, ChatOperatorConsole, …)
// After a deploy, a tab opened on the old version asks for screen files that no longer exist. Load the new version
// (reply drafts are kept in sessionStorage); at most once every 30 seconds, so a real outage cannot loop.
const staleVersion=(error:unknown)=>/dynamically imported module|Importing a module script failed|error loading dynamically imported/i.test(String((error as Error)?.message??error))
function reloadForNewVersion(){const last=Number(sessionStorage.getItem('priyo:version-reload')||0);if(Date.now()-last<30000)return false;sessionStorage.setItem('priyo:version-reload',String(Date.now()));location.reload();return true}
window.addEventListener('vite:preloadError',event=>{if(reloadForNewVersion())event.preventDefault()})
class ErrorBoundary extends React.Component<{children:React.ReactNode},{failed:boolean;updated?:boolean}>{state:{failed:boolean;updated?:boolean}={failed:false};static getDerivedStateFromError(){return{failed:true}};componentDidCatch(error:unknown){if(staleVersion(error)){this.setState({updated:true});reloadForNewVersion()}};render(){return this.state.failed?<main className="fatal-error">{this.state.updated?<><h1>Priyo Helpdesk was updated.</h1><p>Reload to open the new version. Your reply drafts are kept.</p></>:<><h1>The workspace could not render.</h1><p>Your saved records are still on the server. Reload the page to try again.</p></>}<button className="primary" onClick={()=>location.reload()}>Reload workspace</button></main>:this.props.children}}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ErrorBoundary><App/></ErrorBoundary></React.StrictMode>)
