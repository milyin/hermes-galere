import assert from 'node:assert/strict'
import test from 'node:test'
import { cardTree } from './card-tree.mjs'

const card = (id, ...dependencies) => ({ id, dependencies })
const outline = (tree) => tree.map(({ row, depth }) => [row.id, depth])
const ids = (refs) => refs.map(({ row }) => row.id)

test('keep priority order among siblings and show a shared dependent once', () => {
  const root = card('root')
  const a = card('a', 'root')
  const b = card('b', 'root')
  const child = card('child', 'a', 'b')
  const tree = cardTree([root, a, b, child], [b, a, child, root])
  assert.deepEqual(outline(tree), [['root', 0], ['b', 1], ['child', 2], ['a', 1]])
  assert.deepEqual(ids(tree[2].needs), ['a', 'b'])
  assert.deepEqual(ids(tree[3].shared), ['child'])
})

test('retain direct references across filters without inventing a transitive branch', () => {
  const root = card('root')
  const a = card('a', 'root')
  const b = card('b', 'root')
  const child = card('child', 'a', 'b')
  const cards = [root, a, b, child]
  const tree = cardTree(cards, [root, child])
  assert.deepEqual(outline(tree), [['root', 0], ['child', 0]])
  assert.deepEqual(ids(tree[0].filtered), ['a', 'b'])
  assert.ok(tree[1].needs.every((ref) => ref.hidden))
  assert.deepEqual(outline(cardTree(cards, [root, b, child])), [['root', 0], ['b', 1], ['child', 2]])
  assert.deepEqual(cardTree(cards, []), [])
})

test('qualify duplicate issue numbers even when the other repository is filtered out', () => {
  const a = { ...card('a'), source: 'https://github.com/acme/web/issues/42' }
  const b = { ...card('b', 'a'), source: 'https://github.com/acme/api/issues/42' }
  const c = { ...card('c', 'a'), source: 'https://github.com/acme/web/issues/43' }
  const tree = cardTree([a, b, c], [a, c])
  assert.equal(tree[0].label, 'acme/web#42')
  assert.equal(tree[0].filtered[0].label, 'acme/api#42')
  assert.equal(tree[1].label, '#43')
})

test('continue lines across nested subtrees only while a sibling remains visible', () => {
  const cards = [
    card('root'), card('a', 'root'), card('b', 'a'), card('c', 'b'),
    card('d', 'a'), card('e', 'root'), card('other'),
  ]
  const guides = (visible) => cardTree(cards, visible).map((entry) => entry.guides)
  assert.deepEqual(guides(cards), [[], [1], [1, 2], [1, 2], [1], [], []])
  assert.deepEqual(guides(cards.filter((row) => row.id !== 'e')), [[], [], [2], [2], [], []])
})

const issue = (number, project = 'port') => ({
  ...card(project + '-' + number), project, source: 'https://github.com/acme/web/issues/' + number,
})
const plan = (priority, ...items) => ({ priority, children: items.map((item) => item.source) })

test('nest checklists in their own order, even when board priority puts a shared member first', () => {
  const member = issue(11)
  const nested = { ...issue(12), plan: plan(800, member) }
  const last = issue(13)
  const goal = { ...issue(1), plan: plan(900, nested, last) }
  const other = { ...issue(2), plan: plan(700, member) }
  const cards = [other, member, last, nested, goal]
  const tree = cardTree(cards, cards)
  assert.deepEqual(outline(tree), [
    ['port-2', 0], ['port-1', 0], ['port-12', 1], ['port-11', 2], ['port-13', 1],
  ])
  assert.deepEqual(ids(tree[0].sharedItems), [member.id])
  assert.deepEqual(ids(tree[3].umbrellas), [nested.id, other.id])
  assert.deepEqual(tree[3].guides, [1])
  assert.equal(tree[4].planItem.position, 2)

  const filtered = cardTree(cards, [goal, last, other, member])
  assert.deepEqual(outline(filtered), [['port-1', 0], ['port-13', 1], ['port-2', 0], ['port-11', 1]])
  assert.deepEqual(ids(filtered[0].filteredItems), [nested.id])
  assert.equal(filtered[1].planItem.position, 2)
  assert.equal(filtered[3].planItem.umbrella.id, other.id)
  assert.ok(filtered[3].umbrellas[0].hidden)
})

test('retain ordinary prerequisites without letting a reverse branch swallow a plan', () => {
  const base = issue(3)
  const item = { ...issue(12), dependencies: [base.id] }
  const goal = { ...issue(1), plan: plan(900, item), dependencies: [item.id] }
  const cards = [base, item, goal]
  const tree = cardTree(cards, cards)
  assert.deepEqual(outline(tree), [['port-3', 0], ['port-1', 0], ['port-12', 1]])
  assert.deepEqual(ids(tree[0].shared), [item.id])
  assert.deepEqual(ids(tree[2].shared), [goal.id])
  assert.deepEqual(ids(tree[2].needs), [base.id])
  assert.deepEqual(ids(tree[1].needs), [item.id])
  assert.deepEqual(outline(cardTree(cards, [item, base])), [['port-3', 0], ['port-12', 1]])
})

test('a saved plan only links cards in its own project, including after closure', () => {
  const item = { ...issue(12), closed: true }
  const other = issue(12, 'docs')
  const external = issue(13, 'docs')
  const goal = { ...issue(1), closed: true, plan: plan(900, item, external) }
  const cards = [item, goal, other, external]
  const tree = cardTree(cards, cards)
  assert.deepEqual(outline(tree), [['port-1', 0], ['port-12', 1], ['docs-12', 0], ['docs-13', 0]])
  assert.deepEqual(tree[2].umbrellas, [])
  assert.deepEqual(ids(cardTree(cards, [goal, other])[0].filteredItems), [item.id])
})
