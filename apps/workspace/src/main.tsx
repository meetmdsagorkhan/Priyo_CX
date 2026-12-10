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
import './dark-theme.css' // Dark round: last, so its html[data-theme="dark"] overrides win
// zoho-inc28.css and zoho-inc29.css are imported by their own components (TicketPresence, PortalRegister, PortalRecovery, ChatOperatorConsole, …)
class ErrorBoundary extends React.Component<{children:React.ReactNode},{failed:boolean}>{state={failed:false};static getDerivedStateFromError(){return{failed:true}};render(){return this.state.failed?<main className="fatal-error"><h1>The workspace could not render.</h1><p>Your saved records are still on the server. Reload the page to try again.</p><button className="primary" onClick={()=>location.reload()}>Reload workspace</button></main>:this.props.children}}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ErrorBoundary><App/></ErrorBoundary></React.StrictMode>)
