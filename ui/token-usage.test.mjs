import assert from 'node:assert/strict'
import test from 'node:test'
import { tokenUsage } from './token-usage.mjs'

const run = (worker, start, finish, tokens) => ({ kind: 'run', worker, start, finish, metrics: { tokens } })
const chart = (...timeline) => tokenUsage({ start: 10, end: 50, now: 45, timeline }, 4)

test('stack parallel agents and sum concurrent runs by the same agent, clipping both edges', () => {
  const { series, points } = chart(
    run('Developer', 0, 30, 60),
    run('Architect', 15, 55, 40),
    run('Developer', 20, 25, 7),
    run('Staff', 40, null, 12),
    { kind: 'skip' },
    { kind: 'refusal' },
    run('Reviewer', 10, null, undefined),
  )
  assert.deepEqual([...series.keys()], ['Developer', 'Architect', 'Staff'])
  assert.deepEqual([...series.get('Developer')], [20, 27, 0, 0])
  assert.deepEqual([...series.get('Architect')], [5, 10, 10, 10])
  assert.deepEqual(points, [[15, 25], [25, 37], [35, 10], [45, 22]])
})

test('distinguish missing and zero usage, count instantaneous runs in a single bucket', () => {
  assert.deepEqual(chart(run('A', 0, 10, 22), run('B', 10, null)).points, [])
  const { series } = chart(run('A', 10, 30, 0), run('B', 20, 20, 5), run('B', 50, 50, 9))
  assert.deepEqual([...series.get('A')], [0, 0, 0, 0])
  assert.deepEqual([...series.get('B')], [0, 5, 0, 0])
})
