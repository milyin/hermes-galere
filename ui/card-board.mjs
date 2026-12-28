import { matchesSearch } from './search.mjs'

// These predicates drive both project counts and the matching Cards shortcuts.
export const currentCard = (r) => !r.closed && r.hold !== 'parked'
const blockedCard = (r) =>
  currentCard(r) && !r.hold && (r.stop === 'blocked' || r.waiting.length > 0 || r.run_state === 'verifying')
const needsApproval = (r) => currentCard(r) && !r.hold && !r.stop && !r.run && r.destination?.wait

export const metrics = [
  { label: 'Open cards', match: currentCard, shortcut: 'Current' },
  { label: 'Worker slots', slots: true },
  { label: 'Awaiting approval', match: needsApproval, shortcut: 'Decisions' },
  { label: 'Blocked or waiting', match: blockedCard, shortcut: 'Blocked or waiting' },
]

export const priorityOrder = (a, b) =>
  b.effective - a.effective || a.position - b.position || a.created - b.created || a.id.localeCompare(b.id)

export const shortcuts = metrics.filter((metric) => metric.match && metric.match !== currentCard)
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

// Intake replaces an issue URL with a local ID. Keep the saved URL as the
// option key, including when the prerequisite itself is outside the results.
function prerequisiteKey(cards, selected) {
  if (!selected?.startsWith('https://')) return (id) => id
  const issue = selected.toLowerCase()
  const local = new Set(cards.filter((row) => row.source?.toLowerCase() === issue).map((row) => row.id))
  return (id) => (local.has(id) || id.toLowerCase() === issue) ? selected : id
}

function matchesFacts(row, filters, waitKey) {
  if (!filters.scope.includes(row.closed ? 'closed' : 'open')) return false
  if (filters.unmet === 'none' && row.waiting.length) return false
  if (filters.unmet === 'some' && !row.waiting.length) return false
  if (filters.prerequisite && !row.waiting.some((id) => waitKey(id) === filters.prerequisite)) return false
  return Object.entries(byFact).every(([key, read]) => {
    const value = filters[key]
    if (key === 'hold' && value === 'unparked') return row.hold !== 'parked'
    return !value || value === (read(row) || '-')
  })
}

// A shortcut never overwrites the saved view or silently switches projects.
export function cardBoard(cards, saved, shortcut, query, boardQuery = '') {
  const filters = shortcut === 'All' ? allFilters
    : shortcut ? { ...defaultFilters, project: saved.project } : saved
  const waitKey = prerequisiteKey(cards, filters.prerequisite)
  const special = shortcuts.find((metric) => metric.shortcut === shortcut)?.match
  const customFilters = filters.scope.join() !== 'open' || filters.hold !== 'unparked' ||
    Object.keys(filters).some((k) => !['scope', 'hold'].includes(k) && filters[k])
  // Toolbar search temporarily bypasses the entire view, including Filter's own text.
  const searching = !!boardQuery.trim()
  const term = searching ? boardQuery : query
  const rows = cards
    .filter(
      (r) =>
        (searching || ((!special || special(r)) && matchesFacts(r, filters, waitKey))) &&
        matchesSearch(term, r.name, r.title, r.id, r.source, ...Object.values(r.links)),
    )
    .sort(priorityOrder)
  return { rows, filters, waitKey, searching, active: !!(query || special || customFilters) }
}
