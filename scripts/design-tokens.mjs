// Keep the approved DESIGN.md color vocabulary and runtime variables identical.
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..')
const doc=fs.readFileSync(path.join(root,'DESIGN.md'),'utf8').replace(/\r\n/g,'\n')
const section=doc.match(/^colors:\n([\s\S]*?)(?=^[a-zA-Z][\w-]*:)/m)?.[1]
if(!section)throw new Error('DESIGN.md must declare a colors token section.')
const entries=[]
for(const line of section.trimEnd().split('\n')){
 if(!line.trim()||line.trim().startsWith('#'))continue
 const match=line.match(/^  ([a-z][a-z0-9-]*): "(#[0-9a-fA-F]{6})"$/)
 if(!match)throw new Error('Unsupported design color token: '+line)
 entries.push([match[1],match[2].toLowerCase()])
}
if(!entries.length)throw new Error('Design color tokens are empty.')
const output='/* Generated from DESIGN.md. Run node scripts/design-tokens.mjs --write after an approved token change. */\n:root {\n'+entries.map(([key,value])=>' --cx-color-'+key+':'+value+';').join('\n')+'\n}\n'
const target=path.join(root,'apps/workspace/src/design-tokens.css')
if(process.argv.includes('--write'))fs.writeFileSync(target,output)
else if(!fs.existsSync(target)||fs.readFileSync(target,'utf8').replace(/\r\n/g,'\n')!==output)throw new Error('Design tokens drifted. Run node scripts/design-tokens.mjs --write and review the diff.')
console.log('Approved design colors synchronized ('+entries.length+' tokens).')
