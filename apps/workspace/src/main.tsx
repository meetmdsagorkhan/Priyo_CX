import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import '@fontsource-variable/manrope'
import './styles.css'
class ErrorBoundary extends React.Component<{children:React.ReactNode},{failed:boolean}>{state={failed:false};static getDerivedStateFromError(){return{failed:true}};render(){return this.state.failed?<main className="fatal-error"><h1>The workspace could not render.</h1><p>Your saved records are still on the server. Reload the page to try again.</p><button className="primary" onClick={()=>location.reload()}>Reload workspace</button></main>:this.props.children}}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ErrorBoundary><App/></ErrorBoundary></React.StrictMode>)
