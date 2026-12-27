import assert from 'node:assert/strict'
import test from 'node:test'
import { cardBoard, defaultFilters, metrics, runningCard } from './card-board.mjs'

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
  for (const { match, shortcut } of metrics.filter((m) => m.match)) {
    const expected = cards.filter((r) => r.project === 'one' && match(r))
    assert.ok(expected.length)
    assert.deepEqual(cardBoard(cards, saved, { key: shortcut, project: 'one' }, '').rows, expected)
  }
  assert.equal(cardBoard(cards, saved, { key: 'All' }, '').rows.length, cards.length)
  assert.deepEqual(cardBoard(cards, saved, '', '').rows, [])
})

test('only cards in the running state count as running tasks', () => {
  const rows = ['reserved', 'running', 'verifying', null].map((run_state) => ({ run_state }))
  assert.deepEqual(rows.filter(runningCard), [rows[1]])
})
