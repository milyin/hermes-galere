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
  const view = cardBoard(cards, defaultFilters)
  assert.equal(view.active, false)
  assert.deepEqual(view.rows.map((r) => r.id), ['parent', 'other', 'child'])
  const filters = { ...defaultFilters, prerequisite: 'parent' }
  assert.deepEqual(cardBoard(cards, filters, { project: 'one', query: ' WORK:CHILD ' }).rows, [cards[1]])
  assert.deepEqual(cardBoard(cards, filters, { project: 'two' }).rows, [])
  assert.deepEqual(cardBoard(cards, { ...filters, stop: 'blocked' }).rows, [])
})

test('card names and permanent IDs find the same row across projects', () => {
  const rows = [
    card('abc123', 'one', { name: 'PORT-42', links: {} }),
    card('def456', 'two', { name: 'HAND-42', links: {} }),
  ]
  for (const row of rows) {
    for (const reference of [row.name.toLowerCase(), row.id]) {
      assert.deepEqual(cardBoard(rows, defaultFilters, { query: reference }).rows, [row])
    }
  }
})

test('dashboard counts cover every open ID and shortcuts preserve saved filters across projects', () => {
  const rows = [
    card('loop', 'one', { stop: 'stalled', loop: { limit: 3 } }),
    card('retries', 'one', { stop: 'stalled' }),
    card('invalid', 'one', { stop: 'invalid' }),
    card('blocked', 'one', { stop: 'blocked' }),
    card('quiet', 'one', { stop: 'quiet_host' }),
    card('waiting-merge', 'one', { waiting: ['blocked', 'loop'], in_project_queue: true }),
    card('merging', 'one', { run: 'm', run_purpose: 'merge', in_project_queue: true }),
    card('decision', 'one', { destination: { wait: 'delivery' } }),
    card('reserved', 'one', { run: 'a', run_state: 'reserved' }),
    card('running', 'one', { run: 'b', run_state: 'running' }),
    card('verifying', 'one', { run: 'c', run_state: 'verifying' }),
    card('queued', 'one', { eligible: true }),
    card('controlled', 'one', { hold: 'controlled' }),
    card('closing', 'one', { destination: { operation: 'close' } }),
    card('old-target', 'one', { destination: { operation: 'merge' }, in_project_queue: false }),
    card('umbrella', 'one', { plan: {}, destination: { operation: 'subtasks' }, unfinished: ['queued'] }),
    card('settling', 'one', { plan: {}, destination: { operation: 'subtasks' }, unfinished: [] }),
    card('external', 'one', { waiting: ['https://github.com/demo/project/issues/13'] }),
    card('parked', 'one', { stop: 'stalled', hold: 'parked' }),
    card('closed', 'one', { closed: true }),
    card('elsewhere', 'two', { stop: 'stalled' }),
  ]
  const [open, ...groups] = metrics
  const saved = Object.freeze({ ...defaultFilters, runner: 'Reviewer' })
  for (const project of ['one', 'two']) {
    const ids = ({ match }) => rows.filter((r) => r.project === project && match(r)).map((r) => r.id)
    // waiting-merge appears twice. Adding counts could hide a missing card.
    assert.deepEqual(new Set(groups.flatMap(ids)), new Set(ids(open)))
    for (const group of groups.filter((m) => m.parts)) {
      assert.deepEqual(group.parts.flatMap(ids).sort(), ids(group).sort())
    }
    for (const metric of shortcuts) {
      if (project === 'one') assert.ok(ids(metric).length, metric.label)
      const result = cardBoard(rows, saved, { shortcut: { key: metric.shortcut }, project }).rows
      assert.deepEqual(result.map((r) => r.id).sort(), ids(metric).sort())
    }
  }
  assert.equal(cardBoard(rows, saved, { shortcut: { key: 'All' } }).rows.length, rows.length)
  const scoped = cardBoard(rows, saved, { shortcut: { key: 'All' }, project: 'two' })
  assert.deepEqual(scoped.rows.map((r) => r.id), ['elsewhere'])
  assert.deepEqual(cardBoard(rows, saved).rows, [])
  const members = (label) => rows.filter([...metrics, ...shortcuts].find((m) => m.label === label).match)
    .map((r) => r.id)
  assert.deepEqual(members('Processing'), ['reserved', 'running'])
  assert.deepEqual(members('Ready to start'), ['queued'])
  assert.deepEqual(members('Tasks'), ['waiting-merge', 'external'])
  assert.deepEqual(members('Umbrellas'), ['umbrella'])
  assert.deepEqual(members('Merging'), ['waiting-merge', 'merging'])
  assert.deepEqual(members('Blocked or waiting'), [
    'loop', 'retries', 'invalid', 'blocked', 'quiet', 'decision', 'verifying', 'controlled',
    'closing', 'old-target', 'settling', 'elsewhere',
  ])
  assert.deepEqual(members('Stalled'), ['loop', 'retries', 'elsewhere'])
})

test('a parked queue entry stays visible in Merging and out of Open cards', () => {
  const parked = card('held', 'one', { hold: 'parked', in_project_queue: true })
  assert.deepEqual(metrics.filter((m) => m.match(parked)).map((m) => m.label), ['Merging'])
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

test('operator control takes precedence over a quiet host wait in the breakdown', () => {
  const wait = card('bench', 'one', { stop: 'quiet_host' })
  const held = card('held', 'one', { stop: 'quiet_host', hold: 'controlled' })
  const blocked = cards[2]
  const rows = [wait, held, blocked]
  const { match, shortcut: key } = shortcuts.find((m) => m.label === 'Waiting for quiet host')
  assert.deepEqual(rows.filter(match), [wait])
  assert.deepEqual(cardBoard(rows, defaultFilters, { shortcut: { key: 'controlled' } }).rows, [held])
  assert.deepEqual(cardBoard(rows, defaultFilters, { shortcut: { key }, project: 'one' }).rows, [wait])
  assert.deepEqual(cardBoard(rows, defaultFilters, { shortcut: { key }, project: 'two' }).rows, [])
  const filters = { ...defaultFilters, stop: 'quiet_host', run: '-', hold: '-' }
  assert.deepEqual(cardBoard(rows, filters).rows, [wait])
})

test('saved replies stay in Blocked or waiting and only the verifying run filter', () => {
  const rows = ['reserved', 'running', 'verifying'].map((run_state) =>
    card(run_state, 'one', { run: 'run-' + run_state, run_state, run_worker: 'Developer' }))
  const waiting = metrics.find((m) => m.label === 'Blocked or waiting')
  assert.deepEqual(rows.filter(waiting.match), [rows[2]])
  const shortcut = { key: waiting.shortcut }
  assert.deepEqual(cardBoard(rows, defaultFilters, { shortcut, project: 'one' }).rows, [rows[2]])
  for (const row of rows) {
    const filters = { ...defaultFilters, run: row.run_state }
    assert.deepEqual(cardBoard(rows, filters).rows, [row])
  }
})

test('toolbar search finds names and numbers outside the view without changing it', () => {
  const closed = card('abc', 'one', { name: 'PREB-1163', closed: true, links: {} })
  const parked = card('def', 'two', { name: 'DOCS-1163', hold: 'parked', effective: 5 })
  const renamed = card('ghi', 'two', { name: 'DOCS-index', source: 'https://github.com/team/docs/issues/87' })
  const rows = [closed, parked, renamed, ...cards]
  const saved = Object.freeze({ ...defaultFilters, step: 'review' })
  const view = (boardQuery) => cardBoard(rows, saved, {
    shortcut: { key: 'Decisions' }, project: 'one', query: 'parent', boardQuery,
  })
  assert.deepEqual(view(' PREB-1163 ').rows, [closed])
  assert.deepEqual(view('preb-1163').rows, [closed])
  assert.deepEqual(view('1163').rows, [parked, closed])
  assert.deepEqual(view('87').rows, [renamed])
  assert.deepEqual(view('missing').rows, [])
  for (const empty of ['', '   ']) {
    assert.equal(view(empty).searching, false)
    assert.deepEqual(view(empty).filters, defaultFilters)
    assert.deepEqual(view(empty).rows, [cards[0]])
  }
  assert.deepEqual(cardBoard(rows, defaultFilters, { query: '1163' }).rows, [])
  assert.deepEqual(cardBoard(rows, { scope: [] }, { boardQuery: '1163' }).rows, [parked, closed])
})

test('a saved issue wait follows intake even when its local card is filtered out', () => {
  const issue = 'https://github.com/demo/project/issues/13'
  const parent = card('local', 'one', { source: issue, hold: 'parked' })
  const other = card('other', 'two', { source: issue.replace('demo/project', 'team/guide') })
  const unrelated = card('unrelated', 'two', { waiting: [other.id] })
  const child = card('child', 'one', { waiting: [issue] })
  const bound = { ...child, waiting: [parent.id] }
  const saved = Object.freeze({ ...defaultFilters, prerequisite: issue.replace('demo', 'Demo') })
  const board = (rows, filters = saved, search = '') => cardBoard(rows, filters, { query: 'notes', boardQuery: search })
  assert.deepEqual(board([unrelated, other, child]).rows, [child])
  const sibling = card('sibling', 'one', { waiting: [parent.id, 'manual'] })
  const rows = [unrelated, other, parent, bound, sibling]
  assert.deepEqual(board(rows).rows, [bound, sibling])
  assert.deepEqual(cardBoard(rows, saved, { project: 'two', query: 'notes' }).rows, [])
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
    assert.deepEqual(cardBoard(rows, saved).rows, [one, two])
    assert.deepEqual(cardBoard(rows, { ...saved, prerequisite: port.id }).rows, [one])
    assert.deepEqual(cardBoard(rows, saved, { project: 'two' }).rows, [two])
  }
})
