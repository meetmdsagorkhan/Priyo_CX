import {createRoot} from 'react-dom/client'
import SupportWidget from './SupportWidget'
import '@fontsource-variable/manrope'
import './styles.css'
import './desk.css'
import './design-system.css'
import './portal.css'
import './widget.css'

createRoot(document.getElementById('root')!).render(<SupportWidget/>)
