import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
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
// zoho-inc28.css and zoho-inc29.css are imported by their own components (TicketPresence, PortalRegister, PortalRecovery, ChatOperatorConsole, …)
class ErrorBoundary extends React.Component<{children:React.ReactNode},{failed:boolean}>{state={failed:false};static getDerivedStateFromError(){return{failed:true}};render(){return this.state.failed?<main className="fatal-error"><h1>The workspace could not render.</h1><p>Your saved records are still on the server. Reload the page to try again.</p><button className="primary" onClick={()=>location.reload()}>Reload workspace</button></main>:this.props.children}}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ErrorBoundary><App/></ErrorBoundary></React.StrictMode>)
