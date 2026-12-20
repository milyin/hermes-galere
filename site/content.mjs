import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import GithubSlugger from 'github-slugger'
import MarkdownIt from 'markdown-it'

const read = (file) => readFileSync(file, 'utf8')

// Numeric sources are the matching sections of the existing GitHub setup guide.
// Keep the original fragment IDs so a link works both on GitHub and on Pages.
const navigation = {
  'Get started': [
    ['', 'Documentation', 'README'],
    ['team', 'People and accounts', 'TEAM'],
    ['setup', 'Install Galère', 1],
    ['github-app', 'Create a GitHub App', 2],
    ['keys', 'Import a private key', 3],
    ['connect', 'Connect a project', 4],
    ['first-issue', 'Your first issue', 'FIRST-ISSUE'],
  ],
  'Run a project': [
    ['webapp', 'WebApp tour', 'WEBAPP'],
    ['cards', 'Cards and approvals', 'CARDS'],
    ['forum', 'Forum and Staff messages', 'FORUM'],
    ['delivery', 'Follow a delivery', 5],
    ['pipelines', 'Team and pipelines', 'PIPELINES'],
    ['schedules', 'Schedules and Stats', 'SCHEDULES'],
    ['projects', 'Multiple repositories', 6],
  ],
  'Maintain Galère': [
    ['backup', 'Backup and restore', 7],
    ['maintenance', 'Updates and repairs', 8],
    ['troubleshooting', 'Troubleshooting', 9],
  ],
  Reference: [
    ['configuration', 'Configuration', 'CONFIGURATION'],
    ['api', 'WebApp, CLI and Staff API', 'API'],
    ['contracts', 'Runtime contracts', 'CONTRACTS'],
    ['verification', 'Verification and limits', 'VERIFICATION'],
  ],
  Contribute: [
    ['testing', 'Testing Galère', 'TESTING'],
    ['scenarios', 'Write a scenario', 'scenarios/README'],
    ['site', 'Work on this site', 'SITE'],
  ],
}

function pagesFromSources(root) {
  const chapters = read(join(root, 'docs/SETUP.md')).split(/(?=^## \d+\. )/m)
  const pages = []
  for (const [group, items] of Object.entries(navigation)) {
    for (const [slug, label, file] of items) {
      const chapter = typeof file === 'number'
      const source = 'docs/' + (chapter ? 'SETUP' : file) + '.md'
      let body
      if (!chapter) body = read(join(root, source))
      else if (file === 1) body = chapters[0] + chapters[1]
      else {
        if (!chapters[file]?.startsWith(`## ${file}. `)) throw Error(`Missing setup section ${file}`)
        body = chapters[file].replace(/^#(?=##? )/gm, '')
      }
      pages.push({ group, label, source, body, path: slug ? `docs/${slug}/` : 'docs/' })
    }
  }
  if (chapters.length !== pages.filter((p) => p.source === 'docs/SETUP.md').length + 1)
    throw Error('Update the site navigation for the new setup guide sections')
  return pages
}

const plain = (token) =>
  token.children
    .filter((t) => ['text', 'code_inline', 'softbreak'].includes(t.type))
    .map((t) => t.content || ' ')
    .join('')
    .trim()

function headings(md, page) {
  const slugger = new GithubSlugger()
  page.tokens = md.parse(page.body, {})
  page.headings = []
  page.sections = []
  let section
  for (const [i, token] of page.tokens.entries()) {
    if (token.type === 'heading_open') {
      const title = page.tokens[i + 1]
      const id = slugger.slug(plain(title))
      token.attrSet('id', id)
      if (token.tag === 'h1' && page.source === 'docs/SETUP.md')
        title.children[0].content = title.children[0].content.replace(/^\d+\. /, '')
      const text = plain(title)
      if (token.tag === 'h1') page.title = text
      const heading = { level: token.tag, id, text }
      page.headings.push(heading)
      section = { heading: text, id, lines: [] }
      page.sections.push(section)
    } else if (token.type === 'inline' && page.tokens[i - 1]?.type !== 'heading_open') {
      section.lines.push(plain(token))
    }
  }
  if (!page.title || page.headings.filter((h) => h.level === 'h1').length !== 1)
    throw Error(`Expected a single title in ${page.source}`)
  page.description = page.sections[0].lines[0] || page.sections[1]?.lines[0] || page.title
}

function rewrite(root, pages, { base, source, screenshots }) {
  const paths = new Map()
  for (const page of pages) {
    if (!paths.has(page.source)) paths.set(page.source, page.path)
    for (const h of page.headings) {
      const key = page.source + '#' + h.id
      if (paths.has(key)) throw Error(`Duplicate heading ${key}`)
      paths.set(key, page.path)
    }
  }
  for (const page of pages) {
    for (const token of page.tokens) {
      for (const child of token.children || []) {
        const attr = child.type === 'image' ? 'src' : 'href'
        const link = child.attrGet(attr)
        if (!link || link.startsWith('https://') || link.startsWith('http://')) continue
        const url = new URL(link, 'https://local/' + page.source)
        const file = decodeURIComponent(url.pathname.slice(1))
        const key = file + decodeURIComponent(url.hash)
        const dest = paths.get(key)
        if (dest) child.attrSet(attr, base + dest + url.hash)
        else if (paths.has(file) || !existsSync(join(root, file))) {
          throw Error(`${page.source} has a broken link to ${link}`)
        } else if (screenshots.has(file)) {
          child.attrSet(attr, base + file)
          if (attr === 'src') {
            const { width, height } = screenshots.get(file)
            child.attrSet('width', String(width))
            child.attrSet('height', String(height))
            child.attrSet('loading', 'lazy')
          }
        } else {
          child.attrSet(attr, source + file + url.hash)
        }
      }
    }
  }
}

export function documents(root, options) {
  const { base } = options
  const md = new MarkdownIt({ html: true })
  const { escapeHtml } = md.utils
  md.renderer.rules.table_open = () =>
    '<div class="table-wrap" role="region" aria-label="Reference table" tabindex="0"><table>\n'
  md.renderer.rules.table_close = () => '</table></div>\n'
  md.renderer.rules.heading_close = (tokens, i) => {
    const tag = tokens[i].tag
    if (tag === 'h1') return '</h1>\n'
    const id = tokens[i - 2].attrGet('id')
    const label = escapeHtml(plain(tokens[i - 1]))
    return `<a class="permalink" href="#${id}" aria-label="Link to ${label}">#</a></${tag}>\n`
  }
  const pages = pagesFromSources(root)
  for (const page of pages) headings(md, page)
  rewrite(root, pages, options)
  const index = []
  for (const page of pages) {
    page.html = md.renderer.render(page.tokens, md.options, {})
    for (const { heading, id, lines } of page.sections) {
      index.push({ page: page.label, heading, href: base + page.path + '#' + id, text: lines.join(' ') })
    }
  }
  return { pages, index }
}
