import assert from 'node:assert/strict'
import test from 'node:test'
import { incompleteTokens, laneTokens, tokenReport, tokenText, tokenUsage } from './token-usage.mjs'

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

test('lane totals preserve known counts and flag gaps without counting non-model events', () => {
  const turn = (tokens, token_status) => ({
    ...run('Developer', 10, 20, tokens),
    metrics: { tokens, token_status },
  })
  const zero = turn(0, 'complete')
  const measured = turn(48, 'complete')
  const missing = turn(undefined, 'missing')
  const partial = turn(12, 'partial')
  const other = [{ kind: 'skip' }, { kind: 'refusal' }, { kind: 'run', agent_type: 'merge' }]
  assert.equal(laneTokens(other), null)
  assert.equal(tokenText(laneTokens([zero, ...other])), '0')
  assert.equal(tokenText(laneTokens([missing])), 'Missing')
  assert.equal(tokenText(laneTokens([missing, zero])), '0 · partial')
  assert.equal(tokenText(laneTokens([measured, ...other, missing, partial]), ' tokens'), '60 tokens · partial')
  assert.equal(tokenText(laneTokens([turn(undefined, 'partial')])), 'Partial · no total')
  assert.equal(incompleteTokens([laneTokens([measured]), laneTokens([zero])]), false)
  assert.equal(incompleteTokens([laneTokens([measured]), laneTokens([missing])]), true)
})

test('retain ambiguous and historical counts, distinguishing them from a pending report', () => {
  assert.equal(tokenText(tokenReport(run('Staff', 10, 30, 0))), '0 · unknown')
  assert.equal(tokenText(tokenReport(run('Staff', 10, 30, 8))), '8 · unknown')
  assert.equal(tokenText(tokenReport(run('Staff', 10, 30))), 'Unknown')
  assert.equal(tokenText(tokenReport(run('Staff', 10, null))), 'Pending')
  assert.equal(tokenText(tokenReport({ metrics: { tokens: 0, token_status: 'unknown' } })), '0 · unknown')
})
