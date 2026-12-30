import { matchesSearch } from './search.mjs'

// These predicates drive both project counts and the matching Cards shortcuts.
export const currentCard = (r) => !r.closed && r.hold !== 'parked'

// Each split counts a card once, even if it has several unmet prerequisites.
// An umbrella has a plan on both the full and compact project boards.
function dependency(r) {
  const subtasks = r.destination?.operation === 'subtasks' && r.unfinished.length > 0
  if (subtasks || r.waiting.length) return r.plan ? 'umbrella' : 'task'
}

function intervention(r) {
  if (r.hold === 'controlled') return r.hold
  if (r.stop) return r.stop
  if (r.run_state === 'verifying') return 'verifying'
  const { wait, operation } = r.destination || {}
  if (operation === 'merge' && !r.in_project_queue) return 'outsideQueue'
  if (r.run) return
  if (wait) return 'Decisions'
  if (operation === 'close') return 'close'
  if ((operation === 'subtasks' || operation === 'prerequisites') && !dependency(r)) return 'checks'
}

function split(label, classify, labels) {
  return {
    label, shortcut: label, match: (r) => currentCard(r) && !!classify(r),
    parts: Object.entries(labels).map(([shortcut, name]) => ({
      label: name, shortcut, match: (r) => currentCard(r) && classify(r) === shortcut,
    })),
  }
}

// Slot usage also includes scheduled jobs without a card. Merge runs and
// verification retries do not occupy Worker slots.
const processing = (r) => currentCard(r) && r.run && r.run_purpose !== 'merge' && r.run_state !== 'verifying'
export const metrics = [
  { label: 'Open cards', match: currentCard, shortcut: 'Current' },
  { label: 'Processing', match: processing, shortcut: 'Processing', slots: true },
  { label: 'Ready to start', match: (r) => currentCard(r) && r.eligible, shortcut: 'Ready to start' },
  { ...split('Dependencies', dependency, { task: 'Tasks', umbrella: 'Umbrellas' }), showEmpty: true },
  // The queue also shows parked cards with a hold reason.
  { label: 'Merging', match: (r) => r.in_project_queue },
  split('Blocked or waiting', intervention, {
    blocked: 'Blocked', stalled: 'Stalled', invalid: 'Invalid pipeline', Decisions: 'Awaiting approval',
    controlled: 'Operator control', quiet_host: 'Waiting for quiet host', verifying: 'Verifying reply',
    close: 'Awaiting closure', outsideQueue: 'Outside project queue', checks: 'Pending checks',
  }),
]

export const priorityOrder = (a, b) =>
  b.effective - a.effective || a.position - b.position || a.created - b.created || a.id.localeCompare(b.id)

export const shortcuts = metrics.flatMap((m) => m.shortcut ? [m, ...(m.parts || [])] : [])
export const defaultFilters = { scope: ['open'], hold: 'unparked' }
export const allFilters = { scope: ['open', 'closed'] }

export const byFact = {
  pipeline: (r) => r.active_pipeline,
  step: (r) => r.node,
  worker: (r) => r.destination?.worker,
  decision: (r) => r.destination?.wait,
  check: (r) => r.destination?.operation,
  run: (r) => r.run_state,
  runner: (r) => r.run_worker,
  outcome: (r) => r.last_outcome,
  hold: (r) => r.hold,
  stop: (r) => r.stop,
}

// A saved URL follows intake in every project. An explicit local choice stays on that card.
function waitingFor(cards, selected) {
  if (!selected?.startsWith('https://')) return (id) => id === selected
  const issue = selected.toLowerCase()
  const local = new Set(cards.filter((row) => row.source?.toLowerCase() === issue).map((row) => row.id))
  return (id) => local.has(id) || id.toLowerCase() === issue
}

// A project can still be waiting on GitHub while another has admitted the same issue.
export function prerequisiteOptions(cards, { project, prerequisite }) {
  const sources = new Map(cards.map((row) => [row.id, row.source]))
  const groups = new Map()
  for (const row of cards) {
    if (project && row.project !== project) continue
    for (const p of row.unmet) {
      const url = p.url || sources.get(p.id)
      const key = url?.toLowerCase() || p.id
      if (!groups.has(key)) groups.set(key, { url, waits: new Map() })
      groups.get(key).waits.set(p.url ? key : p.id, p)
    }
  }

  const options = new Map()
  for (const [key, { url, waits }] of groups) {
    const saved = url && prerequisite?.toLowerCase() === key
    if (waits.size === 1) {
      const [p] = waits.values()
      options.set(saved ? prerequisite : p.id, p)
    } else {
      const issue = saved ? prerequisite : url
      const name = issue.replace('https://github.com/', '').replace('/issues/', '#')
      options.set(issue, { name, title: 'All projects' })
      for (const p of waits.values()) if (!p.url) options.set(p.id, p)
    }
  }
  return options
}

function matchesFacts(row, filters, matchesWait) {
  if (!filters.scope.includes(row.closed ? 'closed' : 'open')) return false
  if (filters.unmet === 'none' && row.waiting.length) return false
  if (filters.unmet === 'some' && !row.waiting.length) return false
  if (filters.prerequisite && !row.waiting.some(matchesWait)) return false
  return Object.entries(byFact).every(([key, read]) => {
    const value = filters[key]
    if (key === 'hold' && value === 'unparked') return row.hold !== 'parked'
    return !value || value === (read(row) || '-')
  })
}

// The header project applies equally to saved filters and temporary shortcuts.
export function cardBoard(cards, saved, { project, shortcut, query = '', boardQuery = '' } = {}) {
  const filters = shortcut?.key === 'All' ? allFilters : shortcut ? defaultFilters : saved
  const special = shortcuts.find((metric) => metric.shortcut === shortcut?.key)?.match
  const matchesWait = waitingFor(cards, filters.prerequisite)
  const customFilters = filters.scope.join() !== 'open' || filters.hold !== 'unparked' ||
    Object.keys(filters).some((k) => !['scope', 'hold'].includes(k) && filters[k])
  // Toolbar search temporarily bypasses the entire view, including Filter's own text.
  const searching = !!boardQuery.trim()
  const term = searching ? boardQuery : query
  const rows = cards
    .filter(
      (r) =>
        (searching || (
          (!project || r.project === project) &&
          (!special || special(r)) &&
          matchesFacts(r, filters, matchesWait)
        )) &&
        matchesSearch(term, r.name, r.title, r.id, r.source, ...Object.values(r.links)),
    )
    .sort(priorityOrder)
  return { rows, filters, searching, active: !!(query || special || customFilters) }
}
