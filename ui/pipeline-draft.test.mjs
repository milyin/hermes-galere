import test from 'node:test'
import assert from 'node:assert/strict'
import {
  chosen,
  conditions,
  connects,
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
  resolve,
  placement,
  setChoice,
  references,
  stepError,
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
  loop_limit: 3,
  steps: {
    build: {
      worker: 'Builder',
      prompt: 'Build the library. {{choices}}',
      choices: {
        done: { prompt: 'Publish the result', require: ['links.sample'] },
        report: { prompt: 'Publish a report', publish: 'report' },
        blocked: { prompt: 'Explain why', require: ['reason'] },
      },
    },
    findings: {
      worker: 'Planner',
      prompt: 'Assess. {{choices}}',
      choices: { done: { prompt: 'I have written up the plan.' } },
    },
    measure: {
      worker: 'Tester',
      prompt: 'Compare performance. {{choices}}',
      choices: { ready: { prompt: 'All clear.' }, blocked: { prompt: 'Explain why.' } },
    },
  },
  pipelines: {
    build: {
      entry: 'begin',
      states: {
        begin: {
          step: 'build',
          on: {
            done: { to: 'finish' },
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
      states: { propose: { step: 'findings', on: { done: { to: 'propose' } } } },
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
  d.steps.build.choices.done.name = 'published'
  assert.equal(validate(d), undefined)
  const { config, rename_pipelines } = materialize(d, cfg)
  assert.deepEqual(rename_pipelines, { build: 'delivery', findings: 'investigate' })
  assert.equal(config.routes.priority, 'delivery')
  const delivery = config.pipelines.delivery
  assert.equal(delivery.entry, 'propose')
  assert.equal(delivery.states.release.on.revise.to, 'propose')
  assert.equal(delivery.states.propose.on.report.pipeline, 'investigate')
  assert.deepEqual(delivery.states.propose.on.published, { to: 'release' })
  assert.deepEqual(config.pipelines.goal.states.wait.on, { done: { to: 'wait' } })
  assert.deepEqual(config.pipelines.investigate.states.propose.on, { done: { to: 'propose' } })
  assert.deepEqual(locate(d, 'delivery / propose / published · Invalid route.'), {
    pipe: 'build',
    step: 'begin',
    result: 'done',
    editor: 'step',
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
  insert(p, placement('verify', 'step', 'measure', d), 'ready', 'begin', 'done')
  assert.deepEqual(p.states.begin.on.done, { to: 'verify' })
  assert.deepEqual(p.states.verify.on.ready, { to: 'finish' })
  assert.equal(d.pipelines.build.states.begin.on.done.to, 'finish')
  insert(p, placement('setup', 'step', 'measure', d), 'ready')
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
  insert(p, placement('verify', 'step', 'measure', d), 'ready', 'begin', 'done')
  assert.equal(validate(d).step, 'verify')
  assert.equal(validate(d).result, 'ready')
  assert.deepEqual(cfg.pipelines.build.states.begin.on.done, { to: 'finish' })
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
  other.steps.measure.choices.ready.prompt += '!'
  assert.equal(compatible(), false)
})
test('raw spaces and trailing commas never change requirements or add an edit on blur', () => {
  const d = draftFor(cfg)
  const def = d.steps.build
  def.choices.done.require = ['reason', ' links.report ', '']
  const p = d.pipelines.build
  const node = resolve(p, p.states.begin, d.steps)
  assert.deepEqual(requirements(node, 'done', null, { inputs_required: {}, external_inputs: {} }), [
    'reason',
    'links.report',
  ])
  const { config } = materialize(d, cfg)
  assert.deepEqual(config.steps.build.choices.done.require, ['reason', 'links.report'])
  assert.deepEqual(def.choices.done.require, ['reason', ' links.report ', ''])
})

test('edit choices across every use, keep renamed routes and require new destinations', () => {
  const d = draftFor(cfg)
  duplicate(d, 'build', 'fast')
  const normal = d.pipelines.build.states.begin
  const fast = d.pipelines.fast.states.begin
  fast.on.done = { to: 'begin' }
  d.steps.build.choices.done.name = 'published'
  d.steps.build.name = 'implement'
  setChoice(d, 'build', 'blocked', null)
  setChoice(d, 'build', 'escalate', { name: 'escalate', prompt: 'Outside scope.' })
  assert.deepEqual(
    references(d, 'step', 'build').map((r) => r.label),
    ['build / begin', 'fast / begin'],
  )
  assert.deepEqual(normal.on.escalate, {})
  assert.deepEqual(fast.on.escalate, {})
  assert.equal(validate(d).pipe, 'build')
  normal.on.escalate = { wait: 'resolution' }
  assert.equal(validate(d).pipe, 'fast')
  fast.on.escalate = { to: 'finish' }
  assert.equal(validate(d), undefined)
  const { config } = materialize(d, cfg)
  const a = config.pipelines.build.states.begin
  const b = config.pipelines.fast.states.begin
  assert.equal(a.step, 'implement')
  assert.equal(b.step, 'implement')
  assert.deepEqual(a.on.published, { to: 'finish' })
  assert.deepEqual(b.on.published, { to: 'begin' })
  assert.deepEqual(Object.keys(config.steps.implement.choices), Object.keys(a.on))
  assert.deepEqual(Object.keys(a.on), Object.keys(b.on))
  assert.equal(a.on.blocked, undefined)
  assert.equal(b.on.blocked, undefined)
  assert.deepEqual(config.steps.findings, cfg.steps.findings)
})

test('a cloned step keeps matching outcomes only, even after an unsaved rename', () => {
  const d = draftFor(cfg),
    p = d.pipelines.build
  const next = structuredClone(d.steps.build)
  d.steps.copy = next
  next.name = 'investigate'
  next.choices.done.name = 'published'
  next.choices.analysis = { name: 'done', prompt: 'Return for rework.' }
  delete next.choices.report
  const node = placement('begin', 'step', 'copy', d, null, p.states.begin)
  assert.deepEqual(node.on, { done: {}, analysis: { to: 'finish' }, blocked: { wait: 'resolution' } })
  p.states.begin = node
  assert.match(validate(d).message, /published/)
  node.on.done = { to: 'finish' }
  assert.equal(validate(d), undefined)
  const draft = materialize(d, cfg).config
  assert.equal(draft.pipelines.build.states.begin.step, 'investigate')
  assert.deepEqual(draft.pipelines.build.states.begin.on.published, { to: 'finish' })
  assert.equal(draft.steps.investigate.choices.done.prompt, 'Return for rework.')
  assert.deepEqual(draft.steps.build, cfg.steps.build)
})

test('a publication belongs to a choice and never follows its route', () => {
  const d = draftFor(cfg)
  const p = d.pipelines.build
  const choice = d.steps.build.choices.done
  const catalog = {
    publications: {
      delivery: { title: 'Pull requests', require: [], external: ['links.delivery'] },
      review: { title: 'Delivery review', require: [], external: [] },
    },
    inputs_required: {},
    external_inputs: {},
  }
  choice.publish = 'delivery'
  for (const route of [{ to: 'finish' }, { to: 'begin' }, { pipeline: 'build' }]) {
    p.states.begin.on.done = route
    const node = resolve(p, p.states.begin, d.steps)
    assert.deepEqual(requirements(node, 'done', null, catalog), ['links.sample', 'links.delivery on GitHub'])
    assert.equal(
      conditions(node, 'done', null, catalog),
      'Signed pull requests · Needs links.sample, links.delivery on GitHub',
    )
    assert.equal(materialize(d, cfg).config.steps.build.choices.done.publish, 'delivery')
  }
  choice.publish = 'review'
  delete choice.require
  assert.equal(
    conditions(resolve(p, p.states.begin, d.steps), 'done', null, catalog),
    'Signed delivery review',
  )
  choice.publish = 'integration'
  assert.equal(materialize(d, cfg).config.pipelines.build.states.begin.requires_closed, true)
  delete choice.publish
  assert.equal(materialize(d, cfg).config.pipelines.build.states.begin.requires_closed, undefined)
})

test('outstanding work and review gaps need reassessment before another review or decision', () => {
  const d = draftFor(cfg)
  const p = d.pipelines.goal
  d.steps.check = { choices: { pass: { publish: 'findings' } } }
  p.states.audit = { step: 'check' }
  p.states.confirm = { wait: 'objective' }
  p.states.assess = { step: 'findings' }
  d.steps.findings.choices.done.publish = 'assessment'
  d.pipelines.other = { ...p, entry: 'audit' }
  for (const publish of ['worklist', 'gaps']) {
    d.steps.custom = { choices: { retry: { publish } } }
    const allowed = (route) => connects(d, p, { step: 'custom' }, 'retry', route)
    assert.equal(allowed({ to: 'audit' }), false)
    assert.equal(allowed({ to: 'confirm' }), false)
    assert.equal(allowed({ pipeline: 'other' }), false)
    assert.equal(allowed({ to: 'assess' }), true)
    assert.equal(allowed({ to: 'wait' }), true)
  }
})

test('changing a publication points to any incompatible destination without deleting it', () => {
  const d = draftFor(cfg)
  const node = d.pipelines.build.states.begin
  const choice = d.steps.build.choices.done
  choice.publish = 'report'
  assert.equal(validate(d).result, 'done')
  assert.deepEqual(node.on.done, { to: 'finish' })
  node.on.done = { pipeline: 'findings' }
  assert.equal(validate(d), undefined)
  choice.publish = 'delivery'
  assert.equal(validate(d).result, 'done')
  node.on.done = { wait: 'resolution' }
  assert.equal(validate(d).result, 'done')
  delete choice.publish
  assert.equal(validate(d), undefined)
  choice.publish = 'integration'
  node.on.done = { to: 'finish' }
  assert.equal(validate(d).result, 'done')
  d.pipelines.build.states.finish = { name: 'close', operation: 'close', on: {} }
  assert.equal(validate(d), undefined)
})

test('old workflows still show fields supplied by separate check positions', () => {
  const d = draftFor(cfg),
    p = d.pipelines.build
  const catalog = { inputs_required: {}, external_inputs: { check_delivery: ['links.delivery'] } }
  const node = p.states.begin
  assert.deepEqual(requirements(resolve(p, node, d.steps), 'done', null, catalog), ['links.sample'])
  p.states.finish = { operation: 'check_delivery' }
  assert.deepEqual(requirements(resolve(p, node, d.steps), 'done', null, catalog), [
    'links.sample',
    'links.delivery on GitHub',
  ])
  assert.deepEqual(d.steps.build.choices.done.require, ['links.sample'])
})

test('a route to delivery verification persists the mandatory wait shown in the editor', () => {
  const d = draftFor(cfg)
  const states = d.pipelines.build.states
  states.finish = { name: 'verify', operation: 'verify_delivery', on: {} }
  states.begin.requires_closed = false
  const value = materialize(d, cfg).config
  assert.equal(value.pipelines.build.states.begin.requires_closed, true)
  assert.equal(states.begin.requires_closed, false)
})

test('a draft points to the exact definition, choice or loop limit that needs attention', () => {
  const d = draftFor(cfg)
  const def = d.steps.build
  def.prompt = '{{choices}} {{choices}}'
  assert.equal(validate(d).id, 'build')
  assert.equal(stepError(d, cfg, 'build').field, 'prompt')
  def.prompt = 'Explain \\{{choices}} and choose {{choices}}'
  assert.equal(stepError(d, cfg, 'build'), undefined)
  def.prompt = 'Choose {{choices}}'
  def.choices.done.prompt = '  '
  assert.equal(validate(d).choice, 'done')
  def.choices.done.prompt = 'Keep going.'
  def.choices.done.require = ['reason', 'reason']
  assert.equal(validate(d).field, 'require')
  def.choices.done.require = ['links.any']
  assert.deepEqual(locate(d, 'Operation build / done · Error'), {
    page: 'steps',
    kind: 'step',
    id: 'build',
    choice: 'done',
    message: 'Operation build / done · Error',
  })
  for (const n of [0, 1.5, '', 101]) {
    d.loop_limit = n
    assert.equal(validate(d).field, 'limit')
  }
  d.loop_limit = 1
  assert.equal(validate(d), undefined)
})
