import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import MarkdownIt from 'markdown-it'
import { parse } from 'parse5'
import { build, root } from './build.mjs'
import { origin, production } from './templates.mjs'
import { documentation, topics } from '../ui/docs.mjs'

const read = (file) => readFileSync(file, 'utf8')

function multiSentenceListLines(markdown) {
  const sentences = new Intl.Segmenter('en', { granularity: 'sentence' })
  const lines = []
  let depth = 0
  for (const token of new MarkdownIt({ html: true }).parse(markdown, {})) {
    if (token.tag === 'li') depth += token.nesting
    if (!depth || token.type !== 'inline') continue
    // Keep source line breaks but exclude markup, link destinations and commands.
    const prose = token.children
      .map((child) => {
        if (child.type === 'text') return child.content
        if (child.type === 'softbreak' || child.type === 'hardbreak') return '\n'
        return child.type === 'code_inline' ? 'Code' : ''
      })
      .join('')
    for (const [offset, line] of prose.split('\n').entries()) {
      if ([...sentences.segment(line)].length > 1) lines.push(token.map[0] + offset + 1)
    }
  }
  return lines
}

test('Testing guide list items keep independent sentences on separate lines', () => {
  const lines = multiSentenceListLines(read(join(root, 'docs/TESTING.md')))
  assert.equal(lines.length, 0, 'Use one sentence per line in docs/TESTING.md at lines ' + lines.join(', '))
})

test('The guide check counts list prose, including continuations, and skips code', () => {
  const sample = [
    'Outside the list. Still outside.',
    '- Run `first. Second` and check [the result](report.html).',
    '  Read it. Check it.',
    '1. **Start here.** Follow the link.',
    '',
    '```sh',
    '- Inside a fence. Ignore this.',
    '```',
  ]
  assert.deepEqual(multiSentenceListLines(sample.join('\n')), [3, 4])
})

function* elements(node) {
  if (node.tagName) yield [node.tagName, Object.fromEntries(node.attrs.map((a) => [a.name, a.value]))]
  for (const child of node.childNodes || []) yield* elements(child)
}

for (const variant of [{}, { pr: '42', revision: 'a'.repeat(40) }, { base: '/' }]) {
  test(
    'Every link, asset and search result resolves at ' +
      (variant.pr ? 'the PR preview' : variant.base || production),
    (t) => {
      const dir = mkdtempSync(join(tmpdir(), 'galere-pages-'))
      t.after(() => rmSync(dir, { recursive: true, force: true }))
      const { pages, base } = build(dir, variant)
      const preview = Boolean(variant.pr)
      assert.equal(base, preview ? production + 'pr-preview/pr-42/' : variant.base || production)
      const files = new Map()
      const targets = []
      for (const path of ['', ...pages.map((p) => p.path)]) {
        const ids = new Set()
        const html = read(join(dir, path, 'index.html'))
        const errors = []
        const nodes = Array.from(elements(parse(html, { onParseError: (e) => errors.push(e.code) })))
        assert.deepEqual(errors, [], path)
        assert.equal(nodes.filter(([tag]) => tag === 'h1').length, 1, path)
        assert.equal(nodes.filter(([tag]) => tag === 'main').length, 1, path)
        assert.equal(
          nodes.some(([, a]) => a.name === 'robots' && a.content.includes('noindex')),
          preview,
        )
        assert.equal(nodes.find(([, a]) => a.rel === 'canonical')[1].href, origin + production + path)
        for (const [tag, attrs] of nodes) {
          if (attrs.id) {
            assert(!ids.has(attrs.id), 'Duplicate ID in ' + path + ': ' + attrs.id)
            ids.add(attrs.id)
          }
          if (tag === 'img') {
            assert('alt' in attrs, path)
            assert(attrs.width > 0 && attrs.height > 0, 'Missing image dimensions on ' + path)
          }
          for (const target of [attrs.href, attrs.src]) {
            if (!target || /^https?:/.test(target)) continue
            if (preview && target === production && tag === 'a') continue
            targets.push([path, new URL(target, origin + base + path)])
          }
        }
        files.set(path, ids)
      }

      const index = JSON.parse(read(join(dir, 'search.json')))
      for (const entry of index) targets.push(['search', new URL(entry.href, origin)])
      for (const [name, fragment] of Object.entries(topics)) {
        targets.push(['WebApp help for ' + name, new URL(base + 'docs/' + fragment, origin)])
      }
      for (const [from, url] of targets) {
        const problem = from + ' → ' + url.href
        assert.equal(url.origin, origin, problem)
        assert(url.pathname.startsWith(base), problem)
        const path = url.pathname.slice(base.length)
        if (!path || path.endsWith('/')) {
          assert(files.has(path), problem)
          if (url.hash) assert(files.get(path).has(decodeURIComponent(url.hash.slice(1))), problem)
        } else assert(existsSync(join(dir, path)), problem)
      }
      for (const font of ['fraunces', 'dm-sans']) {
        assert(existsSync(join(dir, 'assets', font + '.woff2')))
        assert(existsSync(join(dir, 'assets', font + '-LICENSE.txt')))
      }
      assert.equal(existsSync(join(dir, '.nojekyll')), !preview)
      assert.equal(new Set(index.map((result) => result.href.split('#')[0])).size, pages.length)
    },
  )
}

test('The project and CLI link to the guides and the plugin directs setup to the WebApp', () => {
  const homepage = origin + production
  for (const file of ['README.md', 'README.fr.md', 'README.ru.md']) {
    const body = read(join(root, file))
    for (const url of [homepage, documentation]) assert(body.includes('](' + url + ')'), file + ' → ' + url)
  }
  const manifest = read(join(root, 'plugin.yaml'))
  assert(manifest.includes('homepage: ' + homepage + '\n'))
  assert(manifest.includes('Hermes WebApp') && manifest.includes('Prerequisites'))
  assert(read(join(root, 'galere/keys.py')).includes(documentation + 'keys/'))
})

test('All WebApp documentation topics are static, used and public', () => {
  assert.equal(documentation, origin + production + 'docs/')
  const used = new Set()
  for (const file of readdirSync(join(root, 'ui')).filter((f) => f.endsWith('.jsx'))) {
    for (const tag of read(join(root, 'ui', file)).matchAll(/<Doc\b[^>]*>/g)) {
      const name = tag[0].match(/topic=['"]([^'"]+)['"]/)?.[1]
      assert(Object.hasOwn(topics, name), file + ' ' + tag[0])
      used.add(name)
    }
  }
  assert.deepEqual(used, new Set(Object.keys(topics)))
  assert.equal(topics.staff, 'team/#staff')
  assert.equal(topics.workers, 'team/#workers')
})

test('Only safe deployment paths can be built', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'galere-base-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  for (const base of ['//host/', '/../', 'relative', '/no-slash', '/a/"><script>']) {
    assert.throws(() => build(dir, { base }), /absolute base/)
  }
  assert.throws(() => build(dir, { pr: '../main' }), /--pr/)
  assert.throws(() => build(dir, { pr: '42', base: '/' }), /--pr/)
})
