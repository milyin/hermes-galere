import test from 'node:test'
import assert from 'node:assert/strict'
import {
  chosen,
  compatibleRevision,
  draftFor,
  materialize,
  firstError,
  duplicate,
  fresh,
  insert,
  remove,
  locate,
  requirements,
  sequenceOf,
} from './pipeline-draft.mjs'

// A small subset of a project is enough to exercise the editor's references.
// The actual schemas, Worker and Git are covered by tests/pipeline_browser.py.
const cfg = {
  default_pipeline: 'build',
  umbrella_pipeline: 'goal',
  workers: { Builder: { model: 'keep-this' } },
  schedules: { other: { enabled: false } },
  routes: { priority: 'build' },
  signals: {
    ready: { description: 'Ready to continue' },
    done: { description: 'Publish the result' },
    report: { description: 'Publish a report', require: ['links.report'] },
    blocked: { description: 'Blocked', require: ['reason'] },
  },
  pipelines: {
    build: {
      entry: 'begin',
      states: {
        begin: {
          worker: 'Builder',
          on: {
            done: { to: 'finish', require: ['links.sample'] },
            report: { pipeline: 'findings' },
            blocked: { wait: 'resolution' },
          },
        },
        finish: { wait: 'delivery', on: { revise: { to: 'begin' }, approve: { pipeline: 'build' } } },
      },
    },
    findings: {
      input: 'report',
      entry: 'propose',
      states: { propose: { worker: 'Planner', on: { done: { to: 'propose' } } } },
    },
    goal: {
      input: 'objective',
      entry: 'wait',
      states: { wait: { operation: 'subtasks', on: { done: { to: 'wait' } } } },
    },
  },
}
const validate = (d) => firstError(d, cfg, (tag) => !!tag)
test('a clean draft round trips with every unrelated field and no rename', () => {
  assert.deepEqual(materialize(draftFor(cfg), cfg), { config: cfg })
})
test('names can be temporarily blank or collide without changing references', () => {
  const d = draftFor(cfg)
  const p = d.pipelines.build
  p.states.finish.name = 'begin'
  assert.equal(validate(d).step, 'finish')
  p.states.finish.name = 'release'
  p.states.begin.name = ''
  assert.equal(validate(d).step, 'begin')
  p.states.begin.name = 'propose'
  d.pipelines.findings.name = 'investigate'
  p.name = 'delivery'
  d.signals.done.name = 'published'
  assert.equal(validate(d), undefined)
  const { config, rename_pipelines } = materialize(d, cfg)
  assert.deepEqual(rename_pipelines, { build: 'delivery', findings: 'investigate' })
  assert.equal(config.routes.priority, 'delivery')
  const delivery = config.pipelines.delivery
  assert.equal(delivery.entry, 'propose')
  assert.equal(delivery.states.release.on.revise.to, 'propose')
  assert.equal(delivery.states.propose.on.report.pipeline, 'investigate')
  assert.deepEqual(delivery.states.propose.on.published, { to: 'release', require: ['links.sample'] })
  assert.deepEqual(config.pipelines.goal.states.wait.on, { done: { to: 'wait' } })
  assert.deepEqual(config.pipelines.investigate.states.propose.on, { published: { to: 'propose' } })
  assert.deepEqual(locate(d, 'delivery / propose / published · Invalid route.'), {
    pipe: 'build',
    step: 'begin',
    result: 'done',
    editor: 'result',
    message: 'delivery / propose / published · Invalid route.',
  })
})
test('copy and insert keep local loops, evidence and remote transfers on the right result', () => {
  const d = draftFor(cfg)
  const id = fresh(d.pipelines, '2.0 build.testCopy')
  assert.equal(id, 'build-testCopy')
  assert.deepEqual(chosen('pipeline.' + id), { pipeline: id })
  assert.deepEqual(chosen('pipeline.build.test'), { pipeline: 'build.test' })
  duplicate(d, 'build', id)
  const p = d.pipelines[id]
  assert.equal(p.states.finish.on.approve.pipeline, id)
  assert.equal(p.states.begin.on.report.pipeline, 'findings')
  insert(p, 'Tester', 'verify', 'begin', 'done')
  assert.deepEqual(p.states.begin.on.done, { to: 'verify', require: ['links.sample'] })
  assert.deepEqual(p.states.verify.on.ready, { to: 'finish' })
  assert.equal(d.pipelines.build.states.begin.on.done.to, 'finish')
  insert(p, 'Tester', 'setup')
  assert.deepEqual(sequenceOf(p), ['setup', 'begin', 'verify', 'finish'])
  remove(p, 'setup', 'begin')
  remove(p, 'verify', 'finish')
  assert.equal(validate(d), undefined)
  assert.deepEqual(p.states.begin, d.pipelines.build.states.begin)
  assert.equal(p.entry, 'begin')
})
test('a new branch cannot be published without a destination', () => {
  const d = draftFor(cfg)
  const p = d.pipelines.build
  p.states.begin.on.done = {}
  insert(p, 'Tester', 'verify', 'begin', 'done')
  assert.equal(validate(d).step, 'verify')
  assert.equal(validate(d).result, 'ready')
  assert.deepEqual(cfg.pipelines.build.states.begin.on.done, { to: 'finish', require: ['links.sample'] })
})
test('a legal custom result never picks up inherited fields from the assignment table', () => {
  const node = { worker: 'Builder', assignment: 'develop', on: { constructor: { to: 'review' } } }
  assert.deepEqual(
    requirements(
      node,
      'constructor',
      { constructor: { require: ['reason'] } },
      { required: {}, external: { develop: {} } },
    ),
    ['reason'],
  )
})

test('unrelated project edits stay in the next revision, graph or binding edits conflict', () => {
  const other = structuredClone(cfg)
  const draft = draftFor(cfg)
  const compatible = () => compatibleRevision(draft, draftFor(other), cfg, other)
  other.workers.Builder.model = 'new'
  other.schedules.other.enabled = true
  const editing = structuredClone(draft)
  editing.pipelines.build.name = 'newName'
  assert.equal(compatible(), true)
  const compiled = materialize(editing, other)
  assert.equal(compiled.config.workers.Builder.model, 'new')
  assert.equal(compiled.config.schedules.other.enabled, true)
  other.workers.Builder.role = 'Merger'
  assert.equal(compatible(), false)
  delete other.workers.Builder.role
  other.pipelines.build.entry = 'finish'
  assert.equal(compatible(), false)
  other.pipelines.build.entry = 'begin'
  other.routes.second = 'build'
  assert.equal(compatible(), false)
  delete other.routes.second
  other.signals.ready.description += '!'
  assert.equal(compatible(), false)
})
test('raw spaces and trailing commas never change requirements or add an edit on blur', () => {
  const d = draftFor(cfg)
  d.signals.done.require = ['reason', ' links.report ', '']
  const step = d.pipelines.build.states.begin
  step.on.done.require = [' links.sample ', '   ']
  assert.deepEqual(requirements(step, 'done', d.signals, { required: {}, external: {} }), [
    'reason',
    'links.report',
    'links.sample',
  ])
  const { config } = materialize(d, cfg)
  assert.deepEqual(config.signals.done.require, ['reason', 'links.report'])
  assert.deepEqual(config.pipelines.build.states.begin.on.done.require, ['links.sample'])
  assert.deepEqual(step.on.done.require, [' links.sample ', '   '])
})
