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
