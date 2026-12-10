// Keep the approved DESIGN.md color vocabulary and runtime variables identical.
// Dark-mode round: an optional `colors_dark:` section in DESIGN.md emits an
// `html[data-theme="dark"]` block that remaps the same `--cx-color-*`
// variables, so every token-driven surface flips with the theme. The two
// blocks must carry exactly the same keys — a token present in light but
// missing in dark (or vice versa) is a build failure. No palette values
// are invented here — the designer supplies them in DESIGN.md, and
// DARK-SPEC.md owns the per-screen hardcoded-colour overrides the token
// remap cannot reach.
// PRIYO_DESIGN_ROOT overrides the repo root (tests only).
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
const root=path.resolve(process.env.PRIYO_DESIGN_ROOT||path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'))
const doc=fs.readFileSync(path.join(root,'DESIGN.md'),'utf8').replace(/\r\n/g,'\n')
function parseSection(name,required){
 const lines=doc.split('\n')
 const headers=lines.filter(l=>l===name+':')
 if(headers.length>1)throw new Error('DESIGN.md declares the '+name+' token section more than once.')
 const start=lines.findIndex(l=>l===name+':')
 if(start===-1){if(required)throw new Error('DESIGN.md must declare a '+name+' token section.');return null}
 const entries=[]
 for(let i=start+1;i<lines.length;i++){
  const line=lines[i]
  if(/^[a-zA-Z][\w-]*:/.test(line))break
  if(!line.trim()||line.trim().startsWith('#'))continue
  const match=line.match(/^  ([a-z][a-z0-9-]*): "(#[0-9a-fA-F]{6}|rgba\(\d{1,3},\d{1,3},\d{1,3},[\d.]+\))"$/)
  if(!match)throw new Error('Unsupported design color token: '+line)
  entries.push([match[1],match[2].toLowerCase()])
 }
 if(!entries.length)throw new Error('Design color tokens are empty.')
 return entries
}
const entries=parseSection('colors',true)
const darkEntries=parseSection('colors_dark',false)
if(darkEntries){
 const lightKeys=new Set(entries.map(([key])=>key))
 const darkKeys=new Set(darkEntries.map(([key])=>key))
 for(const [key] of darkEntries)if(!lightKeys.has(key))throw new Error('Dark design color token has no light token: '+key)
 for(const [key] of entries)if(!darkKeys.has(key))throw new Error('Light design color token has no dark token: '+key)
}
let output='/* Generated from DESIGN.md. Run node scripts/design-tokens.mjs --write after an approved token change. */\n:root {\n'+entries.map(([key,value])=>' --cx-color-'+key+':'+value+';').join('\n')+'\n}\n'
if(darkEntries)output+='/* Dark theme tokens from DESIGN.md colors_dark:. Applied when the theme module sets data-theme="dark". */\nhtml[data-theme="dark"] {\n'+darkEntries.map(([key,value])=>' --cx-color-'+key+':'+value+';').join('\n')+'\n}\n'
const target=path.join(root,'apps/workspace/src/design-tokens.css')
if(process.argv.includes('--write'))fs.writeFileSync(target,output)
else if(!fs.existsSync(target)||fs.readFileSync(target,'utf8').replace(/\r\n/g,'\n')!==output)throw new Error('Design tokens drifted. Run node scripts/design-tokens.mjs --write and review the diff.')
console.log('Approved design colors synchronized ('+entries.length+' tokens'+(darkEntries?', '+darkEntries.length+' dark':'')+').')
