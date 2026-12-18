import { copyFileSync, cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { parseArgs } from 'node:util'
import { fileURLToPath } from 'node:url'
import { documents } from './content.mjs'
import { article, homepage, production, repository } from './templates.mjs'

const website = import.meta.dirname
export const root = join(website, '..')
const version = readFileSync(join(root, 'plugin.yaml'), 'utf8').match(/^version: ([\d.]+)$/m)[1]

export function build(output, { base, pr, revision = 'main' } = {}) {
  if (pr != null && (!/^[1-9]\d*$/.test(pr) || base)) throw Error('Use --pr=NUMBER without --base')
  if (!/^(main|[a-f0-9]{40})$/.test(revision)) throw Error('Unexpected source revision')
  base ??= pr ? production + 'pr-preview/pr-' + pr + '/' : production
  if (!/^\/(?:[\w-]+\/)*$/.test(base)) throw Error('Expected an absolute base path ending in /')
  const options = { base, pr, version, source: repository + '/blob/' + revision + '/' }
  const { pages, index } = documents(root, base, options.source)

  rmSync(output, { recursive: true, force: true })
  const save = (path, data) => {
    mkdirSync(join(output, path), { recursive: true })
    writeFileSync(join(output, path, 'index.html'), data)
  }
  save('', homepage(options))
  for (const page of pages) save(page.path, article(options, pages, page))
  writeFileSync(join(output, 'search.json'), JSON.stringify(index, null, 2) + '\n')
  writeFileSync(join(output, '.nojekyll'), '')
  cpSync(join(website, 'assets'), join(output, 'assets'), { recursive: true })
  cpSync(join(root, 'docs/images'), join(output, 'docs/images'), { recursive: true })
  for (const name of ['dm-sans', 'fraunces']) {
    const dir = join(website, 'node_modules/@fontsource-variable', name)
    copyFileSync(
      join(dir, 'files', name + '-latin-standard-normal.woff2'),
      join(output, 'assets', name + '.woff2'),
    )
    copyFileSync(join(dir, 'LICENSE'), join(output, 'assets', name + '-LICENSE.txt'))
  }
  return { base, pages }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { values } = parseArgs({
    options: { base: { type: 'string' }, pr: { type: 'string' }, revision: { type: 'string' } },
  })
  const { base, pages } = build(join(root, 'dist/site'), values)
  console.log(`Built the home page and ${pages.length} documentation pages at ${base} in dist/site`)
}
