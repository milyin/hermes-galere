import { matchesSearch } from './search.mjs'

// These predicates drive both project counts and the matching Cards shortcuts.
export const currentCard = (r) => !r.closed && r.hold !== 'parked'
export const runningCard = (r) => r.run_state === 'running'
const blockedCard = (r) =>
  currentCard(r) && !r.hold && (r.stop === 'blocked' || r.waiting.length > 0 || r.run_state === 'verifying')
const needsApproval = (r) => currentCard(r) && !r.hold && !r.stop && !r.run && r.destination?.wait

export const metrics = [
  { label: 'Open cards', match: currentCard, shortcut: 'Current' },
  { label: 'Worker slots', slots: true },
  { label: 'Awaiting approval', match: needsApproval, shortcut: 'Decisions' },
  { label: 'Blocked or waiting', match: blockedCard, shortcut: 'Blocked or waiting' },
]

export const overviewMetrics = [...metrics, { label: 'Running cards', match: runningCard, running: true }]

export const priorityOrder = (a, b) =>
  b.effective - a.effective || a.position - b.position || a.created - b.created || a.id.localeCompare(b.id)

export const shortcuts = metrics.filter((metric) => metric.shortcut)
export const defaultFilters = { scope: ['open'], hold: 'unparked' }
export const allFilters = { scope: ['open', 'closed'] }

export const byFact = {
  project: (r) => r.project,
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

function matchesFacts(row, filters) {
  if (!filters.scope.includes(row.closed ? 'closed' : 'open')) return false
  if (filters.unmet === 'none' && row.waiting.length) return false
  if (filters.unmet === 'some' && !row.waiting.length) return false
  if (filters.prerequisite && !row.waiting.includes(filters.prerequisite)) return false
  return Object.entries(byFact).every(([key, read]) => {
    const value = filters[key]
    if (key === 'hold' && value === 'unparked') return row.hold !== 'parked'
    return !value || value === (read(row) || '-')
  })
}

// Shortcuts carry the project they were opened from and leave the saved view intact.
export function cardBoard(cards, saved, shortcut, query, boardQuery = '') {
  const filters = shortcut?.key === 'All' ? allFilters
    : shortcut ? { ...defaultFilters, project: shortcut.project } : saved
  const special = shortcuts.find((metric) => metric.shortcut === shortcut?.key)?.match
  const customFilters = filters.scope.join() !== 'open' || filters.hold !== 'unparked' ||
    Object.keys(filters).some((k) => !['scope', 'hold'].includes(k) && filters[k])
  // Toolbar search temporarily bypasses the entire view, including Filter's own text.
  const searching = !!boardQuery.trim()
  const term = searching ? boardQuery : query
  const rows = cards
    .filter(
      (r) =>
        (searching || ((!special || special(r)) && matchesFacts(r, filters))) &&
        matchesSearch(term, r.name, r.title, r.id, r.source, ...Object.values(r.links)),
    )
    .sort(priorityOrder)
  return { rows, filters, searching, active: !!(query || special || customFilters) }
}
