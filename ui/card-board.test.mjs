import assert from 'node:assert/strict'
import test from 'node:test'
import { cardBoard, defaultFilters, metrics, shortcuts } from './card-board.mjs'

const card = (id, project, extra = {}) => ({
  id, project, title: 'Release notes', links: { task: 'work:' + id }, waiting: [], effective: 0,
  position: 0, created: 1, ...extra,
})

const cards = [
  card('parent', 'one', { destination: { wait: 'delivery' }, effective: 10 }),
  card('child', 'one', { waiting: ['parent'] }),
  card('other', 'two', { stop: 'blocked', effective: 5 }),
  card('parked', 'two', { hold: 'parked', waiting: ['other'] }),
  card('done', 'one', { closed: true }),
]

test('the combined board uses project IDs and intersects search, workflow and prerequisite filters', () => {
  const view = cardBoard(cards, defaultFilters, '', '')
  assert.equal(view.active, false)
  assert.deepEqual(view.rows.map((r) => r.id), ['parent', 'other', 'child'])
  const filters = { ...defaultFilters, project: 'one', prerequisite: 'parent' }
  assert.deepEqual(cardBoard(cards, filters, '', ' WORK:CHILD ').rows, [cards[1]])
  assert.deepEqual(cardBoard(cards, { ...filters, project: 'two' }, '', '').rows, [])
  assert.deepEqual(cardBoard(cards, { ...filters, stop: 'blocked' }, '', '').rows, [])
})

test('card names and permanent IDs find the same row across projects', () => {
  const rows = [
    card('abc123', 'one', { name: 'PORT-42', links: {} }),
    card('def456', 'two', { name: 'HAND-42', links: {} }),
  ]
  for (const row of rows) {
    for (const reference of [row.name.toLowerCase(), row.id]) {
      assert.deepEqual(cardBoard(rows, defaultFilters, '', reference).rows, [row])
    }
  }
})

test('dashboard shortcuts reproduce each count and leave saved filters untouched', () => {
  const saved = Object.freeze({ ...defaultFilters, project: 'two', runner: 'Reviewer' })
  for (const { match, shortcut } of shortcuts) {
    const expected = cards.filter((r) => r.project === 'one' && match(r))
    assert.ok(expected.length)
    assert.deepEqual(cardBoard(cards, saved, { key: shortcut, project: 'one' }, '').rows, expected)
  }
  assert.equal(cardBoard(cards, saved, { key: 'All' }, '').rows.length, cards.length)
  assert.deepEqual(cardBoard(cards, saved, '', '').rows, [])
})

test('Merging counts waiting cards only when visible in their project queue', () => {
  const waiting = { destination: { operation: 'merge' }, waiting: ['parent'] }
  const rows = [
    { ...waiting, in_project_queue: true },
    { ...waiting, in_project_queue: false },
    card('parent', 'one'),
  ]
  assert.deepEqual(rows.filter(metrics.find((m) => m.label === 'Merging').match), [rows[0]])
})

test('saved replies stay in Blocked or waiting and only the verifying run filter', () => {
  const rows = ['reserved', 'running', 'verifying'].map((run_state) =>
    card(run_state, 'one', { run: 'run-' + run_state, run_state, run_worker: 'Developer' }))
  const waiting = metrics.find((m) => m.label === 'Blocked or waiting')
  assert.deepEqual(rows.filter(waiting.match), [rows[2]])
  const shortcut = { key: waiting.shortcut, project: 'one' }
  assert.deepEqual(cardBoard(rows, defaultFilters, shortcut, '').rows, [rows[2]])
  for (const row of rows) {
    const filters = { ...defaultFilters, run: row.run_state }
    assert.deepEqual(cardBoard(rows, filters, '', '').rows, [row])
  }
})

test('toolbar search finds names and numbers outside the view without changing it', () => {
  const closed = card('abc', 'one', { name: 'PREB-1163', closed: true, links: {} })
  const parked = card('def', 'two', { name: 'DOCS-1163', hold: 'parked', effective: 5 })
  const renamed = card('ghi', 'two', { name: 'DOCS-index', source: 'https://github.com/team/docs/issues/87' })
  const rows = [closed, parked, renamed, ...cards]
  const saved = Object.freeze({ ...defaultFilters, project: 'two', step: 'review' })
  const view = (term) => cardBoard(rows, saved, { key: 'Decisions', project: 'one' }, 'parent', term)
  assert.deepEqual(view(' PREB-1163 ').rows, [closed])
  assert.deepEqual(view('preb-1163').rows, [closed])
  assert.deepEqual(view('1163').rows, [parked, closed])
  assert.deepEqual(view('87').rows, [renamed])
  assert.deepEqual(view('missing').rows, [])
  for (const empty of ['', '   ']) {
    assert.equal(view(empty).searching, false)
    assert.equal(view(empty).filters.project, 'one')
    assert.deepEqual(view(empty).rows, [cards[0]])
  }
  assert.deepEqual(cardBoard(rows, defaultFilters, '', '1163').rows, [])
  assert.deepEqual(cardBoard(rows, { scope: [] }, '', '', '1163').rows, [parked, closed])
})
