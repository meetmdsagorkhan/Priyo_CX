// Load a pure src/*.ts helper in node tests. Modules that import the
// shared './datetime' path get it inlined (exports stripped), since a
// data: URL cannot resolve relative imports.
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

export async function inlineDatetime(source) {
  if (!source.includes("from './datetime'")) return source
  const datetime = await readFile(new URL('../src/datetime.ts', import.meta.url), 'utf8')
  return datetime.replace(/^export /gm, '')
    + source.replace(/import \{[^}]*\} from '\.\/datetime'\n/, '')
      .replace(/export \{[^}]*\} from '\.\/datetime'\n/, '')
}

export async function loadTsModule(relative) {
  const source = await inlineDatetime(await readFile(new URL(relative, import.meta.url), 'utf8'))
  const js = ts.transpileModule(source, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}
