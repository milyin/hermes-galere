// Content and ordinary links work without JavaScript.
const $ = (selector) => document.querySelector(selector)
const topics = $('.topics')
if (topics) {
  topics.hidden = false
  topics.onclick = () => topics.setAttribute('aria-expanded', topics.getAttribute('aria-expanded') !== 'true')
  const active = $('#topics [aria-current]')
  const menu = $('#topics')
  if (active && active.offsetTop > menu.clientHeight - 80) menu.scrollTop = active.offsetTop - 140
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && topics.getAttribute('aria-expanded') === 'true' && !$('#search').open) {
      topics.setAttribute('aria-expanded', 'false')
      topics.focus()
    }
  })
}

const sections = Array.from(document.querySelectorAll('aside a'), (a) => ({
  link: a,
  target: document.getElementById(decodeURIComponent(a.hash.slice(1))),
}))
function followReading() {
  const section = sections.findLast((item) => item.target.getBoundingClientRect().top <= 122)
  for (const item of sections) {
    if (item === section) item.link.setAttribute('aria-current', 'location')
    else item.link.removeAttribute('aria-current')
  }
}
if (sections.length) {
  window.addEventListener('scroll', followReading, { passive: true })
  followReading()
}

const views = $('.views')
if (views) {
  views.hidden = false
  for (const button of views.children) {
    button.onclick = () => {
      for (const tab of views.children) {
        tab.setAttribute('aria-pressed', tab === button)
        document.getElementById(tab.getAttribute('aria-controls')).hidden = tab !== button
      }
    }
  }
}

for (const pre of document.querySelectorAll('pre')) {
  const code = pre.querySelector('code')
  if (!code) continue
  const wrapper = document.createElement('div')
  wrapper.className = 'snippet'
  pre.replaceWith(wrapper)
  wrapper.append(pre)
  const button = document.createElement('button')
  button.type = 'button'
  button.textContent = 'Copy'
  button.setAttribute('aria-live', 'polite')
  button.title = 'Copy code'
  wrapper.append(button)
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(code.textContent.trimEnd())
      button.textContent = 'Copied'
    } catch {
      const range = document.createRange()
      range.selectNodeContents(code)
      const selection = getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
      button.textContent = /Mac/.test(navigator.platform) ? 'Press ⌘C' : 'Press Ctrl+C'
    }
    setTimeout(() => {
      button.textContent = 'Copy'
    }, 2400)
  }
}

const dialog = $('#search')
const field = dialog.querySelector('input')
const statusText = dialog.querySelector('[role=status]')
const results = dialog.querySelector('ul')
const openButton = $('.open-search')
const base = document.body.dataset.base
const normalize = (text) => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
let index
let loading = false
let pendingKeys = []

function renderSearch() {
  if (!index) return
  const q = normalize(field.value.trim())
  const words = q.split(/\s+/)
  const matches = []
  for (const item of index) {
    const { heading, page, text } = item
    const title = normalize(heading)
    const category = normalize(page)
    const content = normalize(text)
    if (!q) {
      if (
        ['Staff', 'Workers', 'Gateway', 'Intake label', 'Talk to a Worker', 'Troubleshooting'].includes(
          heading,
        )
      )
        matches.push(item)
      continue
    }
    const haystack = title + ' ' + category + ' ' + content
    if (words.some((w) => !haystack.includes(w))) continue
    const score =
      (title === q ? 120 : title.includes(q) ? 60 : 0) +
      (category === q ? 40 : category.includes(q) ? 20 : 0) +
      words.reduce((n, w) => n + (title.includes(w) ? 6 : content.includes(w) ? 2 : 0), 0)
    matches.push({ ...item, score })
  }
  if (q) matches.sort((a, b) => b.score - a.score)
  statusText.textContent = !q
    ? 'Common topics'
    : matches.length
      ? matches.length > 12
        ? 'Top 12 results'
        : matches.length === 1
          ? '1 result'
          : matches.length + ' results'
      : 'No results. Try a shorter term or browse the docs.'
  results.replaceChildren()
  for (const { heading, page, text, href } of matches.slice(0, 12)) {
    const item = document.createElement('li')
    const link = document.createElement('a')
    link.href = href
    const strong = document.createElement('strong')
    strong.textContent = heading
    const topic = document.createElement('small')
    topic.textContent = page
    link.append(topic, strong)
    if (q && text) {
      const snippet = document.createElement('span')
      const at = normalize(text).indexOf(words[0])
      const start = Math.max(0, at - 45)
      snippet.textContent =
        (start ? '…' : '') + text.slice(start, start + 140) + (text.length > start + 140 ? '…' : '')
      link.append(snippet)
    }
    item.append(link)
    results.append(item)
  }
  if (!matches.length) {
    const item = document.createElement('li')
    const link = document.createElement('a')
    link.textContent = 'Browse all documentation'
    link.href = base + 'docs/'
    item.append(link)
    results.append(item)
  }
  results.scrollTop = 0
}

async function openSearch() {
  pendingKeys = []
  if (!dialog.open) dialog.showModal()
  field.focus()
  field.select()
  if (loading) return
  if (!index) {
    loading = true
    statusText.textContent = 'Loading topics…'
    try {
      const response = await fetch(base + 'search.json')
      if (!response.ok) throw Error()
      index = await response.json()
    } catch {
      statusText.textContent = 'Search is unavailable. Use Docs to browse by topic.'
      return
    } finally {
      loading = false
    }
  }
  if (!dialog.open) return
  renderSearch()
  if (document.activeElement === field) {
    for (const key of pendingKeys) {
      if (!dialog.open) break
      navigateResults(key)
    }
  }
  pendingKeys = []
}

function navigateResults(key) {
  const links = Array.from(results.querySelectorAll('a'))
  if (!links.length) return
  const n = links.indexOf(document.activeElement)
  if (key === 'Enter') {
    links[Math.max(0, n)].click()
    return
  }
  const next = key === 'ArrowDown' ? n + 1 : n === -1 ? links.length - 1 : n - 1
  ;(links[next] || field).focus()
}
openButton.hidden = false
if (!/Mac|iPhone|iPad/.test(navigator.platform)) openButton.querySelector('kbd').textContent = 'Ctrl K'
openButton.onclick = openSearch
dialog.querySelector('button').onclick = () => dialog.close()
dialog.onclick = (e) => {
  if (e.target.closest('a') || e.target === dialog) dialog.close()
}
field.oninput = () => {
  pendingKeys = []
  renderSearch()
}
field.onblur = () => {
  pendingKeys = []
}
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    openSearch()
  }
  if (!dialog.open) return
  if (e.key === 'Escape') {
    // Close even when the browser would otherwise clear the search input.
    e.preventDefault()
    dialog.close()
    return
  }
  if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
  if (e.target !== field && !results.contains(e.target)) return
  if (e.key === 'Enter' && e.target !== field) return
  if (['ArrowDown', 'ArrowUp', 'Enter'].includes(e.key)) {
    e.preventDefault()
    // Keep fast keyboard input while the first search loads. Edits and blur cancel it.
    if (loading) pendingKeys.push(e.key)
    else navigateResults(e.key)
  }
})
