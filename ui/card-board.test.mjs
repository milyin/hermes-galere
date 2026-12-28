import assert from 'node:assert/strict'
import test from 'node:test'
import { cardBoard, defaultFilters, metrics, prerequisiteOptions, shortcuts } from './card-board.mjs'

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
  const rows = [...cards, card('queued', 'one')]
  const saved = Object.freeze({ ...defaultFilters, project: 'two', runner: 'Reviewer' })
  for (const { match, shortcut } of shortcuts) {
    const expected = rows.filter((r) => r.project === 'one' && match(r))
    assert.ok(expected.length)
    assert.deepEqual(cardBoard(rows, saved, { key: shortcut, project: 'one' }, '').rows, expected)
  }
  assert.equal(cardBoard(rows, saved, { key: 'All' }, '').rows.length, rows.length)
  assert.deepEqual(cardBoard(rows, saved, '', '').rows, [])
})

test('every open card ID appears in a later project metric even when two metrics overlap', () => {
  const rows = [
    card('loop', 'one', { stop: 'stalled', loop: { limit: 3 } }),
    card('retries', 'one', { stop: 'stalled' }),
    card('invalid', 'one', { stop: 'invalid' }),
    card('blocked', 'one', { stop: 'blocked' }),
    card('waiting-merge', 'one', { waiting: ['blocked'], in_project_queue: true }),
    card('merging', 'one', { run: 'm', run_purpose: 'merge', in_project_queue: true }),
    card('decision', 'one', { destination: { wait: 'delivery' } }),
    card('reserved', 'one', { run: 'a', run_state: 'reserved' }),
    card('running', 'one', { run: 'b', run_state: 'running' }),
    card('verifying', 'one', { run: 'c', run_state: 'verifying' }),
    card('queued', 'one'),
    card('controlled', 'one', { hold: 'controlled' }),
    card('closing', 'one', { destination: { operation: 'close' } }),
    card('old-target', 'one', { run: 'd', run_purpose: 'merge', in_project_queue: false }),
    card('parked', 'one', { stop: 'stalled', hold: 'parked' }),
    card('closed', 'one', { closed: true }),
    card('elsewhere', 'two', { stop: 'stalled' }),
  ]
  const [open, ...groups] = metrics
  for (const project of ['one', 'two']) {
    const ids = ({ match }) => rows.filter((r) => r.project === project && match(r)).map((r) => r.id)
    assert.deepEqual(new Set(groups.flatMap(ids)), new Set(ids(open)))
    for (const metric of groups.filter((m) => m.shortcut)) {
      const shortcut = { key: metric.shortcut, project }
      const result = cardBoard(rows, defaultFilters, shortcut, '').rows
      assert.deepEqual(result.map((r) => r.id), ids(metric).sort())
    }
  }
  const members = (label) => rows.filter(groups.find((m) => m.label === label).match).map((r) => r.id)
  assert.deepEqual(members('Blocked or waiting'), [
    'loop', 'retries', 'invalid', 'blocked', 'waiting-merge', 'verifying', 'elsewhere',
  ])
  assert.deepEqual(members('Worker slots'), ['reserved', 'running'])
  assert.deepEqual(members('Merging'), ['waiting-merge', 'merging'])
  assert.deepEqual(members('Other open'), ['queued', 'controlled', 'closing', 'old-target'])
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

test('Blocked or waiting scopes quiet host waits and permanent blocks to the selected project', () => {
  const wait = card('bench', 'one', { stop: 'quiet_host' })
  const held = card('held', 'one', { stop: 'quiet_host', hold: 'controlled' })
  const blocked = cards[2]
  const rows = [wait, held, blocked]
  const { match, shortcut: key } = metrics.find((m) => m.label === 'Blocked or waiting')
  assert.deepEqual(rows.filter(match), [wait, blocked])
  assert.deepEqual(cardBoard(rows, defaultFilters, { key }, '').rows, [blocked, wait])
  assert.deepEqual(cardBoard(rows, defaultFilters, { key, project: 'one' }, '').rows, [wait])
  assert.deepEqual(cardBoard(rows, defaultFilters, { key, project: 'two' }, '').rows, [blocked])
  const filters = { ...defaultFilters, stop: 'quiet_host', run: '-', hold: '-' }
  assert.deepEqual(cardBoard(rows, filters, '', '').rows, [wait])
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

test('a saved issue wait follows intake even when its local card is filtered out', () => {
  const issue = 'https://github.com/demo/project/issues/13'
  const parent = card('local', 'one', { source: issue, hold: 'parked' })
  const other = card('other', 'two', { source: issue.replace('demo/project', 'team/guide') })
  const unrelated = card('unrelated', 'two', { waiting: [other.id] })
  const child = card('child', 'one', { waiting: [issue] })
  const bound = { ...child, waiting: [parent.id] }
  const saved = Object.freeze({ ...defaultFilters, prerequisite: issue.replace('demo', 'Demo') })
  const board = (rows, filters = saved, search = '') => cardBoard(rows, filters, '', 'notes', search)
  assert.deepEqual(board([unrelated, other, child]).rows, [child])
  const sibling = card('sibling', 'one', { waiting: [parent.id, 'manual'] })
  const rows = [unrelated, other, parent, bound, sibling]
  assert.deepEqual(board(rows).rows, [bound, sibling])
  assert.deepEqual(board(rows, { ...saved, project: 'two' }).rows, [])
  assert.deepEqual(board(rows, saved, '13').rows, [parent, other])
  assert.deepEqual(board(rows, saved, '').rows, [bound, sibling])
  assert.deepEqual(board([other, unrelated, parent, { ...bound, waiting: [] }]).rows, [])
  assert.deepEqual(board(rows, { ...saved, prerequisite: other.id }).rows, [unrelated])
})

test('a shared issue keeps its project-specific names and each local wait remains selectable', () => {
  const url = 'https://github.com/demo/project/issues/13'
  const saved = { ...defaultFilters, prerequisite: url }
  const port = card('port', 'one', { source: url, name: 'PORT-13', unmet: [] })
  const library = card('library', 'two', { source: url.replace('demo', 'Demo'), name: 'LIBR-13', unmet: [] })
  const external = { url, id: url, name: 'demo/project#13' }
  const child = (project, wait) => card(project, project, { waiting: [wait.id], unmet: [wait] })
  const one = child('one', port)
  for (const wait of [external, library]) {
    const two = child('two', wait)
    const rows = [two, one, port]
    if (wait === library) rows.push(library)
    const options = (project) => prerequisiteOptions(rows, { ...saved, project })
    assert.deepEqual([...options('one')], [[url, port]])
    assert.deepEqual([...options('two')], [[url, wait]])
    const combined = options('')
    assert.deepEqual(combined.get(url), { name: 'demo/project#13', title: 'All projects' })
    assert.equal(combined.get(port.id), port)
    assert.equal(combined.has(library.id), wait === library)
    assert.deepEqual(cardBoard(rows, saved, '', '').rows, [one, two])
    assert.deepEqual(cardBoard(rows, { ...saved, prerequisite: port.id }, '', '').rows, [one])
    assert.deepEqual(cardBoard(rows, { ...saved, project: 'two' }, '', '').rows, [two])
  }
})
