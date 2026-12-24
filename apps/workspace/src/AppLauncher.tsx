// App launcher (Zoho rebuild, increment 17). Priyo's own module grid —
// the modules that exist in this workspace, with a short line each.
// This is a directory, not a connection: it lists no Zoho catalogue and
// no product Priyo does not have. Preview modules are labelled as such here, at the entry point.
import {BookOpen,ChartNoAxesCombined,ClipboardList,FileText,Globe,Inbox,Layers,LayoutDashboard,LifeBuoy,MessageSquare,Settings,Share2,Store,Users} from 'lucide-react'
import type {User} from './types'
import {LAUNCHER_MODULES} from './hqTypes'
import type {LauncherModule} from './hqTypes'

const icons:Record<LauncherModule['icon'],React.ReactNode>={
 tickets:<Inbox size={18}/>,customers:<Users size={18}/>,knowledge:<BookOpen size={18}/>,reports:<ChartNoAxesCombined size={18}/>,
 operations:<Layers size={18}/>,hq:<LayoutDashboard size={18}/>,feeds:<MessageSquare size={18}/>,community:<MessageSquare size={18}/>,
 contracts:<FileText size={18}/>,social:<Share2 size={18}/>,activities:<ClipboardList size={18}/>,marketplace:<Store size={18}/>,setup:<Settings size={18}/>,
 widget:<Settings size={18}/>,admin:<Settings size={18}/>,portal:<Globe size={18}/>,
}

export default function AppLauncher({open,onClose,user,preview,localSignIn=false}:{open:boolean;onClose:()=>void;user:User;preview:boolean;localSignIn?:boolean}){
 if(!open)return null
 return <div className="hq-panel-pop hq-launcher" role="dialog" aria-label="All Priyo Helpdesk modules">
  <header><div><strong>Priyo Helpdesk modules</strong><span>Everything in this workspace</span></div></header>
  <div className="hq-launcher-grid">{LAUNCHER_MODULES.map(module=><a key={module.key} className="hq-launcher-item" href={module.href} onClick={onClose}>{icons[module.icon]}<strong>{module.label}{module.preview?' — Preview, not live':''}</strong><span>{module.hint}</span></a>)}
   {user.manager&&<a className="hq-launcher-item" href="#widget-admin" onClick={onClose}>{icons.widget}<strong>Support widget</strong><span>Widget text, greeting and colours</span></a>}
   {!preview&&user.manager&&<a className="hq-launcher-item" href={localSignIn?'#setup':'/#manage'} onClick={onClose}>{icons.admin}<strong>Administration</strong><span>{localSignIn?'Setup: staff, channels and settings':'Priyo Helpdesk administration'}</span></a>}
   <a className="hq-launcher-item" href="#notices" onClick={onClose}><LifeBuoy size={18}/><strong>Source and notices</strong><span>Licences and attribution</span></a>
  </div>
  <footer><span>Signed in as {user.name}.</span></footer>
 </div>
}
