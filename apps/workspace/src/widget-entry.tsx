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

createRoot(document.getElementById('root')!).render(<SupportWidget/>)
